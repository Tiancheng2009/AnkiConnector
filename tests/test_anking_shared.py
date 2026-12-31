"""Find matching AnKing cards: one AnKing note matched by several of your notes. It shows on a row under each of them,
but it is one AnKing note: the headline counts it once, and selecting it (clicking one of its AnKing cells) selects it
on every row, coloured purple everywhere it shows (a note matched once turns green). Nothing starts selected; clicking
again unselects it and puts back the plain look (the grey shade on blank filler rows). Only selected notes move. The real
window (Anki's Qt, no screen) against a real collection, with the matcher stood in for. Needs `pip install anki
aqt==<Anki version>` and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, sys, tempfile, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from anki.collection import Collection
from aqt.qt import (QAbstractItemView, QApplication, QComboBox, QDialog, QDoubleSpinBox, QLabel, QMainWindow, QObject, QPushButton,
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
B = add(other, "AnKing B")      # in another subdeck
C = add(top, "AnKing C")        # matched by one note of yours only: green, not purple
yours = [add(mine, f"mine {i}") for i in range(3)]
# mine 0 -> A, B (B at 0.70); mine 1 -> A, B (B at 0.30); mine 2 -> B (0.60), C. Nothing starts selected.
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
ENABLED = Qt.ItemFlag.ItemIsEnabled
def rgba(brush):
    """None for an empty (default) brush, else the brush's colour as (r, g, b, a)."""
    return None if brush.style() == Qt.BrushStyle.NoBrush else brush.color().getRgb()
def look(table, r):
    """What a row looks like: per column, its enabled flag, background, text colour, tooltip and text."""
    out = {}
    for c in range(table.columnCount()):
        it = table.item(r, c)
        out[c] = {"enabled": bool(it.flags() & ENABLED), "bg": rgba(it.background()), "fg": rgba(it.foreground()),
                  "tip": it.toolTip(), "text": it.text()}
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
        headline = lambda: " ".join(l.text() for l in d.findChildren(QLabel))
        click = lambda r, c: (table.cellClicked.emit(r, c), app.processEvents())
        rows_of = lambda t: [r for r in range(table.rowCount()) if table.item(r, 1).text().startswith(t)]
        seen["headline"] = headline()
        seen["columns"] = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]
        seen["selection_mode"] = table.selectionMode()
        seen["start"] = looks(table)
        seen["rows_A"], seen["rows_B"], seen["rows_C"] = rows_of("AnKing A"), rows_of("AnKing B"), rows_of("AnKing C")
        rows_A, rows_B, rows_C = seen["rows_A"], seen["rows_B"], seen["rows_C"]
        click(rows_B[1], 2)                       # B's Score cell on its 2nd row: B selected, purple everywhere
        seen["B_on"] = looks(table)
        seen["headline_B"] = headline()
        click(rows_C[0], 1)                       # C (matched once): green
        seen["C_on"] = looks(table)
        click(rows_B[2], 4)                       # B's System cell on another row: unselected everywhere
        seen["B_off"] = looks(table)
        click(rows_B[0], 3)                       # select B again (Concept cell, hidden online but clickable)
        click(rows_A[0], 1); seen["A_on"] = looks(table)
        click(rows_A[1], 1); seen["A_off"] = looks(table)
        seen["headline_2"] = headline()
        # Your card on a filler row (another match of the note above): nothing happens.
        filler0 = next(r for r in range(1, table.rowCount()) if not table.item(r, 0).text())
        before = looks(table)
        click(filler0, 0)
        seen["filler_click"] = (before, looks(table))
        # A redraw (cutoff change) keeps the selection and its colours.
        d.findChild(QDoubleSpinBox, "subdeck_cutoff").setValue(af.SUBDECK_CUTOFF + 0.01); app.processEvents()
        pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
        seen["redrawn"] = looks(table)
        seen["redrawn_rows_B"], seen["redrawn_rows_C"] = rows_of("AnKing B"), rows_of("AnKing C")
        asked = []
        af.ask_move = lambda text: (asked.append(text), True)[1]
        buttons["Move to subdeck"].click(); app.processEvents()
        af.ask_move = None
        seen["asked"] = asked[0] if asked else ""
    finally:
        d.accept()

QTimer.singleShot(50, drive)
af.show_window()

GREEN, PURPLE, TEXT = tuple(af.PICK_GREEN) + (255,), tuple(af.PICK_PURPLE) + (255,), tuple(af.PICK_TEXT) + (255,)
FILLER = tuple(af.FILLER_SHADE)
AFTER = range(1, len(af.COLUMNS))          # the match, Score, Concept match and System columns
rows_A, rows_B, rows_C = seen.get("rows_A", []), seen.get("rows_B", []), seen.get("rows_C", [])
start = seen.get("start", [])
filler = [r for r in range(len(start)) if r > 0 and not start[r][0]["text"]]

def coloured(rows_look, rows, colour):
    return bool(rows_look) and bool(rows) and all(rows_look[r][c]["bg"] == colour and rows_look[r][c]["fg"] == TEXT
                                                  for r in rows for c in AFTER)
def plain(rows_look, rows):
    """The look with nothing selected: no colour, the grey shade on filler rows, default text colour."""
    return bool(rows_look) and all(rows_look[r][c]["bg"] == (FILLER if r in filler else None)
                                   and rows_look[r][c]["fg"] is None for r in rows for c in AFTER)

print("== the window")
check("the headline counts 3 AnKing notes (not 6 rows), and each system once",
      "All 3 of your notes matched 3 AnKing notes" in seen.get("headline", "")
      and "mostly Cardio (1), Renal (1), Endocrine (1)" in seen["headline"])
check("only the 6 columns: no Move to subdeck, Lock or Keep unsuspended column", seen.get("columns") in (af.COLUMNS, [af.SCORE_HEADER["sapbert"] if c == "Score" else c for c in af.COLUMNS])
      and len(af.COLUMNS) == 6 and not any(hasattr(af, n) for n in
      ("MOVE_COLUMN", "LOCK_COLUMN", "KEEP_COLUMN", "LOCK_TIP", "LOCKED_SHADE", "ticked_by_default")))
check("Qt's own row selection is off (the colours are the selection)",
      seen.get("selection_mode") == QAbstractItemView.SelectionMode.NoSelection)
check("setup: A has 2 rows, B 3, C 1; B has 2 shaded filler rows",
      (len(rows_A), len(rows_B), len(rows_C)) == (2, 3, 1)
      and len([r for r in rows_B if r in filler]) == 2 and all(start[r][1]["bg"] == FILLER for r in filler))
check("nothing starts selected: no AnKing cell is coloured (only the filler shade)", plain(start, range(len(start))))
check("... and the headline says 0 of 3 AnKing notes are selected",
      "Selected to move: 0 of 3 AnKing notes." in seen.get("headline", ""))
check("a shared note's cells say it matches 3 of your notes and how to select it",
      bool(start) and all("matches 3 of your notes" in start[r][c]["tip"] for r in rows_B for c in AFTER)
      and start[rows_B[0]][1]["tip"].startswith("AnKing B"))
check("a note matched once has the plain select tooltip", bool(start) and af.PICK_TIP in start[rows_C[0]][2]["tip"]
      and "of your notes" not in start[rows_C[0]][2]["tip"])

print("== clicking selects")
B_on = seen.get("B_on", [])
check("clicking a shared AnKing note on one row turns it purple (dark text) on every row it shows on",
      coloured(B_on, rows_B, PURPLE))
check("... and nothing else changes colour", bool(B_on) and all(B_on[r] == start[r] for r in rows_A + rows_C))
check("Your card cells are left alone", bool(B_on) and all(B_on[r][0] == start[r][0] for r in rows_B))
check("the headline counts the selection", "Selected to move: 1 of 3 AnKing notes." in seen.get("headline_B", ""))
check("clicking a match matched by one note of yours turns it green", coloured(seen.get("C_on"), rows_C, GREEN)
      and coloured(seen.get("C_on"), rows_B, PURPLE))
B_off = seen.get("B_off", [])
check("clicking it again (on another row) unselects it on every row", plain(B_off, rows_B))
check("... restoring the grey shade on its blank filler rows and no background elsewhere",
      bool(B_off) and all(B_off[r][c]["bg"] == (FILLER if r in filler else None) for r in rows_B for c in AFTER)
      and any(r in filler for r in rows_B) and any(r not in filler for r in rows_B))
check("... and its rows look exactly as at the start", bool(B_off) and all(B_off[r] == start[r] for r in rows_B))
check("... without touching the other selected note", coloured(B_off, rows_C, GREEN))
check("a note in the master deck is shared too: purple on both rows, then plain again",
      coloured(seen.get("A_on"), rows_A, PURPLE) and plain(seen.get("A_off"), rows_A))
check("the headline follows: 2 of 3 selected (B and C)", "Selected to move: 2 of 3 AnKing notes." in seen.get("headline_2", ""))
fb, fa = seen.get("filler_click", ([], []))
check("clicking Your card on a blank filler row does nothing", bool(fb) and fb == fa)
redrawn = seen.get("redrawn", [])
check("a redraw (cutoff change) keeps the selection and its colours",
      coloured(redrawn, seen.get("redrawn_rows_B", []), PURPLE) and coloured(redrawn, seen.get("redrawn_rows_C", []), GREEN))

deck_of = lambda nid: {col.decks.name(col.get_card(c).did) for c in col.get_note(nid).card_ids()}
print("== moving")
check("Move to subdeck moves only the selected notes (B once, and C) and leaves the unselected one",
      'Move 2 AnKing cards ' in seen.get("asked", "") and deck_of(B) == {"AnKing Step Deck::Mine"}
      and deck_of(C) == {"AnKing Step Deck::Mine"} and deck_of(A) == {"AnKing Step Deck"})
check("your three notes, all matched by B, are suspended", "suspend 3 matched cards of yours" in seen.get("asked", "").lower())

col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
