"""Find matching AnKing cards: the "Keep unsuspended" column. A box on the first row of each of your notes that has an
AnKing match (none on its extra-match rows, none on a note with no match). Ticking it is saved at once (per collection,
note ids only), is still ticked in the next window, and Move to subdeck then leaves that note's cards unsuspended (and
unsuspends them if they are suspended) while your other matched notes are suspended. The real window (Anki's Qt, no
screen) against a real collection, with the matcher stood in for. Needs `pip install anki aqt==<Anki version>` and, on
Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, json, sys, tempfile, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from anki.collection import Collection
from aqt.qt import (QApplication, QComboBox, QDialog, QLabel, QMainWindow, QObject, QPushButton, QTableWidget, QTimer,
                    Qt, pyqtSignal)

app = QApplication.instance() or QApplication(["test"])
ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

def pump(until, seconds=20):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.processEvents(); time.sleep(0.01)
    return until()

pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.anking_finder", os.path.join(ROOT, "anking_finder.py"))
af = importlib.util.module_from_spec(spec); sys.modules[spec.name] = af; spec.loader.exec_module(af)
tmp = tempfile.mkdtemp()
af.SNAPSHOT_FILE = os.path.join(tmp, "user_files", "anking_last_move.json")
af.KEEP_FILE = os.path.join(tmp, "user_files", "anking_keep_unsuspended.json")   # never the real user_files

col = Collection(os.path.join(tempfile.mkdtemp(), "c.anki2"))
basic = col.models.by_name("Basic")
reverse = col.models.by_name("Basic (and reversed card)")
top, mine_deck = col.decks.id("AnKing Step Deck"), col.decks.id("Mine")
def add(model, deck, front):
    n = col.new_note(model); n["Front"] = front; n["Back"] = "b"; col.add_note(n, deck); return n.id
A = add(basic, top, "AnKing A")
B = add(basic, top, "AnKing B")
C = add(basic, top, "AnKing C")
M0 = add(basic, mine_deck, "mine zero")       # matches A and B: two rows, a Keep box on the first only
M1 = add(reverse, mine_deck, "mine one")      # matches C, two cards, suspended now: ticked Keep -> unsuspended
M2 = add(basic, mine_deck, "mine two")        # no match: no Keep box, unsuspended by the move
cids = lambda n: list(col.get_note(n).card_ids())
col.sched.suspend_cards(cids(M1) + cids(M2))
queue = lambda c: col.get_card(c).queue

MATCHES = {"mine zero": [(A, 0.90), (B, 0.85)], "mine one": [(C, 0.92)], "mine two": []}
SYSTEM = {A: "Cardio", B: "Renal", C: "Endocrine"}

def fake_sapbert(texts, lookup, service, progress=None, min_score=None, **kw):
    res = []
    for t in texts:
        row = next((v for k, v in MATCHES.items() if k in t), [])
        res.append({"matches": [{"note_id": n, "score": s, "system": SYSTEM[n]} for n, s in row]})
    return af.reselect({"results": res, "concept_scores": {}, "concept_dropped": 0, "concept_unmatched": [],
                        "engine": "sapbert", "seconds": 1}, min_score)
af.sapbert_matches = fake_sapbert
af._sapbert_service = lambda: (lambda: ("https://sapbert.example", "k"))
af._anking_all = lambda c, ids: {A: "AnKing A", B: "AnKing B", C: "AnKing C"}
af.load_index = lambda: None

class Invoker(QObject):
    call = pyqtSignal(object)
    def __init__(self):
        super().__init__(); self.call.connect(lambda f: f())
invoker = Invoker()
mw = QMainWindow(); mw.col = col; aqt.mw = mw
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f))
def _timer(delay, func, repeat, *a, **k):
    t = QTimer(app); t.setSingleShot(not repeat); t.timeout.connect(func); t.start(delay); return t
mw.progress = types.SimpleNamespace(timer=_timer)

KEEP = len(af.COLUMNS) + 2
saved = lambda: json.load(open(af.KEEP_FILE)) if os.path.exists(af.KEEP_FILE) else None

def open_and_find():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    table = d.findChild(QTableWidget)
    buttons = {b.text(): b for b in d.findChildren(QPushButton)}
    d.findChild(QComboBox).setCurrentText("Mine")
    pump(lambda: buttons["Find matches"].isEnabled())
    buttons["Find matches"].click()
    pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
    return d, table, buttons

def keep_boxes(table):
    """(your-note text or "", match text, has a Keep box, ticked) for every row."""
    out = []
    for r in range(table.rowCount()):
        it = table.item(r, KEEP)
        out.append((table.item(r, 0).text(), table.item(r, 1).text(),
                    bool(it.flags() & Qt.ItemFlag.ItemIsUserCheckable), it.checkState() == Qt.CheckState.Checked))
    return out

def row_of(table, mine_text):
    return next(r for r in range(table.rowCount()) if table.item(r, 0).text().startswith(mine_text))

seen = {}

def window_one():
    d = None
    try:
        d, table, buttons = open_and_find()
        seen["header"] = table.horizontalHeaderItem(KEEP).text()
        seen["header_tip"] = table.horizontalHeaderItem(KEEP).toolTip()
        seen["boxes"] = keep_boxes(table)
        seen["tip"] = table.item(row_of(table, "mine one"), KEEP).toolTip()
        seen["file_before"] = saved()
        table.item(row_of(table, "mine one"), KEEP).setCheckState(Qt.CheckState.Checked); app.processEvents()
        seen["file_tick"] = saved()
        table.item(row_of(table, "mine zero"), KEEP).setCheckState(Qt.CheckState.Checked); app.processEvents()
        seen["file_two"] = saved()
        table.item(row_of(table, "mine zero"), KEEP).setCheckState(Qt.CheckState.Unchecked); app.processEvents()
        seen["file_untick"] = saved()
        extra = row_of(table, "mine zero") + 1        # A/B's second row: no box, so ticking it saves nothing
        table.item(extra, KEEP).setCheckState(Qt.CheckState.Checked); app.processEvents()
        seen["file_extra"] = saved()
        seen["queues_unmoved"] = [queue(c) for c in cids(M0) + cids(M1) + cids(M2)]
    finally:
        if d is not None:
            d.accept()

def window_two():
    d = None
    try:
        d, table, buttons = open_and_find()
        seen["boxes2"] = keep_boxes(table)
        asked = []
        af.ask_move = lambda text: (asked.append(text), True)[1]
        buttons["Move to subdeck"].click(); app.processEvents()
        af.ask_move = None
        seen["asked"] = asked[0] if asked else ""
        seen["done"] = " ".join(l.text() for l in d.findChildren(QLabel))
    finally:
        if d is not None:
            d.accept()

print("== the first window: the column and ticking it")
QTimer.singleShot(50, window_one)
af.show_window()
path_key = os.path.abspath(col.path)
check("there is a Keep unsuspended column, with a tooltip", seen.get("header") == "Keep unsuspended"
      and "unsuspended" in seen.get("header_tip", ""))
boxes = seen.get("boxes", [])
check("a Keep box on the first row of each matched note of yours only (not its extra-match row, not an unmatched note)",
      sorted((m.split()[1] if m else "-", t, b) for m, t, b, _c in boxes) ==
      [("-", "AnKing B", False), ("one", "AnKing C", True), ("two", "No close match", False),
       ("zero", "AnKing A", True)]
      and [b for m, t, b, _c in boxes if t == "AnKing B"] == [False]
      and next(i for i, x in enumerate(boxes) if x[1] == "AnKing B") ==
      next(i for i, x in enumerate(boxes) if x[0].startswith("mine zero")) + 1)
check("every box starts unticked (nothing saved yet)", not any(c for *_x, c in boxes)
      and seen.get("file_before") is None)
check("the box has its tooltip", seen.get("tip") == af.KEEP_TIP)
check("ticking it saves the note id at once, keyed by the collection", seen.get("file_tick") == {path_key: [M1]})
check("ticking a second note adds it", seen.get("file_two") == {path_key: sorted([M0, M1])})
check("unticking removes it again", seen.get("file_untick") == {path_key: [M1]})
check("a row with no Keep box saves nothing when ticked", seen.get("file_extra") == {path_key: [M1]})
check("ticking alone changes no card", seen.get("queues_unmoved") == [0, -1, -1, -1])

print("== the next window: the tick is remembered, and Move to subdeck keeps that note unsuspended")
QTimer.singleShot(50, window_two)
af.show_window()
boxes2 = seen.get("boxes2", [])
check("the saved tick shows on the note's box in the next window",
      [(b, c) for m, _t, b, c in boxes2 if m.startswith("mine one")] == [(True, True)]
      and [(b, c) for m, _t, b, c in boxes2 if m.startswith("mine zero")] == [(True, False)])
asked = seen.get("asked", "")
check("the question says 2 matched cards stay unsuspended and counts only the real unmatched card",
      "Also suspend 1 matched card of yours, unsuspend 1 unmatched card of yours and keep 2 matched cards of yours "
      "unsuspended (Keep unsuspended)." in asked)
check("the kept note's cards are unsuspended (they were suspended)", all(queue(c) >= 0 for c in cids(M1)))
check("your other matched note is suspended", all(queue(c) == -1 for c in cids(M0)))
check("your unmatched note is unsuspended", all(queue(c) >= 0 for c in cids(M2)))
check("the AnKing cards moved into the subdeck", all(col.decks.name(col.get_card(c).did) == "AnKing Step Deck::Mine"
                                                     for n in (A, B, C) for c in cids(n)))
check("the done text says so", "kept 2 matched cards of yours unsuspended" in seen.get("done", "").lower())
check("the tick is still saved for later moves", saved() == {path_key: [M1]})

col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
