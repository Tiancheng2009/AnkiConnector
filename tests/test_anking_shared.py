"""Find matching AnKing cards: one AnKing note matched by several of your notes. It shows on a row under each of them,
but it is one AnKing note: the headline counts it once, and its "Move to subdeck" boxes are one tick shown on every
row (they start the same, set from its best match chance, and ticking or unticking one changes them all). Ticking
Lock greys out and disables every row of that note (match cells and Move box); unticking it restores them. The real
window (Anki's Qt, no screen) against a real collection, with the matcher stood in for. Needs `pip install anki
aqt==<Anki version>` and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, sys, tempfile, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from anki.collection import Collection
from aqt.qt import (QApplication, QComboBox, QDialog, QDoubleSpinBox, QLabel, QMainWindow, QObject, QPushButton,
                    QTableWidget, QTimer, Qt, pyqtSignal)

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

KEEP = len(af.COLUMNS) + 2
ENABLED, CHECKABLE = Qt.ItemFlag.ItemIsEnabled, Qt.ItemFlag.ItemIsUserCheckable
def rgba(brush):
    """None for an empty (default) brush, else the brush's colour as (r, g, b, a)."""
    return None if brush.style() == Qt.BrushStyle.NoBrush else brush.color().getRgb()
def look(table, r):
    """What a row looks like: per column, its enabled flag, checkable flag, check state, background, text colour, tooltip."""
    out = {}
    for c in range(table.columnCount()):
        it = table.item(r, c)
        out[c] = {"enabled": bool(it.flags() & ENABLED), "checkable": bool(it.flags() & CHECKABLE),
                  "checked": it.checkState() == Qt.CheckState.Checked if it.flags() & CHECKABLE else None,
                  "bg": rgba(it.background()), "fg": rgba(it.foreground()), "tip": it.toolTip(), "text": it.text()}
    return out
def looks(table):
    return [look(table, r) for r in range(table.rowCount())]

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
        # Lock B (3 of your notes; two of its rows are shaded filler rows): its rows are greyed out and disabled.
        seen["before_lock_B"] = looks(table)
        rows_B = rows_of("AnKing B")
        seen["rows_B"], seen["rows_other"] = rows_B, [r for r in range(table.rowCount()) if r not in rows_B]
        table.item(rows_B[0], LOCK).setCheckState(Qt.CheckState.Checked); app.processEvents()
        seen["locked_B"] = looks(table)
        table.item(rows_B[-1], LOCK).setCheckState(Qt.CheckState.Unchecked); app.processEvents()
        seen["unlocked_B"] = looks(table)
        # Lock it again, and redraw the table (a cutoff change): the locked rows are painted again.
        table.item(rows_B[1], LOCK).setCheckState(Qt.CheckState.Checked); app.processEvents()
        d.findChild(QDoubleSpinBox, "subdeck_cutoff").setValue(af.SUBDECK_CUTOFF + 0.01); app.processEvents()
        pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
        seen["redrawn_B"] = looks(table)
        rows_A = rows_of("AnKing A")   # the redraw ticks A again from its score: untick it as before
        table.item(rows_A[0], MOVE).setCheckState(Qt.CheckState.Unchecked); app.processEvents()
        seen["redrawn_untick_A"] = ticks(table, "AnKing A")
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

print("== a locked row is greyed out")
SHADE, TEXT, FILLER = tuple(af.LOCKED_SHADE), tuple(af.LOCKED_TEXT) + (255,), (128, 128, 128, 40)
AFTER = range(1, len(af.COLUMNS))          # the match, Score, Concept match and System columns
rows_B, rows_other = seen.get("rows_B", []), seen.get("rows_other", [])
locked_B, before, unlocked_B = seen.get("locked_B", []), seen.get("before_lock_B", []), seen.get("unlocked_B", [])
redrawn = seen.get("redrawn_B", [])
filler = [r for r in rows_B if before and not before[r][0]["text"]]
check("setup: B has 3 rows, 2 of them shaded filler rows (another match of the card above)",
      len(rows_B) == 3 and len(filler) == 2 and all(before[r][1]["bg"] == FILLER for r in filler))
def greyed(rows_look, r):
    row = rows_look[r]
    return (all(not row[c]["enabled"] and row[c]["bg"] == SHADE and row[c]["fg"] == TEXT
                and "Untick Lock" in row[c]["tip"] and "3 of your notes" in row[c]["tip"] for c in AFTER))
def move_locked(rows_look, r):
    box = rows_look[r][MOVE]
    return (box["checkable"] and not box["enabled"] and box["checked"] and box["bg"] == SHADE
            and "Untick Lock" in box["tip"])
for name, rows_look in (("after ticking Lock", locked_B), ("after a redraw (cutoff change)", redrawn)):
    check(f"{name}: every row of the locked note has its match, Score, Concept and System cells disabled, greyed "
          "(shade + grey text) and saying why", bool(rows_look) and all(greyed(rows_look, r) for r in rows_B))
    check(f"{name}: its Move to subdeck box is disabled (drawn greyed) but still checkable and ticked, on the shade",
          bool(rows_look) and all(move_locked(rows_look, r) for r in rows_B))
    check(f"{name}: its Lock box stays enabled and ticked, so it can be unticked",
          bool(rows_look) and all(rows_look[r][LOCK]["enabled"] and rows_look[r][LOCK]["checked"] for r in rows_B))
    check(f"{name}: Your card and Keep unsuspended cells are left alone",
          bool(rows_look) and all(rows_look[r][c]["enabled"] == before[r][c]["enabled"]
                                  and rows_look[r][c]["bg"] == before[r][c]["bg"]
                                  and rows_look[r][c]["fg"] == before[r][c]["fg"]
                                  and rows_look[r][c]["tip"] == before[r][c]["tip"]
                                  for r in rows_B for c in (0, KEEP)))
check("the rows of other notes (A, C) are not greyed out or disabled by locking B",
      bool(locked_B) and all(locked_B[r] == before[r] for r in rows_other)
      and all(redrawn[r][c]["enabled"] and redrawn[r][c]["bg"] != SHADE for r in rows_other for c in AFTER)
      and all(redrawn[r][MOVE]["enabled"] for r in rows_other))
check("unticking Lock brings every row back: cells enabled, default text colour, tooltips back (match = its text)",
      bool(unlocked_B) and all(unlocked_B[r][c]["enabled"] and unlocked_B[r][c]["fg"] is None
                               and unlocked_B[r][c]["tip"] == (unlocked_B[r][c]["text"] if c == 1 else "")
                               for r in rows_B for c in AFTER))
check("unticking Lock restores the filler-row shade on extra-match rows and no background elsewhere",
      bool(unlocked_B) and all(unlocked_B[r][c]["bg"] == (FILLER if r in filler else None) for r in rows_B for c in AFTER))
check("unticking Lock re-enables the Move box (still ticked, no tooltip, no shade)",
      bool(unlocked_B) and all(unlocked_B[r][MOVE]["enabled"] and unlocked_B[r][MOVE]["checkable"]
                               and unlocked_B[r][MOVE]["checked"] and unlocked_B[r][MOVE]["tip"] == ""
                               and unlocked_B[r][MOVE]["bg"] is None for r in rows_B))
check("once unlocked, B's rows look exactly as before it was locked", bool(unlocked_B)
      and all(unlocked_B[r] == before[r] for r in rows_B))
check("after the redraw, A is unticked again (the setup for moving)", seen.get("redrawn_untick_A") == [False, False])

print("== moving")
check("Move to subdeck moves the ticked shared note once (plus C), and leaves the unticked one; "
      "B's locked (disabled) Move box still counts as ticked",
      'Move 2 AnKing cards ' in seen.get("asked", "") and deck_of(B) == {"AnKing Step Deck::Mine"}
      and deck_of(A) == {"AnKing Step Deck"})
check("your three notes, all matched by B, are suspended", "suspend 3 matched cards of yours" in seen["asked"].lower())

col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
