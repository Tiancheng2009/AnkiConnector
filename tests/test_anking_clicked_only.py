"""Find matching AnKing cards > Move to subdeck changes the suspension of only the notes of yours you clicked: a note
whose AnKing match you selected is suspended, a green note is unsuspended, every other card keeps its state. In
particular a match hidden because it is already in the target subdeck (from an earlier move) never suspends a note of
yours: its row isn't shown, so it can't be unselected. With nothing selected nothing changes; answering No (Cancel)
changes nothing either. The real window (Anki's Qt, no screen) against a real collection, matcher stood in for.
Needs `pip install anki aqt==<Anki version>` and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, sys, tempfile, time, types
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from anki.collection import Collection
from aqt.qt import QApplication, QComboBox, QDialog, QMainWindow, QObject, QPushButton, QTableWidget, QTimer, pyqtSignal
app = QApplication.instance() or QApplication(["test"])
def pump(until, seconds=20):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.processEvents(); time.sleep(0.01)
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.anking_finder", os.path.join(ROOT, "anking_finder.py"))
af = importlib.util.module_from_spec(spec); sys.modules[spec.name] = af; spec.loader.exec_module(af)
af.SNAPSHOT_FILE = os.path.join(tempfile.mkdtemp(), "u", "s.json"); af.KEEP_FILE = os.path.join(tempfile.mkdtemp(), "k.json")
col = Collection(os.path.join(tempfile.mkdtemp(), "c.anki2"))
basic = col.models.by_name("Basic")
top, tgt, mine = col.decks.id("AnKing Step Deck"), col.decks.id("AnKing Step Deck::Mine"), col.decks.id("Mine")
def add(deck, front):
    n = col.new_note(basic); n["Front"] = front; n["Back"] = "b"; col.add_note(n, deck); return n.id
X = add(tgt, "AnKing X")   # moved into the target subdeck by an earlier Move to subdeck
Y = add(top, "AnKing Y")   # in the master deck
Z = add(top, "AnKing Z")   # in the master deck
m0, m1, m2, m3 = (add(mine, f"mine {i}") for i in range(4))
# m0: only X (hidden: already in the subdeck). m1: Y, and X weakly (hidden). m2: Z. m3: no match, suspended on purpose.
SCORES = [[(X, 0.90)], [(Y, 0.80), (X, 0.30)], [(Z, 0.70)], []]
col.sched.suspend_cards(list(col.get_note(m2).card_ids()) + list(col.get_note(m3).card_ids()))
# The deck's notes come in Anki's order, not the order added: the stand-in matcher goes by each card's text.
def fake_sapbert(texts, *a, min_score=None, **k):
    res = [{"matches": [{"note_id": n, "score": sc, "system": "Cardio"}
                        for n, sc in SCORES[int(t.split("mine ")[1].split()[0])]]} for t in texts]
    return af.reselect({"results": res, "concept_scores": {}, "concept_dropped": 0, "concept_unmatched": [],
                        "engine": "sapbert", "seconds": 1}, min_score)
af.sapbert_matches = fake_sapbert
af._sapbert_service = lambda: (lambda: ("https://x", "k"))
af._anking_all = lambda c, ids: {X: "AnKing X", Y: "AnKing Y", Z: "AnKing Z"}
af.load_index = lambda: None
class Inv(QObject):
    call = pyqtSignal(object)
    def __init__(self): super().__init__(); self.call.connect(lambda f: f())
inv = Inv()
mw = QMainWindow(); mw.col = col; aqt.mw = mw
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: inv.call.emit(f))
def _timer(delay, func, repeat, *a, **k):
    t = QTimer(app); t.setSingleShot(not repeat); t.timeout.connect(func); t.start(delay); return t
mw.progress = types.SimpleNamespace(timer=_timer)
ok = fail = 0
def check(label, cond, extra=""):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label + (f"  [{extra}]" if not cond and extra != "" else ""))

queues = lambda: {c: col.get_card(c).queue for c in col.db.list("select id from cards")}
start = queues()
seen = {}
def drive():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        table = d.findChild(QTableWidget); b = {x.text(): x for x in d.findChildren(QPushButton)}
        d.findChild(QComboBox).setCurrentText("Mine")
        pump(lambda: b["Find matches"].isEnabled()); b["Find matches"].click()
        pump(lambda: b["Find matches"].isEnabled() and table.rowCount() > 0)
        seen["rows"] = [table.item(r, 1).text() for r in range(table.rowCount())]
        asked = []
        af.ask_move = lambda t: (asked.append(t), True)[1]
        b["Move to subdeck"].click(); app.processEvents()           # nothing selected
        seen["asked_none"], seen["after_none"] = list(asked), queues()
        y_row = seen["rows"].index("AnKing Y")
        table.cellClicked.emit(y_row, 1); app.processEvents()      # select Y (for mine 1)
        asked.clear()
        af.ask_move = lambda t: (asked.append(t), False)[1]         # answer No
        b["Move to subdeck"].click(); app.processEvents()
        seen["asked_cancel"], seen["after_cancel"] = list(asked), queues()
        asked.clear()
        af.ask_move = lambda t: (asked.append(t), True)[1]          # answer Yes
        b["Move to subdeck"].click(); app.processEvents()
        seen["asked_yes"], seen["after_yes"] = list(asked), queues()
    finally:
        af.ask_move = None
        d.accept()
QTimer.singleShot(50, drive); af.show_window()

cids = lambda n: list(col.get_note(n).card_ids())
check("the match already in the subdeck (X) gets no row", "AnKing X" not in seen.get("rows", []), seen.get("rows"))
check("nothing selected: Move to subdeck asks nothing and changes nothing",
      seen.get("asked_none") == [] and seen.get("after_none") == start, seen.get("asked_none"))
check("answering No after selecting Y changes nothing", len(seen.get("asked_cancel", [])) == 1
      and seen.get("after_cancel") == start)
q = seen.get("after_yes", {})
check("Yes: mine 1, whose selected match Y moves, is suspended", all(q.get(c) == -1 for c in cids(m1)))
check("mine 0, matched only by X already in the subdeck (not selected), keeps its state",
      all(q.get(c) == start[c] for c in cids(m0)))
check("mine 2, whose match Z you didn't select, stays suspended (not unsuspended)", all(q.get(c) == -1 for c in cids(m2)))
check("mine 3, with no match, stays suspended (not unsuspended)", all(q.get(c) == -1 for c in cids(m3)))
check("the question asks to suspend 1 card and to unsuspend nothing", seen.get("asked_yes")
      and "suspend 1 matched card of yours" in seen["asked_yes"][0].lower()
      and "unsuspend 1" not in seen["asked_yes"][0].lower() and "other card" not in seen["asked_yes"][0])
check("Y moved into the subdeck, Z stayed in the master deck",
      col.decks.name(col.get_card(cids(Y)[0]).did) == "AnKing Step Deck::Mine"
      and col.decks.name(col.get_card(cids(Z)[0]).did) == "AnKing Step Deck")
col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
