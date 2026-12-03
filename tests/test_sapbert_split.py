"""The SapBERT service, sized to cut cost, with one Cloudflare container that only ever gets text.

Lecture PDFs are read on the user's computer now (anking_pdf.py), so the Docling container is gone. Checks, offline
and without the models:
  - app.py: usable_cpus() (CPU affinity capped by the cgroup cpu.max quota), model_threads() (THREADS, else usable
    CPUs), memory_mb() (peak RSS, cgroup memory.max), the /health fields (cpus, memory_mb; no parser/role any more),
    /match answering and /parse gone (404), main() loading SapBERT, the index and MedCPT (no SAPBERT_ROLE);
  - no Docling anywhere in sapbert_server (no docling_parse.py, no Dockerfile.docling, nothing in the code);
  - wrangler.toml: one container class with a custom size that meets Cloudflare's 3 GiB-per-vCPU rule, the SAPBERT
    binding only, and migration v3 deleting DoclingContainer; the Dockerfile's THREADS matches its vcpu;
  - worker/index.js routing, run in Node with a stand-in @cloudflare/containers: only POST /match and GET /health
    reach the container (skipped if Node isn't installed);
  - the deploy workflow: its jq health checks, waiting while /health comes from the old image (no "cpus"), and the
    step retiring the Docling container before the deploy.
Needs numpy. Run from the repo root."""
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import tomllib
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRV = os.path.join(ROOT, "sapbert_server")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


app = load("sapbert_app_split", "sapbert_server/app.py")

ok = fail = 0


def check(label, cond, detail=""):
    global ok, fail
    ok += bool(cond)
    fail += not cond
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  [{detail}]"))


def fake_embed(texts):
    out = np.zeros((len(texts), 64), dtype=np.float32)
    for i, t in enumerate(texts):
        for w in t.lower().split():
            out[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)


class Env:
    """Set/unset environment variables for a block, then restore them."""

    def __init__(self, **kw):
        self.kw, self.old = kw, {}

    def __enter__(self):
        for k, v in self.kw.items():
            self.old[k] = os.environ.get(k)
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def __exit__(self, *a):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def fake_fs(files):
    """An open() that serves the given /sys paths (None = missing) and the real files otherwise."""
    real = open

    def _open(path, *a, **kw):
        if path in files:
            if files[path] is None:
                raise FileNotFoundError(path)
            return io.StringIO(files[path])
        return real(path, *a, **kw)
    return _open


def with_host(affinity, cpu_max, memory_max="max", fn=None):
    """Run fn with a mocked CPU affinity (int, or an exception) and cgroup files, then put things back."""
    had_aff = hasattr(app.os, "sched_getaffinity")
    orig_aff = getattr(app.os, "sched_getaffinity", None)
    if isinstance(affinity, type) and issubclass(affinity, BaseException):
        def aff(_pid):
            raise affinity()
    else:
        def aff(_pid):
            return set(range(affinity))
    app.os.sched_getaffinity = aff
    app.open = fake_fs({"/sys/fs/cgroup/cpu.max": cpu_max, "/sys/fs/cgroup/memory.max": memory_max})
    try:
        return fn()
    finally:
        del app.open
        if had_aff:
            app.os.sched_getaffinity = orig_aff
        else:
            del app.os.sched_getaffinity


print("== usable_cpus: affinity capped by the cgroup quota")
check("1 vCPU quota on an 8-core host -> 1", with_host(8, "100000 100000\n", fn=app.usable_cpus) == 1)
check("2 vCPU quota on an 8-core host -> 2", with_host(8, "200000 100000\n", fn=app.usable_cpus) == 2)
check("a fractional quota rounds up (1.5 vCPU -> 2)", with_host(8, "150000 100000", fn=app.usable_cpus) == 2)
check("a tiny quota still gives 1", with_host(8, "1000 100000", fn=app.usable_cpus) == 1)
check("quota larger than the affinity: affinity wins", with_host(2, "800000 100000", fn=app.usable_cpus) == 2)
check('"max" (no quota) -> the affinity', with_host(4, "max 100000\n", fn=app.usable_cpus) == 4)
check("no cpu.max (cgroup v1 / not Linux) -> the affinity", with_host(3, None, fn=app.usable_cpus) == 3)
check("a garbled cpu.max is ignored", with_host(3, "garbage", fn=app.usable_cpus) == 3)
check("an empty cpu.max is ignored", with_host(3, "", fn=app.usable_cpus) == 3)
check("no sched_getaffinity -> os.cpu_count(), still capped by the quota",
      with_host(OSError, "100000 100000", fn=app.usable_cpus) == 1
      and with_host(OSError, None, fn=app.usable_cpus) == max(1, os.cpu_count() or 1))
check("never less than 1", with_host(0, None, fn=app.usable_cpus) == 1)

print("== model_threads: THREADS, else usable CPUs")
with Env(THREADS="1"):
    check("THREADS=1 -> 1 even on a 4-CPU host", with_host(4, None, fn=app.model_threads) == 1)
with Env(THREADS="3"):
    check("THREADS=3 -> 3", with_host(1, None, fn=app.model_threads) == 3)
with Env(THREADS=None):
    check("THREADS unset -> usable CPUs (quota applied)", with_host(8, "200000 100000", fn=app.model_threads) == 2)
for bad in ("", "0", "-2", "two", "1.5"):
    with Env(THREADS=bad):
        check(f"THREADS={bad!r} (invalid) -> usable CPUs", with_host(4, "100000 100000", fn=app.model_threads) == 1)
src = open(os.path.join(SRV, "app.py")).read()
check("both ONNX sessions use model_threads() (onnxruntime's 0 ignores affinity and cgroups)",
      src.count("intra_op_num_threads = model_threads()") == 2 and 'intra_op_num_threads = int(' not in src)

print("== memory_mb: peak RSS and the cgroup limit")
m = with_host(1, None, "3221225472\n", fn=app.memory_mb)
check("memory.max 3 GiB -> limit 3072", m["limit"] == 3072, m)
check("peak is this process's RSS in MB (> 10, < 100000)", 10 < m["peak"] < 100000, m)
check('memory.max "max" -> limit 0 (unknown)', with_host(1, None, "max\n", fn=app.memory_mb)["limit"] == 0)
check("no memory.max -> limit 0", with_host(1, None, None, fn=app.memory_mb)["limit"] == 0)
check("garbled memory.max -> limit 0", with_host(1, None, "lots", fn=app.memory_mb)["limit"] == 0)


def serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def get(url, key=""):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"} if key else {})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def post(url, data, ctype="application/json", key=""):
    h = {"Content-Type": ctype}
    if key:
        h["Authorization"] = f"Bearer {key}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h)) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


BODY = json.dumps({"queries": ["digoxin inhibits na k atpase"],
                   "candidates": ["digoxin inhibits the na k atpase pump", "krebs cycle"]}).encode()

print("== /health: CPUs and memory (no parser, no role)")
with Env(THREADS="1"):
    srv, url = serve(app.make_handler(fake_embed, ""))
    h = get(url + "/health")
    srv.shutdown()
check("health keeps the old fields", h.get("ok") is True and h.get("model") == app.MODEL_NAME
      and h.get("anking_notes") == 0 and h.get("reranker") == "", h)
check("health no longer says parser or role (there's one container, matching only)",
      "parser" not in h and "role" not in h, h)
cpus = h.get("cpus") or {}
check("health: cpus.seen / usable / threads are numbers", all(isinstance(cpus.get(k), int) for k in
                                                               ("seen", "usable", "threads")), cpus)
check("health: cpus.threads follows THREADS, usable <= seen", cpus.get("threads") == 1
      and 1 <= cpus.get("usable", 0) <= max(cpus.get("seen", 0), 1), cpus)
mem = h.get("memory_mb") or {}
check("health: memory_mb.peak and .limit are numbers, peak > 0",
      isinstance(mem.get("peak"), int) and isinstance(mem.get("limit"), int) and mem["peak"] > 0, mem)

print("== the handler: /match only, no /parse")
check("make_handler(embed, key, index=None, cross=None, load=None): no parse_pdf or role parameter",
      list(__import__("inspect").signature(app.make_handler).parameters) == ["embed", "key", "index", "cross", "load"])
srv, url = serve(app.make_handler(fake_embed, "k"))
code, res = post(url + "/match", BODY, key="k")
check("/match answers", code == 200 and res["results"][0][0][0] == 0, (code, res))
code, res = post(url + "/match", BODY)
check("/match without the key is 401", code == 401, code)
code, res = post(url + "/parse", b"%PDF-1.4 test", "application/pdf", key="k")
check("/parse is gone: 404 (PDFs are read on the user's computer)", code == 404, (code, res))
code, res = post(url + "/parse", b"%PDF-1.4 test", "application/pdf")
check("/parse without the key: 404 too, nothing read", code == 404, code)
srv.shutdown()
for gone in ("NoParser", "NoMatcher", "MAX_PDF_BYTES"):
    check(f"app.py has no {gone} any more", not hasattr(app, gone))

print("== main(): always loads SapBERT, the index and MedCPT")


def run_main(role=None):
    seen = {"embedder": 0, "index": 0, "handler": None}

    class FakeEmbedder:
        def __init__(self, d):
            seen["embedder"] += 1

        def __call__(self, texts):
            return fake_embed(texts)

    class FakeServer:
        def __init__(self, addr, handler):
            seen["handler"] = handler

        def serve_forever(self):
            pass

    orig = (app.Embedder, app.AnkingIndex.load, app.ThreadingHTTPServer, app.make_handler)

    def fake_load(path):
        seen["index"] += 1
        return None

    def rec_handler(*args, **kw):
        seen["args"] = (args, kw)
        return orig[3](*args, **kw)

    app.Embedder, app.ThreadingHTTPServer, app.make_handler = FakeEmbedder, FakeServer, rec_handler
    app.AnkingIndex.load = staticmethod(fake_load)
    out = io.StringIO()
    old_stdout = sys.stdout
    try:
        with Env(SAPBERT_ROLE=role, MEDCPT_DIR=tempfile.gettempdir() + "/no-medcpt-here"):
            sys.stdout = out
            app.main()
        return seen, None, out.getvalue()
    except SystemExit as e:
        return seen, e, out.getvalue()
    finally:
        sys.stdout = old_stdout
        app.Embedder, app.AnkingIndex.load, app.ThreadingHTTPServer, app.make_handler = orig


s, err, out = run_main()
check("main(): SapBERT and the index load, the handler gets (embed, key, index, cross)",
      err is None and s["embedder"] == 1 and s["index"] == 1 and len(s["args"][0]) == 4 and not s["args"][1], (s, err))
check("main() prints no PDF reader", "PDF" not in out and "Docling" not in out, out)
s, err, _ = run_main("parse")
check("a leftover SAPBERT_ROLE is ignored (no role any more): still loads the matcher", err is None
      and s["embedder"] == 1, (s, err))

print("== no Docling anywhere in sapbert_server")
check("docling_parse.py is gone", not os.path.exists(os.path.join(SRV, "docling_parse.py")))
check("Dockerfile.docling is gone", not os.path.exists(os.path.join(SRV, "Dockerfile.docling")))
code_files = []
for d, dirs, files in os.walk(SRV):
    dirs[:] = [x for x in dirs if x not in ("__pycache__", "node_modules", "index", "model", "medcpt")]
    for f in files:
        if f.endswith((".py", ".js", ".mjs", ".sh", ".txt")) or f.startswith("Dockerfile"):
            code_files.append(os.path.join(d, f))
with_docling = [os.path.relpath(f, ROOT) for f in code_files
                if re.search(r"docling|/parse\b|SAPBERT_ROLE", open(f, encoding="utf-8").read(), re.I)]
check("no code, Dockerfile or requirements in sapbert_server mention Docling, /parse or SAPBERT_ROLE",
      not with_docling and code_files, with_docling)

print("== wrangler.toml: one right-sized container")
cfg = tomllib.load(open(os.path.join(SRV, "wrangler.toml"), "rb"))
cons = {c["class_name"]: c for c in cfg.get("containers", [])}
check("one container class: SapbertContainer", set(cons) == {"SapbertContainer"}, list(cons))
c = cons.get("SapbertContainer", {})
it = c.get("instance_type")
check("SapbertContainer: image ./Dockerfile", c.get("image") == "./Dockerfile", c.get("image"))
check("SapbertContainer: a custom instance type (vcpu, memory_mib, disk_mb)",
      isinstance(it, dict) and all(isinstance(it.get(k), int) for k in ("vcpu", "memory_mib", "disk_mb")), it)
if isinstance(it, dict):
    check("SapbertContainer: >= 3 GiB memory per vCPU (Cloudflare's rule for custom sizes)",
          it.get("memory_mib", 0) >= 3072 * it.get("vcpu", 1), it)
check("SapbertContainer: 1 vCPU / 3 GiB / 4 GB disk (the cheap size)",
      it == {"vcpu": 1, "memory_mib": 3072, "disk_mb": 4000}, it)
check("the container rolls a new image out in one step (else a fresh container can start on the old image)",
      c.get("rollout_step_percentage") == 100)
binds = {b["name"]: b["class_name"] for b in cfg.get("durable_objects", {}).get("bindings", [])}
check("bindings: only SAPBERT -> SapbertContainer", binds == {"SAPBERT": "SapbertContainer"}, binds)
migs = cfg.get("migrations", [])
check("migrations v1, v2 kept (Cloudflare replays them), v3 deletes DoclingContainer",
      [m.get("tag") for m in migs] == ["v1", "v2", "v3"] and migs[0].get("new_sqlite_classes") == ["SapbertContainer"]
      and migs[1].get("new_sqlite_classes") == ["DoclingContainer"]
      and migs[2].get("deleted_classes") == ["DoclingContainer"], migs)
check("no request logs (cards are private)", cfg.get("observability", {}).get("enabled") is False)

print("== Dockerfile: threads match vCPUs; no Docling")


def env_of(dockerfile):
    text = open(os.path.join(SRV, dockerfile)).read()
    joined = re.sub(r"\\\n\s*", " ", text)
    env = {}
    for line in joined.splitlines():
        if line.startswith("ENV "):
            env.update(dict(re.findall(r"(\w+)=(\S+)", line)))
    return text, env


match_text, match_env = env_of("Dockerfile")
vcpu = (it or {}).get("vcpu")
check(f"Dockerfile: THREADS = OMP_NUM_THREADS = wrangler vcpu ({vcpu})",
      match_env.get("THREADS") == str(vcpu) and match_env.get("OMP_NUM_THREADS") == str(vcpu), match_env)
check("Dockerfile: no SAPBERT_ROLE any more", "SAPBERT_ROLE" not in match_env, match_env)
runtime = match_text.split("\nFROM ")[-1]       # the last stage is what runs
check("Dockerfile: the runtime stage installs no Docling or torch",
      "docling" not in runtime.lower() and "torch" not in runtime and "whl/cpu" not in runtime, runtime[:200])
check("Dockerfile: the runtime stage has onnxruntime, the models and app.py",
      "onnxruntime==" in runtime and "/app/model" in runtime and "/app/medcpt" in runtime and "app.py" in runtime)
check("the image runs as nobody", "USER nobody" in match_text)

print("== worker/index.js routing (Node)")
node = shutil.which("node")
if not node:
    print("SKIP Node isn't installed; worker routing not checked")
else:
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(os.path.join(SRV, "worker", "index.js"), os.path.join(d, "index.mjs"))
        pkg = os.path.join(d, "node_modules", "@cloudflare", "containers")
        os.makedirs(pkg)
        with open(os.path.join(pkg, "package.json"), "w") as f:
            json.dump({"name": "@cloudflare/containers", "type": "module", "main": "index.js"}, f)
        with open(os.path.join(pkg, "index.js"), "w") as f:
            f.write("""
export const calls = [];
export class Container { constructor(ctx, env) { this.ctx = ctx; this.env = env; } }
export function getContainer(binding, name) {
  return { fetch: async (req) => {
    const u = new URL(req.url);
    calls.push({ binding: binding && binding.name, name, method: req.method, path: u.pathname,
                 auth: req.headers.get("authorization"), body: req.method === "POST" ? await req.text() : null });
    return new Response(JSON.stringify({ from: binding && binding.name }), { headers: { "content-type": "application/json" } });
  } };
}
""")
        with open(os.path.join(d, "run.mjs"), "w") as f:
            f.write("""
import * as mod from "./index.mjs";
import { calls } from "@cloudflare/containers";
const worker = mod.default, { SapbertContainer } = mod;
const env = { SAPBERT_KEY: "k3y", SAPBERT: { name: "SAPBERT" }, DOCLING: { name: "DOCLING" } };
const auth = { authorization: "Bearer k3y" };
const cases = [
  ["GET", "/health", auth], ["POST", "/match", auth, "{}"], ["GET", "/health/", auth], ["POST", "/match/", auth, "{}"],
  ["POST", "/match", {}, "{}"], ["GET", "/health", { authorization: "Bearer nope" }],
  ["POST", "/parse", auth, "%PDF"], ["GET", "/parse/health", auth], ["GET", "/parse/health/", auth],
  ["POST", "/parse", {}, "%PDF"], ["GET", "/parse", auth], ["GET", "/match", auth], ["POST", "/health", auth, "x"],
  ["GET", "/other", auth], ["PUT", "/match", auth, "{}"],
];
const out = [];
for (const [method, path, headers, body] of cases) {
  const before = calls.length;
  const r = await worker.fetch(new Request("https://svc.example" + path, { method, headers, body }), env);
  out.push({ method, path, status: r.status, call: calls.length > before ? calls[calls.length - 1] : null });
}
const nokey = await worker.fetch(new Request("https://svc.example/health", { headers: auth }), { SAPBERT: env.SAPBERT });
const s = new SapbertContainer({}, env);
console.log(JSON.stringify({ out, nokey: nokey.status, calls: calls.length, exports: Object.keys(mod).sort(),
  sapbert: { sleepAfter: s.sleepAfter, port: s.defaultPort, internet: s.enableInternet, env: s.envVars } }));
""")
        p = subprocess.run([node, "run.mjs"], cwd=d, capture_output=True, text=True, timeout=60)
        try:
            res = json.loads(p.stdout.strip().splitlines()[-1])
        except (IndexError, ValueError):
            res = None
        check("the worker runs under Node with a stand-in @cloudflare/containers", res is not None, p.stderr[-800:])
        if res:
            out = res["out"]
            check("the worker exports only the default handler and SapbertContainer (no DoclingContainer)",
                  res["exports"] == ["SapbertContainer", "default"], res["exports"])
            c = out[0]["call"] or {}
            check("GET /health -> SAPBERT, instance main-<hash>", out[0]["status"] == 200 and c.get("binding") == "SAPBERT"
                  and re.fullmatch(r"main-[0-9a-f]{12}", c.get("name", "")) and c.get("path") == "/health", c)
            main_name = c.get("name")
            check("the instance name hashes the key (never the key itself)", main_name and "k3y" not in main_name)
            c = out[1]["call"] or {}
            check("POST /match -> SAPBERT, same instance, body and key passed on", out[1]["status"] == 200
                  and c.get("binding") == "SAPBERT" and c.get("name") == main_name and c.get("body") == "{}"
                  and c.get("auth") == "Bearer k3y", c)
            check("trailing slashes still route (/health/, /match/)",
                  all(o["status"] == 200 and (o["call"] or {}).get("binding") == "SAPBERT" for o in out[2:4]), out[2:4])
            check("no key on /match: 401 and no container woken", out[4]["status"] == 401 and out[4]["call"] is None,
                  out[4])
            check("wrong key on /health: 401 and no container woken", out[5]["status"] == 401 and out[5]["call"] is None,
                  out[5])
            for o in out[6:]:
                if o["path"] == "/parse" and o["method"] == "POST" and o["status"] == 401:
                    check("POST /parse without the key: 401, no container woken", o["call"] is None, o)
                    continue
                check(f"{o['method']} {o['path']}: 404, no container woken (only /match and /health route)",
                      o["status"] == 404 and o["call"] is None, o)
            check("no SAPBERT_KEY on the worker: 503", res["nokey"] == 503, res["nokey"])
            check("exactly the 4 good requests reached a container, all SAPBERT", res["calls"] == 4, res["calls"])
            cfg_c = res["sapbert"]
            check("container: sleepAfter stays 10m, port 8080, no internet, gets the key",
                  cfg_c["sleepAfter"] == "10m" and cfg_c["port"] == 8080 and cfg_c["internet"] is False
                  and cfg_c["env"] == {"SAPBERT_KEY": "k3y"}, cfg_c)
    wsrc = open(os.path.join(SRV, "worker", "index.js")).read()
    check("worker/index.js has no DOCLING binding or /parse route", "DOCLING" not in wsrc and "/parse" not in wsrc)

print("== deploy workflow: health checks and retiring the Docling container")
wf = open(os.path.join(ROOT, ".github", "workflows", "deploy-sapbert.yml")).read()
jq = shutil.which("jq")
good = {"ok": True, "anking_notes": 5, "reranker": "MedCPT cross-encoder",
        "cpus": {"seen": 8, "usable": 1, "threads": 1}, "memory_mb": {"peak": 650, "limit": 3072}}
exprs = re.findall(r"jq -e '([^']+)'", wf)
check("the workflow checks threads <= usable with jq", ".cpus.threads <= .cpus.usable" in exprs, exprs)
check("the workflow no longer checks role or parser", not any(".role" in e or ".parser" in e or "role" in e
                                                              for e in exprs), exprs)
if jq:
    def jq_ok(expr, obj):
        return subprocess.run([jq, "-e", expr], input=json.dumps(obj), capture_output=True, text=True).returncode == 0
    health_exprs = [e for e in exprs if e.split()[0] in (".anking_notes", ".reranker", ".cpus.threads")]
    check("a good /health passes every check", health_exprs and all(jq_ok(e, good) for e in health_exprs),
          [e for e in health_exprs if not jq_ok(e, good)])
    check("4 threads on 1 usable CPU fails", not jq_ok(".cpus.threads <= .cpus.usable",
                                                       dict(good, cpus={"seen": 8, "usable": 1, "threads": 4})))
    check('the new image\'s /health has "cpus"; the old image\'s (no cpus) doesn\'t',
          jq_ok('has("cpus")', good) and not jq_ok('has("cpus")', {"ok": True, "anking_notes": 5}))
else:
    print("SKIP jq isn't installed; the workflow's jq expressions weren't run")
check("the health check waits while /health still comes from the old image (no cpus yet) instead of failing",
      'has("cpus")' in wf and "still the old image" in wf and "continue" in wf)
check("no Docling PDF step or /parse request left", "/parse" not in wf and "lecture.pdf" not in wf
      and "Dockerfile.docling" not in wf)
steps = re.findall(r"^      - name: (.+)$", wf, re.M)
retire = next((i for i, n in enumerate(steps) if "Retire the Docling container" in n), None)
deploy = next((i for i, n in enumerate(steps) if n.startswith("Deploy to Cloudflare")), None)
check("a step retires the Docling container before the deploy (migration v3 needs it gone)",
      retire is not None and deploy is not None and retire < deploy, steps)
m = re.search(r"- name: Retire the Docling container.*?(?=\n      - name:)", wf, re.S)
block = m.group(0) if m else ""
check("the retire step finds the Docling container by name and deletes it, and does nothing when it's gone",
      "containers list" in block and "doclingcontainer" in block and "containers delete" in block
      and "exit 0" in block and "CLOUDFLARE_API_TOKEN" in block, block[:300])

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
