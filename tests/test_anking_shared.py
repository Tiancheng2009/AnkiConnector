"""Find matching AnKing cards: one AnKing note matched by several of your notes. It shows on a row under each of them,
but it is one AnKing note: the headline counts it once, and its "Move to subdeck" boxes are one tick shown on every
row (they start the same, set from its best match chance, and ticking or unticking one changes them all). The real
window (Anki's Qt, no screen) against a real collection, with the matcher stood in for. Needs `pip install anki
aqt==<Anki version>` and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, sys, tempfile, time, types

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
af.SNAPSHOT_FILE = os.path.join(tempfile.mkdtemp(), "user_files", "anking_last_move.json")

col = Collection(os.path.join(tempfile.mkdtemp(), "c.anki2"))
basic = col.models.by_name("Basic")
top, other, mine = col.decks.id("AnKing Step Deck"), col.decks.id("AnKing Step Deck::Other"), col.decks.id("Mine")
def add(deck, front):
    n = col.new_note(basic); n["Front"] = front; n["Back"] = "b"; col.add_note(n, deck); return n.id
A = add(top, "AnKing A")        # in the master deck
B = add(other, "AnKing B")      # in another subdeck: ticked only from the subdeck cutoff (0.50) up
C = add(top, "AnKing C")        # matched by one note of yours only: no Lock box
yours = [add(mine, f"mine {i}") for i in range(3)]
# mine 0 -> A, B (B at 0.70); mine 1 -> A, B (B at 0.30); mine 2 -> B (0.60), C. B's best chance is 0.70: ticked everywhere.
SCORES = [[(A, 0.90), (B, 0.70)], [(A, 0.85), (B, 0.30)], [(B, 0.60), (C, 0.50)]]
SYSTEM = {A: "Cardio", B: "Renal", C: "Endocrine"}

print("== counting: an AnKing note is counted once, however many of your notes it matches")
res = [{"matches": [{"note_id": n, "score": s, "system": SYSTEM[n]} for n, s in row]} for row in SCORES]
sel = {"note_ids": [A, B, C], "scores": {A: .9, B: .7, C: .5}, "per_card": [[n for n, _ in row] for row in SCORES], "unmatched": []}
check("best_systems counts each AnKing note once", dict(af.best_systems(res, sel)) == {"Cardio": 1, "Renal": 1, "Endocrine": 1})
check("shared_notes: the AnKing notes matched by 2+ of your notes, and by how many", af.shared_notes(sel["per_card"]) == {A: 2, B: 3})

def fake_sapbert(texts, lookup, service, progress=None, min_score=None, **kw):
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

seen = {}
MOVE, LOCK = len(af.COLUMNS), len(af.COLUMNS) + 1
def ticks(table, note_text, col=MOVE):
    return [table.item(r, col).checkState() == Qt.CheckState.Checked for r in range(table.rowCount())
            if table.item(r, 1).text().startswith(note_text)]

def drive():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        table = d.findChild(QTableWidget)
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        d.findChild(QComboBox).setCurrentText("Mine")
        pump(lambda: buttons["Find matches"].isEnabled())
        buttons["Find matches"].click()
        pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
        seen["headline"] = " ".join(l.text() for l in d.findChildren(QLabel))
        seen["start_B"], seen["start_A"] = ticks(table, "AnKing B"), ticks(table, "AnKing A")
        rows_B = [r for r in range(table.rowCount()) if table.item(r, 1).text().startswith("AnKing B")]
        table.item(rows_B[1], MOVE).setCheckState(Qt.CheckState.Unchecked); app.processEvents()
        seen["untick_B"] = ticks(table, "AnKing B")
        table.item(rows_B[2], MOVE).setCheckState(Qt.CheckState.Checked); app.processEvents()
        seen["tick_B"] = ticks(table, "AnKing B")
        rows_A = [r for r in range(table.rowCount()) if table.item(r, 1).text().startswith("AnKing A")]
        table.item(rows_A[0], MOVE).setCheckState(Qt.CheckState.Unchecked); app.processEvents()
        seen["untick_A"] = ticks(table, "AnKing A")
        rows_of = lambda t: [r for r in range(table.rowCount()) if table.item(r, 1).text().startswith(t)]
        checkable = lambda r: bool(table.item(r, LOCK).flags() & Qt.ItemFlag.ItemIsUserCheckable)
        seen["lock_header"] = table.horizontalHeaderItem(LOCK).text()
        seen["lock_boxes"] = {t: [checkable(r) for r in rows_of(t)] for t in ("AnKing A", "AnKing B", "AnKing C")}
        seen["lock_start"] = ticks(table, "AnKing A", LOCK) + ticks(table, "AnKing B", LOCK)
        seen["lock_tip"] = table.item(rows_of("AnKing B")[0], LOCK).toolTip()
        table.item(rows_A[1], LOCK).setCheckState(Qt.CheckState.Checked); app.processEvents()
        seen["lock_on"] = (ticks(table, "AnKing A", LOCK), ticks(table, "AnKing A"))
        table.item(rows_A[0], MOVE).setCheckState(Qt.CheckState.Unchecked); app.processEvents()
        seen["locked_untick"] = ticks(table, "AnKing A")
        seen["locked_tip"] = table.item(rows_A[0], MOVE).toolTip()
        table.item(rows_A[0], LOCK).setCheckState(Qt.CheckState.Unchecked); app.processEvents()
        seen["lock_off"] = (ticks(table, "AnKing A", LOCK), ticks(table, "AnKing A"))
        table.item(rows_A[1], MOVE).setCheckState(Qt.CheckState.Unchecked); app.processEvents()
        seen["unlocked_untick"] = ticks(table, "AnKing A")
        asked = []
        af.ask_move = lambda text: (asked.append(text), True)[1]
        buttons["Move to subdeck"].click(); app.processEvents()
        af.ask_move = None
        seen["asked"] = asked[0] if asked else ""
    finally:
        d.accept()

QTimer.singleShot(50, drive)
af.show_window()

print("== the window")
check("the headline counts 3 AnKing notes (not 6 rows), and each system once",
      "3/3 notes matched 3 AnKing notes" in seen.get("headline", "")
      and "top: Cardio (1), Renal (1), Endocrine (1)" in seen["headline"])
check("an AnKing note matched by several of your notes starts ticked on every row (from its best match chance)",
      seen.get("start_B") == [True, True, True] and seen.get("start_A") == [True, True])
check("unticking it on one row unticks it on every row", seen.get("untick_B") == [False, False, False])
check("ticking it on one row ticks it on every row", seen.get("tick_B") == [True, True, True])
check("the same for a match still in the master deck", seen.get("untick_A") == [False, False])
deck_of = lambda nid: {col.decks.name(col.get_card(c).did) for c in col.get_note(nid).card_ids()}
print("== the Lock column")
check("there is a Lock column", seen.get("lock_header") == "Lock")
check("an empty Lock box on every row of an AnKing note shared by 2+ of your notes, none for one matched once",
      seen.get("lock_boxes") == {"AnKing A": [True, True], "AnKing B": [True, True, True], "AnKing C": [False]}
      and seen.get("lock_start") == [False] * 5)
check("its tooltip says how many of your notes it matches", "matches 3 of your notes" in seen.get("lock_tip", ""))
check("ticking Lock on one row locks every row of that note, and ticks its Move box", seen.get("lock_on") == ([True, True], [True, True]))
check("a locked Move box can't be unticked, and says why", seen.get("locked_untick") == [True, True]
      and "Untick Lock" in seen.get("locked_tip", ""))
check("unticking Lock unlocks every row and leaves the Move box ticked", seen.get("lock_off") == ([False, False], [True, True]))
check("once unlocked, the Move box can be unticked again (on every row)", seen.get("unlocked_untick") == [False, False])

print("== moving")
check("Move to subdeck moves the ticked shared note once (plus C), and leaves the unticked one",
      'Move 2 AnKing cards ' in seen.get("asked", "") and deck_of(B) == {"AnKing Step Deck::Mine"}
      and deck_of(A) == {"AnKing Step Deck"})
check("your three notes, all matched by B, are suspended", "suspend 3 matched cards of yours" in seen["asked"].lower())

col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
