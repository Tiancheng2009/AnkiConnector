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
yours = [add(mine, f"mine {i}") for i in range(3)]
# mine 0 -> A, B (B at 0.70); mine 1 -> A, B (B at 0.30); mine 2 -> B (0.60). B's best chance is 0.70: ticked everywhere.
SCORES = [[(A, 0.90), (B, 0.70)], [(A, 0.85), (B, 0.30)], [(B, 0.60)]]

print("== counting: an AnKing note is counted once, however many of your notes it matches")
res = [{"matches": [{"note_id": n, "score": s, "system": "Cardio" if n == A else "Renal"} for n, s in row]} for row in SCORES]
sel = {"note_ids": [A, B], "scores": {A: .9, B: .7}, "per_card": [[n for n, _ in row] for row in SCORES], "unmatched": []}
check("best_systems counts each AnKing note once", dict(af.best_systems(res, sel)) == {"Cardio": 1, "Renal": 1})

def fake_sapbert(texts, lookup, service, progress=None, min_score=None, **kw):
    return af.reselect({"results": res, "concept_scores": {}, "concept_dropped": 0, "concept_unmatched": [],
                        "engine": "sapbert", "seconds": 1}, min_score)
af.sapbert_matches = fake_sapbert
af._sapbert_service = lambda: (lambda: ("https://sapbert.example", "k"))
af._anking_all = lambda c, ids: {A: "AnKing A", B: "AnKing B"}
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
C = len(af.COLUMNS)
def ticks(table, note_text):
    return [table.item(r, C).checkState() == Qt.CheckState.Checked for r in range(table.rowCount())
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
        table.item(rows_B[1], C).setCheckState(Qt.CheckState.Unchecked); app.processEvents()
        seen["untick_B"] = ticks(table, "AnKing B")
        table.item(rows_B[2], C).setCheckState(Qt.CheckState.Checked); app.processEvents()
        seen["tick_B"] = ticks(table, "AnKing B")
        rows_A = [r for r in range(table.rowCount()) if table.item(r, 1).text().startswith("AnKing A")]
        table.item(rows_A[0], C).setCheckState(Qt.CheckState.Unchecked); app.processEvents()
        seen["untick_A"] = ticks(table, "AnKing A")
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
check("the headline counts 2 AnKing notes (not 5 rows), and each system once",
      "3/3 notes matched 2 AnKing notes" in seen.get("headline", "") and "top: Cardio (1), Renal (1)" in seen["headline"])
check("an AnKing note matched by several of your notes starts ticked on every row (from its best match chance)",
      seen.get("start_B") == [True, True, True] and seen.get("start_A") == [True, True])
check("unticking it on one row unticks it on every row", seen.get("untick_B") == [False, False, False])
check("ticking it on one row ticks it on every row", seen.get("tick_B") == [True, True, True])
check("the same for a match still in the master deck", seen.get("untick_A") == [False, False])
deck_of = lambda nid: {col.decks.name(col.get_card(c).did) for c in col.get_note(nid).card_ids()}
check("Move to subdeck moves the ticked shared note once, and leaves the unticked one",
      'Move 1 AnKing card ' in seen.get("asked", "") and deck_of(B) == {"AnKing Step Deck::Mine"}
      and deck_of(A) == {"AnKing Step Deck"})
check("your three notes, all matched by B, are suspended", "suspend 3 matched cards of yours" in seen["asked"].lower())

col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
