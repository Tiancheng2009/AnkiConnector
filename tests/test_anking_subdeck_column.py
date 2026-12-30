"""Find matching AnKing cards: the Subdeck column. For each AnKing match whose cards sit in a subdeck under the AnKing
deck, it shows only the last 3 levels of that deck name (lowest deck, parent, grandparent); several decks are joined
with ", "; a card in a filtered deck counts in its home deck; a note only directly in the AnKing deck gets a blank cell.
Checks short_deck_name and subdeck_names against a real collection, then the real window (Anki's Qt, no screen) with the
matcher stood in for. Needs `pip install anki aqt==<Anki version>` and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, sys, tempfile, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.anking_finder", os.path.join(ROOT, "anking_finder.py"))
af = importlib.util.module_from_spec(spec); sys.modules[spec.name] = af
try:
    spec.loader.exec_module(af)
    from anki.collection import Collection
except ImportError as e:
    print(f"SKIP: {e}"); sys.exit(0)
af.SNAPSHOT_FILE = os.path.join(tempfile.mkdtemp(), "user_files", "anking_last_move.json")

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

print("== short_deck_name")
check("a deep name keeps its last 3 levels", af.short_deck_name("A::B::C::D::E") == "C::D::E")
check("exactly 3 levels is kept whole", af.short_deck_name("A::B::C") == "A::B::C")
check("2 levels is kept whole", af.short_deck_name("AnKing Step Deck::Pharm") == "AnKing Step Deck::Pharm")
check("a single name is itself", af.short_deck_name("Solo") == "Solo")
check("levels can be changed", af.short_deck_name("A::B::C::D", levels=2) == "C::D"
      and af.short_deck_name("A::B::C::D", levels=1) == "D")
check("the default is SUBDECK_LEVELS = 3", af.SUBDECK_LEVELS == 3)

print("== subdeck_names")
col = Collection(os.path.join(tempfile.mkdtemp(), "c.anki2"))
basic = col.models.by_name("Basic")
TOP = "AnKing Step Deck"
top = col.decks.id(TOP)
deep_name = f"{TOP}::Step 1::Cardio::Drugs::Beta blockers"
deep = col.decks.id(deep_name)
pharm = col.decks.id(f"{TOP}::Pharm")
renal = col.decks.id(f"{TOP}::Renal")
mine = col.decks.id("Mine")
def add(deck, front, model=basic):
    n = col.new_note(model); n["Front"] = front; n["Back"] = "b"; col.add_note(n, deck); return n.id
D = add(deep, "AnKing deep")          # deep subdeck -> last 3 levels
P = add(pharm, "AnKing pharm")        # shallow subdeck -> kept whole
M = add(top, "AnKing master")         # directly in the AnKing deck -> left out
F = add(pharm, "AnKing filtered")     # its card moved into a filtered deck: still counts in Pharm
# a note with two cards in two subdecks: both decks, joined with ", "
two = col.models.by_name("Basic (and reversed card)")
T = add(pharm, "AnKing two decks", two)
t_cards = col.get_note(T).card_ids()
col.set_deck([t_cards[1]], renal)
# a note with a card in the master deck and one in a subdeck: only the subdeck shows
H = add(top, "AnKing half", two)
col.set_deck([col.get_note(H).card_ids()[1]], deep)
X = add(mine, "not AnKing")           # outside the AnKing deck: left out

fid = col.decks.new_filtered("Cram")
fdeck = col.decks.get(fid)
fdeck["terms"] = [[f"nid:{F}", 100, 0]]
col.decks.save(fdeck)
col.sched.rebuild_filtered_deck(fid)
f_card = col.get_card(col.get_note(F).card_ids()[0])
check("setup: the filtered note's card sits in the filtered deck, home Pharm",
      f_card.did == fid and f_card.odid == pharm)

got = af.subdeck_names(col, [TOP], [D, P, M, F, T, H, X])
check("deep subdeck shows only the last 3 levels", got.get(D) == "Cardio::Drugs::Beta blockers")
check("shallow 'AnKing Step Deck::Pharm' is kept whole", got.get(P) == f"{TOP}::Pharm")
check("a note only directly in the AnKing deck is left out", M not in got)
check("a card in a filtered deck counts in its home deck", got.get(F) == f"{TOP}::Pharm")
check("a note in two subdecks lists both, joined with ', '", got.get(T) == f"{TOP}::Pharm, {TOP}::Renal")
check("a note half in the master deck shows only its subdeck", got.get(H) == "Cardio::Drugs::Beta blockers")
check("a note outside the AnKing deck is left out", X not in got)
check("only the asked-for notes come back", set(got) == {D, P, F, T, H})
check("no notes, no names", af.subdeck_names(col, [TOP], []) == {})
check("no AnKing deck found, no names", af.subdeck_names(col, ["No Such Deck"], [D, P]) == {})
check("no AnKing decks given, no names", af.subdeck_names(col, [], [D, P]) == {})
many = [D] + list(range(10**12, 10**12 + 1200))  # more ids than one 500-id chunk, unknown ids ignored
check("more than 500 notes are looked up in chunks", af.subdeck_names(col, [TOP], many + [P]) ==
      {D: "Cardio::Drugs::Beta blockers", P: f"{TOP}::Pharm"})

print("== the column")
check("Subdeck is the 3rd column", af.COLUMNS[:3] == ["Your card", "Best AnKing match", "Subdeck"]
      and len(af.COLUMNS) == 6)
check("the Subdeck column has a header tooltip", "Subdeck" in af.COLUMN_TIPS and af.COLUMN_TIPS["Subdeck"])

print("== the window")
try:
    import aqt
    from aqt.qt import QApplication, QComboBox, QDialog, QMainWindow, QObject, QPushButton, QTableWidget, QTimer, pyqtSignal
except ImportError as e:
    print(f"SKIP window part: {e}")
    print(f"{ok} passed, {fail} failed"); sys.exit(1 if fail else 0)

app = QApplication.instance() or QApplication(["test"])
def pump(until, seconds=20):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.processEvents(); time.sleep(0.01)
    return until()

yours = [add(mine, f"mine {i}") for i in range(3)]
# mine 0 -> D, M; mine 1 -> T; mine 2 -> P
SCORES = [[(D, 0.90), (M, 0.80)], [(T, 0.85)], [(P, 0.70)]]
TEXT = {D: "AnKing deep", M: "AnKing master", T: "AnKing two decks", P: "AnKing pharm"}
res = [{"matches": [{"note_id": n, "score": s, "system": "Cardio"} for n, s in row]} for row in SCORES]
def fake_sapbert(texts, lookup, service, progress=None, min_score=None, **kw):
    return af.reselect({"results": res, "concept_scores": {}, "concept_dropped": 0, "concept_unmatched": [],
                        "engine": "sapbert", "seconds": 1}, min_score)
af.sapbert_matches = fake_sapbert
af._sapbert_service = lambda: (lambda: ("https://sapbert.example", "k"))
af._anking_all = lambda c, ids: dict(TEXT)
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
def drive():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        table = d.findChild(QTableWidget)
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        d.findChild(QComboBox).setCurrentText("Mine")
        pump(lambda: buttons["Find matches"].isEnabled())
        buttons["Find matches"].click()
        pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
        seen["columns"] = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]
        seen["header_tip"] = table.horizontalHeaderItem(2).toolTip()
        seen["rows"] = {table.item(r, 1).text(): (table.item(r, 2).text(), table.item(r, 2).toolTip(),
                                                   table.item(r, 3).text())
                        for r in range(table.rowCount())}
    finally:
        d.accept()

QTimer.singleShot(50, drive)
af.show_window()

rows = seen.get("rows", {})
check("the table's headers are COLUMNS (Score reads Match chance online), Subdeck 3rd",
      seen.get("columns") in (af.COLUMNS, [af.SCORE_HEADER["sapbert"] if c == "Score" else c for c in af.COLUMNS])
      and af.COLUMNS[2] == "Subdeck")
check("the Subdeck header explains the column", "subdeck" in seen.get("header_tip", "").lower())
check("deep match: the Subdeck cell shows the last 3 levels",
      rows.get("AnKing deep", ("",))[0] == "Cardio::Drugs::Beta blockers")
check("shallow match: the Subdeck cell shows 'AnKing Step Deck::Pharm'",
      rows.get("AnKing pharm", ("",))[0] == f"{TOP}::Pharm")
check("two-deck match: both decks in the cell", rows.get("AnKing two decks", ("",))[0] == f"{TOP}::Pharm, {TOP}::Renal")
check("master-deck match: the Subdeck cell is blank", "AnKing master" in rows and rows["AnKing master"][0] == "")
check("the Score moved to the 4th column", rows.get("AnKing deep", ("", "", ""))[2] == "0.90")

print(f"{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
