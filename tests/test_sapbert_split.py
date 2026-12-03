"""The SapBERT service split into two Cloudflare containers (matching and Docling), sized to cut cost.

Checks, offline and without the models:
  - app.py: usable_cpus() (CPU affinity capped by the cgroup cpu.max quota), model_threads() (THREADS, else usable
    CPUs), memory_mb() (peak RSS, cgroup memory.max), the new /health fields, the parse-only handler (embed=None:
    /match is 409, parser true), the match-only handler, and main() picking what to load by SAPBERT_ROLE;
  - docling_parse.threads();
  - wrangler.toml: two container classes with custom sizes that meet Cloudflare's 3 GiB-per-vCPU rule, the DOCLING
    binding and migration v2; each Dockerfile's THREADS matches its container's vcpu; the matching image has no
    Docling/torch at runtime;
  - worker/index.js routing, run in Node with a stand-in @cloudflare/containers that records which container and
    instance got each request (skipped if Node isn't installed);
  - the deploy workflow's checks: its jq health checks and its 150-page test PDF.
Needs numpy (reportlab for the PDF check). Run from the repo root."""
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
dp = load("docling_parse_split", "sapbert_server/docling_parse.py")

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

print("== /health: role, CPUs and memory")
with Env(THREADS="1"):
    srv, url = serve(app.make_handler(fake_embed, "", role="match"))
    h = get(url + "/health")
    srv.shutdown()
check("health keeps the old fields", h.get("ok") is True and h.get("model") == app.MODEL_NAME
      and h.get("anking_notes") == 0 and h.get("reranker") == "" and h.get("parser") is False, h)
check("health says the role", h.get("role") == "match", h)
cpus = h.get("cpus") or {}
check("health: cpus.seen / usable / threads are numbers", all(isinstance(cpus.get(k), int) for k in
                                                               ("seen", "usable", "threads")), cpus)
check("health: cpus.threads follows THREADS, usable <= seen", cpus.get("threads") == 1
      and 1 <= cpus.get("usable", 0) <= max(cpus.get("seen", 0), 1), cpus)
mem = h.get("memory_mb") or {}
check("health: memory_mb.peak and .limit are numbers, peak > 0",
      isinstance(mem.get("peak"), int) and isinstance(mem.get("limit"), int) and mem["peak"] > 0, mem)
srv, url = serve(app.make_handler(fake_embed, ""))
check("role defaults to \"all\"", get(url + "/health").get("role") == "all")
srv.shutdown()

print("== parse-only container (embed=None)")
parsed = []


def fake_parse(data, name):
    parsed.append((data, name))
    return {"model": "Docling test", "pages": 1, "items": [{"page": 1, "label": "title", "level": 0, "text": "Renal"}]}


srv, url = serve(app.make_handler(None, "k", None, None, fake_parse, role="parse"))
h = get(url + "/health")
check("health: parser true, no matcher (model \"\"), role parse",
      h.get("parser") is True and h.get("model") == "" and h.get("role") == "parse" and h.get("reranker") == "", h)
code, res = post(url + "/match", BODY, key="k")
check("/match answers 409 (matching is on the other container)", code == 409 and "PDF" in res.get("error", ""),
      (code, res))
code, res = post(url + "/match", BODY)
check("/match without the key is still 401", code == 401, code)
code, res = post(url + "/parse", b"%PDF-1.4 test", "application/pdf", key="k")
check("/parse works", code == 200 and res.get("pages") == 1 and parsed and parsed[-1][0] == b"%PDF-1.4 test",
      (code, res))
srv.shutdown()
try:
    app.match(json.loads(BODY), None)
    check("match() with no embedder raises NoMatcher", False)
except app.NoMatcher:
    check("match() with no embedder raises NoMatcher", True)

print("== match-only container (no Docling)")
srv, url = serve(app.make_handler(fake_embed, "k", None, None, None, role="match"))
h = get(url + "/health")
check("health: parser false, matcher present, role match",
      h.get("parser") is False and h.get("model") == app.MODEL_NAME and h.get("role") == "match", h)
code, res = post(url + "/match", BODY, key="k")
check("/match answers", code == 200 and res["results"][0][0][0] == 0, (code, res))
code, res = post(url + "/parse", b"%PDF-1.4", "application/pdf", key="k")
check("/parse answers 409 (no Docling here)", code == 409, code)
srv.shutdown()

print("== main(): SAPBERT_ROLE picks what loads")


def run_main(role):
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

    def rec_handler(embed, key, index=None, cross=None, parse_pdf=None, role="all"):
        seen["args"] = (embed, parse_pdf, role)
        return orig[3](embed, key, index, cross, parse_pdf, role)

    app.Embedder, app.ThreadingHTTPServer, app.make_handler = FakeEmbedder, FakeServer, rec_handler
    app.AnkingIndex.load = staticmethod(fake_load)
    out = io.StringIO()
    old_stdout = sys.stdout
    try:
        with Env(SAPBERT_ROLE=role, MEDCPT_DIR=tempfile.gettempdir() + "/no-medcpt-here"):
            sys.stdout = out
            app.main()
        return seen, None
    except SystemExit as e:
        return seen, e
    finally:
        sys.stdout = old_stdout
        app.Embedder, app.AnkingIndex.load, app.ThreadingHTTPServer, app.make_handler = orig


s, err = run_main("parse")
check("parse: no SapBERT model or index is loaded", err is None and s["embedder"] == 0 and s["index"] == 0
      and s["args"][0] is None and s["args"][2] == "parse", (s, err))
s, err = run_main("match")
check("match: SapBERT loads, Docling is never looked for", err is None and s["embedder"] == 1
      and s["args"][1] is None and s["args"][2] == "match", (s, err))
s, err = run_main(" MATCH ")
check("role is trimmed and case-insensitive", err is None and s["args"][2] == "match", (s, err))
s, err = run_main("")
check("unset role = all", err is None and s["embedder"] == 1 and s["args"][2] == "all", (s, err))
s, err = run_main("bogus")
check("an unknown role stops the server with a clear message", err is not None and "SAPBERT_ROLE" in str(err), err)

print("== docling_parse.threads()")
for env, want, label in (({"THREADS": "2", "OMP_NUM_THREADS": "4"}, 2, "THREADS first"),
                         ({"THREADS": None, "OMP_NUM_THREADS": "4"}, 4, "then OMP_NUM_THREADS"),
                         ({"THREADS": "x", "OMP_NUM_THREADS": "3"}, 3, "invalid THREADS -> OMP_NUM_THREADS"),
                         ({"THREADS": "0", "OMP_NUM_THREADS": "0"}, 1, "both 0 -> 1"),
                         ({"THREADS": None, "OMP_NUM_THREADS": None}, 1, "neither -> 1"),
                         ({"THREADS": "-1", "OMP_NUM_THREADS": "bad"}, 1, "both invalid -> 1")):
    with Env(**env):
        check(f"threads(): {label}", dp.threads() == want, dp.threads())
dsrc = open(os.path.join(SRV, "docling_parse.py")).read()
check("Docling's AcceleratorOptions get threads(), guarded for older Docling",
      "AcceleratorOptions(num_threads=threads()" in dsrc and re.search(r"try:.*?AcceleratorOptions.*?except", dsrc, re.S))

print("== wrangler.toml: two right-sized containers")
cfg = tomllib.load(open(os.path.join(SRV, "wrangler.toml"), "rb"))
cons = {c["class_name"]: c for c in cfg.get("containers", [])}
check("two container classes: SapbertContainer and DoclingContainer",
      set(cons) == {"SapbertContainer", "DoclingContainer"}, list(cons))
for name, image, disk_min in (("SapbertContainer", "./Dockerfile", 1000), ("DoclingContainer", "./Dockerfile.docling", 4000)):
    c = cons.get(name, {})
    it = c.get("instance_type")
    check(f"{name}: image {image}", c.get("image") == image, c.get("image"))
    check(f"{name}: a custom instance type (vcpu, memory_mib, disk_mb)",
          isinstance(it, dict) and all(isinstance(it.get(k), int) for k in ("vcpu", "memory_mib", "disk_mb")), it)
    if isinstance(it, dict):
        check(f"{name}: >= 3 GiB memory per vCPU (Cloudflare's rule for custom sizes)",
              it.get("memory_mib", 0) >= 3072 * it.get("vcpu", 1), it)
        check(f"{name}: disk holds its image (>= {disk_min} MB)", it.get("disk_mb", 0) >= disk_min, it)
check("SapbertContainer: 1 vCPU / 3 GiB (the cheap size)",
      cons.get("SapbertContainer", {}).get("instance_type") == {"vcpu": 1, "memory_mib": 3072, "disk_mb": 4000})
check("DoclingContainer: 1 vCPU / 3 GiB / 8 GB disk, one instance",
      cons.get("DoclingContainer", {}).get("instance_type") == {"vcpu": 1, "memory_mib": 3072, "disk_mb": 8000}
      and cons.get("DoclingContainer", {}).get("max_instances") == 1)
check("both containers roll a new image out in one step (else a fresh container can start on the old image)",
      all(cons.get(n, {}).get("rollout_step_percentage") == 100 for n in ("SapbertContainer", "DoclingContainer")))
binds = {b["name"]: b["class_name"] for b in cfg.get("durable_objects", {}).get("bindings", [])}
check("bindings SAPBERT -> SapbertContainer, DOCLING -> DoclingContainer",
      binds == {"SAPBERT": "SapbertContainer", "DOCLING": "DoclingContainer"}, binds)
migs = cfg.get("migrations", [])
check("migration v1 kept (SapbertContainer), v2 adds DoclingContainer as a new SQLite class",
      [m.get("tag") for m in migs] == ["v1", "v2"] and migs[0].get("new_sqlite_classes") == ["SapbertContainer"]
      and migs[1].get("new_sqlite_classes") == ["DoclingContainer"], migs)
check("no request logs (cards are private)", cfg.get("observability", {}).get("enabled") is False)

print("== Dockerfiles: threads match vCPUs; matching image has no Docling")


def env_of(dockerfile):
    text = open(os.path.join(SRV, dockerfile)).read()
    joined = re.sub(r"\\\n\s*", " ", text)
    env = {}
    for line in joined.splitlines():
        if line.startswith("ENV "):
            env.update(dict(re.findall(r"(\w+)=(\S+)", line)))
    return text, env


for name, dockerfile, role in (("SapbertContainer", "Dockerfile", "match"),
                               ("DoclingContainer", "Dockerfile.docling", "parse")):
    text, env = env_of(dockerfile)
    vcpu = (cons.get(name, {}).get("instance_type") or {}).get("vcpu")
    check(f"{dockerfile}: THREADS = OMP_NUM_THREADS = wrangler vcpu ({vcpu})",
          env.get("THREADS") == str(vcpu) and env.get("OMP_NUM_THREADS") == str(vcpu), env)
    check(f"{dockerfile}: SAPBERT_ROLE={role}", env.get("SAPBERT_ROLE") == role, env)
match_text, match_env = env_of("Dockerfile")
runtime = match_text.split("\nFROM ")[-1]       # the last stage is what runs
check("Dockerfile: the runtime stage installs no Docling or torch and copies no docling_parse.py",
      "docling" not in runtime.lower() and "torch" not in runtime and "whl/cpu" not in runtime, runtime[:200])
check("Dockerfile: the runtime stage has onnxruntime, the models and app.py",
      "onnxruntime==" in runtime and "/app/model" in runtime and "/app/medcpt" in runtime and "app.py" in runtime)
doc_text, doc_env = env_of("Dockerfile.docling")
check("Dockerfile.docling: Docling, CPU-only torch, its models, offline",
      "docling==" in doc_text and "whl/cpu" in doc_text and "docling-tools models download" in doc_text
      and doc_env.get("HF_HUB_OFFLINE") == "1" and doc_env.get("DOCLING_ARTIFACTS_PATH") == "/app/docling_models")
check("Dockerfile.docling: copies app.py and docling_parse.py, and numpy (app.py imports it)",
      re.search(r"COPY app\.py docling_parse\.py /app/", doc_text) and "numpy==" in doc_text)
check("Dockerfile.docling: no ONNX models (matching isn't here)", "onnxruntime" not in doc_text
      and "/app/model" not in doc_text)
check("both images run as nobody", "USER nobody" in match_text and "USER nobody" in doc_text)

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
    calls.push({ binding: binding.name, name, method: req.method, path: u.pathname,
                 auth: req.headers.get("authorization"), body: req.method === "POST" ? await req.text() : null });
    return new Response(JSON.stringify({ from: binding.name }), { headers: { "content-type": "application/json" } });
  } };
}
""")
        with open(os.path.join(d, "run.mjs"), "w") as f:
            f.write("""
import worker, { SapbertContainer, DoclingContainer } from "./index.mjs";
import { calls } from "@cloudflare/containers";
const env = { SAPBERT_KEY: "k3y", SAPBERT: { name: "SAPBERT" }, DOCLING: { name: "DOCLING" } };
const auth = { authorization: "Bearer k3y" };
const cases = [
  ["GET", "/health", auth], ["POST", "/match", auth, "{}"], ["POST", "/parse", auth, "%PDF"],
  ["GET", "/parse/health", auth], ["GET", "/parse/health/", auth], ["POST", "/match/", auth, "{}"],
  ["POST", "/parse", {}, "%PDF"], ["GET", "/health", { authorization: "Bearer nope" }],
  ["GET", "/parse/health", {}], ["GET", "/parse", auth], ["POST", "/health", auth, "x"], ["GET", "/other", auth],
  ["POST", "/parse/health", auth, "x"],
];
const out = [];
for (const [method, path, headers, body] of cases) {
  const before = calls.length;
  const r = await worker.fetch(new Request("https://svc.example" + path, { method, headers, body }), env);
  out.push({ method, path, status: r.status, call: calls.length > before ? calls[calls.length - 1] : null });
}
const nokey = await worker.fetch(new Request("https://svc.example/health", { headers: auth }),
                                 { SAPBERT: env.SAPBERT, DOCLING: env.DOCLING });
const s = new SapbertContainer({}, env), dc = new DoclingContainer({}, env);
console.log(JSON.stringify({ out, nokey: nokey.status, calls: calls.length,
  sapbert: { sleepAfter: s.sleepAfter, port: s.defaultPort, internet: s.enableInternet, env: s.envVars },
  docling: { sleepAfter: dc.sleepAfter, port: dc.defaultPort, internet: dc.enableInternet, env: dc.envVars } }));
""")
        p = subprocess.run([node, "run.mjs"], cwd=d, capture_output=True, text=True, timeout=60)
        try:
            res = json.loads(p.stdout.strip().splitlines()[-1])
        except (IndexError, ValueError):
            res = None
        check("the worker runs under Node with a stand-in @cloudflare/containers", res is not None, p.stderr[-800:])
        if res:
            by = {}
            for o in res["out"][:6]:        # the first six cases carry the right key
                by[(o["method"], o["path"])] = o

            def routed(method, path):
                return (by[(method, path)]["call"] or {}) if by[(method, path)]["status"] == 200 else {}

            c = routed("GET", "/health")
            check("GET /health -> SAPBERT, instance main-<hash>", c.get("binding") == "SAPBERT"
                  and re.fullmatch(r"main-[0-9a-f]{12}", c.get("name", "")) and c.get("path") == "/health", c)
            main_name = c.get("name")
            c = routed("POST", "/match")
            check("POST /match -> SAPBERT, same instance, body passed on", c.get("binding") == "SAPBERT"
                  and c.get("name") == main_name and c.get("body") == "{}", c)
            c = routed("POST", "/parse")
            check("POST /parse -> DOCLING, instance docling-<hash>, PDF passed on", c.get("binding") == "DOCLING"
                  and re.fullmatch(r"docling-[0-9a-f]{12}", c.get("name", "")) and c.get("body") == "%PDF"
                  and c.get("path") == "/parse", c)
            doc_name = c.get("name")
            check("both instance names hash the same key (never the key itself)",
                  main_name and doc_name and main_name[5:] == doc_name[8:] and "k3y" not in main_name + doc_name)
            c = routed("GET", "/parse/health")
            check("GET /parse/health -> DOCLING's own /health (path rewritten), auth header kept",
                  c.get("binding") == "DOCLING" and c.get("name") == doc_name and c.get("path") == "/health"
                  and c.get("auth") == "Bearer k3y", c)
            c = routed("GET", "/parse/health/")
            check("a trailing slash still routes (/parse/health/)", c.get("binding") == "DOCLING"
                  and c.get("path") == "/health", c)
            check("POST /match/ (trailing slash) -> SAPBERT", routed("POST", "/match/").get("binding") == "SAPBERT")
            o_parse_noauth = res["out"][6]
            o_bad_key = res["out"][7]
            o_ph_noauth = res["out"][8]
            check("no key on /parse: 401 and no container woken",
                  o_parse_noauth["status"] == 401 and o_parse_noauth["call"] is None, o_parse_noauth)
            check("wrong key on /health: 401 and no container woken",
                  o_bad_key["status"] == 401 and o_bad_key["call"] is None, o_bad_key)
            check("no key on /parse/health: 401 and no container woken",
                  o_ph_noauth["status"] == 401 and o_ph_noauth["call"] is None, o_ph_noauth)
            for o in res["out"][9:]:
                check(f"{o['method']} {o['path']}: 404, no container woken", o["status"] == 404 and o["call"] is None, o)
            check("no SAPBERT_KEY on the worker: 503", res["nokey"] == 503, res["nokey"])
            check("exactly the 6 good requests reached a container", res["calls"] == 6, res["calls"])
            for k in ("sapbert", "docling"):
                cfg_c = res[k]
                check(f"{k} container: sleepAfter stays 10m, port 8080, no internet, gets the key",
                      cfg_c["sleepAfter"] == "10m" and cfg_c["port"] == 8080 and cfg_c["internet"] is False
                      and cfg_c["env"] == {"SAPBERT_KEY": "k3y"}, cfg_c)

print("== deploy workflow: health checks and the Docling memory test")
wf = open(os.path.join(ROOT, ".github", "workflows", "deploy-sapbert.yml")).read()
jq = shutil.which("jq")
good = {"ok": True, "anking_notes": 5, "reranker": "MedCPT cross-encoder", "role": "match",
        "cpus": {"seen": 8, "usable": 1, "threads": 1}, "memory_mb": {"peak": 650, "limit": 3072}}
exprs = re.findall(r"jq -e '([^']+)'", wf)
check("the workflow checks role and threads <= usable with jq",
      ".role == \"match\"" in exprs and ".cpus.threads <= .cpus.usable" in exprs, exprs)
if jq:
    def jq_ok(expr, obj):
        return subprocess.run([jq, "-e", expr], input=json.dumps(obj), capture_output=True, text=True).returncode == 0
    health_exprs = [e for e in exprs if e.split()[0] in (".anking_notes", ".reranker", ".role", ".cpus.threads")]
    check("a good matching /health passes every check", all(jq_ok(e, good) for e in health_exprs),
          [e for e in health_exprs if not jq_ok(e, good)])
    check("4 threads on 1 usable CPU fails", not jq_ok(".cpus.threads <= .cpus.usable",
                                                       dict(good, cpus={"seen": 8, "usable": 1, "threads": 4})))
    check("the Docling container answering /health fails the role check",
          not jq_ok('.role == "match"', dict(good, role="parse")))
    pe = [e for e in exprs if e.startswith(".parser")]
    check("the Docling /parse/health check accepts parser+parse and refuses the matcher",
          pe and jq_ok(pe[0], {"parser": True, "role": "parse"}) and not jq_ok(pe[0], {"parser": True, "role": "match"}))
else:
    print("SKIP jq isn't installed; the workflow's jq expressions weren't run")
check("the health check waits while /health still comes from the old image (no role yet) instead of failing",
      'has("role")' in wf and "still the old image" in wf and "continue" in wf)
check("the memory check fails above 90% of the limit",
      "peak * 10" in wf and "limit * 9" in wf and "/parse/health" in wf)
mpy = next((m for m in re.finditer(r"python - <<'PY'\n(.*?)\n\s*PY\n", wf, re.S) if "lecture.pdf" in m.group(1)),
           None)
check("the workflow builds its test PDF with an inline script", bool(mpy))
try:
    import reportlab  # noqa: F401
    have_rl = True
except ImportError:
    have_rl = False
if mpy and have_rl:
    lines = mpy.group(1).splitlines()
    indent = min(len(l) - len(l.lstrip()) for l in lines if l.strip())
    script = "\n".join(l[indent:] for l in lines)
    with tempfile.TemporaryDirectory() as d:
        p = subprocess.run([sys.executable, "-c", script], cwd=d, capture_output=True, text=True, timeout=300)
        pdf = os.path.join(d, "lecture.pdf")
        pages = 0
        if os.path.exists(pdf):
            pages = len(re.findall(rb"/Type\s*/Page[^s]", open(pdf, "rb").read()))
        check("the workflow's script makes a 150-page lecture.pdf", p.returncode == 0 and pages == 150,
              (p.returncode, pages, p.stderr[-400:]))
        if os.path.exists(pdf):
            size = os.path.getsize(pdf)
            check("the test PDF fits the Docling upload limit", 0 < size <= app.MAX_PDF_BYTES, size)
elif not have_rl:
    print("SKIP reportlab isn't installed; the test PDF wasn't built")

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
