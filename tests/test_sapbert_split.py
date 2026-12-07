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
  - build_id() (sapbert_server/BUILD: the commit, stripped, max 64 chars, "dev" if missing/empty) and /health "build";
    the Dockerfile copying BUILD;
  - the deploy workflow: its jq health checks and the step retiring the Docling container before the deploy; and, run
    in bash with a stand-in curl/npx/sleep, the local image check step stamping BUILD with $GITHUB_SHA before wrangler deploy,
    the live check waiting while /health reports another build or none (an old image has cpus too), and the
    end-to-end check (40 tries through the relay, then the busy check through the relay); the step order (the relay
    gets the new key right after the deploy, before the wait for the new image) and the steps from the deploy to the
    end-to-end check run one after another, sharing GITHUB_ENV as on GitHub (skipped without bash/jq).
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

print("== build_id(): the commit the image was built from (sapbert_server/BUILD), reported by /health")


def build_with(content):
    """build_id() for an app.py whose BUILD holds `content` (None: no BUILD; a dict: BUILD is a directory)."""
    real = app.__file__
    with tempfile.TemporaryDirectory() as d:
        if isinstance(content, dict):
            os.mkdir(os.path.join(d, "BUILD"))
        elif content is not None:
            with open(os.path.join(d, "BUILD"), "w", encoding="utf-8") as f:
                f.write(content)
        app.__file__ = os.path.join(d, "app.py")
        try:
            return app.build_id()
        finally:
            app.__file__ = real


sha = "0123456789abcdef0123456789abcdef01234567"
check("BUILD present: its commit, newline stripped", build_with(sha + "\n") == sha, build_with(sha + "\n"))
check("BUILD with spaces around: stripped", build_with("  abc123 \n\n") == "abc123", build_with("  abc123 \n\n"))
check('no BUILD: "dev"', build_with(None) == "dev", build_with(None))
check('empty BUILD: "dev"', build_with("") == "dev", build_with(""))
check('whitespace-only BUILD: "dev"', build_with(" \n\t\n") == "dev", build_with(" \n\t\n"))
check('BUILD unreadable (a directory): "dev", no crash', build_with({}) == "dev", build_with({}))
long_id = "x" * 100
check("a long BUILD is cut to 64 characters", build_with(long_id) == "x" * 64, len(build_with(long_id)))
check("exactly 64 characters are kept whole", build_with("y" * 64) == "y" * 64)
with open(os.path.join(SRV, "BUILD"), encoding="utf-8") as f:
    committed = f.read().strip()
check('sapbert_server/BUILD is committed as "dev" (the deploy overwrites it with the commit)', committed == "dev",
      committed)
check("build_id() of the real app.py reads that file", app.build_id() == committed, app.build_id())
check('/health reports "build" = build_id()', h.get("build") == app.build_id(), h.get("build"))
real_file = app.__file__
with tempfile.TemporaryDirectory() as d:
    with open(os.path.join(d, "BUILD"), "w") as f:
        f.write(sha + "\n")
    app.__file__ = os.path.join(d, "app.py")
    try:
        srv, url = serve(app.make_handler(fake_embed, "k"))
        h2 = get(url + "/health", key="k")
        srv.shutdown()
    finally:
        app.__file__ = real_file
check("/health reports the deployed commit when BUILD holds it", h2.get("build") == sha, h2.get("build"))
check("/health keeps cpus and load next to build (an old image has those too, so they can't tell images apart)",
      "cpus" in h2 and "load" in h2, sorted(h2))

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
copies = [ln.split()[1:] for ln in runtime.splitlines() if ln.startswith("COPY ") and "--from" not in ln]
build_copy = [c for c in copies if "BUILD" in c[:-1]]
check("Dockerfile: the runtime stage copies BUILD next to app.py in /app/ (build_id() reads it there)",
      any(c[-1] in ("/app/", "/app") and "app.py" in c[:-1] for c in build_copy), copies)
ignored = ""
for ign in (".dockerignore", ".gitignore"):
    p = os.path.join(SRV, ign)
    if os.path.exists(p):
        ignored += open(p).read()
check("BUILD isn't ignored by sapbert_server/.dockerignore or .gitignore (the build context needs it)",
      not re.search(r"^/?BUILD/?$", ignored, re.M), ignored)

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
            check("container: sleepAfter stays 3m (billed while awake), port 8080, no internet, gets the key",
                  cfg_c["sleepAfter"] == "3m" and cfg_c["port"] == 8080 and cfg_c["internet"] is False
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
    new_rule = re.search(r"jq -e --arg b \"\$GITHUB_SHA\" '([^']+)'", wf)
    new_rule = new_rule.group(1) if new_rule else ""

    def is_new(obj, sha="c0ffee"):
        return subprocess.run([jq, "-e", "--arg", "b", sha, new_rule], input=json.dumps(obj), capture_output=True,
                              text=True).returncode == 0
    check("the new image is told apart by its build (this commit), not by having cpus", new_rule == ".build == $b"
          and is_new(dict(good, build="c0ffee")) and not is_new(dict(good, build="0ld")) and not is_new(good)
          and not is_new({"ok": True, "anking_notes": 5}) and not is_new(dict(good, build="dev")), new_rule)
else:
    print("SKIP jq isn't installed; the workflow's jq expressions weren't run")
check("the health check no longer takes has(\"cpus\") as proof of the new image (the old image has cpus too)",
      'has("cpus")' not in wf, re.findall(r".*has\(\"cpus\"\).*", wf))
check("the health check waits while /health reports another build or none, instead of failing",
      ".build == $b" in wf and "still the old image" in wf and "continue" in wf)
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

print("== deploy workflow: the relay gets the new key right after the deploy")
# Run 47179809691: the relay was switched only after the 16-minute wait for the new image, so every add-on's cloud
# matching was refused (the service already had the new key, the relay the old one) for the whole wait.
idx = {k: next((i for i, n in enumerate(steps) if n.startswith(k)), None)
       for k in ("Deploy to Cloudflare", "Switch it on in the relay", "Check the live service", "Check end to end")}
order = [idx[k] for k in idx]
check("step order: Deploy -> Switch it on in the relay -> Check the live service -> Check end to end",
      None not in order and order == sorted(order), {k: v for k, v in idx.items()})
check("the relay step comes straight after the deploy step (nothing in between to wait on)",
      None not in order and idx["Switch it on in the relay"] == idx["Deploy to Cloudflare"] + 1, steps)


def step_block(name_start):
    m = re.search(r"^      - name: " + re.escape(name_start) + r".*?(?=^      - name:|\Z)", wf, re.S | re.M)
    return m.group(0) if m else ""


def shell_vars(script):
    """(variables a script reads, variables it assigns itself). Single-quoted text ($u in a jq filter) isn't shell."""
    used = set(re.findall(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)", re.sub(r"'[^']*'", "''", script)))
    assigned = set(re.findall(r"(?:^|[\s;(])([A-Za-z_][A-Za-z0-9_]*)=", script, re.M))
    assigned |= set(re.findall(r"\bfor ([A-Za-z_][A-Za-z0-9_]*) in\b", script))
    return used, assigned


relay_block = step_block("Switch it on in the relay")
relay_m = re.search(r"^        run: \|\n(.*)", relay_block, re.S | re.M)
relay_sh = relay_m.group(1) if relay_m else ""
used, assigned = shell_vars(relay_sh)
needs = used - assigned - {"RUNNER_TEMP", "GITHUB_ENV"}
check("the relay step reads only url and SAPBERT_KEY from earlier steps", needs == {"url", "SAPBERT_KEY"}, needs)
deploy_block = step_block("Deploy to Cloudflare")
check("... url comes from the deploy step's GITHUB_ENV", 'echo "url=$url" >> "$GITHUB_ENV"' in deploy_block)
key_i = next((i for i, n in enumerate(steps) if n.startswith("Make a new key")), None)
check("... SAPBERT_KEY from the key step, which runs before the deploy",
      key_i is not None and None not in order and key_i < idx["Deploy to Cloudflare"]
      and 'SAPBERT_KEY=$key" >> "$GITHUB_ENV"' in step_block("Make a new key"), key_i)
live_block = step_block("Check the live service")
check("... and the live check hands nothing on (no GITHUB_ENV), so the relay step can't depend on it",
      live_block and "GITHUB_ENV" not in live_block)
check("the relay step still runs in relay/ with the Cloudflare token and reads relay_url from config.json",
      "working-directory: relay\n" in relay_block and "CLOUDFLARE_API_TOKEN" in relay_block
      and "../config.json" in relay_sh and 'echo "relay=$relay" >> "$GITHUB_ENV"' in relay_sh)
check("the relay step says why it runs before the wait", "before the wait" in relay_block, relay_block[:400])

print("== deploy workflow steps run in bash with stand-in curl / npm / npx / sleep")


def step_run(name_start):
    """The `run: |` script of the step whose name starts with name_start, dedented."""
    m = re.search(r"^      - name: " + re.escape(name_start) + r".*?^        run: \|\n(.*?)(?=^      - name:|\Z)",
                  wf, re.S | re.M)
    if not m:
        return ""
    return "".join(ln[10:] if ln.startswith(" " * 10) else ln.lstrip(" ") for ln in m.group(1).splitlines(True))


STUB_CURL = r'''#!/usr/bin/env python3
"""Stand-in curl: answers from $STUB/plan.json by kind (status code probe, health, register, match, status); the
n-th call of a kind gets the n-th answer (the last one repeats). Every call is logged to $STUB/calls.jsonl."""
import json, os, sys
d = os.environ["STUB"]
args = sys.argv[1:]
plan = json.load(open(os.path.join(d, "plan.json")))
body = args[args.index("-d") + 1] if "-d" in args else None
url = next((a for a in args if a.startswith("http")), "")
if "-w" in args:
    kind = "code"
elif url.endswith("/health"):
    kind = "health"
elif url.endswith("/api/register"):
    kind = "register"
elif body and json.loads(body).get("status"):
    kind = "status"
else:
    kind = "match"
cnt = os.path.join(d, "count_" + kind)
n = int(open(cnt).read()) if os.path.exists(cnt) else 0
open(cnt, "w").write(str(n + 1))
with open(os.path.join(d, "calls.jsonl"), "a") as f:
    f.write(json.dumps({"kind": kind, "url": url, "body": body}) + "\n")
answers = plan.get(kind, [""])
ans = answers[min(n, len(answers) - 1)]
sys.stdout.write(ans if isinstance(ans, str) else json.dumps(ans))
'''


def run_steps(steps, plan, env_extra, files=None):
    """Run workflow steps' scripts one after another under bash with the stubs first on PATH, as GitHub does: each in
    its working directory (relative to the checkout), with what earlier steps wrote to $GITHUB_ENV in its environment;
    stops at the first failing step. steps: [(script, working_directory or "")]; files: {path in the checkout: text}.
    Returns ([exit code per step run], output, calls, dir)."""
    d = tempfile.mkdtemp()
    stub = os.path.join(d, "stub")
    binp = os.path.join(d, "bin")
    work = os.path.join(d, "work")
    for p in (stub, binp, work):
        os.makedirs(p)
    with open(os.path.join(stub, "plan.json"), "w") as f:
        json.dump(plan, f)
    tools = {"curl": STUB_CURL, "sleep": "#!/bin/sh\nexit 0\n", "npm": "#!/bin/sh\nexit 0\n",
             "npx": '#!/bin/sh\necho "npx $*" >> "$STUB/npx.log"\n'
                    # Logged in calls.jsonl too, so a run of several steps shows what happened in which order.
                    'printf \'{"kind": "npx", "url": "", "body": "%s"}\\n\' "$*" >> "$STUB/calls.jsonl"\n'
                    'case "$*" in *"secret bulk"*) for a; do last="$a"; done; cp "$last" "$STUB/relay-secrets.at-bulk";'
                    ' echo "Finished processing secrets file"; exit 0;; esac\n'
                    'cp BUILD "$STUB/BUILD.at-deploy" 2>/dev/null\n'
                    'echo "Deployed to https://aiconnector-sapbert.example.workers.dev"\n'}
    for name, src in tools.items():
        with open(os.path.join(binp, name), "w") as f:
            f.write(src)
        os.chmod(os.path.join(binp, name), 0o755)
    for name, src in (files or {}).items():
        os.makedirs(os.path.dirname(os.path.join(work, name)), exist_ok=True)
        with open(os.path.join(work, name), "w") as f:
            f.write(src)
    github_env = os.path.join(d, "github_env")
    codes, out = [], ""
    for script, wd in steps:
        shared = {}
        if os.path.exists(github_env):
            shared = dict(ln.rstrip("\n").split("=", 1) for ln in open(github_env) if "=" in ln)
        env = dict(os.environ, PATH=binp + os.pathsep + os.environ.get("PATH", ""), STUB=stub, RUNNER_TEMP=d,
                   GITHUB_ENV=github_env, GITHUB_STEP_SUMMARY=os.path.join(d, "summary"), **{**shared, **env_extra})
        cwd = os.path.join(work, wd) if wd else work
        os.makedirs(cwd, exist_ok=True)
        p = subprocess.run(["bash", "-e", "-c", script], cwd=cwd, env=env, capture_output=True, text=True, timeout=60)
        codes.append(p.returncode)
        out += p.stdout + p.stderr
        if p.returncode:
            break
    calls = []
    if os.path.exists(os.path.join(stub, "calls.jsonl")):
        calls = [json.loads(ln) for ln in open(os.path.join(stub, "calls.jsonl"))]
    return codes, out, calls, d


def run_step(script, plan, env_extra, files=None):
    """Run one workflow step's script in the checkout's root. Returns (code, output, calls, dir)."""
    codes, out, calls, d = run_steps([(script, "")], plan, env_extra, files)
    return codes[0], out, calls, d


SHA = "feedc0de" * 5
bash = shutil.which("bash")
if not (bash and jq):
    print("SKIP bash or jq isn't installed; the workflow steps weren't run")
else:
    # The deploy step: BUILD holds this commit when wrangler deploy builds the image. Local first: the step that checks
    # the image on the runner (before anything goes to Cloudflare) writes sapbert_server/BUILD, and the deploy step, in
    # sapbert_server, builds from it.
    deploy_sh = step_run("Deploy to Cloudflare")
    local_sh = step_run("Check the image on the runner first")
    check("the deploy step's script was found", "wrangler" in deploy_sh and "deploy" in deploy_sh, deploy_sh[:200])
    check("the local image check step's script was found", "local_check" in local_sh, local_sh[:200])
    w = local_sh.find('echo "$GITHUB_SHA" > sapbert_server/BUILD')
    chk = local_sh.find("local_check")
    check("the local check step writes BUILD from $GITHUB_SHA before checking the image", 0 <= w < chk, (w, chk))
    check("... and that step comes before the deploy step", 0 <= wf.find("- name: Check the image on the runner first")
          < wf.find("- name: Deploy to Cloudflare"))
    check("the deploy step doesn't write a different BUILD", "> BUILD" not in deploy_sh and "BUILD\n" not in deploy_sh)
    check("the deploy step runs in sapbert_server (where the Dockerfile copies BUILD from)",
          re.search(r"- name: Deploy to Cloudflare.*?\n        working-directory: sapbert_server\n", wf, re.S) is not None)
    # The image check itself needs Docker (tests/test_sapbert_local_check.py covers it offline): stubbed out here.
    local_stub = re.sub(r"python scripts/sapbert_local_check\.py[^\n]*", ": local image check stubbed", local_sh)
    codes, out, _, d = run_steps([(local_stub, ""), (deploy_sh, "sapbert_server")], {},
                                 {"GITHUB_SHA": SHA, "SAPBERT_KEY": "k"}, files={"sapbert_server/BUILD": "dev\n"})
    at_deploy = open(os.path.join(d, "stub", "BUILD.at-deploy")).read() if os.path.exists(
        os.path.join(d, "stub", "BUILD.at-deploy")) else None
    check("local check + deploy steps (stubbed) succeed", codes == [0, 0], (codes, out[-400:]))
    check("... and wrangler deploy sees BUILD = this commit (not the committed \"dev\")",
          at_deploy is not None and at_deploy.strip() == SHA, at_deploy)
    check("... and the address goes to GITHUB_ENV", "url=https://aiconnector-sapbert.example.workers.dev" in
          open(os.path.join(d, "github_env")).read())
    shutil.rmtree(d, ignore_errors=True)

    # The live check: waits on the old image (even one with cpus and load), passes once build == this commit.
    live_sh = step_run("Check the live service")
    new_h = dict(good, reranker="MedCPT cross-encoder", load={"jobs": 0, "capacity": 4}, build=SHA)
    old_cpus = dict(good, load={"jobs": 0, "capacity": 4})                 # the image before this one: no build
    old_other = dict(new_h, build="0123abcd" * 5)                          # an older image built with BUILD

    def live(healths):
        code, out, calls, d = run_step(live_sh, {"code": ["401"], "health": healths},
                                       {"url": "https://svc.example", "SAPBERT_KEY": "k", "GITHUB_SHA": SHA})
        shutil.rmtree(d, ignore_errors=True)
        return code, out, sum(c["kind"] == "health" for c in calls)
    check("the live check's script was found", ".build == $b" in live_sh, live_sh[:200])
    code, out, n = live([new_h])
    check("live check: the new image straight away -> passes on the first /health", code == 0 and n == 1, (code, n,
                                                                                                         out[-300:]))
    code, out, n = live([old_cpus, old_cpus, new_h])
    check("live check: the old image (has cpus and load, no build) -> waits, then passes on the new one",
          code == 0 and n == 3 and out.count("still the old image") == 2, (code, n, out[-400:]))
    code, out, n = live([old_other, new_h])
    check("live check: an image from another commit -> waits, then passes", code == 0 and n == 2
          and "still the old image" in out, (code, n, out[-400:]))
    code, out, n = live([dict(new_h, build="dev"), new_h])
    check('live check: a "dev" build (BUILD not stamped) isn\'t taken for the new image', code == 0 and n == 2, (code, n))
    code, out, n = live([old_cpus])
    check("live check: the old image never goes -> fails after 40 tries with a clear error",
          code == 1 and n == 40 and "didn't come up on the new image" in out, (code, n, out[-300:]))
    code, out, n = live([old_cpus, dict(new_h, anking_notes=0)])
    check("live check: the new image without the AnKing index still fails (checks run on the new image)",
          code == 1 and "no AnKing index" in out, (code, out[-300:]))
    code, out, n = live([dict(new_h, cpus={"seen": 8, "usable": 1, "threads": 4})])
    check("live check: too many threads on the new image still fails", code == 1 and "more threads" in out,
          (code, out[-300:]))

    # End to end: up to 40 tries through the relay (its new secrets can take minutes to spread), then the busy check.
    e2e_sh = step_run("Check end to end")
    good_match = {"results": [[[17, 0.93]]]}
    unauth = {"error": "unauthorized", "message": "the service refused the relay's key"}

    def e2e(matches, statuses=({"busy": False, "load": {"jobs": 0}},)):
        code, out, calls, d = run_step(e2e_sh, {"register": [{"id": "u1", "secret": "s3"}], "match": list(matches),
                                                "status": list(statuses)}, {"relay": "https://relay.example"})
        summary = open(os.path.join(d, "summary")).read() if os.path.exists(os.path.join(d, "summary")) else ""
        shutil.rmtree(d, ignore_errors=True)
        return code, out, [c for c in calls if c["kind"] == "match"], [c for c in calls if c["kind"] == "status"], summary
    check("the end-to-end script was found", "agent/sapbert/match" in e2e_sh and "seq 1 40" in e2e_sh
          and not re.search(r"seq 1 (6|12)\b", e2e_sh), e2e_sh[:200])
    check("e2e: 15 s between tries (40 x 15 s = 10 minutes)", re.search(r"; sleep 15\n\s*done", e2e_sh) is not None)
    code, out, m, st, summ = e2e([unauth] * 11 + [good_match])
    check("e2e: 11 \"unauthorized\" (relay secrets still spreading) then a match -> passes on the 12th try",
          code == 0 and len(m) == 12 and "SapBERT matching is on." in summ, (code, len(m), out[-400:]))
    check("e2e: after the match it asks the busy check through the relay: {\"status\": true, \"job\": \"deploy-check\"}",
          len(st) == 1 and json.loads(st[0]["body"]) == {"status": True, "job": "deploy-check"}
          and st[0]["url"] == "https://relay.example/u/u1/agent/sapbert/match", st)
    code, out, m, st, summ = e2e([unauth] * 12 + [good_match])
    check("e2e: 12 \"unauthorized\" (what run 47179809691 saw) then a match -> passes on the 13th try (was a failure)",
          code == 0 and len(m) == 13 and "SapBERT matching is on." in summ, (code, len(m), out[-400:]))
    code, out, m, st, summ = e2e([unauth] * 39 + [good_match])
    check("e2e: 39 \"unauthorized\" then a match -> passes on the 40th (last) try",
          code == 0 and len(m) == 40 and len(st) == 1 and "SapBERT matching is on." in summ, (code, len(m), out[-400:]))
    code, out, m, st, summ = e2e([unauth] * 40 + [good_match])
    check("e2e: 40 \"unauthorized\" -> fails; no 41st try", code == 1 and len(m) == 40 and not st, (code, len(m)))
    code, out, m, st, summ = e2e([unauth])
    check("e2e: \"unauthorized\" every time -> fails after exactly 40 tries, no busy check",
          code == 1 and len(m) == 40 and not st and "didn't pass SapBERT requests through" in out, (code, len(m)))
    code, out, m, st, summ = e2e([good_match], [{"busy": True, "load": {"jobs": 4}}])
    check("e2e: busy true is a fine answer (the check only needs a boolean)", code == 0 and len(st) == 1, (code, out[-300:]))
    code, out, m, st, summ = e2e([good_match], ['{"error": "bad request: no queries"}'])
    check("e2e: the busy check answered by an old app (400, no busy) -> fails with a clear error",
          code == 1 and "busy check didn't answer" in out and "SapBERT matching is on." not in summ, (code, out[-300:]))
    code, out, m, st, summ = e2e([good_match], [{"busy": "no"}])
    check("e2e: busy that isn't a boolean -> fails", code == 1 and "busy check didn't answer" in out, (code, out[-300:]))
    code, out, m, st, summ = e2e([good_match], ["<html>502 Bad Gateway</html>"])
    check("e2e: a non-JSON busy answer -> fails", code == 1 and "busy check didn't answer" in out, (code, out[-300:]))
    code, out, m, st, summ = e2e([{"error": "not found"}])
    check("e2e: a relay without the SapBERT route still ends with the warning, no busy check",
          code == 0 and len(m) == 1 and not st and "doesn't have the SapBERT route" in out, (code, out[-300:]))

    # The steps from the deploy to the end-to-end check, run in the workflow's order and sharing GITHUB_ENV.
    names = [n for n in steps[idx["Deploy to Cloudflare"]:] if n]
    flow = []
    for n in names:
        blk = step_block(n)
        wd = re.search(r"^        working-directory: (\S+)", blk, re.M)
        flow.append((n, step_run(n), wd.group(1) if wd else ""))
    check("the steps from the deploy on are the four expected ones, each with a script",
          [n.split(" (")[0] for n, _, _ in flow] == ["Deploy to Cloudflare", "Switch it on in the relay",
                                                     "Check the live service", "Check end to end"]
          and all(sh for _, sh, _ in flow), [n for n, _, _ in flow])
    KEY = "k" * 64

    def pipeline(healths, matches):
        plan = {"code": ["401"], "health": healths, "register": [{"id": "u1", "secret": "s3"}],
                "match": list(matches), "status": [{"busy": False, "load": {"jobs": 0}}]}
        codes, out, calls, d = run_steps([(sh, wd) for _, sh, wd in flow], plan, {"GITHUB_SHA": SHA,
                                         "SAPBERT_KEY": KEY},
                                         files={"sapbert_server/BUILD": "dev\n",
                                                "config.json": json.dumps({"relay_url": "https://relay.example"})})
        bulk = os.path.join(d, "stub", "relay-secrets.at-bulk")
        relay_secrets = json.load(open(bulk)) if os.path.exists(bulk) else None
        summary = open(os.path.join(d, "summary")).read() if os.path.exists(os.path.join(d, "summary")) else ""
        shutil.rmtree(d, ignore_errors=True)
        return codes, out, calls, relay_secrets, summary

    old_img = dict(good, load={"jobs": 0, "capacity": 4})
    codes, out, calls, rs, summ = pipeline([old_img] * 5 + [new_h], [unauth] * 20 + [good_match])
    kinds = [(c["kind"], c["body"]) for c in calls]
    bulk_i = next((i for i, (k, b) in enumerate(kinds) if k == "npx" and "secret bulk" in (b or "")), None)
    deploy_i = next((i for i, (k, b) in enumerate(kinds) if k == "npx" and " deploy " in f" {b} "), None)
    health_i = next((i for i, (k, _) in enumerate(kinds) if k in ("code", "health")), None)
    n_match = sum(k == "match" for k, _ in kinds)
    check("pipeline: deploy, relay, live check (old image x5), end to end (20 \"unauthorized\" then a match) -> all pass",
          codes == [0, 0, 0, 0] and "SapBERT matching is on." in summ, (codes, out[-600:]))
    check("pipeline: the relay gets the service's address and the new key (from the deploy step's GITHUB_ENV)",
          rs == {"SAPBERT_URL": "https://aiconnector-sapbert.example.workers.dev", "SAPBERT_KEY": KEY}, rs)
    check("pipeline: the relay's secrets are set after the deploy and before the first look at the live service",
          None not in (deploy_i, bulk_i, health_i) and deploy_i < bulk_i < health_i, (deploy_i, bulk_i, health_i))
    check("pipeline: the end-to-end check went through the relay 21 times", n_match == 21, n_match)
    codes, out, calls, rs, summ = pipeline([new_h], [unauth] * 39 + [good_match])
    check("pipeline: 39 \"unauthorized\" then a match still passes", codes == [0, 0, 0, 0], (codes, out[-400:]))
    codes, out, calls, rs, summ = pipeline([new_h], [unauth])
    check("pipeline: \"unauthorized\" every time -> only the end-to-end step fails, after 40 tries",
          codes == [0, 0, 0, 1] and sum(c["kind"] == "match" for c in calls) == 40, codes)
    codes, out, calls, rs, summ = pipeline([old_img], [good_match])
    check("pipeline: the new image never comes up -> the live check fails, but the relay was already switched",
          codes == [0, 0, 1] and rs is not None and rs.get("SAPBERT_KEY") == KEY, (codes, rs))

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
