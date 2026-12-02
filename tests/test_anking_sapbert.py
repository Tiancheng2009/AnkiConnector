"""AIConnector > Find matching AnKing cards with SapBERT in the cloud: the real window (Anki's Qt, no screen) on a real
collection, against a SapBERT service on this computer that holds an AnKing index (stand-in model).

- With sapbert_url set, SapBERT is always used (there is no switch): Find matches sends the deck to SapBERT
  (whole-AnKing search) and shows its matches and scores, so Move to subdeck works on them.
- The service's MedCPT cross-encoder reads each card with its top matches; the window keeps matches by match chance.
- Two cutoffs, in the folded-away Advanced section: matches are kept from a match chance of 0.15; matches already in
  another subdeck are shown too, and start ticked to move from 0.50. Changing them updates the results without asking SapBERT again, and each
  window opening starts at the defaults again.
- The tag search: an AnKing note the service's index doesn't hold is still found under its matches' AnKing tag.
- Service down: says so and matches offline instead.
- No sapbert_url: offline as before.
- Through the relay: requests go to <relay>/u/<id>/agent/sapbert/a/<hash of the AnkiWeb account> (never the name);
  not signed in to AnkiWeb asks to sign in; feedback goes to the relay without the account. The daily notes limit:
  the "uses" line shows today's notes left, and a deck with more new notes than are left is refused up front and
  matched offline, saying why. quota_text / too_many / local_time / note_hash on their own.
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
                    QTableWidget, QTimer, QToolButton, QWidget, Qt, pyqtSignal)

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
def cross(pairs):  # stand-in for the MedCPT cross-encoder: shared words, on MedCPT's scale
    words = lambda t: {w.strip(".,") for w in t.lower().replace("+", " ").replace("/", " ").split()}
    return np.array([len(words(a) & words(b)) * 2.0 - 6 for a, b in pairs], dtype=np.float32)
ids = list(anking_text)
index = service.AnkingIndex(np.array(ids), embed([service.clean(anking_text[i]) for i in ids]), "test index")
requests_seen = []
Base = service.make_handler(embed, "k3y", index, cross)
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
aqt.dialogs = types.SimpleNamespace(open=lambda name, parent, **kw: None)
to_move = []   # what Move to subdeck is handed; its question is answered No, so nothing moves
_plan_move = af.plan_move
af.plan_move = lambda col_, src, anking, note_ids: (to_move.append(list(note_ids)), _plan_move(col_, src, anking, note_ids))[1]
af.ask_move = lambda text: False
ticked_moves = []   # the ticked "Move to subdeck" boxes that Move to subdeck is handed
plans_seen = []   # the plan Move to subdeck asks about (after ticked boxes were added and unticked ones dropped)
_move_text = af.move_text
af.move_text = lambda plan: (plans_seen.append(plan), _move_text(plan))[1]
_add_ticked = af.add_ticked
af.add_ticked = lambda col_, plan, entries: (ticked_moves.append(entries), _add_ticked(col_, plan, entries))[1]

def open_window(steps):
    seen = {}
    def drive():
        d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
        try:
            parts = {"dialog": d, "table": d.findChild(QTableWidget), 
                     "checkboxes": [c.text() for c in d.findChildren(QCheckBox)],
                     "buttons": {b.text(): b for b in d.findChildren(QPushButton)},
                     "cutoff": d.findChild(QDoubleSpinBox, "new_cutoff"), "sub": d.findChild(QDoubleSpinBox, "subdeck_cutoff"),
                     "advanced": d.findChild(QToolButton, "advanced"), "panel": d.findChild(QWidget, "advanced_panel"),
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
    pump(lambda: b.isEnabled() and parts["table"].rowCount() >= len(cards))

before = snapshot()

print("== SapBERT in the cloud (always, when set up)")
def with_sapbert(p, seen):
    seen["no_switch"] = not any("SapBERT" in t or "cloud" in t.lower() for t in p["checkboxes"])
    seen["cutoff_folded"] = p["panel"].isHidden() and not p["cutoff"].isVisible()
    seen["cutoff_default"] = (p["cutoff"].value(), p["sub"].value())
    p["advanced"].click(); app.processEvents()
    seen["cutoff_shown"] = p["cutoff"].isVisible() and p["sub"].isVisible()
    seen["banner_before"] = p["banner"]()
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
    p["cutoff"].setValue(0.15); app.processEvents()
    seen["low"] = [p["table"].item(r, 1).text() for r in range(p["table"].rowCount())]
    seen["requests_for_cutoff"] = len(requests_seen) - n
    seen["saved"] = "sapbert_min_score" in config
    # What Move to subdeck would move (answering No to its question, so nothing moves).
    to_move.clear()
    p["buttons"]["Move to subdeck"].click(); app.processEvents()
    seen["to_move"] = set(to_move[-1]) if to_move else set()
seen = open_window(with_sapbert)
check("no switch for SapBERT: it is simply used", seen["no_switch"])
check("the cutoffs are folded away under Advanced", seen["cutoff_folded"])
check("default cutoffs: match chance 0.15 to keep a match, 0.50 to tick one already in a subdeck",
      seen["cutoff_default"] == (0.15, 0.50))
check("Advanced unfolds to show both cutoffs", seen["cutoff_shown"])
check("banner: Online, and says card text is sent",
      seen["banner_before"].startswith("<b>Online") and "Card text is sent" in seen["banner_before"])
check("banner still says Online after a SapBERT search", seen["banner_after"].startswith("<b>Online"))
check("the offline-only Concept match column is hidden for SapBERT results", seen["concept_hidden"])
check("cutoff 0.99: the matches drop out at once; Move to subdeck stays on only to unsuspend your unmatched cards",
      all(t in ("No close match", "No AnKing match for the same concept") for t in seen["high"])
      and seen["high_move"] and "Match chance 0.99+" in seen["high_headline"]
      and "unsuspends your unmatched cards" in seen["high_headline"])
check("cutoff back to 0.15: they come back, each AnKing note on its own row",
      {t.split("\n")[0] for t in seen["low"][:2]} == {af.plain(anking_text[digoxin_true]), af.plain(anking_text[digoxin_also])}
      and seen["low"][2].split("\n")[0] == af.plain(anking_text[lithium_true]))
check("changing the cutoff doesn't ask SapBERT again", seen["requests_for_cutoff"] == 0)
check("the cutoffs aren't written to the add-on's config (each window starts at the defaults)", not seen["saved"])
check("image occlusion ids aren't shown as card text",
      af.plain("804ebe4b7bdc446089cd6ca5c1e1e32b-ao-1 Lymph Node - Paracortex") == "Lymph Node - Paracortex")
check("Find matches asked SapBERT (whole-AnKing search)", "/match" in requests_seen)
check("the headline says which cutoffs are in use, and the matches were checked with MedCPT",
      "Match chance 0.15+ (0.50+ if already in another subdeck)." in seen["headline"]
      and "Not checked with MedCPT" not in seen["headline"])
check("Find matches asked the reranker too", requests_seen.count("/match") >= 2)
rows = seen["rows"]
check("digoxin card: its two AnKing cards, one per row, each with a match chance",
      {r[1] for r in rows[:2]} == {af.plain(anking_text[digoxin_true]), af.plain(anking_text[digoxin_also])} and all(float(r[2]) >= 0.15 for r in rows[:2]))
check("same-topic AnKing cards testing something else (ouabain, lithium as a mood stabilizer) aren't shown",
      not {af.plain(anking_text[dig[0]]), af.plain(anking_text[lit[0]])} & {r[1] for r in rows})
check("... the card's text is on the first row only; the second is blank filler",
      rows[0][0] != "" and rows[1][0] == "" and rows[2][0] != "")
check("lithium card: its AnKing card", rows[2][1] == af.plain(anking_text[lithium_true]))
check("the nonsense card has no match", rows[3][1] in ("No close match", "No AnKing match for the same concept"))
check("one card, many AnKing cards: Move to subdeck would move both digoxin AnKing cards (and the lithium one)",
      seen["to_move"] >= {digoxin_true, digoxin_also, lithium_true})
check("Move to subdeck is ready", seen["move"])
check("finding matches didn't change the collection", snapshot() == before)

print("== matches already in another subdeck: always shown, ticked to move from the subdeck cutoff")
renal = col.decks.id("AnKing Step Deck::Renal")
lithium_cards = list(col.get_note(lithium_true).card_ids())
col.set_deck(lithium_cards, renal)    # moved there earlier, for another deck of yours
def in_subdeck(p, seen):
    seen["reopened"] = (p["cutoff"].value(), p["sub"].value())
    p["advanced"].click(); app.processEvents()
    p["sub"].setValue(0.99)
    find(p)
    t = p["table"]
    texts = lambda: [t.item(r, 1).text() for r in range(t.rowCount())]
    def lithium_box():
        row = next((r for r in range(t.rowCount()) if t.item(r, 1).text() == af.plain(anking_text[lithium_true])), None)
        return row, (t.item(row, len(af.COLUMNS)) if row is not None else None)
    def moved_now():
        ticked_moves.clear(); to_move.clear()
        p["buttons"]["Move to subdeck"].click(); app.processEvents()
        return ({c for e in (ticked_moves[-1] if ticked_moves else []) for c in e["cards"]},
                set(to_move[-1]) if to_move else set())
    seen["strict"] = texts()
    row, box = lithium_box()
    seen["strict_box"] = box is not None and bool(box.flags() & Qt.ItemFlag.ItemIsUserCheckable) \
        and box.checkState() == Qt.CheckState.Unchecked
    seen["strict_moved"] = moved_now()
    n = len(requests_seen)
    p["sub"].setValue(0.5); app.processEvents()
    seen["requests"] = len(requests_seen) - n
    row, box = lithium_box()
    seen["ticked"] = box is not None and box.checkState() == Qt.CheckState.Checked
    in_deck = {af.plain(tx) for tx in anking_text.values()}
    others = [t.item(r, len(af.COLUMNS)) for r in range(t.rowCount()) if r != row and t.item(r, 1).text() in in_deck]
    seen["others_box"] = bool(others) and all(b.flags() & Qt.ItemFlag.ItemIsUserCheckable
                                              and b.checkState() == Qt.CheckState.Checked for b in others)
    # The counts at the top follow the boxes: untick the lithium match, then tick it again.
    import re as _re
    counts = lambda: tuple(map(int, _re.search(r"(\d+)/(\d+) notes matched (\d+) AnKing", p["headline"]()).groups()))
    seen["counts_ticked"] = counts()
    box.setCheckState(Qt.CheckState.Unchecked); app.processEvents()
    seen["counts_unticked"] = counts()
    box.setCheckState(Qt.CheckState.Checked); app.processEvents()
    seen["counts_reticked"] = counts()
    seen["ticked_moved"], seen["master_moved"] = moved_now()
    # Untick a master-deck match: its cards stay out of the move.
    other_rows = [r for r in range(t.rowCount()) if r != row and t.item(r, len(af.COLUMNS)).flags() & Qt.ItemFlag.ItemIsUserCheckable]
    seen["unticked_text"] = t.item(other_rows[0], 1).text()
    t.item(other_rows[0], len(af.COLUMNS)).setCheckState(Qt.CheckState.Unchecked); app.processEvents()
    plans_seen.clear()
    p["buttons"]["Move to subdeck"].click(); app.processEvents()
    seen["after_untick"] = {c for cs in plans_seen[-1]["move"].values() for c in cs} if plans_seen else None
    seen["unticked_cards"] = set(col.get_note(next(n for n, tx in anking_text.items()
                                                    if af.plain(tx) == seen["unticked_text"])).card_ids())
    plans_seen.clear()
    t.item(other_rows[0], len(af.COLUMNS)).setCheckState(Qt.CheckState.Checked); app.processEvents()
    p["buttons"]["Move to subdeck"].click(); app.processEvents()
    seen["after_retick"] = {c for cs in plans_seen[-1]["move"].values() for c in cs} if plans_seen else None
seen = open_window(in_subdeck)
check("unticking a match's box updates the counts at the top at once (one AnKing note and its only card of yours fewer)",
      seen["counts_unticked"][0] == seen["counts_ticked"][0] - 1 and seen["counts_unticked"][2] == seen["counts_ticked"][2] - 1
      and seen["counts_unticked"][1] == seen["counts_ticked"][1])
check("... and ticking it again puts them back", seen["counts_reticked"] == seen["counts_ticked"])
check("reopening the window starts at the default cutoffs again", seen["reopened"] == (0.15, 0.50))
check("below the subdeck cutoff, a match already in another subdeck is still shown, with its box unticked",
      af.plain(anking_text[lithium_true]) in seen["strict"] and seen["strict_box"])
check("... and Move to subdeck leaves it where it is", seen["strict_moved"][0] == set()
      and not set(lithium_cards) & seen["strict_moved"][1])
check("at or above the subdeck cutoff it starts ticked (no new request to SapBERT); master-deck matches have a ticked box too",
      seen["ticked"] and seen["others_box"] and seen["requests"] == 0)
check("unticking a master-deck match keeps its cards out of Move to subdeck",
      seen["after_untick"] is not None and seen["unticked_cards"]
      and not seen["unticked_cards"] & seen["after_untick"] and seen["unticked_cards"] <= seen["after_retick"])
check("Move to subdeck takes the ticked match along with the master-deck ones",
      seen["ticked_moved"] == set(lithium_cards) and {digoxin_true, digoxin_also} <= seen["master_moved"])
col.set_deck(lithium_cards, ak)
before = snapshot()

print("== a service deployed before the reranker: SapBERT-only match chance, and says so")
old_srv = ThreadingHTTPServer(("127.0.0.1", 0), service.make_handler(embed, "k3y", index))
threading.Thread(target=old_srv.serve_forever, daemon=True).start()
config["sapbert_url"] = f"http://127.0.0.1:{old_srv.server_address[1]}"
def no_reranker(p, seen):
    find(p)
    seen["headline"] = p["headline"]()
    t = p["table"]
    seen["texts"] = [t.item(r, 1).text() for r in range(t.rowCount())]
seen = open_window(no_reranker)
check("the headline says matches weren't checked with MedCPT", "Not checked with MedCPT" in seen["headline"]
      and "Match chance 0.15+" in seen["headline"])
check("... and the matches still come (from SapBERT alone)", af.plain(anking_text[lithium_true]) in seen["texts"])
old_srv.shutdown(); old_srv.server_close()
config["sapbert_url"] = URL

print("== tag search: an AnKing note the whole-AnKing search can't find, found under its matches' AnKing tag")
# The digoxin card's two matches share a tag; a third note under it isn't in the service's index (as if the service
# held another AnKing version), so only the tag search can find it.
DIG_TAG = "#AK_Step1_v12::Topic::Subtopic"
for nid in (digoxin_true, digoxin_also):
    n = col.get_note(nid); n.tags = [DIG_TAG]; col.update_note(n)
missed = col.new_note(cloze)
missed["Text"] = "{{c1::Digoxin}} inhibits the Na+/K+ ATPase in cardiac myocytes, increasing intracellular calcium"
missed.tags = [DIG_TAG]
col.add_note(missed, ak)
def with_tags(p, seen):
    find(p)
    seen["headline"] = p["headline"]()
    t = p["table"]
    seen["texts"] = [t.item(r, 1).text() for r in range(t.rowCount())]
seen = open_window(with_tags)
check("the tagged note is shown as a match for the digoxin card", af.plain(missed["Text"]) in seen["texts"])
check("the headline says how many matches only the tag search found", "found through AnKing tags." in seen["headline"])
col.remove_notes([missed.id])
for nid in (digoxin_true, digoxin_also):
    n = col.get_note(nid); n.tags = []; col.update_note(n)
before = snapshot()

print("== service down: offline, and says why")
srv.shutdown(); srv.server_close()
def down(p, seen):
    find(p)
    seen["headline"] = p["headline"]()
    seen["rows"] = p["table"].rowCount()
    seen["banner"] = p["banner"]()
seen = open_window(down)
check("says the matching service was unavailable and these are offline matches",
      "Matching service unavailable: offline matches." in seen["headline"])
check("still shows results", seen["rows"] >= len(cards))
check("banner: couldn't reach the service, with the reason, showing offline matches",
      seen["banner"].startswith("<b>Couldn't reach the matching service (") and "internet" in seen["banner"]
      and "Offline matches" in seen["banner"])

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
EMAIL = "Student@Example.com"
ACCOUNT = sc.account_id(EMAIL)
mw.pm = types.SimpleNamespace(profile={"syncUser": EMAIL, "syncKey": "k"})
config.clear(); config.update(sapbert_url="relay", relay_url="https://relay.example/")
remote.load_state = lambda: {"relay": "https://relay.example", "id": "abc123", "secret": "my-relay-secret"}
check("signed in to AnkiWeb: the profile's sync user is the account", af.anki_account() == EMAIL)
got = af._sapbert_service()()
check("uses this install's relay address, this AnkiWeb account and the relay secret (the service's own key is never "
      "in the add-on)", got == (f"https://relay.example/u/abc123/agent/sapbert/a/{ACCOUNT}", "my-relay-secret"))
check("the account in the URL is a 64-hex hash, never the AnkiWeb name",
      len(ACCOUNT) == 64 and all(c in "0123456789abcdef" for c in ACCOUNT)
      and got[0].rsplit("/a/", 1)[1] == ACCOUNT and "student" not in got[0].lower() and "@" not in got[0])
check("the same account however its name is typed", sc.account_id(" student@example.com ") == ACCOUNT)
check(".api is the relay address without the account (used for feedback)",
      af._sapbert_service().api() == ("https://relay.example/u/abc123/agent/sapbert", "my-relay-secret"))
mw.pm.profile = {"syncUser": EMAIL}   # a remembered name but no sync key: signed out
check("a sync user without a sync key is not signed in", af.anki_account() == "")
for prof in ({"syncUser": EMAIL}, {}, None):
    mw.pm.profile = prof
    try:
        af._sapbert_service()(); raised = ""
    except sc.SapbertError as e:
        raised = str(e)
    check(f"not signed in to AnkiWeb ({prof!r}): asks to sign in, nothing is sent",
          raised == str(sc.no_account_error()) and raised.startswith("Sign in to AnkiWeb"))
mw.pm = None
check("no profile manager at all: not signed in (never crashes)", af.anki_account() == "")
mw.pm = types.SimpleNamespace(profile={"syncUser": EMAIL, "syncKey": "k"})
config.update(relay_url="")
check("relay mode without a relay_url: not set up (offline)", af._sapbert_service() is None)

# Feedback goes to the relay address without /a/<account>: it isn't matching, so it isn't counted.
posted = []
import requests as _requests
_real_post = _requests.post
_requests.post = lambda url, **kw: (posted.append((url, kw["headers"]["authorization"])),
                                    types.SimpleNamespace(raise_for_status=lambda: None))[1]
config.update(relay_url="https://relay.example/")
try:
    af._feedback_poster()('{"x": 1}\n')
finally:
    _requests.post = _real_post
check("feedback is posted to <relay>/u/<id>/agent/anking-feedback (no /a/<account>)",
      posted == [("https://relay.example/u/abc123/agent/anking-feedback", "Bearer my-relay-secret")])
mw.pm.profile = {}
posted.clear(); _requests.post = lambda url, **kw: (posted.append(url), types.SimpleNamespace(raise_for_status=lambda: None))[1]
try:
    af._feedback_poster()("{}\n")
finally:
    _requests.post = _real_post
check("feedback still goes when not signed in to AnkiWeb (it needs no account)",
      posted == ["https://relay.example/u/abc123/agent/anking-feedback"])
mw.pm.profile = {"syncUser": EMAIL, "syncKey": "k"}

print("== the daily notes limit, pure functions")
check("note_hash is the first 16 hex of the text's UTF-8 SHA-256 (as the relay computes it)",
      sc.note_hash("Digoxin → Na+/K+ ATPase") == hashlib.sha256("Digoxin → Na+/K+ ATPase".encode("utf-8")).hexdigest()[:16]
      and len(sc.note_hash("")) == 16)
from datetime import datetime, timezone
reset_iso = "2026-12-03T00:00:00.000Z"
want = datetime(2026, 12, 3, tzinfo=timezone.utc).astimezone().strftime("%I:%M %p").lstrip("0")
check("local_time: UTC midnight in this computer's time zone", sc.local_time(reset_iso) == want and want)
_tz = os.environ.get("TZ")
os.environ["TZ"] = "America/Chicago"; time.tzset()
check("local_time: UTC midnight is 6:00 PM in Central time", sc.local_time(reset_iso) == "6:00 PM")
if _tz is None: os.environ.pop("TZ")
else: os.environ["TZ"] = _tz
time.tzset()
check("local_time: unreadable times give \"\"", sc.local_time("") == "" and sc.local_time("soon") == ""
      and sc.local_time(None) == "")
info = {"used": 80, "limit": 400, "left": 320, "resets": reset_iso, "new": 0}
qt = sc.quota_text(info)
check("quota_text: left of limit, for the AnkiWeb account, when it comes back",
      qt.startswith("Cloud matching: 320 of 400 notes left today for your AnkiWeb account (back at ")
      and f"(back at {sc.local_time(reset_iso)})" in qt and "counts once a day" in qt and "Shared" not in qt)
check("quota_text: thousands separators", "1,200 of 2,000" in sc.quota_text({"left": 1200, "limit": 2000}))
check("quota_text: no reset time, no (back at ...)", "back at" not in sc.quota_text({"left": 1, "limit": 400}))
check("quota_text: the shared daily pool when the relay has one",
      "Shared by everyone today: 9,000 of 10,000 left." in sc.quota_text(dict(info, pool={"used": 1000, "limit": 10000,
                                                                                          "left": 9000})))
check("quota_text: a pool without a limit isn't mentioned", "Shared" not in sc.quota_text(dict(info, pool={"limit": 0})))
check("quota_text: nothing known, nothing shown", sc.quota_text(None) == "" and sc.quota_text({}) == ""
      and sc.quota_text({"left": 3}) == "")
check("too_many: fits (new <= left) -> \"\"", sc.too_many(dict(info, new=320), 500) == ""
      and sc.too_many(dict(info, new=0), 3) == "")
tm = sc.too_many(dict(info, new=321), 400)
check("too_many: more new notes than are left -> why, with the numbers and when it comes back",
      "321 notes not matched today" in tm and "320 of its 400 left" in tm and "back at" in tm and "smaller deck" in tm)
check("too_many: nothing left", "0 of its 400" in sc.too_many({"limit": 400, "left": 0, "new": 1}, 1))
check("too_many: no cards -> \"\"", sc.too_many(dict(info, new=999), 0) == "")
check("too_many: missing fields are treated as 0", sc.too_many({}, 5) == "")

print("== the daily notes limit in the window (through a relay on this computer)")
# A stand-in relay: /u/abc123/agent/sapbert/a/<account>/quota answers from `allowance`; match/parse go to the same
# SapBERT stand-in as above (signed in with the relay secret, as the relay would add the service's key).
allowance = {"used": 10, "limit": 400, "left": 390, "resets": reset_iso, "new": 0}
new_is = None     # or: how many of the posted note hashes are new today
relay_seen = []   # (path, body)
PREFIX = f"/u/abc123/agent/sapbert/a/{ACCOUNT}"
RelayBase = service.make_handler(embed, "my-relay-secret", index, cross)
class FakeRelay(RelayBase):
    def do_POST(self):
        if not self.path.startswith(PREFIX + "/"):
            relay_seen.append((self.path, None))
            return self._reply(403, {"message": "Update the AIConnector add-on"})
        rest = self.path[len(PREFIX):]
        if rest.rstrip("/") == "/quota":
            body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
            relay_seen.append((self.path, body))
            if not self._authorized():
                return self._reply(401, {"message": "unauthorized"})
            return self._reply(200, dict(allowance, new=new_is(body["notes"]) if new_is else allowance["new"]))
        relay_seen.append((self.path, None))
        self.path = rest
        super().do_POST()
relay_srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeRelay)
threading.Thread(target=relay_srv.serve_forever, daemon=True).start()
RELAY = f"http://127.0.0.1:{relay_srv.server_address[1]}"
config.clear(); config.update(sapbert_url="relay", relay_url=RELAY)
remote.load_state = lambda: {"relay": RELAY, "id": "abc123", "secret": "my-relay-secret"}
deck_hashes = sorted({sc.note_hash(af.note_text([("Text", t)])) for t in cards})

def quota_paths():
    return [p for p, _ in relay_seen if p.endswith("/quota")]

def fits(p, seen):
    pump(lambda: p["dialog"].findChild(QLabel, "uses").isVisible(), 10)
    uses = p["dialog"].findChild(QLabel, "uses")
    seen["uses_open"] = (uses.isVisible(), uses.text())
    seen["quota_on_open"] = len(quota_paths())
    allowance.update(used=13, left=387)          # what the relay says after this run
    find(p)
    pump(lambda: "387 of 400" in uses.text(), 10)
    seen["uses_after"] = uses.text()
    seen["banner"] = p["banner"]()
    seen["headline"] = p["headline"]()
    seen["rows"] = p["table"].rowCount()
relay_seen.clear()
seen = open_window(fits)
check("the window shows today's notes left for this AnkiWeb account on open (the \"uses\" line)",
      seen["uses_open"] == (True, sc.quota_text(dict(allowance, used=10, left=390))))
check("... asked the relay once on open, under this account's hashed address", seen["quota_on_open"] == 1
      and all(p == PREFIX + "/quota" for p in quota_paths()))
pre = [b for p, b in relay_seen if p.endswith("/quota") and b and b["notes"]]
check("before matching, it asks how many of the deck's notes are new today (their hashes, never the text)",
      len(pre) == 1 and pre[0]["notes"] == deck_hashes and not any("Digoxin" in json.dumps(b) for _, b in relay_seen))
check("the deck fits: it is matched in the cloud through /a/<account>/match",
      any(p == PREFIX + "/match" for p, _ in relay_seen) and "Match chance" in seen["headline"]
      and seen["banner"].startswith("<b>Online") and seen["rows"] >= len(cards))
check("no request goes to the old address without the account",
      all(p.startswith(PREFIX + "/") for p, _ in relay_seen))
check("after a cloud run the \"uses\" line is refreshed", seen["uses_after"] == sc.quota_text(dict(allowance)))

def too_big(p, seen):
    find(p)
    uses = p["dialog"].findChild(QLabel, "uses")
    pump(lambda: "0 of 400" in uses.text(), 10)
    seen["banner"] = p["banner"]()
    seen["headline"] = p["headline"]()
    seen["rows"] = p["table"].rowCount()
    seen["uses"] = (uses.text(), uses.styleSheet())
allowance.update(used=400, left=0)
new_is = len
refusal = sc.too_many(dict(allowance, new=len(deck_hashes)), len(cards))
relay_seen.clear()
seen = open_window(too_big)
check("a deck with more new notes than are left is refused up front: nothing is sent to /match",
      not any(p.endswith("/match") or p.endswith("/parse") for p, _ in relay_seen))
check("... and matched offline instead", "Matching service unavailable: offline matches." in seen["headline"]
      and seen["rows"] >= len(cards))
check("... with the reason in the banner", refusal and refusal in seen["banner"] and "Offline matches" in seen["banner"])
check("... and the \"uses\" line says none are left, in red",
      seen["uses"][0] == sc.quota_text(allowance) and "#c62828" in seen["uses"][1])

def signed_out(p, seen):
    uses = p["dialog"].findChild(QLabel, "uses")
    pump(lambda: uses.isVisible(), 10)
    seen["uses"] = uses.text()
    find(p)
    seen["banner"] = p["banner"]()
    seen["headline"] = p["headline"]()
mw.pm.profile = {}
new_is = None; allowance.update(used=0, left=400)
relay_seen.clear()
seen = open_window(signed_out)
check("not signed in to AnkiWeb: the \"uses\" line asks to sign in", seen["uses"] == str(sc.no_account_error()))
check("... nothing is sent to the relay, and it matches offline saying why", relay_seen == []
      and "Sign in to AnkiWeb" in seen["banner"] and "Matching service unavailable" in seen["headline"])
mw.pm.profile = {"syncUser": EMAIL, "syncKey": "k"}
relay_srv.shutdown(); relay_srv.server_close()
remote.load_state = real_load

print("== not set up: offline as before")
config.clear()
def not_set_up(p, seen):
    seen["banner"] = p["banner"]()
    n = len(requests_seen)
    find(p)
    seen["calls"] = len(requests_seen) - n
    seen["concept_hidden"] = p["table"].isColumnHidden(af.COLUMNS.index("Concept match"))
    seen["headline"] = p["headline"]()
seen = open_window(not_set_up)
check("no request to SapBERT", seen["calls"] == 0)
check("offline results show the Concept match column", not seen["concept_hidden"])
check("the defaults: keep from 0.15, tick subdeck matches from 0.50", (af.NEW_CUTOFF, af.SUBDECK_CUTOFF) == (0.15, 0.50))
check("banner: Offline, nothing is sent", seen["banner"].startswith("<b>Offline.") and "nothing is sent" in seen["banner"])
check("offline results", "Match chance 0." not in seen["headline"] and "unavailable" not in seen["headline"]
      and "matched" in seen["headline"])
check("the collection is still unchanged", snapshot() == before)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
