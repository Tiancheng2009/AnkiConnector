"""AIConnector > Find matching AnKing cards: the helpers, the bundled matcher, and the real window (Anki's Qt, no
screen) against a real collection. Needs `pip install anki aqt==<Anki version>` and, on Linux, libegl1.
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

print("== helpers")
names = ["AnKing Step Deck", "AnKing Step Deck::Cardio", "ankingmed", "AnKing::Renal", "My AnKing notes",
         "Pharm::AnKing extras", "Default", "bio::Cells"]
check("the AnKing deck (any of its download names, any case) and its subdecks are left out of the picker",
      af.deck_choices(names) == ["bio::Cells", "Default", "My AnKing notes", "Pharm::AnKing extras"])
check("the AnKing deck is found under each download name", af.anking_decks(names) == ["AnKing Step Deck", "ankingmed"])
check("no AnKing deck: nothing to match to", af.anking_decks(["Default", "My AnKing notes"]) == [])
check("cloze note: matches its Text field", af.note_text([("Text", "{{c1::Digoxin}} x"), ("Extra", "e")]) == "{{c1::Digoxin}} x")
check("basic note: Front plus Back", af.note_text([("Front", "Q?"), ("Back", "A")]) == "Q? A")
check("other note types: first two fields", af.note_text([("Term", "t"), ("Def", "d"), ("X", "x")]) == "t d")
check("plain text for the table", af.plain("<b>{{c1::Lithium::drug}}</b>&nbsp;causes") == "Lithium causes")
check("copy has a header and no stray tabs", af.results_tsv([("a\tb", "c", "0.50", "Renal")]).splitlines()
      == ["Your card\tBest AnKing match\tScore\tSystem", "a b\tc\t0.50\tRenal"])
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
ak = col.decks.id("AnKing Step Deck::Renal")
# One AnKing note with the id the matcher returns for the nephrotic card, so the Browser button has something to open.
nephro_best = found["results"][1]["matches"][0]["note_id"]
n = col.new_note(cloze); n["Text"] = "{{c1::Minimal change disease}} is the top cause of nephrotic syndrome in kids"
col.add_note(n, ak)
col.db.execute("update notes set id=? where id=?", nephro_best, n.id)
col.db.execute("update cards set nid=? where nid=?", nephro_best, n.id)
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
        box.setCurrentText("My Step 1 deck")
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
        seen["hinted_systems"] = {table.item(r, 3).text() for r in range(4)} - {""}
    finally:
        d.accept()

QTimer.singleShot(50, drive)
af.show_window()

check("window title", seen.get("title") == "AIConnector: Find matching AnKing cards")
check("deck list leaves out the AnKing deck", "My Step 1 deck" in seen["decks"] and not any("AnKing" in x for x in seen["decks"]))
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
check("Show in Browser opens the matched AnKing note", seen["browse"] and len(opened) == 1 and opened[0][0] == "Browser"
      and list(col.find_notes(opened[0][1]["search"][0])) == [nephro_best])
check("Copy results gives a table", seen["clip"].startswith("Your card\tBest AnKing match") and len(seen["clip"].splitlines()) == 5)
check("with Cardio ticked, matches come only from Cardio", seen["hinted_systems"] <= {"Cardio", "Unassigned"} and seen["hinted_systems"])
check("the collection was not changed by matching", col.note_count() == 6)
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
