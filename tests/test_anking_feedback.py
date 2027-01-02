"""AnKing finder feedback: the per-try log, the weekly (Sunday) upload, and the Sunday processing. Pure Python, no Anki.
Run from the repo root."""
import datetime, importlib.util, json, os, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m
fb = load("anking_feedback", "anking_feedback.py")
pf = load("process_feedback", "scripts/process_feedback.py")

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

tmp = tempfile.mkdtemp(); LOG = os.path.join(tmp, "uf", "log.jsonl"); STATE = os.path.join(tmp, "uf", "state.json")
SUN = datetime.datetime(2026, 12, 6, 10, 0).timestamp()      # a Sunday
WED = datetime.datetime(2026, 12, 9, 10, 0).timestamp()
SUN2 = datetime.datetime(2026, 12, 13, 10, 0).timestamp()
check("test dates are Sunday / Wednesday", datetime.datetime.fromtimestamp(SUN).weekday() == 6
      and datetime.datetime.fromtimestamp(WED).weekday() == 2)

def found():
    mk = lambda n, s, sb, mc: {"note_id": n, "score": s, "sapbert": sb, "medcpt": mc}
    return {"engine": "sapbert", "min_score": 0.15, "subdeck_min_score": 0.5,
            "results": [{"matches": [mk(1, 0.9, 0.8, 2.0), mk(2, 0.2, 0.6, -1.0), mk(3, 0.05, 0.5, -3.0)]},
                        {"matches": [mk(4, 0.7, 0.7, 1.0)]}],
            "selection": {"per_card": [[1, 2], [4]]}}
texts = ["<b>Card</b> one  text", "card two"]; lookup = {1: "<i>A1</i>", 2: "A2", 3: "A3", 4: "A4"}

rec = fb.build_record(found(), texts, lookup, kept={1, 4}, now=1000)
m = rec["cards"][0]["matches"]
check("record keeps text with the HTML stripped", rec["cards"][0]["text"] == "Card one text" and m[0]["text"] == "A1")
check("ticked shown match is kept=True, unticked shown is False", m[0]["kept"] is True and m[1]["kept"] is False)
check("a match hidden by the cutoffs is shown=False with no judgement", m[2]["shown"] is False and m[2]["kept"] is None)
check("record carries chance, sapbert, medcpt, cutoffs, judged",
      m[0]["chance"] == 0.9 and m[0]["sapbert"] == 0.8 and m[0]["medcpt"] == 2.0 and rec["new_cutoff"] == 0.15 and rec["judged"])
un = fb.build_record(found(), texts, lookup, kept=None, now=1000)
check("leaving without moving is recorded as not judged", not un["judged"] and all(x["kept"] is None for c in un["cards"] for x in c["matches"]))
check("long text is cut", len(fb.build_record(found(), ["x" * 5000], lookup, None)["cards"][0]["text"]) == fb.TEXT_LIMIT)

check("nothing to send, nothing due", not fb.due(SUN, STATE, LOG))
fb.append(rec, LOG); fb.append(un, LOG)
check("log has one line per try", len(open(LOG).read().splitlines()) == 2)
check("not due on a Wednesday the first time", not fb.due(WED, STATE, LOG))
check("due on a Sunday", fb.due(SUN, STATE, LOG))

sent = []
check("upload sends the log", fb.maybe_upload(sent.append, SUN, STATE, LOG) and len("".join(sent).splitlines()) == 2)
check("log emptied after a good upload", open(LOG).read() == "")
fb.append(rec, LOG)
check("not due again the same Sunday", not fb.due(SUN + 3600, STATE, LOG))
check("not due midweek", not fb.due(WED, STATE, LOG))
check("due the next Sunday", fb.due(SUN2, STATE, LOG))
check("a missed Sunday is made up for after 7 days", fb.due(SUN + 8 * 86400 + 3600 * 0, STATE, LOG))

big, limit = os.path.join(tmp, "big.jsonl"), fb.MAX_LOG_BYTES
fb.MAX_LOG_BYTES = 1000
for i in range(40):
    fb.append({"i": i, "x": "é" * 20}, big)
kept_i = [json.loads(x)["i"] for x in open(big, encoding="utf-8")]
check("a log over the limit drops its oldest tries and keeps the newest, whole",
      os.path.getsize(big) <= 1000 and kept_i == list(range(kept_i[0], 40)) and 0 < kept_i[0] < 30)
fb.MAX_LOG_BYTES = limit

def boom(_):
    raise RuntimeError("relay down")
check("a failed upload doesn't raise", fb.maybe_upload(boom, SUN2, STATE, LOG) is False)
check("a failed upload keeps the log and the date", len(open(LOG).read().splitlines()) == 1
      and json.load(open(STATE))["last_upload"] == int(SUN))

calls = []
def flaky(body):
    calls.append(body)
    if len(calls) == 2: raise RuntimeError("second chunk fails")
big = [json.dumps({"v": 1, "pad": "x" * 30000}) + "\n" for _ in range(5)]
open(LOG, "w").write("".join(big))
check("chunks stay under the limit", all(sum(len(l.encode()) for l in c) <= fb.CHUNK_BYTES for c in fb.chunks(big)) and len(fb.chunks(big)) == 3)
try: fb.upload(flaky, SUN2, STATE, LOG)
except RuntimeError: pass
check("a chunk failing keeps the whole log for next time", len(open(LOG).read().splitlines()) == 5)
check("an oversized line is dropped, not sent", fb.chunks(["x" * (fb.CHUNK_BYTES + 1) + "\n"]) == [])

# ---- Sunday processing
def make_try(judged, rows):
    return {"v": 1, "t": 1, "judged": judged, "engine": "sapbert",
            "cards": [{"text": "SECRET CARD TEXT", "matches": [
                {"note_id": i, "chance": c, "sapbert": 0.5, "medcpt": 0.0, "shown": True, "kept": k, "text": "SECRET ANKING TEXT"}
                for i, (c, k) in enumerate(rows)]}]}
rows = [(0.9, True)] * 100 + [(0.6, True)] * 60 + [(0.6, False)] * 20 + [(0.2, False)] * 80 + [(0.2, True)] * 20
tries = pf.parse("\n".join(json.dumps(t) for t in [make_try(True, rows), make_try(False, rows)]) + "\nnot json\n")
check("parse skips damaged lines", len(tries) == 2)
check("unjudged tries don't count", len(pf.judged_pairs(tries)) == len(rows))
rep = pf.report(tries)
check("precision is the share left ticked", abs(rep["precision"] - 180 / 280) < 1e-3)
check("band numbers add up", sum(b["shown"] for b in rep["bands"]) == len(rows))
check("suggests the lowest cutoff reaching the target", rep["suggested_new_cutoff"] == 0.6)
check("too little data: no suggestion", pf.report([make_try(True, rows[:20])])["suggested_new_cutoff"] is None)
md = pf.markdown(rep)
check("the report holds no card text", "SECRET" not in md and "SECRET" not in json.dumps(rep))
lab = pf.labelled(tries)
check("fit input has labels but no text", len(lab) == 1 and lab[0]["matches"][0]["same"] is True and "SECRET" not in json.dumps(lab))


# ---- Talking to the relay. A local stand-in for the relay behind Cloudflare: Cloudflare's bot protection answers 403 to
# Python's default "Python-urllib/3.x" agent (or none) before the relay sees the request; the relay itself answers 404
# to a wrong key; otherwise the real routes (GET /api/feedback, 40 batches a page; POST /api/feedback/ack).
import http.server, threading
ADMIN_KEY = "right-key"
relay_store = {f"k{i:03d}": f'{{"n": {i}}}\n' for i in range(95)}
relay_agents = []
class Relay(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, body):
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code); self.send_header("content-length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def _gate(self):
        ua = self.headers.get("User-Agent") or ""
        relay_agents.append(ua)
        if not ua or ua.startswith("Python-urllib"):
            self._send(403, "error code: 1010"); return False
        if self.headers.get("authorization") != f"Bearer {ADMIN_KEY}":
            self._send(404, "Not found"); return False
        return True
    def do_GET(self):
        if not self._gate(): return
        if self.path != "/api/feedback": return self._send(404, "Not found")
        self._send(200, {"batches": [{"key": k, "body": relay_store[k]} for k in sorted(relay_store)[:40]]})
    def do_POST(self):
        if not self._gate(): return
        if self.path != "/api/feedback/ack": return self._send(404, "Not found")
        keys = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)))["keys"]
        for k in keys: relay_store.pop(k, None)
        self._send(200, {"deleted": len(keys)})
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Relay)
threading.Thread(target=srv.serve_forever, daemon=True).start()
RELAY = f"http://127.0.0.1:{srv.server_address[1]}/"

def refusal(fn):
    """The SystemExit message fn ends with, or None if it didn't end that way."""
    try: fn()
    except SystemExit as e: return str(e.code)
    except Exception as e: return f"raised {type(e).__name__} instead of SystemExit: {e}"
    return None

# The paging only moves on once a page is acked, as on the real relay; fetch reads all it can see without acking.
try:
    got_texts, got_keys = pf.fetch(RELAY, ADMIN_KEY)
except Exception as e:  # e.g. Cloudflare's 403 to the default agent
    got_texts, got_keys = [], []; print(f"  fetch raised {type(e).__name__}: {e}")
UA = getattr(pf, "USER_AGENT", None)
check("fetch with the right key gets the first page of 40", len(got_keys) == 40 and got_texts[0] == relay_store["k000"])
check("requests carry the job's own User-Agent, not Python-urllib",
      UA and relay_agents and all(a == UA for a in relay_agents) and not UA.startswith("Python-urllib"))
if got_keys:
    pf.ack(RELAY, ADMIN_KEY, got_keys)
    check("ack removes the acked batches from the relay", len(relay_store) == 55 and "k000" not in relay_store)
    all_keys = []
    while True:
        _, ks = pf.fetch(RELAY, ADMIN_KEY)
        if not ks: break
        all_keys += ks; pf.ack(RELAY, ADMIN_KEY, ks)
    check("fetch + ack drain the relay page by page", len(all_keys) == 55 and not relay_store)
    check("an empty relay gives nothing", pf.fetch(RELAY, ADMIN_KEY) == ([], []))
else:
    check("ack and paging could be checked (fetch failed above)", False)
relay_store.clear()

relay_store.update({"z1": "x\n"})
msg = refusal(lambda: pf.fetch(RELAY, "wrong-key"))
check("a wrong key ends the run with a message naming 404 and FEEDBACK_ADMIN_KEY",
      msg is not None and "404" in msg and "FEEDBACK_ADMIN_KEY" in msg)
msg = refusal(lambda: pf.ack(RELAY, "wrong-key", ["z1"]))
check("a wrong key on ack also ends the run naming 404", msg is not None and "404" in msg and "z1" in relay_store)

pf.USER_AGENT = "Python-urllib/3.13"   # what Cloudflare sees without our own agent
try:
    msg = refusal(lambda: pf.fetch(RELAY, ADMIN_KEY))
finally:
    pf.USER_AGENT = UA
check("a 403 ends the run with a message naming 403 and Cloudflare", msg is not None and "403" in msg and "Cloudflare" in msg)
check("the refusal message carries the start of the reply", msg is not None and "1010" in msg)
srv.shutdown()

# ---- A RELAY_URL whose host doesn't exist (the 2026-12-14 and 12-20 scheduled runs): a plain message that says to fix
# the secret and names the add-on's relay, not a traceback.
msg = refusal(lambda: pf.fetch("https://no-such-host.invalid", ADMIN_KEY))
known = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))["relay_url"]
check("an unknown relay host ends the run with a message, not a traceback", msg is not None and "Couldn't reach" in msg)
check("that message says to set RELAY_URL to the add-on's relay", msg is not None and "RELAY_URL" in msg and known in msg)
check("a known relay that can't be reached is not blamed on the secret",
      "is the add-on's relay" in pf._relay_hint(known + "/api/feedback"))

# ---- The weekly workflow (.github/workflows/anking-weekly-fit.yml) must fail its step when process_feedback.py fails:
# its output is piped into tee, so without pipefail the step took tee's exit code and a failed run showed green.
import re, shutil, subprocess
wf = open(os.path.join(ROOT, ".github", "workflows", "anking-weekly-fit.yml"), encoding="utf-8").read().splitlines()
def step_run(lines, name):
    """The run: script of the step named name (block "run: |" or one line), without a YAML library."""
    i = next(n for n, l in enumerate(lines) if re.match(r"\s*- name:\s*" + re.escape(name) + r"\s*$", l))
    step_indent = len(lines[i]) - len(lines[i].lstrip()) + 2
    for n in range(i + 1, len(lines)):
        l = lines[n]
        if l.strip() and len(l) - len(l.lstrip()) < step_indent: break
        m = re.match(r"\s*run:\s*(.*)$", l)
        if not m: continue
        if m.group(1) not in ("|", "|-", ">", ">-"): return m.group(1)
        body = []
        for b in lines[n + 1:]:
            if b.strip() and len(b) - len(b.lstrip()) <= len(l) - len(l.lstrip()): break
            body.append(b)
        ind = min(len(b) - len(b.lstrip()) for b in body if b.strip())
        return "\n".join(b[ind:] for b in body)
    raise LookupError(name)
script = step_run(wf, "Process the week's feedback")
check("the feedback step still runs process_feedback.py through tee", "process_feedback.py" in script and "| tee" in script)
bash = shutil.which("bash")
if bash:
    fake = tempfile.mkdtemp(); summary = os.path.join(fake, "summary.md")
    open(os.path.join(fake, "python"), "w").write("#!/bin/sh\necho 'The relay answered 403' >&2\nexit 1\n")
    os.chmod(os.path.join(fake, "python"), 0o755)
    env = dict(os.environ, PATH=fake + os.pathsep + os.environ.get("PATH", ""), RELAY="http://x", KEY="k",
               GITHUB_STEP_SUMMARY=summary)
    r = subprocess.run([bash, "-e", "-c", script], env=env, capture_output=True, text=True, timeout=60, cwd=ROOT)
    check("the step fails when process_feedback.py fails (pipefail)", r.returncode != 0)
    open(os.path.join(fake, "python"), "w").write("#!/bin/sh\necho report\n")
    r = subprocess.run([bash, "-e", "-c", script], env=env, capture_output=True, text=True, timeout=60, cwd=ROOT)
    check("the step passes and fills the summary when it succeeds", r.returncode == 0 and "report" in open(summary).read())
else:
    check("bash is available to run the workflow step", False)

print(f"\n{ok} passed, {fail} failed"); sys.exit(1 if fail else 0)
