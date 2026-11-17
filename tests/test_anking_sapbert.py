"""AIConnector > Find matching AnKing cards with SapBERT in the cloud: the real window (Anki's Qt, no screen) on a real
collection, against a SapBERT service on this computer that holds an AnKing index (stand-in model).

- With sapbert_url set, "Use SapBERT in the cloud" shows next to Find matches, ticked; Find matches then sends the
  deck to SapBERT (whole-AnKing search), shows SapBERT's matches and scores, says so, and saves them to the match
  cache, so Move to subdeck / Check with AI work on them. Ticked system hints filter SapBERT's matches.
- Unticked: matches offline, with no request to the service.
- Service down: says why and matches offline instead.
- No sapbert_url: no checkbox, offline as before.
- The collection isn't changed by finding matches.
Needs `pip install anki aqt==<Anki version> numpy` and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import hashlib, importlib, importlib.util, json, sys, tempfile, threading, time, types
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import aqt
from anki.collection import Collection
from aqt.qt import (QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QLabel, QListWidget, QMainWindow, QObject, QPushButton,
                    QTableWidget, QTimer, Qt, pyqtSignal)

app = QApplication.instance() or QApplication(["test"])
ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

def pump(until, seconds=60):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.processEvents(); time.sleep(0.02)
    return until()

# ---------------------------------------------------------------- the add-on, loaded the way Anki loads it
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
af = importlib.import_module("claude_anki_mcp.anking_finder")
cache_mod = sys.modules["claude_anki_mcp.anking_cache"]
cache_mod.PATH = os.path.join(tempfile.mkdtemp(), "anking_matches.json")
sc = importlib.import_module("claude_anki_mcp.sapbert_client")
spec = importlib.util.spec_from_file_location("sapbert_app", os.path.join(ROOT, "sapbert_server", "app.py"))
service = importlib.util.module_from_spec(spec); spec.loader.exec_module(service)

# ---------------------------------------------------------------- a collection with an AnKing deck
tmp = tempfile.mkdtemp()
col = Collection(os.path.join(tmp, "c.anki2"))
cloze = col.models.by_name("Cloze")
cards = ["{{c1::Digoxin}} inhibits the Na+/K+ ATPase, increasing intracellular {{c2::calcium}}",
         "{{c1::Lithium}} can cause nephrogenic diabetes insipidus",
         "The best way to pick a study schedule is to ask a friend"]
mine = col.decks.id("Pharm")
for t in cards:
    n = col.new_note(cloze); n["Text"] = t; col.add_note(n, mine)
short = af.load_index().match_cards([af.note_text([("Text", t)]) for t in cards], top_k=20)
dig = [m["note_id"] for m in short[0]["matches"]]
lit = [m["note_id"] for m in short[1]["matches"]]
ak = col.decks.id("AnKing Step Deck")
anking_text = {}
def as_anking_note(text, nid):
    n = col.new_note(cloze); n["Text"] = text; col.add_note(n, ak)
    col.db.execute("update notes set id=? where id=?", nid, n.id)
    col.db.execute("update cards set nid=? where nid=?", nid, n.id)
    anking_text[nid] = text
digoxin_true, lithium_true = dig[2], lit[3]
as_anking_note("{{c1::Digoxin}} inhibits the sodium potassium Na+/K+ ATPase pump so intracellular calcium increases",
               digoxin_true)
as_anking_note("{{c1::Ouabain}} is a plant toxin", dig[0])
digoxin_also = dig[4]   # a second AnKing card on the same fact: the digoxin card must keep both
as_anking_note("{{c1::Digoxin}} inhibits the cardiac Na+/K+ ATPase", digoxin_also)
as_anking_note("{{c1::Lithium}} can cause nephrogenic diabetes insipidus by ADH resistance", lithium_true)
as_anking_note("{{c1::Lithium}} is a mood stabilizer", lit[0])

def snapshot():
    h = hashlib.sha256()
    for t in ("notes", "cards", "revlog", "decks"):
        h.update(repr(col.db.all(f"select * from {t} order by 1")).encode())
    return h.hexdigest()

# ---------------------------------------------------------------- the SapBERT service, with a stored AnKing index
def embed(texts):  # stand-in for SapBERT: word overlap
    out = np.zeros((len(texts), 256), dtype=np.float32)
    for i, t in enumerate(texts):
        for w in t.lower().replace("+", " ").replace("/", " ").split():
            out[i, int(hashlib.md5(w.strip(".,").encode()).hexdigest(), 16) % 256] += 1
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)
ids = list(anking_text)
index = service.AnkingIndex(np.array(ids), embed([service.clean(anking_text[i]) for i in ids]), "test index")
requests_seen = []
Base = service.make_handler(embed, "k3y", index)
class Watching(Base):
    def do_POST(self):
        requests_seen.append(self.path); super().do_POST()
srv = ThreadingHTTPServer(("127.0.0.1", 0), Watching)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}"

# ---------------------------------------------------------------- Anki's window, stood in for
class Invoker(QObject):
    call = pyqtSignal(object)
    def __init__(self):
        super().__init__(); self.call.connect(lambda f: f())
invoker = Invoker()
config = {"sapbert_url": URL, "sapbert_key": "k3y"}
mw = QMainWindow(); mw.col = col
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f))
mw.addonManager = types.SimpleNamespace(getConfig=lambda k: dict(config), writeConfig=lambda k, c: config.update(c))
def _timer(delay, func, repeat, *args, **kwargs):
    t = QTimer(app); t.setSingleShot(not repeat); t.timeout.connect(func); t.start(delay); return t
mw.progress = types.SimpleNamespace(timer=_timer)
aqt.mw = mw
af._ask_ai = lambda text, on_done: True
af._ai_name = lambda: "ChatGPT"
aqt.dialogs = types.SimpleNamespace(open=lambda name, parent, **kw: None)

def open_window(steps):
    seen = {}
    def drive():
        d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
        try:
            parts = {"dialog": d, "table": d.findChild(QTableWidget), "hints": d.findChild(QListWidget),
                     "cloud": d.findChild(QCheckBox), "buttons": {b.text(): b for b in d.findChildren(QPushButton)},
                     "cutoff": d.findChild(QDoubleSpinBox, "sapbert_cutoff"),
                     "headline": lambda: " ".join(l.text() for l in d.findChildren(QLabel)),
                     "banner": lambda: d.findChild(QLabel, "mode_banner").text()}
            pump(lambda: parts["buttons"]["Find matches"].isEnabled())
            box = d.findChild(QComboBox)
            box.setCurrentIndex(box.findText("Pharm"))
            app.processEvents()
            steps(parts, seen)
        finally:
            d.accept()
    QTimer.singleShot(50, drive)
    af.show_window()
    return seen

def find(parts):
    b = parts["buttons"]["Find matches"]
    b.click()
    pump(lambda: b.isEnabled() and parts["table"].rowCount() == len(cards))

before = snapshot()

print("== SapBERT in the cloud (default when set up)")
def with_sapbert(p, seen):
    seen["cloud_shown"] = p["cloud"] is not None and p["cloud"].isVisible() and p["cloud"].isChecked()
    seen["cutoff_shown"] = p["cutoff"].isVisible()
    seen["cutoff_default"] = p["cutoff"].value()
    p["cutoff"].setValue(0.5)   # the stand-in model's word-overlap scores run lower than SapBERT's
    seen["banner_before"] = p["banner"]()
    p["cloud"].setChecked(False); seen["banner_unticked"] = p["banner"]()
    p["cloud"].setChecked(True); seen["banner_reticked"] = p["banner"]()
    find(p)
    seen["banner_after"] = p["banner"]()
    seen["concept_hidden"] = p["table"].isColumnHidden(af.COLUMNS.index("Concept match"))
    t = p["table"]
    seen["rows"] = [(t.item(r, 0).text(), t.item(r, 1).text(), t.item(r, 2).text()) for r in range(t.rowCount())]
    seen["headline"] = p["headline"]()
    seen["move"] = p["buttons"]["Move to subdeck"].isEnabled()
    # Raise the cutoff: matches drop out at once, with no new request to SapBERT; lower it: they come back.
    n = len(requests_seen)
    p["cutoff"].setValue(0.99); app.processEvents()
    seen["high"] = [p["table"].item(r, 1).text() for r in range(p["table"].rowCount())]
    seen["high_headline"] = p["headline"]()
    seen["high_move"] = p["buttons"]["Move to subdeck"].isEnabled()
    p["cutoff"].setValue(0.5); app.processEvents()
    seen["low"] = [p["table"].item(r, 1).text() for r in range(p["table"].rowCount())]
    seen["requests_for_cutoff"] = len(requests_seen) - n
    seen["saved"] = config.get("sapbert_min_score")
    c = cache_mod.load(col.path)
    seen["cached"] = set(cache_mod.kept_anking_ids(c)) if c else set()
    mine0 = next((x for x in (c or {}).get("cards", []) if "Digoxin" in x["your_note"]["text"]), None)
    seen["digoxin_pairs"] = {p["anking_note"]["note_id"] for p in c["pairs"] if mine0 and p["pair"] in mine0["pairs"]} if c else set()
    # Tick a system none of the matches is in: SapBERT's matches are filtered by it.
    h = p["hints"]
    for i in range(h.count()):
        h.item(i).setCheckState(Qt.CheckState.Checked if h.item(i).data(Qt.ItemDataRole.UserRole) == "Cardio"
                                else Qt.CheckState.Unchecked)
    find(p)
    seen["cardio_rows"] = [p["table"].item(r, 1).text() for r in range(p["table"].rowCount())]
seen = open_window(with_sapbert)
check("'Use SapBERT in the cloud' shows next to Find matches, ticked", seen["cloud_shown"])
check("the Cutoff box shows next to it, at 0.80 by default", seen["cutoff_shown"] and seen["cutoff_default"] == 0.80)
check("banner: Online, SapBERT in the cloud, and says card text is sent",
      seen["banner_before"].startswith("<b>Online") and "card text is sent" in seen["banner_before"])
check("banner switches to Offline as soon as the box is unticked, and back when ticked",
      seen["banner_unticked"].startswith("<b>Offline: matching on this computer")
      and seen["banner_reticked"].startswith("<b>Online"))
check("banner still says Online after a SapBERT search", seen["banner_after"].startswith("<b>Online"))
check("the offline-only Concept match column is hidden for SapBERT results", seen["concept_hidden"])
check("cutoff 0.99: the matches drop out at once and there's nothing to move",
      all(t in ("No close match", "No AnKing match for the same concept") for t in seen["high"])
      and not seen["high_move"] and "Score 0.99 and up" in seen["high_headline"])
check("cutoff back to 0.50: they come back", seen["low"][0].split("\n")[0] in ({af.plain(anking_text[digoxin_true]), af.plain(anking_text[digoxin_also])})
      and seen["low"][1].split("\n")[0] == af.plain(anking_text[lithium_true]))
check("changing the cutoff doesn't ask SapBERT again", seen["requests_for_cutoff"] == 0)
check("the cutoff is remembered in the add-on's config", seen["saved"] == 0.5)
check("image occlusion ids aren't shown as card text",
      af.plain("804ebe4b7bdc446089cd6ca5c1e1e32b-ao-1 Lymph Node - Paracortex") == "Lymph Node - Paracortex")
check("Find matches asked SapBERT (whole-AnKing search)", "/match" in requests_seen)
check("the headline says SapBERT compared each card with all of AnKing", af.SAPBERT_NOTE in seen["headline"])
rows = seen["rows"]
check("digoxin card: its AnKing card, with a SapBERT score",
      rows[0][1].split("\n")[0] in ({af.plain(anking_text[digoxin_true]), af.plain(anking_text[digoxin_also])}) and float(rows[0][2]) >= 0.5)
check("lithium card: its AnKing card", rows[1][1].split("\n")[0] == af.plain(anking_text[lithium_true]))
check("the nonsense card has no match", rows[2][1] in ("No close match", "No AnKing match for the same concept"))
check("matches saved to the match cache (for Check with AI / Move to subdeck)",
      seen["cached"] >= {digoxin_true, lithium_true})
check("one card, many AnKing cards: the digoxin card keeps both digoxin AnKing cards (both cached, so both move)",
      seen["cached"] >= {digoxin_true, digoxin_also} and seen["digoxin_pairs"] >= {digoxin_true, digoxin_also})
check("... and its row says so under the best match", "+1 more AnKing card (" in rows[0][1]
      or "+2 more AnKing cards (" in rows[0][1])
check("the '+N more' note", (af.more_matches_text([0.86, 0.82]), af.more_matches_text([0.9]), af.more_matches_text([]))
      == ("+2 more AnKing cards (0.86, 0.82)", "+1 more AnKing card (0.90)", ""))
check("Move to subdeck is ready", seen["move"])
check("a ticked system hint filters SapBERT's matches (only the Cardio card keeps its match)",
      seen["cardio_rows"][0].split("\n")[0] in ({af.plain(anking_text[digoxin_true]), af.plain(anking_text[digoxin_also])}) and seen["cardio_rows"][1] == "No close match")
check("finding matches didn't change the collection", snapshot() == before)

print("== unticked: offline")
def unticked(p, seen):
    seen["cutoff_reopened"] = p["cutoff"].value()
    p["cloud"].setChecked(False)
    seen["cutoff_hidden"] = not p["cutoff"].isVisible()
    n = len(requests_seen)
    find(p)
    seen["calls"] = len(requests_seen) - n
    seen["concept_hidden"] = p["table"].isColumnHidden(af.COLUMNS.index("Concept match"))
    seen["headline"] = p["headline"]()
    seen["banner"] = p["banner"]()
seen = open_window(unticked)
check("no request to SapBERT", seen["calls"] == 0)
check("reopening the window keeps the saved cutoff", seen["cutoff_reopened"] == 0.5)
check("the Cutoff box hides when SapBERT is unticked", seen["cutoff_hidden"])
check("offline results show the Concept match column again", not seen["concept_hidden"])
check("banner: Offline, nothing leaves the computer", seen["banner"].startswith("<b>Offline: matching on this computer")
      and "nothing leaves" in seen["banner"])
check("offline results, without the SapBERT note", af.SAPBERT_NOTE not in seen["headline"]
      and "matched" in seen["headline"])

print("== service down: offline, and says why")
srv.shutdown(); srv.server_close()
def down(p, seen):
    find(p)
    seen["headline"] = p["headline"]()
    seen["rows"] = p["table"].rowCount()
    seen["banner"] = p["banner"]()
seen = open_window(down)
check("says SapBERT wasn't available and matched offline", "wasn't available" in seen["headline"]
      and "Matched offline instead" in seen["headline"])
check("still shows results", seen["rows"] == len(cards))
check("banner: Offline because SapBERT couldn't be reached, with the reason",
      seen["banner"].startswith("<b>Offline: SapBERT couldn't be reached (") and "internet" in seen["banner"])

print("== never through chat (ChatGPT / Claude)")
tools = importlib.import_module("claude_anki_mcp.tools"); server = importlib.import_module("claude_anki_mcp.server")
config.update(sapbert_url=URL, sapbert_key="k3y")
listed = {t["name"] for t in server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]}
check("with SapBERT set up, no SapBERT tool is offered to ChatGPT/Claude",
      not any("sapbert" in n for n in listed) and not any("sapbert" in t["name"] for t in tools.all_specs()))
r = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": "anking_sapbert_match", "arguments": {"deck": "Pharm"}}})
check("calling it by name anyway is refused", r["result"]["isError"])
check("tools.py has no way to reach SapBERT", "sapbert" not in open(os.path.join(ROOT, "tools.py")).read().lower())

print("== relay settings (the default: sapbert_url = relay)")
remote = importlib.import_module("claude_anki_mcp.remote")
real_load = remote.load_state
config.clear(); config.update(sapbert_url="relay", relay_url="https://relay.example/")
remote.load_state = lambda: {"relay": "https://relay.example", "id": "abc123", "secret": "my-relay-secret"}
check("uses this install's relay address and relay secret (the service's own key is never in the add-on)",
      af._sapbert_service()() == ("https://relay.example/u/abc123/agent/sapbert", "my-relay-secret"))
config.update(relay_url="")
check("relay mode without a relay_url: not set up (offline)", af._sapbert_service() is None)
remote.load_state = real_load

print("== not set up: no checkbox, offline as before")
config.clear()
def not_set_up(p, seen):
    seen["cloud_shown"] = p["cloud"] is not None and p["cloud"].isVisible()
    seen["banner"] = p["banner"]()
    find(p)
    seen["headline"] = p["headline"]()
seen = open_window(not_set_up)
check("no SapBERT checkbox", not seen["cloud_shown"])
check("the window's default cutoff is SapBERT's", af.DEFAULT_CUTOFF == sc.MIN_SCORE)
check("saved cutoffs are kept in range", (af.clamp_cutoff("abc"), af.clamp_cutoff(2), af.clamp_cutoff(0.1),
      af.clamp_cutoff(float("nan")), af.clamp_cutoff(0.856)) == (0.8, 0.99, 0.5, 0.8, 0.86))
check("banner: Offline", seen["banner"].startswith("<b>Offline: matching on this computer"))
check("offline results", af.SAPBERT_NOTE not in seen["headline"] and "wasn't available" not in seen["headline"])
check("the collection is still unchanged", snapshot() == before)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
