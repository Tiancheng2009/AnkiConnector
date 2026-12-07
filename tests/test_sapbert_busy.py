"""The "cloud is busy" check (80% of capacity) for the SapBERT service, used by "Find matching AnKing cards"
(anking_finder.py) and "Filter AnKing subdeck by lectures" (anking_scope.py). Offline, without the models:

- the service (sapbert_server/app.py, Load): busy at ceil(80%) of CAPACITY_JOBS jobs (4 of 5), or at 80% of the
  container's memory; a NEW job is then refused while a job already running carries on; jobs idle for JOB_IDLE
  seconds stop counting (never while a request is in progress); requests without a job id count only while they run;
  a fake clock and memory reading drive it;
- the HTTP handler: {"status": true} answers {"busy", "load"} without counting a job (and still needs the key); a
  refused job gets 503 {"error": "busy", "message", "retry_after": 120, "load"}; every answered /match, also a 400 or
  a 500, finishes its job; /health shows the load; the Dockerfile sets CAPACITY_JOBS=5 and MEMORY_LIMIT_MB to the
  container's memory (wrangler.toml);
- the add-on (sapbert_client.py): new_job, with_job (every request of a run carries its job), check_busy (busy ->
  SapbertBusy; an old service that answers 400, or no answer at all, counts as not busy), post() turning a 503 "busy"
  into SapbertBusy (any other 503 stays a plain SapbertError);
- anking_finder.sapbert_matches: asks first and raises SapbertBusy before any matching request (or loading the index);
  when not busy every request carries the same job; the "busy" banner text;
- anking_scope.find_evidence: SapbertBusy from the SapBERT stage is passed up (the window shows its busy banner)
  rather than turned into a "BM25 only" note.
The windows themselves are checked in tests/test_anking_sapbert.py and tests/test_anking_scope.py.
Needs numpy. Run from the repo root."""
import hashlib
import importlib
import importlib.util
import json
import math
import os
import re
import sys
import threading
import tomllib
import types
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRV = os.path.join(ROOT, "sapbert_server")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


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


with Env(CAPACITY_JOBS=None, MEMORY_LIMIT_MB=None):
    app = load("sapbert_app_busy", "sapbert_server/app.py")

# The add-on, loaded the way Anki loads it (a package), so anking_finder / anking_scope share this sapbert_client.
pkg = types.ModuleType("claude_anki_mcp")
pkg.__path__ = [ROOT]
sys.modules["claude_anki_mcp"] = pkg
sc = importlib.import_module("claude_anki_mcp.sapbert_client")
af = importlib.import_module("claude_anki_mcp.anking_finder")
scope = importlib.import_module("claude_anki_mcp.anking_scope")

ok = fail = 0


def check(label, cond, detail=""):
    global ok, fail
    ok += bool(cond)
    fail += not cond
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  [{detail}]"))


def raises(fn, exc):
    try:
        fn()
    except exc as e:
        return e
    except Exception as e:  # noqa: BLE001
        return ("wrong", e)
    return None


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def fake_embed(texts):
    out = np.zeros((len(texts), 64), dtype=np.float32)
    for i, t in enumerate(texts):
        for w in t.lower().split():
            out[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)


def serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def raw_post(url, body, key=""):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    req = urllib.request.Request(url + "/match", data=data, method="POST", headers={"Content-Type": "application/json"})
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


MATCH = {"queries": ["digoxin inhibits na k atpase"],
         "candidates": ["digoxin inhibits the na k atpase pump", "krebs cycle"]}

print("== Load: busy at 80% of the capacity")
check("defaults: CAPACITY_JOBS 5 (env unset), BUSY_SHARE 0.8, JOB_IDLE 300 s",
      (app.CAPACITY_JOBS, app.BUSY_SHARE, app.JOB_IDLE) == (5, 0.8, 300))
check("busy_at = ceil(capacity * 0.8): 1->1, 2->2, 3->3, 4->4, 5->4, 10->8, 12->10",
      [app.Load(c, memory_limit_mb=1, memory=lambda: 0).busy_at for c in (1, 2, 3, 4, 5, 10, 12)]
      == [1, 2, 3, 4, 4, 8, 10])
check("a capacity of 0 or less counts as 1", app.Load(0, memory_limit_mb=1, memory=lambda: 0).capacity == 1
      and app.Load(-3, memory_limit_mb=1, memory=lambda: 0).busy_at == 1)
with Env(CAPACITY_JOBS="10", MEMORY_LIMIT_MB=None):
    app10 = load("sapbert_app_busy10", "sapbert_server/app.py")
check("CAPACITY_JOBS=10 in the environment: capacity 10, busy at 8", app10.CAPACITY_JOBS == 10
      and app10.Load(memory_limit_mb=1, memory=lambda: 0).busy_at == 8)
with Env(MEMORY_LIMIT_MB="3072"):
    check("MEMORY_LIMIT_MB in the environment is the memory limit", app.Load(memory=lambda: 0).memory_limit_mb == 3072)

clock = Clock()
L = app.Load(5, memory_limit_mb=1000, clock=clock, memory=lambda: 0)
keys = [L.start(j) for j in ("a", "b", "c")]
check("3 of 5 jobs: not busy", all(keys) and L.status()["busy"] is False, L.status())
kd = L.start("d")
check("the 4th job is let in (it asked before the service was busy)", kd == "job:d")
st = L.status()
check("4 of 5 jobs (80%): busy", st["busy"] is True and st["load"]["jobs"] == 4, st)
check("busy: a NEW job is refused (None)", L.start("e") is None and "job:e" not in L.jobs)
again = L.start("a")
check("busy: a job already running carries on", again == "job:a")
check("status() doesn't count a job", L.status()["load"]["jobs"] == 4)
check("snapshot: jobs, capacity, busy_at, memory_mb, memory_limit_mb",
      L.snapshot() == {"jobs": 4, "capacity": 5, "busy_at": 4, "memory_mb": 0, "memory_limit_mb": 1000}, L.snapshot())
for k in keys + [kd, again]:
    L.finish(k)
check("finishing requests doesn't forget the job (the run may send more)", L.status()["busy"] is True
      and not L.running, (L.jobs, L.running))
clock.t += app.JOB_IDLE
check(f"exactly {app.JOB_IDLE} s idle: the jobs still count", L.status()["busy"] is True)
clock.t += 1
check(f"over {app.JOB_IDLE} s without a request: the jobs stop counting, not busy",
      L.status() == {"busy": False, "load": {"jobs": 0, "capacity": 5, "busy_at": 4, "memory_mb": 0,
                                             "memory_limit_mb": 1000}})
check("... and a new job is let in again", L.start("e") == "job:e")

print("== Load: idle time counts from a job's last request")
clock = Clock()
L = app.Load(5, memory_limit_mb=1000, clock=clock, memory=lambda: 0)
long = L.start("long")                # one request still running for a long time
clock.t += 10 * app.JOB_IDLE
check("a job with a request in progress is never pruned, however long it takes",
      L.status()["load"]["jobs"] == 1 and "job:long" in L.jobs)
L.finish(long)
clock.t += app.JOB_IDLE - 1
check("idle time starts when its last request finished", "job:long" in L.jobs and L.status()["load"]["jobs"] == 1)
clock.t += 2
check("... and it's pruned once idle for longer than JOB_IDLE", L.status()["load"]["jobs"] == 0)

print("== Load: requests without a job id")
L = app.Load(10, memory_limit_mb=1000, clock=Clock(), memory=lambda: 0)
anon = [L.start(j) for j in (None, "", "   ", 42, ["x"])]
check("no job, an empty or blank one, or a non-string: each request is its own job",
      all(k and k.startswith("anon:") for k in anon) and len(set(anon)) == 5, anon)
check("... counted while it runs", L.status()["load"]["jobs"] == 5 and L.status()["busy"] is False)
L.capacity = 5
check("... so 5 running anonymous requests make it busy (capacity 5)", L.status()["busy"] is True)
for k in anon:
    L.finish(k)
check("... and gone as soon as it finishes", L.status()["load"]["jobs"] == 0 and not L.running and not L.jobs)
L = app.Load(5, memory_limit_mb=1000, clock=Clock(), memory=lambda: 0)
k1, k2 = L.start("  " + "a" * 100), L.start("a" * 64 + "zzz")
check("job ids are trimmed and capped at 64 characters", k1 == k2 == "job:" + "a" * 64 and len(L.jobs) == 1)
L.finish(k1)
check("two requests of one job in progress: still running after one finishes", L.running.get(k1) == 1)
L.finish(k2)
check("... and not running after both", k1 not in L.running and k1 in L.jobs)

print("== Load: memory at 80% of the limit")
mem = {"mb": 799}
L = app.Load(5, memory_limit_mb=1000, clock=Clock(), memory=lambda: mem["mb"])
k = L.start("a")
check("799 of 1000 MB: not busy", L.status()["busy"] is False and k)
mem["mb"] = 800
check("800 of 1000 MB (80%): busy, with a single job", L.status()["busy"] is True and L.status()["load"]["memory_mb"] == 800)
check("busy on memory: a new job is refused, the running one carries on", L.start("b") is None and L.start("a") == "job:a")
mem["mb"] = 100
check("memory back down: a new job is let in", L.start("b") == "job:b")
old_mm = app.memory_mb
app.memory_mb = lambda: {"peak": 1, "limit": 0}
try:
    with Env(MEMORY_LIMIT_MB=None):
        L = app.Load(5, clock=Clock(), memory=lambda: 10 ** 9)
    check("no known memory limit (no MEMORY_LIMIT_MB, no cgroup limit): memory never makes it busy",
          L.memory_limit_mb == 0 and L.status()["busy"] is False and L.start("a"))
    app.memory_mb = lambda: {"peak": 1, "limit": 2000}
    with Env(MEMORY_LIMIT_MB=None):
        L = app.Load(5, clock=Clock(), memory=lambda: 1600)
    check("no MEMORY_LIMIT_MB: the container's cgroup limit is used (1600 of 2000 MB -> busy)",
          L.memory_limit_mb == 2000 and L.status()["busy"] is True)
finally:
    app.memory_mb = old_mm
check("rss_mb() reads this process's memory now (> 0 on Linux)", app.rss_mb() > 0 or not os.path.exists("/proc/self/status"))

print("== Load: many people at once")
L = app.Load(5, memory_limit_mb=1000, clock=Clock(), memory=lambda: 0)
got, gate = [], threading.Barrier(20)


def racer(i):
    gate.wait()
    got.append(L.start(f"job{i}"))


threads = [threading.Thread(target=racer, args=(i,)) for i in range(20)]
for t in threads:
    t.start()
for t in threads:
    t.join()
check("20 new jobs at the same moment: exactly busy_at (4) are let in", sum(k is not None for k in got) == 4, got)

print("== the handler")
check("make_handler(embed, key, index=None, cross=None, load=None)",
      list(__import__("inspect").signature(app.make_handler).parameters) == ["embed", "key", "index", "cross", "load"])
clock = Clock()
SL = app.Load(5, memory_limit_mb=1000, clock=clock, memory=lambda: 0)
srv, url = serve(app.make_handler(fake_embed, "k", load=SL))
code, res = raw_post(url, {"status": True, "job": "x"}, key="k")
check("{'status': true} -> 200 {'busy': false, 'load': {...}}", code == 200 and res.get("busy") is False
      and res.get("load", {}).get("capacity") == 5 and res["load"].get("busy_at") == 4, (code, res))
check("... and doesn't count the job", SL.jobs == {} and SL.running == {})
code, res = raw_post(url, {"status": True})
check("the status question still needs the key (401)", code == 401, (code, res))
code, res = raw_post(url, {"status": "yes", **MATCH}, key="k")
check("only status: true asks; anything else is a normal match", code == 200 and "results" in res, (code, res))
for j in ("a", "b", "c", "d"):
    code, res = raw_post(url, {**MATCH, "job": j}, key="k")
check("4 jobs matched", code == 200 and set(SL.jobs) == {"job:a", "job:b", "job:c", "job:d"} and SL.running == {},
      (SL.jobs, SL.running))
code, res = raw_post(url, {"status": True, "job": "e"}, key="k")
check("status now says busy", code == 200 and res.get("busy") is True and res["load"]["jobs"] == 4, res)
code, res = raw_post(url, {**MATCH, "job": "e"}, key="k")
check("a new job's match -> 503 {'error': 'busy', 'message', 'retry_after': 120, 'load'}",
      code == 503 and res.get("error") == "busy" and res.get("message") == app.BUSY_MESSAGE
      and res.get("retry_after") == 120 and res.get("load", {}).get("jobs") == 4, (code, res))
check("... and nothing is matched or counted for it", "results" not in res and "job:e" not in SL.jobs)
code, res = raw_post(url, MATCH, key="k")
check("busy: a request with no job is refused too (503 busy)", code == 503 and res.get("error") == "busy")
code, res = raw_post(url, {**MATCH, "job": "a"}, key="k")
check("busy: a job already started is still answered", code == 200 and res["results"][0][0][0] == 0, (code, res))
code, res = raw_post(url, {"queries": "not a list", "job": "a"}, key="k")
check("a bad request of a running job: 400, and its request still finishes", code == 400 and SL.running == {},
      (code, SL.running))
code, res = raw_post(url, b"{not json", key="k")
check("bad JSON: 400 before any job is counted", code == 400 and SL.running == {} and len(SL.jobs) == 4)
with urllib.request.urlopen(url + "/health", timeout=10) as r:
    h = json.loads(r.read())
check("/health shows the load", h.get("load", {}).get("jobs") == 4 and h["load"].get("capacity") == 5, h.get("load"))
clock.t += app.JOB_IDLE + 1
code, res = raw_post(url, {**MATCH, "job": "e"}, key="k")
check("once the old jobs are idle past JOB_IDLE, the new job is answered", code == 200 and set(SL.jobs) == {"job:e"},
      (code, SL.jobs))
srv.shutdown()


def broken_embed(texts):
    raise RuntimeError("model fell over")


SL2 = app.Load(5, memory_limit_mb=1000, clock=Clock(), memory=lambda: 0)
srv, url = serve(app.make_handler(broken_embed, "", load=SL2))
code, res = raw_post(url, {**MATCH, "job": "z"})
check("an internal error (500) still finishes the job's request, and says nothing of the card",
      code == 500 and res == {"error": "internal error"} and SL2.running == {}, (code, res, SL2.running))
srv.shutdown()
srv, url = serve(app.make_handler(fake_embed, ""))
code, res = raw_post(url, {"status": True})
check("make_handler without a load makes its own (status answers)", code == 200 and isinstance(res.get("busy"), bool)
      and res["load"]["capacity"] == app.CAPACITY_JOBS, (code, res))
srv.shutdown()

print("== Dockerfile and wrangler.toml")
docker = re.sub(r"\\\n\s*", " ", open(os.path.join(SRV, "Dockerfile")).read())
env = {}
for line in docker.splitlines():
    if line.startswith("ENV "):
        env.update(dict(re.findall(r"(\w+)=(\S+)", line)))
memory_mib = tomllib.load(open(os.path.join(SRV, "wrangler.toml"), "rb"))["containers"][0]["instance_type"]["memory_mib"]
check("Dockerfile: CAPACITY_JOBS=5", env.get("CAPACITY_JOBS") == "5", env)
check(f"Dockerfile: MEMORY_LIMIT_MB = the container's memory in wrangler.toml ({memory_mib})",
      env.get("MEMORY_LIMIT_MB") == str(memory_mib), env)

print("== the add-on: new_job, with_job")
jobs = {sc.new_job() for _ in range(50)}
check("new_job(): a fresh URL-safe id each time (>= 16 characters)", len(jobs) == 50
      and all(re.fullmatch(r"[A-Za-z0-9_-]{16,}", j) for j in jobs))
seen_bodies = []
send = sc.with_job(lambda b: (seen_bodies.append(b), {"ok": 1})[1], "J1")
body = {"queries": ["q"], "top_k": 3}
out = send(body)
check("with_job: the body is sent with 'job' added and the answer passed back",
      seen_bodies == [{"queries": ["q"], "top_k": 3, "job": "J1"}] and out == {"ok": 1})
check("with_job: the caller's body isn't changed", body == {"queries": ["q"], "top_k": 3})

print("== the add-on: check_busy and post against the real service")
clock = Clock()
SL = app.Load(5, memory_limit_mb=1000, clock=clock, memory=lambda: 0)
srv, url = serve(app.make_handler(fake_embed, "k", load=SL))
check("not busy: check_busy returns quietly", sc.check_busy(url, "k", "mine") is None)
check("check_busy doesn't count the job", SL.jobs == {})
for j in ("a", "b", "c"):
    sc.post(url, "k", {**MATCH, "job": j})
mine = sc.new_job()
sc.check_busy(url, "k", mine)
started = sc.with_job(lambda b: sc.post(url, "k", b), mine)
check("3 others and my run starting: not busy, my first request answered", started(MATCH)["results"])
e = raises(lambda: sc.check_busy(url, "k", "late"), sc.SapbertBusy)
check("4 of 5: check_busy raises SapbertBusy (a SapbertError, status 503) with the busy message",
      isinstance(e, sc.SapbertBusy) and isinstance(e, sc.SapbertError) and e.status == 503
      and str(e) == sc.BUSY_MESSAGE, e)
e = raises(lambda: sc.post(url, "k", {**MATCH, "job": "late"}), sc.SapbertBusy)
check("post() of a new job while busy: SapbertBusy with the service's message", isinstance(e, sc.SapbertBusy)
      and str(e) == app.BUSY_MESSAGE and e.status == 503, e)
check("my run, started before it got busy, carries on to the end", started(MATCH)["results"] and started(MATCH)["results"])
e = raises(lambda: sc.check_busy(url, "wrong", "late"), sc.SapbertError)
check("a sign-in problem isn't 'busy': check_busy leaves it to the run's own requests", e is None, e)
srv.shutdown()
check("the service can't be reached: check_busy counts it as not busy (the run then says why)",
      sc.check_busy(url, "k", "x", timeout=3) is None)

print("== the add-on: old services and other 503s (a local stub)")
stub = {"code": 200, "body": {}, "raw": None}
stub_seen = []


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        stub_seen.append((self.path, self.headers.get("Authorization"), json.loads(self.rfile.read(n) or b"{}")))
        data = stub["raw"] if stub["raw"] is not None else json.dumps(stub["body"]).encode()
        self.send_response(stub["code"])
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


ssrv, surl = serve(Stub)


def answer(code, body=None, raw=None):
    stub.update(code=code, body=body or {}, raw=raw)
    stub_seen.clear()


answer(200, {"busy": False, "load": {}})
sc.check_busy(surl, "s3cret", "J9")
check("check_busy posts {'status': true, 'job': ...} to /match with the key",
      stub_seen == [("/match", "Bearer s3cret", {"status": True, "job": "J9"})], stub_seen)
answer(400, {"error": "queries must be a non-empty list"})
check("a service from before the busy check (400 to the question): not busy", sc.check_busy(surl, "", "J") is None)
answer(200, {"model": "old", "results": []})
check("an answer without 'busy': not busy", sc.check_busy(surl, "", "J") is None)
answer(200, {"busy": "true"})
check("only busy: true counts (not the string 'true')", sc.check_busy(surl, "", "J") is None)
answer(200, {"busy": True, "load": {}})
check("busy: true -> SapbertBusy", isinstance(raises(lambda: sc.check_busy(surl, "", "J"), sc.SapbertBusy), sc.SapbertBusy))
answer(503, {"error": "busy", "message": "Busy, come back later."})
e = raises(lambda: sc.check_busy(surl, "", "J"), sc.SapbertBusy)
check("a 503 'busy' answer to the question itself -> SapbertBusy (not swallowed as an error)",
      isinstance(e, sc.SapbertBusy) and str(e) == "Busy, come back later.", e)
e = raises(lambda: sc.post(surl, "", MATCH), sc.SapbertBusy)
check("post(): 503 {'error': 'busy', 'message'} -> SapbertBusy with that message", isinstance(e, sc.SapbertBusy)
      and str(e) == "Busy, come back later." and e.status == 503, e)
answer(503, {"error": "busy"})
e = raises(lambda: sc.post(surl, "", MATCH), sc.SapbertBusy)
check("post(): 503 busy without a message -> SapbertBusy with BUSY_MESSAGE", isinstance(e, sc.SapbertBusy)
      and str(e) == sc.BUSY_MESSAGE, e)
answer(503, {"error": "sapbert_off", "message": "SapBERT matching isn't switched on for this relay yet."})
e = raises(lambda: sc.post(surl, "", MATCH), sc.SapbertError)
check("post(): the relay's other 503 (switched off) stays a plain SapbertError with its words",
      type(e) is sc.SapbertError and "isn't switched on" in str(e) and e.status == 503, e)
check("... and check_busy counts it as not busy", sc.check_busy(surl, "", "J") is None)
answer(503, raw=b"<html>Service Unavailable</html>")
e = raises(lambda: sc.post(surl, "", MATCH), sc.SapbertError)
check("post(): a 503 that isn't JSON stays a plain SapbertError", type(e) is sc.SapbertError and e.status == 503, e)
answer(429, {"error": "busy", "message": "x"})
e = raises(lambda: sc.post(surl, "", MATCH), sc.SapbertError)
check("post(): 'busy' with another status (429) isn't the busy answer", type(e) is sc.SapbertError and e.status == 429, e)

print("== Find matching AnKing cards: sapbert_matches asks first")
check("the 'busy' banner says the cloud is busy and to try again", "busy" in af.banner("busy")[0].lower()
      and "try again" in af.banner("busy")[0] and "background:" in af.banner("busy")[1])
check("the other banners are unchanged", set(af.BANNERS) >= {"online", "offline", "fallback", "busy"})
real_run, real_index = sc.run, af.load_index
calls = {"run": 0, "index": 0}


def fake_index():
    calls["index"] += 1
    return real_index()


def fake_run(texts, lookup, send, shortlist, systems_of, progress=None, anking_tags=None):
    calls["run"] += 1
    send({"queries": texts, "search": "anking", "top_k": 3})
    send({"queries": texts, "candidates": ["a"], "shortlist": [[0]], "rerank": "medcpt"})
    return {"results": [{"matches": []} for _ in texts], "seconds": 0.1}


sc.run, af.load_index = fake_run, fake_index
try:
    answer(200, {"busy": True, "load": {"jobs": 4}})
    e = raises(lambda: af.sapbert_matches(["digoxin card"], {1: "digoxin"}, lambda: (surl, "kk")), sc.SapbertBusy)
    check("busy: sapbert_matches raises SapbertBusy", isinstance(e, sc.SapbertBusy), e)
    check("... after only the status question: no matching request, the index isn't even loaded",
          [b for _, _, b in stub_seen] == [{"status": True, "job": stub_seen[0][2].get("job")}]
          and calls == {"run": 0, "index": 0}, (stub_seen, calls))
    answer(200, {"busy": False, "load": {}})
    out = af.sapbert_matches(["digoxin card"], {1: "digoxin"}, lambda: (surl, "kk"))
    bodies = [b for _, _, b in stub_seen]
    job = bodies[0].get("job") if bodies else None
    check("not busy: the status question first, then the run's requests", len(bodies) == 3
          and bodies[0] == {"status": True, "job": job} and calls["run"] == 1, bodies)
    check("... every request carries the same new job id", isinstance(job, str) and len(job) >= 16
          and all(b.get("job") == job for b in bodies), bodies)
    check("... with the key, to /match", all(p == "/match" and a == "Bearer kk" for p, a, _ in stub_seen))
    check("... and returns SapBERT results", out.get("engine") == "sapbert")
    first_job = job
    stub_seen.clear()
    af.sapbert_matches(["digoxin card"], {1: "digoxin"}, lambda: (surl, "kk"))
    check("each run is a new job", stub_seen and stub_seen[0][2].get("job") not in (None, first_job))
    answer(400, {"error": "queries must be a non-empty list"})   # an old service: the question isn't understood
    calls["run"] = 0
    e = raises(lambda: af.sapbert_matches(["digoxin card"], {1: "digoxin"}, lambda: (surl, "kk")), sc.SapbertError)
    check("an old service that doesn't know the question: the run goes ahead (its own errors then show)",
          calls["run"] == 1 and len(stub_seen) >= 2, (calls, stub_seen))
finally:
    sc.run, af.load_index = real_run, real_index

print("== Filter AnKing subdeck by lectures: find_evidence passes busy up")
chunks = [{"pdf": "L.pdf", "page": 1, "heading": "Lithium", "text": "Lithium causes nephrogenic diabetes insipidus"},
          {"pdf": "L.pdf", "page": 2, "heading": "Loops", "text": "Furosemide causes ototoxicity"}]
cards = ["Lithium can cause nephrogenic diabetes insipidus"]
answers = [[["nephrogenic diabetes insipidus"]]]


def busy_send(body):
    raise sc.SapbertBusy(sc.BUSY_MESSAGE, 503)


e = raises(lambda: scope.find_evidence(cards, answers, chunks, busy_send), sc.SapbertBusy)
check("SapbertBusy from the SapBERT stage is raised (the window shows the busy banner), not a 'BM25 only' note",
      isinstance(e, sc.SapbertBusy), e)


def broken_send(body):
    raise sc.SapbertError("Couldn't reach the SapBERT service (down).")


found = scope.find_evidence(cards, answers, chunks, broken_send)
check("any other SapbertError still falls back to BM25, with a note", "BM25 only" in found["note"]
      and len(found["evidence"]) == 1)
ssrv.shutdown()

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
