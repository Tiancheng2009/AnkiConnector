"""AIConnector > Find matching AnKing cards: the helpers, the match cache, the bundled matcher, and the real window
(Anki's Qt, no screen) against a real collection. The main path is offline (Find matches, then Move to subdeck,
never asking an AI); the optional Check with AI is driven with a stand-in AI that works through the match cache. Needs `pip install anki aqt==<Anki version>` and, on Linux, libegl1.
Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, sys, tempfile, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from anki.collection import Collection
from aqt.qt import (QApplication, QComboBox, QDialog, QLabel, QListWidget, QMainWindow, QObject, QPushButton,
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
cache_mod = sys.modules["claude_anki_mcp.anking_cache"]
cache_mod.PATH = os.path.join(tempfile.mkdtemp(), "anking_matches.json")  # not the repo's user_files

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
check("copy has a header and no stray tabs", af.results_tsv([("a\tb", "c", "0.50", "0.90", "Renal", "Same concept (1)")]).splitlines()
      == ["Your card\tBest AnKing match\tScore\tConcept match\tSystem\tAI check", "a b\tc\t0.50\t0.90\tRenal\tSame concept (1)"])

print("== the match cache")
cache = cache_mod.build("Pharm", "/c.anki2", [
    {"your_note": {"note_id": 1, "text": "mine A"}, "anking": [{"note_id": 11, "text": "ak 11", "score": 0.6, "system": "Renal"},
                                                              {"note_id": 12, "text": "ak 12", "score": 0.5, "system": "Renal"}]},
    {"your_note": {"note_id": 2, "text": "mine B" * 100}, "anking": [{"note_id": 11, "text": "ak 11", "score": 0.4, "system": "Renal"}]}])
check("each pair labels which note is yours and which is AnKing", cache["pairs"][0]["your_note"]["note_id"] == 1
      and cache["pairs"][0]["anking_note"]["note_id"] == 11 and [p["pair"] for p in cache["pairs"]] == [1, 2, 3])
check("text is cut short so reading it costs few tokens", len(cache["pairs"][2]["your_note"]["text"]) == cache_mod.TEXT_CHARS)
v = cache_mod.view(cache)
check("the AI's view sends each of your notes once, with its AnKing notes and pair numbers",
      v["items"][0] == {"your_note": "mine A", "anking_notes": [{"pair": 1, "anking_note": "ak 11"}, {"pair": 2, "anking_note": "ak 12"}]}
      and v["pairs_left"] == 3 and "next_offset" not in v)
check("the view is paged", cache_mod.view(cache, 0, 1)["next_offset"] == 1 and cache_mod.view(cache, 1, 1)["items"][0]["your_note"].startswith("mine B"))
r = cache_mod.prune(cache, [2, 3, 99])
check("pruning removes pairs, reports unknown numbers, isn't finished yet",
      r == {"removed": [2, 3], "unknown": [99], "pairs_left": 1, "checked": False})
check("rows show what's left; a note of yours with nothing left says so", cache_mod.rows(cache) == [
      ("mine A", "ak 11", "0.60", "", "Renal", "Not checked (1)"),
      ("mine B" * 50, "No match left after the AI check", "", "", "", "Not the same concept")])
cache_mod.prune(cache, [], done=True)
check("done marks it checked", cache["checked"] and cache_mod.rows(cache)[0][5] == "Same concept (1)")
check("kept AnKing notes, once each", cache_mod.kept_anking_ids(cache) == [11])
cache_mod.save(cache)
check("saved and loaded for the same collection only", cache_mod.load("/c.anki2") == cache and cache_mod.load("/other.anki2") is None)
os.remove(cache_mod.PATH)
check("no cache: nothing to load", cache_mod.load("/c.anki2") is None)
fresh = cache_mod.build("Pharm", "/c.anki2", [{"your_note": {"note_id": 1, "text": "a"},
                                              "anking": [{"note_id": 11, "text": "b", "score": 0.5}]}])
check("Reload headline, no AI used: the matches can be moved as they are",
      "(not checked by an AI). Move to subdeck moves them" in af.reload_text(fresh, 1))
fresh["ai_requested"] = True
check("Reload headline, AI still checking: Move moves what's left now", "The AI is checking" in af.reload_text(fresh, 1)
      and "moves what's left now" in af.reload_text(fresh, 1) and cache_mod.rows(fresh)[0][5] == "Checking... (1)")
fresh["checked"] = True
check("Reload headline, AI done", "The AI checked the matches from Pharm and kept 1 of 1 pairs" in af.reload_text(fresh, 1))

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
# The AI in the sidebar, stood in for: it gets the one-line request, then (a moment later, like a real AI using the
# Anki tools) reads the pairs from the cache and removes the ones in ai_plan["remove"].
ai_plan = {"remove": set(), "answer": True}
requests = []
def fake_ai(text, on_done):
    requests.append(text)
    on_done(True, "")
    if ai_plan["answer"]:
        QTimer.singleShot(800, lambda: ai_check(ai_plan["remove"]))
    return True
af._ask_ai = fake_ai
af._ai_name = lambda: "ChatGPT"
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
        pump(lambda: table.rowCount() == 4 and buttons["Find matches"].isEnabled())
        seen["rows"] = [[table.item(r, c).text() for c in range(4)] for r in range(table.rowCount())]
        seen["headline"] = labels()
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
check("one row per card of the deck", len(seen["rows"]) == 4)
check("the nonsense card says no close match", any(r[1] == "No close match" for r in seen["rows"]))
check("the matched AnKing note's text is shown when it's in the AnKing deck",
      any(r[1].startswith("Minimal change disease is the top cause") for r in seen["rows"]))
check("a matched note outside the AnKing deck isn't used", any(r[1] == f"AnKing note {digoxin_best} (not in your AnKing deck)"
      for r in seen["rows"]) and not any(r[1].startswith("Digoxin copy") for r in seen["rows"]))
check("headline names the best fitting systems", "Best fitting AnKing systems: Cardio (1 card), Renal (1 card)" in seen["headline"]
      and "3 of your 4 cards matched" in seen["headline"])
check("Show in Browser opens the matched AnKing notes", seen["browse"] and len(opened) == 1 and opened[0][0] == "Browser"
      and sorted(col.find_notes(opened[0][1]["search"][0])) == sorted([nephro_best, lithium_best]))
check("Copy results gives a table", seen["clip"].startswith("Your card\tBest AnKing match") and len(seen["clip"].splitlines()) == 5)
check("with Cardio ticked, matches come only from Cardio", seen["hinted_systems"] <= {"Cardio", "Unassigned"} and seen["hinted_systems"])
check("the collection was not changed by matching", col.note_count() == 8)
print("== moving matches to a subdeck")
def deck_of(nid):
    return sorted({col.decks.name(col.get_card(c).did) for c in col.get_note(nid).card_ids()})
asked = []
def ai_check(remove_anking=()):
    """Stand-in for ChatGPT/Claude: read the cache, remove the pairs whose AnKing note is in remove_anking, finish."""
    cache = cache_mod.load(col.path)
    seen["ai_saw"] = cache_mod.view(cache)
    cache_mod.prune(cache, [p["pair"] for p in cache["pairs"] if p["anking_note"]["note_id"] in remove_anking], done=True)
    cache_mod.save(cache)

def drive_move(deck, answer, remove_anking=(), ai="off"):
    """ai: "off" (no internet: Find, then Move), "button" (Check with AI; the window reloads by itself) or
    "by_hand" (the user asked their AI themselves, then clicks Reload)."""
    ai_plan.update(remove=set(remove_anking), answer=True)
    def go():
        d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
        try:
            box, table = d.findChild(QComboBox), d.findChild(QTableWidget)
            buttons = {b.text(): b for b in d.findChildren(QPushButton)}
            labels = lambda: " ".join(l.text() for l in d.findChildren(QLabel))
            pump(lambda: buttons["Find matches"].isEnabled())
            seen["hidden_before"] = buttons["Move to subdeck"].isHidden() and buttons["Check with AI"].isHidden()
            box.setCurrentText(deck)
            n_requests = len(requests)
            buttons["Find matches"].click()
            pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
            seen["find_headline"] = labels()
            seen["after_find"] = (not buttons["Move to subdeck"].isHidden(), buttons["Move to subdeck"].isEnabled(),
                                  buttons["Check with AI"].isEnabled())
            seen["ai_asked_by_find"] = len(requests) > n_requests
            if ai == "button":
                buttons["Check with AI"].click()
                seen["asking_headline"] = labels()
                pump(lambda: "The AI checked the matches" in labels(), 15)   # no clicks: it reloads by itself
            elif ai == "by_hand":
                ai_check(remove_anking)
                buttons["Reload"].click()
            pump(lambda: False, 0.2)
            seen["reload_headline"] = labels()
            seen["reload_rows"] = [[table.item(r, c).text() for c in range(6)] for r in range(table.rowCount())]
            af.ask_move = lambda text: (asked.append(text), answer)[1]
            seen["move_enabled"] = buttons["Move to subdeck"].isEnabled()
            buttons["Move to subdeck"].click()
            seen["move_after"] = buttons["Move to subdeck"].isEnabled()
            seen["move_headline"] = labels()
        finally:
            d.accept()
    QTimer.singleShot(50, go)
    af.show_window()

before = {nid: deck_of(nid) for nid in (nephro_best, lithium_best)}
drive_move("Peds", False)
check("Move to subdeck and Check with AI are hidden until Find matches is clicked", seen["hidden_before"])
check("no internet needed: right after Find, Move to subdeck is on, and the AI isn't asked",
      seen["after_find"] == (True, True, True) and not seen["ai_asked_by_find"] and not requests
      and "works offline" in seen["find_headline"])
check("it asks first, naming the new subdeck", asked and 'into "AnKing Step Deck::Peds"?' in asked[-1]
      and "Edit > Undo" in asked[-1])
check("answering No moves nothing", {nid: deck_of(nid) for nid in before} == before
      and col.decks.id_for_name("AnKing Step Deck::Peds") is None)

drive_move("Peds", True)
check("answering Yes moves the match into a new subdeck named like your deck (offline, no AI)",
      deck_of(nephro_best) == ["AnKing Step Deck::Peds"] and deck_of(lithium_best) == ["AnKing Step Deck"] and not requests)
check("the window says what moved, and the button turns off", "Moved 1 card into AnKing Step Deck::Peds" in
      seen["move_headline"] and seen["move_after"] is False)
check("one Edit > Undo step", col.undo_status().undo == af.UNDO_LABEL)

drive_move("My Step 1 deck", True, remove_anking={lithium_best}, ai="button")
check("Check with AI (optional) sends one request, with no card text", len(requests) == 1
      and 'deck "My Step 1 deck"' in requests[-1] and "anking_matches tool" in requests[-1]
      and "anking_matches_prune" in requests[-1] and "lithium" not in requests[-1].lower()
      and "Asking ChatGPT in the AI sidebar to check" in seen["asking_headline"])
check("the AI reads the pairs from the cache, each side labelled", seen["ai_saw"]["your_deck"] == "My Step 1 deck"
      and all("your_note" in i and "anking_notes" in i for i in seen["ai_saw"]["items"]))
check("once the AI is done, the window reloads by itself", "The AI checked the matches from My Step 1 deck"
      in seen["reload_headline"] and any(r[5] == "Not the same concept" for r in seen["reload_rows"]))
check("a match the AI removed is never moved", deck_of(lithium_best) == ["AnKing Step Deck"]
      and "Nothing to move." in seen["move_headline"])

drive_move("My Step 1 deck", True)
check("overlapping deck: the card already in a subdeck stays where it is", deck_of(nephro_best) == ["AnKing Step Deck::Peds"])
check("overlapping deck: the new match moves, with all its cards",
      deck_of(lithium_best) == ["AnKing Step Deck::My Step 1 deck"] and len(col.get_note(lithium_best).card_ids()) == 2)
check("it says which cards stay", "1 card is already in a subdeck of the AnKing deck" in asked[-1]
      and "already in a subdeck" in seen["move_headline"])
check("cards outside the AnKing deck are never moved", deck_of(digoxin_best) == ["Someone else's copy"])
check("your own decks are never touched", {col.decks.name(col.get_card(c).did) for nid in col.find_notes('"deck:My Step 1 deck"')
      for c in col.get_note(nid).card_ids()} == {"My Step 1 deck"})

drive_move("My Step 1 deck", True, ai="by_hand")
check("Reload by hand still works (and nothing new: nothing to move)", "The AI checked the matches" in seen["reload_headline"]
      and "Nothing to move." in seen["move_headline"]
      and deck_of(lithium_best) == ["AnKing Step Deck::My Step 1 deck"])

col.undo()
check("undo puts the cards back", deck_of(lithium_best) == ["AnKing Step Deck"]
      and col.decks.id_for_name("AnKing Step Deck::My Step 1 deck") is None
      and deck_of(nephro_best) == ["AnKing Step Deck::Peds"])
af.ask_move = None

print("== the AI sidebar can't send the request")
af._ask_ai = lambda text, on_done: (on_done(False, "Finish signing in to ChatGPT here, then click Find matches again."), True)[1]
def drive_unsent():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        box, table = d.findChild(QComboBox), d.findChild(QTableWidget)
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        pump(lambda: buttons["Find matches"].isEnabled())
        box.setCurrentText("Peds")
        buttons["Find matches"].click()
        pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
        buttons["Check with AI"].click()
        seen["unsent"] = " ".join(l.text() for l in d.findChildren(QLabel))
        seen["unsent_buttons"] = (buttons["Check with AI"].isEnabled(), buttons["Move to subdeck"].isEnabled())
    finally:
        d.accept()
QTimer.singleShot(50, drive_unsent)
af.show_window()
check("it says why and what to ask the AI by hand", "Couldn't ask ChatGPT in the AI sidebar: Finish signing in" in seen["unsent"]
      and '"Check my AnKing matches"' in seen["unsent"])
check("and Move to subdeck still works without it; Check with AI can be tried again", seen["unsent_buttons"] == (True, True)
      and "Move to subdeck works without it" in seen["unsent"])
af._ask_ai = fake_ai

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
check("no errors inside the window", not slot_errors)
for e in slot_errors:
    print("   ", e)
col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
