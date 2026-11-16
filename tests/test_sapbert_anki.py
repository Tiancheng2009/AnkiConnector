"""SapBERT matching through the add-on's MCP tools (anking_sapbert_match / anking_sapbert_status), in real Anki (Qt, no
screen) on a real collection, against a SapBERT service on this computer:

- the tools are hidden until the add-on's config names a service (sapbert_url)
- the job runs off Anki's main thread (Anki stays responsive) and the AI polls for the result
- each card's shortlist is re-ranked by the service; a reworded AnKing card beats look-alikes the keyword finder
  ranked higher; the results go to the AnKing match cache (so the Find matching window and Move to subdeck work)
- the collection is not changed; a service that's down or refuses the key gives a readable error

The service uses a stand-in embedder (word overlap) unless SAPBERT_MODEL_DIR points at an exported SapBERT
(sapbert_server/export_onnx.py), or SAPBERT_URL (+ SAPBERT_KEY) at a running one, e.g. the Docker image.
Needs `pip install anki aqt==<Anki version> numpy` and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import hashlib, importlib, importlib.util, json, sys, tempfile, threading, time, types
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from anki.collection import Collection
from aqt.qt import QApplication, QObject, QTimer, pyqtSignal

app = QApplication.instance() or QApplication(["test"])
ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

def pump(until, seconds=30):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.processEvents(); time.sleep(0.02)
    return until()


# ---------------------------------------------------------------- the SapBERT service
spec = importlib.util.spec_from_file_location("sapbert_app", os.path.join(ROOT, "sapbert_server", "app.py"))
service = importlib.util.module_from_spec(spec); spec.loader.exec_module(service)
import numpy as np

def word_overlap(texts):
    out = np.zeros((len(texts), 256), dtype=np.float32)
    for i, t in enumerate(texts):
        for w in t.lower().replace("+", " ").replace("/", " ").split():
            out[i, int(hashlib.md5(w.strip(".,").encode()).hexdigest(), 16) % 256] += 1
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)

KEY = os.environ.get("SAPBERT_KEY", "k3y")
if os.environ.get("SAPBERT_URL"):
    URL, real = os.environ["SAPBERT_URL"], True
else:
    real = bool(os.environ.get("SAPBERT_MODEL_DIR"))
    embed = service.Embedder(os.environ["SAPBERT_MODEL_DIR"]) if real else word_overlap
    srv = ThreadingHTTPServer(("127.0.0.1", 0), service.make_handler(embed, KEY))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    URL = f"http://127.0.0.1:{srv.server_address[1]}"
import urllib.request
with urllib.request.urlopen(URL + "/health") as _r:
    has_index = json.loads(_r.read()).get("anking_notes", 0) > 0
print(f"(service: {URL}, {'real SapBERT' if real else 'stand-in embedder'}, "
      f"{'compares with all of AnKing (stored index)' if has_index else 'no AnKing index: re-ranks shortlists'})")


# ---------------------------------------------------------------- a collection with an AnKing deck
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
def load(name):
    s = importlib.util.spec_from_file_location(f"claude_anki_mcp.{name}", os.path.join(ROOT, f"{name}.py"))
    m = importlib.util.module_from_spec(s); sys.modules[s.name] = m; s.loader.exec_module(m); return m
af = load("anking_finder")
cache_mod = sys.modules["claude_anki_mcp.anking_cache"]
cache_mod.PATH = os.path.join(tempfile.mkdtemp(), "anking_matches.json")

tmp = tempfile.mkdtemp()
col = Collection(os.path.join(tmp, "c.anki2"))
cloze, basic = col.models.by_name("Cloze"), col.models.by_name("Basic")
cards = ["{{c1::Digoxin}} inhibits the Na+/K+ ATPase, increasing intracellular {{c2::calcium}}",
         "{{c1::Lithium}} can cause nephrogenic diabetes insipidus",
         "The best way to pick a study schedule is to ask a friend"]
mine = col.decks.id("Pharm")
for t in cards:
    n = col.new_note(cloze); n["Text"] = t; col.add_note(n, mine)
ak = col.decks.id("AnKing Step Deck")
def as_anking_note(text, nid):
    n = col.new_note(cloze); n["Text"] = text; col.add_note(n, ak)
    col.db.execute("update notes set id=? where id=?", nid, n.id)
    col.db.execute("update cards set nid=? where nid=?", nid, n.id)

# The keyword finder's own shortlists; put AnKing text behind them, with the true match NOT first by keyword score.
shortlists = af.load_index().match_cards([af.note_text([("Text", t)]) for t in cards], top_k=20)
dig = [m["note_id"] for m in shortlists[0]["matches"]]
lit = [m["note_id"] for m in shortlists[1]["matches"]]
check("the keyword finder shortlists the first two cards", len(dig) >= 4 and len(lit) >= 4)
digoxin_true, lithium_true = dig[2], lit[3]
as_anking_note("{{c1::Digoxin}} blocks the sodium-potassium pump (Na+/K+ ATPase), so intracellular calcium rises "
               "and contractility increases", digoxin_true)
as_anking_note("{{c1::Digoxin}} toxicity: blurry yellow vision, hyperkalemia, arrhythmias", dig[0])
as_anking_note("{{c1::Ouabain}} is a plant toxin", dig[1])
as_anking_note("{{c1::Lithium}} use can lead to nephrogenic diabetes insipidus (ADH resistance in the collecting duct)",
               lithium_true)
as_anking_note("{{c1::Lithium}} is a mood stabilizer for bipolar disorder", lit[0])
as_anking_note("Central {{c1::diabetes insipidus}} is treated with desmopressin", lit[1])
as_anking_note("{{c1::Demeclocycline}} causes nephrogenic DI", lit[2])
as_anking_note("Not in the AnKing deck", dig[3])
col.db.execute("update cards set did=? where nid=?", col.decks.id("Elsewhere"), dig[3])


# ---------------------------------------------------------------- the add-on's MCP server, as Anki loads it
class Invoker(QObject):
    call = pyqtSignal(object)
    def __init__(self):
        super().__init__(); self.call.connect(lambda f: f())
invoker = Invoker()
config = {"sapbert_url": "", "sapbert_key": ""}
mw = types.SimpleNamespace(addonManager=types.SimpleNamespace(getConfig=lambda k: dict(config)),
                           taskman=types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f)),
                           col=col, isVisible=lambda: True)
aqt.mw = mw
tools = load("tools"); server = load("server")
sc = importlib.import_module("claude_anki_mcp.sapbert_client")
if not real:
    sc.MIN_SCORE = 0.3   # the stand-in's word-overlap scores run lower than SapBERT's
post_threads = []
_real_post = sc.post
sc.post = lambda *a, **k: (post_threads.append(threading.current_thread() is threading.main_thread()), time.sleep(1),
                           _real_post(*a, **k))[2]
server.user_files = lambda: tmp

def mcp(method, params=None):
    return server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})

def call_tool(name, args):
    box = {}
    t = threading.Thread(target=lambda: box.update(r=mcp("tools/call", {"name": name, "arguments": args})))
    t.start(); pump(lambda: not t.is_alive(), 60)
    r = box["r"]["result"]
    return r, (json.loads(r["content"][0]["text"]) if not r["isError"] else r["content"][0]["text"])

def listed():
    return {t["name"] for t in mcp("tools/list")["result"]["tools"]}

def snapshot():
    h = hashlib.sha256()
    for t in ("notes", "cards", "revlog", "decks", "col"):
        h.update(repr(col.db.all(f"select * from {t} order by 1")).encode())
    return h.hexdigest()

def wait_done(seconds=300):
    end = time.time() + seconds
    while time.time() < end:
        r, s = call_tool("anking_sapbert_status", {})
        if r["isError"] or s["status"] != "running":
            return r, s
        pump(lambda: False, 0.3)
    return r, s


print("== off until set up")
check("no sapbert_url: the SapBERT tools aren't offered", not listed() & tools.SAPBERT_TOOLS)
r, msg = call_tool("anking_sapbert_match", {"deck": "Pharm"})
check("and calling one anyway says it isn't set up", r["isError"] and "isn't set up" in msg)
config.update(sapbert_url=URL, sapbert_key=KEY)
check("with sapbert_url: both are offered, marked read-only", tools.SAPBERT_TOOLS <= listed() and all(
      t["annotations"]["readOnlyHint"] for t in mcp("tools/list")["result"]["tools"] if t["name"] in tools.SAPBERT_TOOLS))

print("== through the relay (sapbert_url: relay)")
remote = load("remote")
real_load = remote.load_state
saved = dict(config)
config.update(sapbert_url="relay", relay_url="https://relay.example/")
remote.load_state = lambda: {"relay": "https://relay.example", "id": "abc123", "secret": "my-relay-secret"}
check("uses this install's relay address and relay secret (the service's own key is never in the add-on)",
      tools._sapbert_service()() == ("https://relay.example/u/abc123/agent/sapbert", "my-relay-secret"))
config.update(relay_url="")
try:
    tools._sapbert_service()
    check("relay mode without a relay_url is refused", False)
except tools.ToolError:
    check("relay mode without a relay_url is refused", True)
remote.load_state = real_load
config.clear(); config.update(saved)

print("== bad requests")
for args, want in [({"deck": "Nope"}, "No deck named"), ({"deck": "AnKing Step Deck"}, "AnKing deck itself"),
                   ({"deck": "Pharm", "systems": ["Astrology"]}, "unknown systems")]:
    r, msg = call_tool("anking_sapbert_match", args)
    check(f"refused: {args}", r["isError"] and want in msg)

print("== a match job")
before = snapshot()
main_busy = []
r, started = call_tool("anking_sapbert_match", {"deck": "Pharm"})
check("starts and returns at once, running", not r["isError"] and started["status"] == "running"
      and started["cards"] == 3)
r, again = call_tool("anking_sapbert_match", {"deck": "Pharm"})
check("a second start while running doesn't start another", again["status"] in ("running", "done") or r["isError"])
ticks = []
timer = QTimer(); timer.timeout.connect(lambda: ticks.append(1)); timer.start(20)
r, done = wait_done()
timer.stop()
check("finishes (status done)", not r["isError"] and done["status"] == "done")
check("the service is called off Anki's main thread, which keeps running meanwhile",
      post_threads and not any(post_threads) and len(ticks) > 10)
items = done.get("items", [])
best = [it["best_anking"][0]["note_id"] if it["best_anking"] else None for it in items]
print("    best:", best, "scores:", [it["best_anking"][0]["score"] if it["best_anking"] else None for it in items])
in_deck = {digoxin_true, lithium_true, dig[0], dig[1], lit[0], lit[1], lit[2]}
check("says what it compared with", done["compared_with"] == ("all of AnKing" if has_index else "a keyword shortlist"))
if has_index:
    # The index holds the REAL AnKing text of these note ids, not this test's stand-in text, so only check the rules.
    check("whole-AnKing: every match is an AnKing note that's in the user's AnKing deck",
          all(m["note_id"] in in_deck for it in items for m in it["best_anking"]) and best[0] and best[1])
else:
    check("digoxin card: the reworded AnKing card wins over keyword look-alikes ranked above it", best[0] == digoxin_true)
    check("lithium card: same", best[1] == lithium_true)
check("the nonsense card has nothing to compare (or nothing picked)",
      not items[2]["best_anking"] or not any(m["picked"] for m in items[2]["best_anking"]))
check("notes outside the AnKing deck are never offered",
      all(m["note_id"] != dig[3] for it in items for m in it["best_anking"]))
cache = cache_mod.load(col.path)
check("the matches went to the AnKing match cache for the finder window / Move to subdeck",
      cache and cache["your_deck"] == "Pharm"
      and (has_index and real or digoxin_true in cache_mod.kept_anking_ids(cache)))
r, view = call_tool("anking_matches", {})
check("and the AI can check them with anking_matches", not r["isError"] and view["pairs_left"] >= 2)
check("the collection is unchanged", snapshot() == before)

print("== when the service can't help")
config.update(sapbert_key="wrong")
call_tool("anking_sapbert_match", {"deck": "Pharm"})
r, s = wait_done(60)
check("wrong key: a readable error", s["status"] == "error" and "refused" in s["error"])
config.update(sapbert_url="http://127.0.0.1:9", sapbert_key=KEY)
call_tool("anking_sapbert_match", {"deck": "Pharm"})
r, s = wait_done(60)
check("service down: says it needs the internet", s["status"] == "error" and "internet" in s["error"])
check("the collection is still unchanged", snapshot() == before)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
