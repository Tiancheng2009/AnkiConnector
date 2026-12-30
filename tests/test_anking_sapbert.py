"""AIConnector > Find matching AnKing cards with SapBERT in the cloud: the real window (Anki's Qt, no screen) on a real
collection, against a SapBERT service on this computer that holds an AnKing index (stand-in model).

- With sapbert_url set, SapBERT is always used (there is no switch): Find matches sends the deck to SapBERT
  (whole-AnKing search) and shows its matches and scores, so Move to subdeck works on them.
- The service's MedCPT cross-encoder reads each card with its top matches; the window keeps matches by match chance.
- Two cutoffs, in the folded-away Advanced section: matches are kept from a match chance of 0.15; matches already in
  another subdeck are shown too (from 0.50 when that is lower); nothing starts selected to move. Changing them updates the results without asking SapBERT again, and each
  window opening starts at the defaults again.
- The tag search: an AnKing note the service's index doesn't hold is still found under its matches' AnKing tag.
- The cloud busy (80% of its capacity, sapbert_server/app.py Load): the busy banner, no matching request and no
  offline fallback; Find matches works again once the others are done. Every request of a run carries one job id.
- Service down: says so and matches offline instead.
- No sapbert_url: offline as before.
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
# The service's load (the "cloud is busy" check): memory never makes it busy here, and the jobs it counts are recorded.
svc_load = service.Load(memory_limit_mb=1, memory=lambda: 0)
jobs_started = []
_start = svc_load.start
svc_load.start = lambda job: (jobs_started.append(job), _start(job))[1]
Base = service.make_handler(embed, "k3y", index, cross, load=svc_load)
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
    seen["rows"] = [(t.item(r, 0).text(), t.item(r, 1).text(), t.item(r, af.COLUMNS.index("Score")).text()) for r in range(t.rowCount())]
    seen["headline"] = p["headline"]()
    seen["move"] = p["buttons"]["Move to subdeck"].isEnabled()
    _score = t.horizontalHeaderItem(af.COLUMNS.index("Score"))
    seen["score_header"] = (_score.text(), _score.toolTip())
    _fine = p["dialog"].findChild(QLabel, "headline_details") if "dialog" in p else None
    seen["fine"] = (_fine.text(), _fine.isHidden(), _fine.styleSheet()) if _fine is not None else None
    _bold = [l for l in p["dialog"].findChildren(QLabel) if "font-weight: bold" in l.styleSheet()]
    seen["bold"] = _bold[0].text() if len(_bold) == 1 else None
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
      and seen["high_move"] and "match chance 0.99 and up" in seen["high_headline"]
      and "unsuspends your unmatched cards" in seen["high_headline"])
check("cutoff back to 0.15: they come back, each AnKing note on its own row",
      {t.split("\n")[0] for t in seen["low"][:2]} == {af.plain(anking_text[digoxin_true]), af.plain(anking_text[digoxin_also])}
      and seen["low"][2].split("\n")[0] == af.plain(anking_text[lithium_true]))
check("changing the cutoff doesn't ask SapBERT again", seen["requests_for_cutoff"] == 0)
check("the cutoffs aren't written to the add-on's config (each window starts at the defaults)", not seen["saved"])
check("image occlusion ids aren't shown as card text",
      af.plain("804ebe4b7bdc446089cd6ca5c1e1e32b-ao-1 Lymph Node - Paracortex") == "Lymph Node - Paracortex")
check("Find matches asked SapBERT (whole-AnKing search)", "/match" in requests_seen)
check("online: the Score column reads Match chance (the headline's own words), with its meaning as the tooltip",
      seen.get("score_header", ("", ""))[0] == "Match chance" and "same fact" in seen["score_header"][1])
check("online: the cutoff and where Move to subdeck goes are in the grey fine print, not the bold headline",
      seen.get("fine") is not None and "match chance 0.15 and up" in seen["fine"][0]
      and "Move to subdeck" in seen["fine"][0] and not seen["fine"][1] and "gray" in seen["fine"][2])
check("online: the bold headline keeps what matched and what's selected, not the cutoff or the Move to subdeck line",
      seen.get("bold") is not None and "matched" in seen["bold"] and "Selected to move" in seen["bold"]
      and "match chance 0.15" not in seen["bold"] and "Move to subdeck" not in seen["bold"])
check("the headline says which cutoffs are in use, and the matches were checked with MedCPT",
      "match chance 0.15 and up." in seen["headline"] and "if already in another subdeck" not in seen["headline"]
      and "Not checked with MedCPT" not in seen["headline"])
check("Find matches asked the reranker too", requests_seen.count("/match") >= 2)
check("every request of that Find matches carried one job id (the service counts runs, not requests)",
      len(jobs_started) >= 2 and len(set(jobs_started)) == 1 and isinstance(jobs_started[0], str))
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

print("== matches already in another subdeck: always shown; only the matches clicked (selected) move")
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
    in_deck = {af.plain(tx) for tx in anking_text.values()}
    lithium_text = af.plain(anking_text[lithium_true])
    def click(text):
        """Click the first row showing this AnKing note (once: a second click would unselect it)."""
        r = next(r for r in range(t.rowCount()) if t.item(r, 1).text() == text)
        t.cellClicked.emit(r, 1); app.processEvents()
    def moved_now():
        ticked_moves.clear(); plans_seen.clear()
        p["buttons"]["Move to subdeck"].click(); app.processEvents()
        return ({c for e in (ticked_moves[-1] if ticked_moves else []) for c in e["cards"]},
                {c for cs in plans_seen[-1]["move"].values() for c in cs} if plans_seen else set())
    seen["strict"] = texts()
    seen["strict_moved"] = moved_now()
    n = len(requests_seen)
    p["sub"].setValue(0.5); app.processEvents()
    seen["requests"] = len(requests_seen) - n
    seen["after_cutoff"] = texts()
    import re as _re
    counts = lambda: tuple(map(int, _re.search(r"(\d+) of your (\d+) notes matched (\d+) AnKing", p["headline"]()).groups()))
    picked = lambda: tuple(map(int, _re.search(r"Selected to move: (\d+) of (\d+)", p["headline"]()).groups()))
    seen["counts_start"], seen["picked_start"] = counts(), picked()
    seen["nothing_moved"] = moved_now()
    seen["nothing_headline"] = p["headline"]()
    move = p["buttons"]["Move to subdeck"]
    seen["move_after_nothing"] = move.isEnabled()
    click(lithium_text)
    seen["move_after_select"] = move.isEnabled()
    p["sub"].setValue(0.51); app.processEvents()   # a redraw turns Move to subdeck back on (and keeps the selection)
    seen["counts_lithium"], seen["picked_lithium"] = counts(), picked()
    others = sorted({tx for tx in texts() if tx in in_deck and tx != lithium_text})
    for tx in others:
        click(tx)
    seen["picked_all"] = picked()
    seen["ticked_moved"], seen["all_moved"] = moved_now()
    # Unselect a master-deck match: its cards stay out of the move; select it again and they're back.
    seen["unticked_text"] = others[0]
    click(others[0])
    seen["after_untick"] = moved_now()[1]
    seen["unticked_cards"] = set(col.get_note(next(n for n, tx in anking_text.items()
                                                    if af.plain(tx) == seen["unticked_text"])).card_ids())
    click(others[0])
    seen["after_retick"] = moved_now()[1]
seen = open_window(in_subdeck)
check("reopening the window starts at the default cutoffs again", seen["reopened"] == (0.15, 0.50))
check("a match already in another subdeck is shown even with the subdeck cutoff at 0.99 (it only shows more when lower)",
      af.plain(anking_text[lithium_true]) in seen["strict"])
check("nothing starts selected: Move to subdeck hands no selected match over and plans to move nothing",
      seen["strict_moved"] == (set(), set()))
check("changing the subdeck cutoff selects nothing either (and doesn't ask SapBERT again)",
      seen["nothing_moved"] == (set(), set()) and seen["requests"] == 0
      and af.plain(anking_text[lithium_true]) in seen["after_cutoff"])
check("Move to subdeck with nothing selected: Nothing to move, and the button turns off",
      "Nothing to move." in seen["nothing_headline"] and seen["move_after_nothing"] is False)
check("... selecting a match afterwards turns Move to subdeck back on", seen["move_after_select"] is True)
check("the match counts at the top don't depend on the selection; the Selected to move line does",
      seen["counts_lithium"] == seen["counts_start"] and seen["picked_start"][0] == 0
      and seen["picked_lithium"] == (1, seen["picked_start"][1]))
check("selecting every match counts them all", seen["picked_all"][0] == seen["picked_all"][1] >= 3)
check("Move to subdeck takes the selected subdeck match along with the selected master-deck ones",
      seen["ticked_moved"] == set(lithium_cards) and set(lithium_cards) <= seen["all_moved"]
      and {c for n in (digoxin_true, digoxin_also) for c in col.get_note(n).card_ids()} <= seen["all_moved"])
check("unselecting a master-deck match keeps its cards out of Move to subdeck; selecting it again puts them back",
      seen["unticked_cards"] and not seen["unticked_cards"] & seen["after_untick"]
      and seen["unticked_cards"] <= seen["after_retick"])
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
      and "match chance 0.15 and up" in seen["headline"])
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

print("== the cloud is busy (80% of its capacity): says so and stops, no offline fallback")
busy_jobs = [f"job:someone-{i}" for i in range(svc_load.busy_at)]   # other people matching right now
for j in busy_jobs:
    svc_load.jobs[j] = svc_load.clock()
def busy(p, seen):
    seen["banner_before"] = p["banner"]()
    n, started = len(requests_seen), len(jobs_started)
    b = p["buttons"]["Find matches"]
    b.click()
    pump(lambda: b.isEnabled() and "busy" in p["banner"]().lower(), 30)
    seen["banner"] = p["banner"]()
    seen["headline"] = p["headline"]()
    seen["requests"] = len(requests_seen) - n
    seen["jobs"] = len(jobs_started) - started
    seen["rows"] = p["table"].rowCount()
    seen["enabled"] = b.isEnabled()
    seen["move"] = p["buttons"]["Move to subdeck"].isEnabled()
    for j in busy_jobs:                 # the others finish: the next Find matches works again
        svc_load.jobs.pop(j, None)
    find(p)
    seen["banner_after"] = p["banner"]()
    seen["rows_after"] = p["table"].rowCount()
seen = open_window(busy)
check("the busy banner: the cloud is busy, try again in a few minutes",
      seen["banner"] == af.banner("busy")[0] and "busy" in seen["banner"] and "try again" in seen["banner"])
check("the headline says to click Find matches again in a few minutes",
      "The cloud is busy right now. Click Find matches again in a few minutes." in seen["headline"])
check("only the 'are you busy?' question was sent: no matching request, no job counted",
      seen["requests"] == 1 and seen["jobs"] == 0)
check("no offline matches instead (it stops), Find matches is clickable again, nothing to move",
      seen["rows"] == 0 and "cards offline" not in seen["headline"] and "Matching service unavailable" not in seen["headline"]
      and "Couldn't reach" not in seen["banner"] and seen["enabled"] and not seen["move"])
check("once the others are done, Find matches works again: Online, with results",
      seen["banner_after"].startswith("<b>Online") and seen["rows_after"] >= len(cards))
check("the busy check didn't change the collection", snapshot() == before)

print("== a second Find matches in the same window")
svc_load.jobs.clear()   # the earlier windows' runs are over (else the service would still count them and say busy)
def find_twice(p, seen):
    find(p)
    fine = p["dialog"].findChild(QLabel, "headline_details")
    seen["fine_first"] = not fine.isHidden() and "match chance" in fine.text()
    b = p["buttons"]["Find matches"]
    b.click()                               # the matching runs in the background: look before it is done
    seen["fine_on_new_find"] = fine.isHidden()
    pump(lambda: b.isEnabled() and p["table"].rowCount() >= len(cards))
    seen["fine_after_new_find"] = not fine.isHidden() and "match chance" in fine.text()
seen = open_window(find_twice)
check("the first results show the grey fine print", seen.get("fine_first") is True)
check("a new Find matches hides the last results' fine print at once", seen.get("fine_on_new_find") is True)
check("... and the new results bring it back", seen.get("fine_after_new_find") is True)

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
config.clear(); config.update(sapbert_url="relay", relay_url="https://relay.example/")
remote.load_state = lambda: {"relay": "https://relay.example", "id": "abc123", "secret": "my-relay-secret"}
check("uses this install's relay address and relay secret (the service's own key is never in the add-on)",
      af._sapbert_service()() == ("https://relay.example/u/abc123/agent/sapbert", "my-relay-secret"))
config.update(relay_url="")
check("relay mode without a relay_url: not set up (offline)", af._sapbert_service() is None)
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
    _score = p["table"].horizontalHeaderItem(af.COLUMNS.index("Score"))
    seen["score_header"] = (_score.text(), _score.toolTip())
    _fine = p["dialog"].findChild(QLabel, "headline_details")
    seen["fine"] = (_fine.text(), _fine.isHidden())
seen = open_window(not_set_up)
check("no request to SapBERT", seen["calls"] == 0)
check("offline results show the Concept match column", not seen["concept_hidden"])
check("the defaults: keep from 0.15, tick subdeck matches from 0.50", (af.NEW_CUTOFF, af.SUBDECK_CUTOFF) == (0.15, 0.50))
check("banner: Offline, nothing is sent", seen["banner"].startswith("<b>Offline.") and "nothing is sent" in seen["banner"])
check("offline results", "match chance 0." not in seen["headline"] and "unavailable" not in seen["headline"]
      and "matched" in seen["headline"])
check("offline: the Score column reads Score (not Match chance), with the offline meaning as its tooltip",
      seen.get("score_header") == (af.SCORE_HEADER["offline"], af.SCORE_TIP["offline"])
      and af.SCORE_HEADER["offline"] == "Score" and "offline" in af.SCORE_TIP["offline"])
check("offline: the fine print shows no cutoff (cutoffs only steer online matching)",
      "match chance" not in seen["fine"][0].lower())
check("the collection is still unchanged", snapshot() == before)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
