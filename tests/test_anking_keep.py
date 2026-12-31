"""Find matching AnKing cards: keeping a note of yours unsuspended. Clicking the Your card cell on the first row of
each of your notes that has an AnKing match turns it green (nothing on its extra-match rows or on a note with no match).
The click is saved at once (per collection, note ids only), is still green in the next window, and Move to subdeck
then leaves that note's cards unsuspended (and unsuspends them if they are suspended) while your other matched notes
are suspended. Clicking again turns it back. The real window (Anki's Qt, no
screen) against a real collection, with the matcher stood in for. Needs `pip install anki aqt==<Anki version>` and, on
Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, json, sys, tempfile, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from anki.collection import Collection
from aqt.qt import (QApplication, QComboBox, QDialog, QLabel, QMainWindow, QObject, QPushButton, QTableWidget, QTimer, QToolButton,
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
M0 = add(basic, mine_deck, "mine zero")       # matches A and B: two rows, clickable to keep on the first only
M1 = add(reverse, mine_deck, "mine one")      # matches C, two cards, suspended now: kept (green) -> unsuspended
M2 = add(basic, mine_deck, "mine two")        # no match: nothing to keep, left suspended by the move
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

GREEN, TEXT = tuple(af.PICK_GREEN) + (255,), tuple(af.PICK_TEXT) + (255,)
def rgba(brush):
    return None if brush.style() == Qt.BrushStyle.NoBrush else brush.color().getRgb()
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
    """(your-note text or "", match text, its Your card cell offers keeping, kept = green with dark text) per row."""
    out = []
    for r in range(table.rowCount()):
        it = table.item(r, 0)
        out.append((it.text(), table.item(r, 1).text(), af.KEEP_TIP in it.toolTip(),
                    rgba(it.background()) == GREEN and rgba(it.foreground()) == TEXT))
    return out

def click(table, r, c=0):
    table.cellClicked.emit(r, c); app.processEvents()

def anking_colours(table):
    """The backgrounds of every AnKing-side cell, to see that keeping selects no AnKing note."""
    return [rgba(table.item(r, c).background()) for r in range(table.rowCount()) for c in range(1, len(af.COLUMNS))]

def row_of(table, mine_text):
    return next(r for r in range(table.rowCount()) if table.item(r, 0).text().startswith(mine_text))

seen = {}

def window_one():
    d = None
    try:
        d, table, buttons = open_and_find()
        seen["intro_shown"] = any(l.text() == af.INTRO and l.wordWrap() for l in d.findChildren(QLabel))
        how, more = d.findChild(QToolButton, "how_it_works"), d.findChild(QLabel, "intro_more")
        hidden = lambda: more.isHidden()
        first = not hidden(); how.click(); app.processEvents(); opened = not hidden()
        how.click(); app.processEvents()
        seen["how"] = (first, opened and more.text() == af.INTRO_MORE, not hidden())
        seen["headers"] = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]
        seen["header_tip"] = table.horizontalHeaderItem(0).toolTip()
        seen["boxes"] = keep_boxes(table)
        seen["tip"] = table.item(row_of(table, "mine one"), 0).toolTip()
        seen["file_before"] = saved()
        before = anking_colours(table)
        click(table, row_of(table, "mine one"))
        seen["file_tick"] = saved()
        seen["boxes_tick"] = keep_boxes(table)
        seen["anking_untouched"] = anking_colours(table) == before
        seen["headline_tick"] = " ".join(l.text() for l in d.findChildren(QLabel))
        click(table, row_of(table, "mine zero"))
        seen["file_two"] = saved()
        click(table, row_of(table, "mine zero"))
        seen["file_untick"] = saved()
        seen["boxes_untick"] = keep_boxes(table)
        extra = row_of(table, "mine zero") + 1        # A/B's second row (blank filler): clicking it saves nothing
        filler_bg = rgba(table.item(extra, 0).background())
        click(table, extra)
        seen["file_extra"] = saved()
        seen["filler_bg"] = (filler_bg, rgba(table.item(extra, 0).background()))
        click(table, row_of(table, "mine two"))       # no match: nothing to keep
        seen["file_unmatched"] = saved()
        seen["queues_unmoved"] = [queue(c) for c in cids(M0) + cids(M1) + cids(M2)]
    finally:
        if d is not None:
            d.accept()

def window_two():
    d = None
    try:
        d, table, buttons = open_and_find()
        seen["boxes2"] = keep_boxes(table)
        for r in range(table.rowCount()):             # select every AnKing match (nothing starts selected)
            if table.item(r, 1).text().startswith("AnKing"):
                click(table, r, 1)
        _fine = d.findChild(QLabel, "headline_details")
        seen["fine_before_move"] = (not _fine.isHidden() and "Move to subdeck" in _fine.text()) if _fine else None
        asked = []
        af.ask_move = lambda text: (asked.append(text), True)[1]
        buttons["Move to subdeck"].click(); app.processEvents()
        af.ask_move = None
        seen["asked"] = asked[0] if asked else ""
        seen["done"] = " ".join(l.text() for l in d.findChildren(QLabel))
        fine = d.findChild(QLabel, "headline_details")
        seen["fine_after_move"] = fine.isHidden() if fine is not None else None
    finally:
        if d is not None:
            d.accept()

print("== the first window: clicking Your card to keep a note unsuspended")
QTimer.singleShot(50, window_one)
af.show_window()
path_key = os.path.abspath(col.path)
check("the window's intro is INTRO (wrapped), shown above the results", seen.get("intro_shown") is True)
check("INTRO gives numbered steps on one line: Find matches, click matches, Move to subdeck",
      all(s in af.INTRO for s in ("1. ", "Find matches", "2. ", "3. ", "Move to subdeck"))
      and af.INTRO.index("1. ") < af.INTRO.index("2. ") < af.INTRO.index("3. ") and "\n" not in af.INTRO
      and len(af.INTRO) < 120)
check("How it works (INTRO_MORE) says nothing starts selected, green, and how to keep your own card unsuspended",
      "Nothing starts selected" in af.INTRO_MORE and "turns green" in af.INTRO_MORE
      and "unsuspended" in af.INTRO_MORE and "Your card" in af.INTRO_MORE)
check("How it works briefly explains purple: an AnKing card matching 2+ of your cards",
      "purple if it matches 2+ of your cards" in af.INTRO_MORE and len(af.INTRO_MORE) < 600)
check("How it works is folded away until clicked, then shown", seen.get("how") == (False, True, False))
check("INTRO and How it works mention no tick boxes", "tick" not in (af.INTRO + af.INTRO_MORE).lower())
check("no Keep unsuspended column: the Your card header says to click it to keep it unsuspended",
      "Keep unsuspended" not in seen.get("headers", []) and len(seen.get("headers", [])) == len(af.COLUMNS)
      and "keep it unsuspended" in seen.get("header_tip", ""))
boxes = seen.get("boxes", [])
check("keeping is offered on the first row of each matched note of yours only (not its extra-match row, not an "
      "unmatched note)",
      sorted((m.split()[1] if m else "-", t, b) for m, t, b, _c in boxes) ==
      [("-", "AnKing B", False), ("one", "AnKing C", True), ("two", "No close match", False),
       ("zero", "AnKing A", True)]
      and [b for m, t, b, _c in boxes if t == "AnKing B"] == [False]
      and next(i for i, x in enumerate(boxes) if x[1] == "AnKing B") ==
      next(i for i, x in enumerate(boxes) if x[0].startswith("mine zero")) + 1)
check("no note starts green (nothing saved yet)", bool(boxes) and not any(c for *_x, c in boxes)
      and seen.get("file_before") is None)
check("the cell's tooltip is its text plus the keep tip", seen.get("tip", "").startswith("mine one")
      and seen.get("tip", "").endswith(af.KEEP_TIP))
check("clicking it turns it green (dark text)",
      [c for m, *_x, c in seen.get("boxes_tick", []) if m.startswith("mine one")] == [True]
      and sum(c for *_x, c in seen.get("boxes_tick", [])) == 1)
check("... saves the note id at once, keyed by the collection", seen.get("file_tick") == {path_key: [M1]})
check("... selects no AnKing note (no AnKing cell changes colour)", seen.get("anking_untouched") is True)
check("... and the headline counts it", "Kept unsuspended: 1 note of yours." in seen.get("headline_tick", "")
      and "Selected to move: 0 of 3 AnKing notes." in seen.get("headline_tick", ""))
check("clicking a second note adds it", seen.get("file_two") == {path_key: sorted([M0, M1])})
check("clicking it again removes it, and its colour goes back",
      seen.get("file_untick") == {path_key: [M1]}
      and [c for m, *_x, c in seen.get("boxes_untick", []) if m.startswith("mine zero")] == [False])
check("clicking a blank filler row saves nothing and leaves its grey shade",
      seen.get("file_extra") == {path_key: [M1]}
      and seen.get("filler_bg", (0, 1))[0] == seen.get("filler_bg", (0, 1))[1] == tuple(af.FILLER_SHADE))
check("clicking a note with no match saves nothing", seen.get("file_unmatched") == {path_key: [M1]})
check("clicking alone changes no card", seen.get("queues_unmoved") == [0, -1, -1, -1])

print("== the next window: the tick is remembered, and Move to subdeck keeps that note unsuspended")
QTimer.singleShot(50, window_two)
af.show_window()
boxes2 = seen.get("boxes2", [])
check("the saved note is green again in the next window (load_keep on Find)",
      [(b, c) for m, _t, b, c in boxes2 if m.startswith("mine one")] == [(True, True)]
      and [(b, c) for m, _t, b, c in boxes2 if m.startswith("mine zero")] == [(True, False)])
asked = seen.get("asked", "")
check("the question says the kept note's 2 cards stay unsuspended, and nothing about your unmatched note",
      f"Also suspend 1 matched card of yours and keep 2 cards of yours unsuspended ({af.KEEP_NOTE})." in asked
      and af.KEEP_NOTE == "your green notes" and "other card" not in asked)
check("the kept note's cards are unsuspended (they were suspended)", all(queue(c) >= 0 for c in cids(M1)))
check("your other matched note is suspended", all(queue(c) == -1 for c in cids(M0)))
check("your unmatched note is left as it was (still suspended)", all(queue(c) == -1 for c in cids(M2)))
check("the selected AnKing cards moved into the subdeck", all(col.decks.name(col.get_card(c).did) == "AnKing Step Deck::Mine"
                                                     for n in (A, B, C) for c in cids(n)))
check("the done text says so", "kept 2 cards of yours unsuspended" in seen.get("done", "").lower())
check("before the move, the grey fine print says where Move to subdeck goes", seen.get("fine_before_move") is True)
check("after the move, that fine print is hidden (only the done text is left)", seen.get("fine_after_move") is True)
check("the kept note is still saved for later moves", saved() == {path_key: [M1]})

col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
