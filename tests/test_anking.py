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
check("two decks' notes are combined once each, first deck's first",
      af.combined_note_ids([3, 1, 2], [2, 5, 1, 4]) == [3, 1, 2, 5, 4] and af.combined_note_ids([1], []) == [1])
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
check("copy has a header and no stray tabs", af.results_tsv([("a\tb", "c", "0.50", "0.90", "Renal")]).splitlines()
      == ["Your card\tBest AnKing match\tScore\tConcept match\tSystem", "a b\tc\t0.50\t0.90\tRenal"])

check("summary for an empty deck", "no cards" in af.summary_text([], 0, 0, 0, 0))

print("== the bundled matcher")
cards = ["{{c1::Digoxin}} inhibits the Na+/K+ ATPase, increasing intracellular {{c2::calcium}}",
         "Nephrotic syndrome in children is most commonly due to {{c1::minimal change disease}}",
         "{{c1::Lithium}} can cause nephrogenic diabetes insipidus",
         "The best way to pick a study schedule is to ask a friend"]
t = time.time(); systems = af.load_index().list_systems(); load_s = time.time() - t
check(f"index loads quickly ({load_s:.2f}s) and lists the 14 systems", len(systems) == 14 and load_s < 5)
found = af.find_matches(cards, None)
sel = found["selection"]
check("auto mode: the nonsense card has no match, the others do", sel["unmatched"] == [3] and all(sel["per_card"][:3]))
check("auto mode: fitting systems are counted per matched card",
      dict(found["best_systems"]) == {"Cardio": 1, "Renal": 1, "Endocrine": 1})
hinted = af.find_matches(cards[:1], ["Cardio"])
check("hint limits the search to the ticked system", hinted["results"][0]["systems"] == ["Cardio"]
      and all(m["system"] in ("Cardio", "Unassigned") for m in hinted["results"][0]["matches"]))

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
opened = []
aqt.dialogs = types.SimpleNamespace(open=lambda name, parent, **kw: opened.append((name, kw)))

def pump(until, seconds=20):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.processEvents(); time.sleep(0.02)

seen = {}
def drive():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        box, hints, table = d.findChild(QComboBox), d.findChild(QListWidget), d.findChild(QTableWidget)
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        seen["title"] = d.windowTitle()
        seen["decks"] = [box.itemText(i) for i in range(box.count())]
        seen["target"] = " ".join(l.text() for l in d.findChildren(QLabel))
        pump(lambda: buttons["Find matches"].isEnabled())
        seen["hints"] = [hints.item(i).data(Qt.ItemDataRole.UserRole) for i in range(hints.count())]
        seen["checkable"] = all(hints.item(i).flags() & Qt.ItemFlag.ItemIsUserCheckable for i in range(hints.count()))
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
        seen["count"] = "4 notes" in labels()
        buttons["Find matches"].click()
        pump(lambda: table.rowCount() >= 4 and buttons["Find matches"].isEnabled())
        seen["rows"] = [[table.item(r, c).text() for c in range(4)] for r in range(table.rowCount())]
        seen["nrows"] = table.rowCount()
        seen["headline"] = labels()
        # Show in Browser and Copy results are tucked away: Advanced > tick the box to show them.
        from aqt.qt import QToolButton, QWidget
        adv, panel = d.findChild(QToolButton, "advanced"), d.findChild(QWidget, "advanced_panel")
        extra = d.findChild(QCheckBox, "extra_buttons")
        seen["extras_hidden"] = buttons["Show in Browser"].isHidden() and buttons["Copy results"].isHidden()
        seen["advanced_folded"] = panel.isHidden() and not extra.isChecked()
        adv.click(); app.processEvents()
        seen["advanced_open"] = not panel.isHidden()
        extra.setChecked(True); app.processEvents()
        seen["extras_shown"] = not buttons["Show in Browser"].isHidden() and not buttons["Copy results"].isHidden()
        seen["browse"] = buttons["Show in Browser"].isEnabled()
        buttons["Show in Browser"].click()
        buttons["Copy results"].click()
        seen["clip"] = QApplication.clipboard().text()
        # With a hint ticked, only that system is searched.
        for i in range(hints.count()):
            if hints.item(i).data(Qt.ItemDataRole.UserRole) == "Cardio":
                hints.item(i).setCheckState(Qt.CheckState.Checked)
        buttons["Find matches"].click()
        pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() == 4)
        seen["hinted_systems"] = {table.item(r, 4).text() for r in range(4)} - {""}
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
check("hint list: the 14 systems, each tickable", len(seen["hints"]) == 14 and "Cardio" in seen["hints"] and seen["checkable"])
check("shows how many notes the deck has", seen["count"])
check("every card of the deck has a row (a card with several matches has one row per match)",
      sum(1 for r in seen["rows"] if r[0]) == 4 and len(seen["rows"]) >= 4)
check("rows with a blank card cell are extra matches of the card above, each with its own AnKing note",
      all(r[1] and r[1] != "No close match" for r in seen["rows"] if not r[0]) and seen["rows"][0][0] != "")
check("the nonsense card says no close match", any(r[1] == "No close match" for r in seen["rows"]))
check("the matched AnKing note's text is shown when it's in the AnKing deck",
      any(r[1].startswith("Minimal change disease is the top cause") for r in seen["rows"]))
check("a matched note outside the AnKing deck isn't used", any(r[1] == f"AnKing note {digoxin_best} (not in your AnKing deck)"
      for r in seen["rows"]) and not any(r[1].startswith("Digoxin copy") for r in seen["rows"]))
check("headline names the best fitting systems", "Top systems: Cardio (1), Renal (1)" in seen["headline"]
      and "3 of 4 cards matched" in seen["headline"])
check("Show in Browser and Copy results are hidden by default", seen["extras_hidden"] and seen["advanced_folded"])
check("Advanced unfolds; its checkbox shows Show in Browser and Copy results",
      seen["advanced_open"] and seen["extras_shown"])
check("Show in Browser opens the matched AnKing notes", seen["browse"] and len(opened) == 1 and opened[0][0] == "Browser"
      and sorted(col.find_notes(opened[0][1]["search"][0])) == sorted([nephro_best, lithium_best]))
check("Copy results gives a table", seen["clip"].startswith("Your card\tBest AnKing match") and len(seen["clip"].splitlines()) == seen["nrows"] + 1)
check("with Cardio ticked, matches come only from Cardio", seen["hinted_systems"] <= {"Cardio", "Unassigned"} and seen["hinted_systems"])
check("the collection was not changed by matching", col.note_count() == 8)
print("== moving matches to a subdeck")
def deck_of(nid):
    return sorted({col.decks.name(col.get_card(c).did) for c in col.get_note(nid).card_ids()})
asked = []

def drive_move(deck, answer):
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
check("right after Find, Move to subdeck is on", seen["after_find"] == (True, True) and 'Click Move to subdeck to put them in "AnKing Step Deck::' in seen["find_headline"])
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

drive_move("My Step 1 deck", True)
check("overlapping deck: the card already in a subdeck stays where it is", deck_of(nephro_best) == ["AnKing Step Deck::Peds"])
check("overlapping deck: the new match moves, with all its cards",
      deck_of(lithium_best) == ["AnKing Step Deck::My Step 1 deck"] and len(col.get_note(lithium_best).card_ids()) == 2)
check("it says which cards stay", "1 card is already in a subdeck and stays there" in asked[-1]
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

print("== per-row checkbox in the window")
def drive_checkbox():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        box, table = d.findChild(QComboBox), d.findChild(QTableWidget)
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        pump(lambda: buttons["Find matches"].isEnabled())
        box.setCurrentText("My Step 1 deck")
        buttons["Find matches"].click()
        pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
        c = len(af.COLUMNS)
        seen["header"] = table.horizontalHeaderItem(c).text()
        rows = {}
        for r in range(table.rowCount()):
            it = table.item(r, c)
            rows[r] = (table.item(r, 1).text(), bool(it.flags() & Qt.ItemFlag.ItemIsUserCheckable), it.checkState())
        seen["cb_rows"] = rows
        r = next(r for r, v in rows.items() if v[1] and v[0].startswith("Minimal change disease"))
        seen["cb_before"] = deck_of(nephro_best)
        table.item(r, c).setCheckState(Qt.CheckState.Checked); app.processEvents()
        seen["cb_ticked"] = deck_of(nephro_best)
        table.item(r, c).setCheckState(Qt.CheckState.Unchecked); app.processEvents()
        seen["cb_unticked"] = deck_of(nephro_best)
        table.item(r, c).setCheckState(Qt.CheckState.Checked); app.processEvents()
        af.ask_move = lambda text: True
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        buttons["Move to subdeck"].click(); app.processEvents()
        af.ask_move = None
        seen["cb_moved"] = deck_of(nephro_best)
    finally:
        d.accept()
QTimer.singleShot(50, drive_checkbox)
af.show_window()
boxes = [v for v in seen["cb_rows"].values() if v[1] and v[0].startswith("Minimal change disease")]
others_cb = [v for v in seen["cb_rows"].values() if v[0] and not v[0].startswith("Minimal change disease")
             and not v[0].startswith(("No close match", "No AnKing match", "AnKing note "))]
check("the checkbox column exists", seen["header"] == "Move to subdeck")
check("the match already in a subdeck gets a checkbox, unchecked", len(boxes) == 1
      and boxes[0][2] == Qt.CheckState.Unchecked)
check("every other matched row (master deck) gets a checkbox too, ticked", bool(others_cb)
      and all(v[1] and v[2] == Qt.CheckState.Checked for v in others_cb))
check("ticking moves nothing by itself", seen["cb_before"] == seen["cb_ticked"] == ["AnKing Step Deck::Peds"])
check("unticking moves nothing either", seen["cb_unticked"] == ["AnKing Step Deck::Peds"])
check("Move to subdeck moves the ticked card from its old subdeck to the target",
      seen["cb_moved"] == ["AnKing Step Deck::My Step 1 deck"])

print("== a second deck to match from")
def drive_second():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        first, second = d.findChildren(QComboBox)[:2]
        table = d.findChild(QTableWidget)
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        use2 = next(c for c in d.findChildren(QCheckBox) if c.text().startswith("Also match a second deck"))
        pump(lambda: buttons["Find matches"].isEnabled())
        seen["s_off"] = not second.isEnabled() and not use2.isChecked()
        first.setCurrentText("Peds::Renal")            # empty deck: nothing to match on its own
        use2.setChecked(True); second.setCurrentText("My Step 1 deck"); app.processEvents()
        seen["s_on"] = second.isEnabled()
        buttons["Find matches"].click()
        pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
        seen["s_cards"] = sum(1 for r in range(table.rowCount()) if table.item(r, 0).text())
        c = len(af.COLUMNS)
        r = next(r for r in range(table.rowCount())
                 if table.item(r, c).flags() & Qt.ItemFlag.ItemIsUserCheckable)
        seen["s_before"] = deck_of(nephro_best)
        table.item(r, c).setCheckState(Qt.CheckState.Checked); app.processEvents()
        seen["s_ticked"] = deck_of(nephro_best)
        af.ask_move = lambda text: True
        buttons["Move to subdeck"].click(); app.processEvents()
        af.ask_move = None
        seen["s_moved"] = deck_of(nephro_best)
        use2.setChecked(False); app.processEvents()
        seen["s_off_again"] = not second.isEnabled()
    finally:
        d.accept()
QTimer.singleShot(50, drive_second)
af.show_window()
check("the second deck picker is off until its box is ticked, then on", seen["s_off"] and seen["s_on"])
check("with a second deck, its cards are matched too", seen["s_cards"] == 4)
check("with a second deck, ticking alone moves nothing", seen["s_ticked"] == seen["s_before"])
check("the subdeck is still named after the first deck", seen["s_moved"] == ["AnKing Step Deck::Peds::Renal"])
check("unticking the box turns the second picker off again", seen["s_off_again"])

print("== no AnKing deck downloaded")
col.decks.remove([col.decks.id_for_name("AnKing Step Deck")])
def drive_none():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        hints = d.findChild(QListWidget)
        pump(lambda: hints.isEnabled())
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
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
      and "A new subdeck will be created" in af.move_text(fresh) and 'into "AnKing Step Deck::Pharm"?' in af.move_text(fresh))
check("... and moving creates it", af.execute_move(mcol, fresh) == 1 and mcol.decks.id_for_name("AnKing Step Deck::Pharm"))
before_names = {d.name for d in mcol.decks.all_names_and_ids()}
existing_id = int(mcol.decks.id_for_name("AnKing Step Deck::Pharm"))
again = af.plan_move(mcol, "Pharm", ["AnKing Step Deck"], mn[1:2])
check("the subdeck exists now: the prompt says the cards are added to it", again["existing"] == ["AnKing Step Deck::Pharm"]
      and "That subdeck already exists, so the cards are added to it." in af.move_text(again))
moved = af.execute_move(mcol, again)
check("moving puts the cards in that same deck and makes no other deck",
      moved == 1 and {d.name for d in mcol.decks.all_names_and_ids()} == before_names
      and {mcol.get_card(c).did for c in mcol.get_note(mn[1]).card_ids()} == {existing_id})
check("the headline says no new deck was made", "already existed; no new deck was made" in af.done_text(moved, again))
# Anki ignores letter case: a subdeck typed differently counts as the same one.
low = int(mcol.decks.id("AnKing Step Deck::pharm"))
check("a differently-cased name is the same deck (no duplicate)", low == existing_id
      and "AnKing Step Deck::pharm" not in {d.name for d in mcol.decks.all_names_and_ids()} - {"AnKing Step Deck::Pharm"})
other = af.plan_move(mcol, "Peds", ["AnKing Step Deck"], mn[2:3])
check("a mix of existing and new subdecks is described",
      "New subdecks" not in af.move_text(other) and "A new subdeck will be created" in af.move_text(other))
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
mcol.close()

check("no errors inside the window", not slot_errors)
for e in slot_errors:
    print("   ", e)
col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
