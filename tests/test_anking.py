"""AIConnector > Find matching AnKing cards: the helpers, the bundled matcher, and the real window
(Anki's Qt, no screen) against a real collection. The main path is offline (Find matches, then Move to subdeck,
never asking an AI). Needs `pip install anki aqt==<Anki version>` and, on Linux, libegl1.
Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, sys, tempfile, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from anki.collection import Collection
from aqt.qt import (QApplication, QCheckBox, QComboBox, QDialog, QLabel, QListWidget, QMainWindow, QObject, QPushButton,
                    QTableWidget, QTimer, Qt, pyqtSignal)

app = QApplication.instance() or QApplication(["test"])
slot_errors = []
import traceback
def _hook(kind, err, tb):  # errors inside Qt slots are swallowed by Qt; record them, and show them
    slot_errors.append(f"{kind.__name__}: {err}"); traceback.print_exception(kind, err, tb)
sys.excepthook = _hook

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.anking_finder", os.path.join(ROOT, "anking_finder.py"))
af = importlib.util.module_from_spec(spec); sys.modules[spec.name] = af; spec.loader.exec_module(af)
af.SNAPSHOT_FILE = os.path.join(tempfile.mkdtemp(), "anking_last_move.json")  # not into the repo

print("== helpers")
names = ["AnKing Step Deck", "AnKing Step Deck::Cardio", "ankingmed", "AnKing::Renal", "My AnKing notes",
         "Pharm::AnKing extras", "Default", "bio::Cells"]
check("the AnKing deck (any of its download names, any case) and its subdecks are left out of the picker",
      af.deck_choices(names) == ["bio::Cells", "Default", "My AnKing notes", "Pharm::AnKing extras"])
tree = af.deck_tree(["Anatomy::Clark", "Anatomy", "Default", "Anatomy::Clark::Upper limb", "bio::Cells"])
check("deck picker nests decks like Anki's deck list",
      [(n["label"], [c["label"] for c in n["children"]]) for n in tree] == [("Anatomy", ["Clark"]), ("bio", ["Cells"]), ("Default", [])]
      and tree[0]["children"][0]["children"][0]["name"] == "Anatomy::Clark::Upper limb")
check("a parent that isn't offered is shown but can't be picked",
      tree[1]["pickable"] is False and tree[1]["children"][0]["pickable"] is True and tree[0]["pickable"] is True)
check("deck filter: every word, any case, anywhere in the full name",
      af.deck_matches_filter("Anatomy::Clark::Upper limb", "clark LIMB") and not af.deck_matches_filter("Anatomy::Clark", "limb"))
check("the AnKing deck is found under each download name", af.anking_decks(names) == ["AnKing Step Deck", "ankingmed"])
check("no AnKing deck: nothing to match to", af.anking_decks(["Default", "My AnKing notes"]) == [])
check("cloze note: matches its Text field", af.note_text([("Text", "{{c1::Digoxin}} x"), ("Extra", "e")]) == "{{c1::Digoxin}} x")
check("basic note: Front plus Back", af.note_text([("Front", "Q?"), ("Back", "A")]) == "Q? A")
check("other note types: first two fields", af.note_text([("Term", "t"), ("Def", "d"), ("X", "x")]) == "t d")
check("plain text for the table", af.plain("<b>{{c1::Lithium::drug}}</b>&nbsp;causes") == "Lithium causes")

check("summary for an empty deck", "no cards" in af.summary_text([], 0, 0, 0, 0))

print("== the bundled matcher")
cards = ["{{c1::Digoxin}} inhibits the Na+/K+ ATPase, increasing intracellular {{c2::calcium}}",
         "Nephrotic syndrome in children is most commonly due to {{c1::minimal change disease}}",
         "{{c1::Lithium}} can cause nephrogenic diabetes insipidus",
         "The best way to pick a study schedule is to ask a friend"]
t = time.time(); systems = af.load_index().list_systems(); load_s = time.time() - t
check(f"index loads quickly ({load_s:.2f}s) and lists the 14 systems", len(systems) == 14 and load_s < 5)
found = af.find_matches(cards)
sel = found["selection"]
check("auto mode: the index hands every card's candidates on (no index floor), the medical cards find some",
      all(sel["per_card"][:3]) and len(sel["per_card"]) == 4)
check("the index lists each AnKing note at most once per card (a few notes are indexed twice)",
      all(len(r["matches"]) == len({m["note_id"] for m in r["matches"]}) for r in found["results"])
      and all(len(p) == len(set(p)) for p in sel["per_card"]))
_ref = af.refine_by_concept(found, cards, {}, None)
check("with nothing to score, the old index floor still leaves the nonsense card unmatched",
      3 in _ref["selection"]["unmatched"])
_sys = {}
for _i, _p in enumerate(sel["per_card"]):
    for _n in _p:
        _sys.setdefault(_n, next(m["system"] for m in found["results"][_i]["matches"] if m["note_id"] == _n))
check("auto mode: fitting systems count each kept AnKing note once (adding up to the notes found)",
      dict(found["best_systems"]) == dict(__import__("collections").Counter(_sys.values()))
      and sum(n for _, n in found["best_systems"]) == len(set(sum(sel["per_card"], []))))

print("== the window")
tmp = tempfile.mkdtemp()
col = Collection(os.path.join(tmp, "c.anki2"))
basic, cloze = col.models.by_name("Basic"), col.models.by_name("Cloze")
mine = col.decks.id("My Step 1 deck")
for text in cards:
    n = col.new_note(cloze); n["Text"] = text; col.add_note(n, mine)
ak = col.decks.id("AnKing Step Deck")
def as_anking_note(text, nid, deck=ak):
    """Add an AnKing note (cloze) with the given note id, as if it came from the AnKing download."""
    n = col.new_note(cloze); n["Text"] = text; col.add_note(n, deck)
    col.db.execute("update notes set id=? where id=?", nid, n.id)
    col.db.execute("update cards set nid=? where nid=?", nid, n.id)
# One AnKing note with the id the matcher returns for the nephrotic card, so the Browser button has something to open.
nephro_best = found["results"][1]["matches"][0]["note_id"]
as_anking_note("{{c1::Minimal change disease}} is the top cause of nephrotic syndrome in kids", nephro_best)
# The lithium card's match, with two cards (cloze siblings), so moving takes every card of a note.
lithium_best = found["results"][2]["matches"][0]["note_id"]
as_anking_note("{{c1::Lithium}} causes {{c2::nephrogenic DI}}", lithium_best)
# A second deck of yours that overlaps with the first: only the nephrotic card.
peds = col.decks.id("Peds")
col.decks.id("Peds::Renal")  # nested, for the deck picker's tree
n = col.new_note(cloze); n["Text"] = cards[1]; col.add_note(n, peds)
# The digoxin card's best match exists in the collection, but in another deck: it must not count as a match.
digoxin_best = found["results"][0]["matches"][0]["note_id"]
other = col.decks.id("Someone else's copy")
n = col.new_note(cloze); n["Text"] = "{{c1::Digoxin}} copy outside the AnKing deck"; col.add_note(n, other)
col.db.execute("update notes set id=? where id=?", digoxin_best, n.id)
col.db.execute("update cards set nid=? where nid=?", digoxin_best, n.id)


class Invoker(QObject):
    call = pyqtSignal(object)
    def __init__(self):
        super().__init__(); self.call.connect(lambda f: f())
invoker = Invoker()
mw = QMainWindow(); mw.col = col
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f))
def _timer(delay, func, repeat, *args, **kwargs):  # what tooltip() uses
    t = QTimer(app); t.setSingleShot(not repeat); t.timeout.connect(func); t.start(delay); return t
mw.progress = types.SimpleNamespace(timer=_timer)
aqt.mw = mw

def pump(until, seconds=20):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.processEvents(); time.sleep(0.02)

seen = {}
def drive():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        box, table = d.findChild(QComboBox), d.findChild(QTableWidget)
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        seen["no_systems"] = d.findChild(QListWidget) is None and "Untick all" not in buttons
        seen["title"] = d.windowTitle()
        seen["decks"] = [box.itemText(i) for i in range(box.count())]
        seen["target"] = " ".join(l.text() for l in d.findChildren(QLabel))
        pump(lambda: buttons["Find matches"].isEnabled())
        # The dropdown is a deck tree: Peds::Renal sits under Peds, collapsed; click it there.
        from aqt.qt import QTreeWidget
        from PyQt6.QtTest import QTest
        box.showPopup(); app.processEvents()
        tree = box._popup.findChild(QTreeWidget)
        tops = {tree.topLevelItem(i).text(0): tree.topLevelItem(i) for i in range(tree.topLevelItemCount())}
        seen["tree_tops"] = sorted(tops)
        peds_item = tops["Peds"]
        seen["nested"] = [peds_item.child(i).text(0) for i in range(peds_item.childCount())]
        seen["collapsed"] = not peds_item.isExpanded()
        peds_item.setExpanded(True); app.processEvents()
        renal = peds_item.child(0)
        QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=tree.visualItemRect(renal).center())
        app.processEvents()
        seen["clicked"] = box.currentText()
        seen["closed"] = box._popup is None
        # Close and reopen at once: the old dropdown's cleanup must not wipe out the new one.
        box.showPopup(); app.processEvents(); box.hidePopup(); box.showPopup()
        for _ in range(5):
            app.processEvents()
        seen["reopened"] = box._popup is not None and box._popup.isVisible()
        box.hidePopup(); app.processEvents()
        # Type to filter, Enter picks the first match.
        box.showPopup(); app.processEvents()
        QTest.keyClicks(app.focusWidget(), "step 1")
        QTest.keyClick(app.focusWidget(), Qt.Key.Key_Return)
        app.processEvents()
        seen["filtered"] = box.currentText()
        labels = lambda: " ".join(l.text() for l in d.findChildren(QLabel))
        _n_cards = len(col.find_cards('"deck:My Step 1 deck"'))
        seen["count"] = f"4 notes ({_n_cards} cards)" in labels() and _n_cards > 4   # cloze siblings: more cards than notes
        buttons["Find matches"].click()
        pump(lambda: table.rowCount() >= 4 and buttons["Find matches"].isEnabled())
        seen["rows"] = [[table.item(r, c).text() for c in range(4)] for r in range(table.rowCount())]
        seen["nrows"] = table.rowCount()
        seen["tips"] = {table.horizontalHeaderItem(i).text(): table.horizontalHeaderItem(i).toolTip()
                        for i in range(table.columnCount())}
        seen["row_labels"] = [table.verticalHeaderItem(r).text() for r in range(table.rowCount())]
        seen["blank_tips"] = [table.item(r, 0).toolTip() for r in range(table.rowCount()) if not table.item(r, 0).text()]
        from aqt.qt import QLabel as _QL
        seen["cutoffs_note"] = (lambda n: n is not None and not n.isHidden())(d.findChild(_QL, "cutoffs_note"))
        seen["cutoffs_enabled"] = [b.isEnabled() for b in d.findChildren(__import__("aqt.qt", fromlist=["QDoubleSpinBox"]).QDoubleSpinBox)]
        seen["headline"] = labels()
        # No Show in Browser / Copy results buttons, and no second-deck picker; Advanced folds out the cutoffs.
        from aqt.qt import QToolButton, QWidget
        adv, panel = d.findChild(QToolButton, "advanced"), d.findChild(QWidget, "advanced_panel")
        names = {b.text() for b in d.findChildren(QPushButton)}
        seen["no_extras"] = not names & {"Show in Browser", "Copy results"} and not [c for c in d.findChildren(QCheckBox) if c.objectName() != "show_in_target"]
        seen["advanced_folded"] = panel.isHidden()
        adv.click(); app.processEvents()
        seen["advanced_open"] = not panel.isHidden()
    finally:
        d.accept()

QTimer.singleShot(50, drive)
af.show_window()

check("window title", seen.get("title") == "AIConnector: Find matching AnKing cards")
check("deck list leaves out the AnKing deck", "My Step 1 deck" in seen["decks"] and not any("AnKing" in x for x in seen["decks"]))
check("deck dropdown is a tree: top-level decks only, subdecks nested and collapsed",
      "Peds" in seen["tree_tops"] and "Peds::Renal" not in seen["tree_tops"] and seen["nested"] == ["Renal"] and seen["collapsed"])
check("clicking a subdeck in the tree picks it (full name) and closes the dropdown",
      seen["clicked"] == "Peds::Renal" and seen["closed"])
check("closing and at once reopening the dropdown keeps the new one open", seen["reopened"])
check("typing in the dropdown filters it; Enter picks the match", seen["filtered"] == "My Step 1 deck")
check("the window says which AnKing deck it matches to", "Matching to: <b>AnKing Step Deck</b>" in seen["target"])
check("no Systems hint list", seen["no_systems"])
check("shows how many notes the deck has, and how many cards (what Anki's deck list counts)", seen["count"])
check("every column header explains itself in a tooltip (5 columns, no checkbox columns)",
      all(seen["tips"].values()) and list(seen["tips"]) == af.COLUMNS and len(af.COLUMNS) == 6
      and set(af.COLUMN_TIPS) == set(af.COLUMNS) and "Closer to 1" in seen["tips"]["Score"]
      and "Click it to select it for Move to subdeck" in seen["tips"]["Best AnKing match"]
      and "purple" in seen["tips"]["Best AnKing match"]
      and "Click it to keep it unsuspended" in seen["tips"]["Your card"])
check("row numbers count your notes: an extra match of the note above gets no number",
      [x for x in seen["row_labels"] if x] == ["1", "2", "3", "4"]
      and all(not seen["row_labels"][r] for r, row in enumerate(seen["rows"]) if not row[0]))
check("a blank card cell says it's another match for the note above",
      seen["blank_tips"] and all(t == af.SAME_CARD_TIP for t in seen["blank_tips"]))
check("offline, the cut-offs are greyed out with a note that they apply online only",
      seen["cutoffs_note"] and seen["cutoffs_enabled"] == [False, False])
check("every card of the deck has a row (a card with several matches has one row per match)",
      sum(1 for r in seen["rows"] if r[0]) == 4 and len(seen["rows"]) >= 4)
check("rows with a blank card cell are extra matches of the card above, each with its own AnKing note",
      all(r[1] and r[1] != "No close match" for r in seen["rows"] if not r[0]) and seen["rows"][0][0] != "")
check("the nonsense card says it has no match",
      any(r[1] in ("No close match", "No AnKing match for the same concept") for r in seen["rows"] if r[0].startswith("The best way")))
check("the matched AnKing note's text is shown when it's in the AnKing deck",
      any(r[1].startswith("Minimal change disease is the top cause") for r in seen["rows"]))
check("a matched note outside the AnKing deck isn't used", any(r[1] == f"AnKing note {digoxin_best} (not in your AnKing deck)"
      for r in seen["rows"]) and not any(r[1].startswith("Digoxin copy") for r in seen["rows"]))
import re as _re
_m = _re.search(r"matched (\d+) AnKing notes? · mostly ([^\n]*)", seen["headline"])
check("headline names the best fitting systems, each AnKing note counted once",
      "3 of your 4 notes matched" in seen["headline"] and _m and "Cardio (" in _m.group(2) and "Renal (" in _m.group(2)
      and sum(int(x) for x in _re.findall(r"\((\d+)\)", _m.group(2))) <= int(_m.group(1)))
check("no Show in Browser, Copy results or second-deck checkbox (only the show-in-target one)", seen["no_extras"])
check("Advanced is folded by default and unfolds", seen["advanced_folded"] and seen["advanced_open"])
check("the collection was not changed by matching", col.note_count() == 8)
print("== moving matches to a subdeck")
def deck_of(nid):
    return sorted({col.decks.name(col.get_card(c).did) for c in col.get_note(nid).card_ids()})
asked = []

def select_rows(table, skip=()):
    """Click every AnKing match (except the ones starting with a text in skip): nothing starts selected."""
    for r in range(table.rowCount()):
        text = table.item(r, 1).text()
        if text and not text.startswith(("No close match", "No AnKing match", "AnKing note ") + tuple(skip)):
            table.cellClicked.emit(r, 1); app.processEvents()

def drive_move(deck, answer, skip=()):
    def go():
        d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
        try:
            box, table = d.findChild(QComboBox), d.findChild(QTableWidget)
            buttons = {b.text(): b for b in d.findChildren(QPushButton)}
            labels = lambda: " ".join(l.text() for l in d.findChildren(QLabel))
            pump(lambda: buttons["Find matches"].isEnabled())
            seen["hidden_before"] = buttons["Move to subdeck"].isHidden()
            seen["no_ai_buttons"] = "Check with AI" not in buttons and "Reload" not in buttons
            box.setCurrentText(deck)
            buttons["Find matches"].click()
            pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
            seen["find_headline"] = labels()
            seen["after_find"] = (not buttons["Move to subdeck"].isHidden(), buttons["Move to subdeck"].isEnabled())
            seen["columns"] = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]
            select_rows(table, skip)
            af.ask_move = lambda text: (asked.append(text), answer)[1]
            buttons["Move to subdeck"].click()
            seen["move_after"] = buttons["Move to subdeck"].isEnabled()
            seen["move_headline"] = labels()
        finally:
            d.accept()
    QTimer.singleShot(50, go)
    af.show_window()

before = {nid: deck_of(nid) for nid in (nephro_best, lithium_best)}
drive_move("Peds", False)
check("Move to subdeck is hidden until Find matches is clicked, and there is no Check with AI or Reload button",
      seen["hidden_before"] and seen["no_ai_buttons"] and "AI check" not in seen["columns"])
check("right after Find, Move to subdeck is on", seen["after_find"] == (True, True) and 'Move to subdeck → "' in seen["find_headline"])
check("it asks first, naming the new subdeck", asked and 'into "AnKing Step Deck::Peds"?' in asked[-1]
      and "Edit > Undo" in asked[-1])
check("answering No moves nothing", {nid: deck_of(nid) for nid in before} == before
      and col.decks.id_for_name("AnKing Step Deck::Peds") is None)

drive_move("Peds", True)
check("answering Yes moves the match into a new subdeck named like your deck (offline)",
      deck_of(nephro_best) == ["AnKing Step Deck::Peds"] and deck_of(lithium_best) == ["AnKing Step Deck"])
check("the window says what moved, and the button turns off", "Moved 1 card into AnKing Step Deck::Peds" in
      seen["move_headline"] and seen["move_after"] is False)
check("one Edit > Undo step", col.undo_status().undo == af.UNDO_LABEL)
snap = af.load_snapshot(col)
check("clicking Move to subdeck first saved where the moved cards were (for Revert last AnKing subdeck move)",
      snap is not None and set(map(int, snap["cards"])) == set(col.get_note(nephro_best).card_ids())
      and set(snap["cards"].values()) == {ak} and snap["created"] == ["AnKing Step Deck::Peds"])

drive_move("My Step 1 deck", True, skip=("Minimal change disease",))
check("overlapping deck: the card already in a subdeck stays where it is", deck_of(nephro_best) == ["AnKing Step Deck::Peds"])
check("overlapping deck: the new match moves, with all its cards",
      deck_of(lithium_best) == ["AnKing Step Deck::My Step 1 deck"] and len(col.get_note(lithium_best).card_ids()) == 2)
check("it says which cards stay", "1 card already in a subdeck stays" in asked[-1]
      and "already in a subdeck" in seen["move_headline"])
check("the next move replaces that snapshot: only the most recent move is kept",
      set(map(int, af.load_snapshot(col)["cards"])) == set(col.get_note(lithium_best).card_ids()))
check("cards outside the AnKing deck are never moved", deck_of(digoxin_best) == ["Someone else's copy"])
check("your own decks are never touched", {col.decks.name(col.get_card(c).did) for nid in col.find_notes('"deck:My Step 1 deck"')
      for c in col.get_note(nid).card_ids()} == {"My Step 1 deck"})

col.undo()
check("undo puts the cards back", deck_of(lithium_best) == ["AnKing Step Deck"]
      and col.decks.id_for_name("AnKing Step Deck::My Step 1 deck") is None
      and deck_of(nephro_best) == ["AnKing Step Deck::Peds"])
af.ask_move = None

print("== selecting matches by clicking in the window")
def rgba(brush):
    return None if brush.style() == Qt.BrushStyle.NoBrush else brush.color().getRgb()
def drive_click():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        box, table = d.findChild(QComboBox), d.findChild(QTableWidget)
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        labels = lambda: " ".join(l.text() for l in d.findChildren(QLabel))
        pump(lambda: buttons["Find matches"].isEnabled())
        box.setCurrentText("My Step 1 deck")
        buttons["Find matches"].click()
        pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
        seen["click_cols"] = table.columnCount()
        seen["click_start"] = {r: (table.item(r, 1).text(), rgba(table.item(r, 1).background()))
                               for r in range(table.rowCount())}
        seen["click_headline"] = labels()
        r = next(r for r in range(table.rowCount()) if table.item(r, 1).text().startswith("Minimal change disease"))
        seen["cb_before"] = deck_of(nephro_best)
        table.cellClicked.emit(r, 1); app.processEvents()
        seen["cb_ticked"] = (deck_of(nephro_best), rgba(table.item(r, 1).background()))
        table.cellClicked.emit(r, 2); app.processEvents()
        seen["cb_unticked"] = (deck_of(nephro_best), rgba(table.item(r, 1).background()))
        table.cellClicked.emit(r, 4); app.processEvents()
        seen["click_after"] = labels()
        af.ask_move = lambda text: True
        buttons["Move to subdeck"].click(); app.processEvents()
        af.ask_move = None
        seen["cb_moved"] = deck_of(nephro_best)
        seen["cb_others"] = deck_of(lithium_best)
    finally:
        d.accept()
QTimer.singleShot(50, drive_click)
af.show_window()
GREEN = tuple(af.PICK_GREEN) + (255,)
starts = seen["click_start"]
check("the table has just the 6 columns", seen["click_cols"] == len(af.COLUMNS) == 6)
check("nothing starts selected: no match is coloured, the master-deck ones included",
      all(bg in (None, tuple(af.FILLER_SHADE)) for _t, bg in starts.values()))
check("the headline says none of the movable matches is selected", "Selected to move: 0 of " in seen["click_headline"])
check("clicking a match selects it (green) and moves nothing by itself",
      seen["cb_before"] == seen["cb_ticked"][0] == ["AnKing Step Deck::Peds"] and seen["cb_ticked"][1] == GREEN)
check("clicking it again (another of its cells) unselects it, moving nothing either",
      seen["cb_unticked"][0] == ["AnKing Step Deck::Peds"] and seen["cb_unticked"][1] in (None, tuple(af.FILLER_SHADE)))
check("the headline counts the selection", "Selected to move: 1 of " in seen["click_after"])
check("Move to subdeck moves the selected card from its old subdeck to the target",
      seen["cb_moved"] == ["AnKing Step Deck::My Step 1 deck"])
check("... and leaves the unselected master-deck match where it is", seen["cb_others"] == ["AnKing Step Deck"])

print("== no AnKing deck downloaded")
col.decks.remove([col.decks.id_for_name("AnKing Step Deck")])
def drive_none():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        pump(lambda: af._index is not None)   # the index has loaded, so Find matches would be on if it could be
        for _ in range(10):
            app.processEvents()
        seen["none_find"] = buttons["Find matches"].isEnabled()
        seen["none_text"] = " ".join(l.text() for l in d.findChildren(QLabel))
    finally:
        d.accept()
QTimer.singleShot(50, drive_none)
af.show_window()
check("without an AnKing deck, Find matches stays off and says why",
      seen["none_find"] is False and "No AnKing deck found" in seen["none_text"])
print("== moving into a subdeck that already exists")
mcol = Collection(os.path.join(tempfile.mkdtemp(), "m.anki2"))
mcloze = mcol.models.by_name("Cloze")
mak = mcol.decks.id("AnKing Step Deck")
mn = []
for t in ("{{c1::a}}", "{{c1::b}}", "{{c1::c}}"):
    nt = mcol.new_note(mcloze); nt["Text"] = t; mcol.add_note(nt, mak); mn.append(nt.id)
fresh = af.plan_move(mcol, "Pharm", ["AnKing Step Deck"], mn[:1])
check("no such subdeck yet: the prompt says a new one will be created", fresh["existing"] == []
      and "Creates a new subdeck" in af.move_text(fresh) and 'into "AnKing Step Deck::Pharm"?' in af.move_text(fresh))
check("... and moving creates it", af.execute_move(mcol, fresh) == 1 and mcol.decks.id_for_name("AnKing Step Deck::Pharm"))
before_names = {d.name for d in mcol.decks.all_names_and_ids()}
existing_id = int(mcol.decks.id_for_name("AnKing Step Deck::Pharm"))
again = af.plan_move(mcol, "Pharm", ["AnKing Step Deck"], mn[1:2])
check("the subdeck exists now: the prompt says the cards are added to it", again["existing"] == ["AnKing Step Deck::Pharm"]
      and "Subdeck exists; cards are added to it." in af.move_text(again))
moved = af.execute_move(mcol, again)
check("moving puts the cards in that same deck and makes no other deck",
      moved == 1 and {d.name for d in mcol.decks.all_names_and_ids()} == before_names
      and {mcol.get_card(c).did for c in mcol.get_note(mn[1]).card_ids()} == {existing_id})
check("the headline says no new deck was made", "Subdeck already existed" in af.done_text(moved, again))
# Anki ignores letter case: a subdeck typed differently counts as the same one.
low = int(mcol.decks.id("AnKing Step Deck::pharm"))
check("a differently-cased name is the same deck (no duplicate)", low == existing_id
      and "AnKing Step Deck::pharm" not in {d.name for d in mcol.decks.all_names_and_ids()} - {"AnKing Step Deck::Pharm"})
other = af.plan_move(mcol, "Peds", ["AnKing Step Deck"], mn[2:3])
check("a mix of existing and new subdecks is described",
      "New subdecks" not in af.move_text(other) and "Creates a new subdeck" in af.move_text(other))
# Per-row checkbox: only for matches already in a subdeck; moves them into <AnKing>::<deck>.
mcol2_notes = mn[:3]
sub = int(mcol.decks.id("AnKing Step Deck::Cardio"))
top = int(mcol.decks.id_for_name("AnKing Step Deck"))
mcol.set_deck(list(mcol.get_note(mn[2]).card_ids()), sub)
mcol.set_deck(list(mcol.get_note(mn[1]).card_ids()), top)
rm = af.plan_subdeck_moves(mcol, "Peds", ["AnKing Step Deck"], mn[:3])
check("a checkbox for every note with cards that can move: subdeck ones and master-deck ones", mn[2] in rm and mn[1] in rm)
check("... a master-deck note lists its cards as master (default move), a subdeck note as cards",
      rm[mn[1]]["master"] == list(mcol.get_note(mn[1]).card_ids()) and not rm[mn[1]]["cards"]
      and rm[mn[2]]["master"] == [] and rm[mn[2]]["cards"])
mf = mcol.new_note(mcloze); mf["Text"] = "{{c1::filtered}}"; mcol.add_note(mf, mak)
mcol.db.execute("update cards set odid = did where nid = ?", mf.id)
check("a note whose only card is in a filtered deck has no checkbox", mf.id not in af.plan_subdeck_moves(mcol, "Peds", ["AnKing Step Deck"], [mf.id]))
mcol.db.execute("update cards set odid = 0 where nid = ?", mf.id); mcol.remove_notes([mf.id])
ent = rm[mn[2]]
check("target is the AnKing deck's subdeck named like the deck", ent["target"] == "AnKing Step Deck::Peds"
      and set(ent["cards"].values()) == {sub})
af.move_note_cards(mcol, ent)
check("checking moves from the old subdeck to the target",
      {mcol.get_card(c).did for c in ent["cards"]} == {int(mcol.decks.id_for_name("AnKing Step Deck::Peds"))})
check("already in the target: no checkbox", mn[2] not in af.plan_subdeck_moves(mcol, "Peds", ["AnKing Step Deck"], mn[:3]))
af.move_note_cards(mcol, ent, back=True)
check("unchecking puts them back", {mcol.get_card(c).did for c in ent["cards"]} == {sub})
# Ticked boxes join the Move to subdeck plan (together with the master-deck cards); nothing moves before that.
plan = af.plan_move(mcol, "Peds", ["AnKing Step Deck"], mn[:3])
sub_cards = set(ent["cards"])
check("unticked subdeck cards are not in the plan", not sub_cards & set(sum(plan["move"].values(), [])))
af.add_ticked(mcol, plan, [ent])
check("ticked subdeck cards are added to the plan",
      sub_cards <= set(plan["move"]["AnKing Step Deck::Peds"]) and not sub_cards & set(plan["already"]))
# Unticked master-deck boxes drop their cards from the plan (ticked ones move as before).
plan = af.plan_move(mcol, "Peds", ["AnKing Step Deck"], mn[:3])
m1 = set(rm[mn[1]]["master"])
check("master-deck cards are in the plan by default", m1 <= set(plan["move"]["AnKing Step Deck::Peds"]))
af.drop_unticked(plan, [rm[mn[1]]])
check("unticking the box takes them out of the plan", not m1 & set(sum(plan["move"].values(), [])))
only = af.plan_move(mcol, "Zzz", ["AnKing Step Deck"], mn[1:2])
af.drop_unticked(only, [rm[mn[1]]])
check("unticking the only match leaves nothing to move (no empty subdeck is made)", only["move"] == {} and only["existing"] == [])
# Several matches at once (Cram picks, a big deck): each card once, in order, and targets left empty go.
plan = {"move": {"T": [1, 2]}, "already": [7, 8, 9], "existing": []}
af.add_ticked(mcol, plan, [{"target": "T", "cards": {2: 5, 7: 5}}, {"target": "U", "cards": {8: 5}},
                           {"target": "T", "cards": {7: 5}}, {"target": "V", "cards": {}}])
check("ticking several matches adds each card once to its own target",
      plan["move"] == {"T": [1, 2, 7], "U": [8]} and plan["already"] == [9])
af.drop_unticked(plan, [{"master": [1, 2]}, {"master": []}, {"cards": {}}, {"master": [8]}])
check("unticking several matches takes them all out, and a target left empty is dropped", plan["move"] == {"T": [7]})
check("ids go into SQL in chunks, as whole numbers",
      list(af._id_chunks(range(5), 2)) == ["0,1", "2,3", "4"] and list(af._id_chunks({"7"})) == ["7"] and not list(af._id_chunks([])))
saved = os.path.join(tempfile.mkdtemp(), "new folder", "x.json")
af._write_json(saved, {"a": [1]}); af._write_json(saved, {"a": [2]})
check("a saved file is replaced whole, in a folder made if missing, with no temp file left",
      open(saved).read() == '{"a":[2]}' and os.listdir(os.path.dirname(saved)) == ["x.json"])
mcol.close()

check("no errors inside the window", not slot_errors)
for e in slot_errors:
    print("   ", e)
col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
