"""SapBERT through the relay: the add-on -> relay (/u/<id>/agent/sapbert/match) -> SapBERT service, with the real
relay Worker run locally by `npx wrangler dev` (needs Node) and a SapBERT service on this computer (stand-in model).

- only a registered add-on, with its own relay secret, gets through; the service's key stays on the relay
- answers pass through unchanged (whole-AnKing search and shortlists); the relay's per-install daily limit holds
- only text: the relay has no PDF route (/agent/sapbert/parse is 404 and never reaches the service; lecture PDFs
  are read on the user's computer, anking_pdf.py)
- the cloud busy (sapbert_server/app.py Load): the service's 503 "busy" passes through the relay, so the add-on
  reads it as SapbertBusy; a run that had started carries on
- a relay with SapBERT not switched on says so, in words the add-on shows; a service that refuses the relay's key
  is the operator's problem (502), not reported to the add-on as a sign-in problem
Needs numpy and requests. Run from the repo root."""
import hashlib, importlib.util, json, os, socket, subprocess, sys, tempfile, threading, time
from http.server import ThreadingHTTPServer

import numpy as np
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
http = requests.Session(); http.trust_env = False

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
app = load("sapbert_app", "sapbert_server/app.py")
sc = load("sapbert_client", "sapbert_client.py")

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

def fake_embed(texts):
    out = np.zeros((len(texts), 64), dtype=np.float32)
    for i, t in enumerate(texts):
        for w in t.lower().split():
            out[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)

# ---- the SapBERT service (stand-in model, small AnKing index), with its own key
SERVICE_KEY = "service-key-only-the-relay-knows"
seen_auth = []
index = app.AnkingIndex(np.array([11, 12]), fake_embed(["digoxin inhibits the pump", "lithium causes nephrogenic di"]))
seen_paths = []
svc_load = app.Load(memory_limit_mb=1, memory=lambda: 0)   # the "cloud is busy" check; memory never makes it busy
Handler = app.make_handler(fake_embed, SERVICE_KEY, index, None, load=svc_load)
class Watching(Handler):
    def do_POST(self):
        seen_auth.append(self.headers.get("Authorization")); seen_paths.append(self.path); super().do_POST()
svc = ThreadingHTTPServer(("127.0.0.1", 0), Watching)
threading.Thread(target=svc.serve_forever, daemon=True).start()
SERVICE = f"http://127.0.0.1:{svc.server_address[1]}"

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]

procs = []
def relay(vars_):
    port = free_port()
    # A fresh state folder each time, so earlier runs' registrations don't count against the per-IP limit.
    cmd = ["npx", "--yes", "wrangler@4.157.0", "dev", "--port", str(port), "--ip", "127.0.0.1",
           "--persist-to", tempfile.mkdtemp()]
    for k, v in vars_.items():
        cmd += ["--var", f"{k}:{v}"]
    env = {**os.environ, "WRANGLER_SEND_METRICS": "false", "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}
    procs.append(subprocess.Popen(cmd, cwd=os.path.join(ROOT, "relay"), stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, env=env))
    url = f"http://127.0.0.1:{port}"
    for _ in range(180):
        try:
            if http.get(url + "/", timeout=2).ok: return url
        except requests.RequestException: time.sleep(1)
    raise SystemExit("the relay didn't start (is Node installed?)")

relay_src = open(os.path.join(ROOT, "relay", "src", "index.js")).read()
print("== the relay's code: only text")
check("no /agent/sapbert/parse route and no PARSE_* limits in the relay",
      "/agent/sapbert/parse" not in relay_src and "PARSE_" not in relay_src and "application/pdf" not in relay_src)
check("sapbert() forwards only to the service's /match", 'target + "/match"' in relay_src
      and "target + path" not in relay_src)

try:
    on = relay({"SAPBERT_URL": SERVICE, "SAPBERT_KEY": SERVICE_KEY})
    me = http.post(on + "/api/register", timeout=20).json()
    other = http.post(on + "/api/register", timeout=20).json()
    mine = f"{on}/u/{me['id']}/agent/sapbert"
    body = {"queries": ["lithium nephrogenic di"], "search": "anking", "top_k": 2}

    print("== who gets through")
    check("no secret: refused", http.post(mine + "/match", json=body).status_code == 401)
    check("another install's secret: refused", http.post(mine + "/match", json=body,
          headers={"Authorization": f"Bearer {other['secret']}"}).status_code == 401)
    check("the service was never called for those", seen_auth == [])
    r = sc.post(mine, me["secret"], body)
    check("the add-on, with its own relay secret: answered (whole-AnKing search)", r["results"][0][0][0] == 12)
    check("the relay used the service's key; the add-on never had it",
          seen_auth == [f"Bearer {SERVICE_KEY}"] and SERVICE_KEY not in json.dumps(r))
    short = {"queries": ["lithium di"], "candidates": ["lithium causes di", "krebs"], "shortlist": [[0, 1]], "top_k": 2}
    check("shortlist requests pass through too", sc.post(mine, me["secret"], short)["results"][0][0][0] == 0)
    check("only POST", http.get(mine + "/match", headers={"Authorization": f"Bearer {me['secret']}"}).status_code == 405)
    big = http.post(mine + "/match", data=b"x" * 2_100_000,
                    headers={"Authorization": f"Bearer {me['secret']}", "content-type": "application/json"})
    check("oversized requests are refused at the relay", big.status_code == 413)

    print("== no PDFs through the relay")
    before = len(seen_paths)
    r = http.post(mine + "/parse", data=b"%PDF-1.4 " + b"x" * 1000, headers={"Authorization": f"Bearer {me['secret']}",
                  "content-type": "application/pdf", "x-filename": "Renal 4.pdf"})
    check("POST /agent/sapbert/parse with the add-on's secret: 404, nothing reaches the service",
          r.status_code == 404 and len(seen_paths) == before)
    check("no secret: refused (401) before anything else", http.post(mine + "/parse", data=b"%PDF-1.4 x").status_code == 401)
    check("the service only ever got /match", set(seen_paths) == {"/match"})

    print("== limits")
    codes = [http.post(mine + "/match", json=body, headers={"Authorization": f"Bearer {me['secret']}"}).status_code
             for _ in range(400)]
    check("the daily limit per install holds (400 a day; the refused /parse didn't count)", codes[-1] == 429
          and codes.count(200) == 400 - 3)
    try:
        sc.post(mine, me["secret"], body)
        check("the add-on shows the relay's words for the limit", False)
    except sc.SapbertError as e:
        check("the add-on shows the relay's words for the limit", "Daily SapBERT limit" in str(e) and e.status == 429)
    theirs = f"{on}/u/{other['id']}/agent/sapbert"
    check("another install has its own limit", sc.post(theirs, other["secret"], body)["results"])

    print("== the cloud is busy: the relay passes it on")
    check("not busy: the add-on's question gets through the relay", sc.check_busy(theirs, other["secret"], "early") is None)
    early = sc.with_job(lambda b: sc.post(theirs, other["secret"], b), "early")
    early(body)                                          # a run that started before the others came
    for i in range(svc_load.busy_at):
        svc_load.jobs[f"job:someone-{i}"] = svc_load.clock()
    try:
        sc.check_busy(theirs, other["secret"], "late")
        check("busy: check_busy through the relay raises SapbertBusy", False)
    except sc.SapbertBusy:
        check("busy: check_busy through the relay raises SapbertBusy", True)
    r = http.post(theirs + "/match", json={**body, "job": "late"}, headers={"Authorization": f"Bearer {other['secret']}"})
    check("busy: a new job gets the service's 503 {'error': 'busy'} through the relay unchanged",
          r.status_code == 503 and r.json().get("error") == "busy" and r.json().get("message") == app.BUSY_MESSAGE)
    try:
        sc.post(theirs, other["secret"], {**body, "job": "late"})
        check("... which the add-on reads as SapbertBusy", False)
    except sc.SapbertBusy as e:
        check("... which the add-on reads as SapbertBusy", e.status == 503)
    check("busy: the run that had started carries on through the relay", early(body)["results"])
    for i in range(svc_load.busy_at):
        svc_load.jobs.pop(f"job:someone-{i}", None)

    print("== not switched on / misconfigured")
    off = relay({})
    me2 = http.post(off + "/api/register", timeout=20).json()
    try:
        sc.post(f"{off}/u/{me2['id']}/agent/sapbert", me2["secret"], body)
        check("SapBERT off on the relay: the add-on is told it isn't switched on", False)
    except sc.SapbertError as e:
        check("SapBERT off on the relay: the add-on is told it isn't switched on", "isn't switched on" in str(e))
    wrong = relay({"SAPBERT_URL": SERVICE, "SAPBERT_KEY": "not-the-service-key"})
    me3 = http.post(wrong + "/api/register", timeout=20).json()
    r = http.post(f"{wrong}/u/{me3['id']}/agent/sapbert/match", json=body, headers={"Authorization": f"Bearer {me3['secret']}"})
    check("the relay's key is wrong: 502 (operator problem), not a 401 sign-in problem for the add-on", r.status_code == 502)
    dead = relay({"SAPBERT_URL": "http://127.0.0.1:9", "SAPBERT_KEY": SERVICE_KEY})
    me4 = http.post(dead + "/api/register", timeout=20).json()
    r = http.post(f"{dead}/u/{me4['id']}/agent/sapbert/match", json=body, headers={"Authorization": f"Bearer {me4['secret']}"})
    check("service down: the relay says so (504)", r.status_code == 504 and r.json()["error"] == "sapbert_unreachable")
finally:
    for p in procs:
        p.terminate()
    svc.shutdown()

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
