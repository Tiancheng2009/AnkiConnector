"""Find matching AnKing cards: cancelling leaves everything alone. Whatever the user does in the window (Find matches,
clicking matches, Cram picks, keeping a note green), if they then cancel (No / Esc on the Move to subdeck question,
Close or the window's X, closing it while matching still runs, No on Revert last AnKing subdeck move), NOTHING in the
collection changes: no AnKing card moves, none is suspended or unsuspended, no subdeck is created, and nothing of the
user's own deck changes either. The last move's revert snapshot is left as it was. And a move that fails partway is
put back completely, so a move that doesn't finish also changes nothing. The real window (Anki's Qt, no screen)
against a real collection, with the matcher stood in for. Needs `pip install anki aqt==<Anki version>` and, on Linux,
libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, sys, tempfile, threading, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from anki.collection import Collection
from aqt.qt import (QApplication, QComboBox, QDialog, QLabel, QMainWindow, QMessageBox, QObject, QPushButton,
                    QTableWidget, QTimer, pyqtSignal)

app = QApplication.instance() or QApplication(["test"])
# A step that breaks inside a window callback leaves the modal window open and would hang the run: fail instead.
_watchdog = threading.Timer(300, lambda: (print("FAIL the suite hung (a window was left open); stopping", flush=True),
                                          os._exit(1)))
_watchdog.daemon = True; _watchdog.start()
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
af.anking_feedback.append = lambda *a, **k: None                                 # no feedback file either

col = Collection(os.path.join(tempfile.mkdtemp(), "c.anki2"))
basic = col.models.by_name("Basic")
reverse = col.models.by_name("Basic (and reversed card)")
top, mine_deck = col.decks.id("AnKing Step Deck"), col.decks.id("Mine")
other_sub = col.decks.id("AnKing Step Deck::Other")
def add(model, deck, front):
    n = col.new_note(model); n["Front"] = front; n["Back"] = "b"; col.add_note(n, deck); return n.id
cids = lambda n: list(col.get_note(n).card_ids())
A = add(basic, top, "AnKing A")             # active, directly in the AnKing deck
B = add(reverse, top, "AnKing B")           # suspended AnKing cards: must stay suspended
C = add(basic, top, "AnKing C")             # buried AnKing card: must stay buried
D = add(basic, other_sub, "AnKing D")       # already in another AnKing subdeck
M0 = add(basic, mine_deck, "mine zero")     # matches A and B
M1 = add(reverse, mine_deck, "mine one")    # matches C, suspended now
M2 = add(basic, mine_deck, "mine two")      # matches D
M3 = add(basic, mine_deck, "mine three")    # no match, suspended now
col.sched.suspend_cards(cids(B) + cids(M1) + cids(M3))
col.sched.bury_cards(cids(C), manual=True)

MATCHES = {"mine zero": [(A, 0.90), (B, 0.85)], "mine one": [(C, 0.92)], "mine two": [(D, 0.88)], "mine three": []}
SYSTEM = {A: "Cardio", B: "Renal", C: "Endocrine", D: "Pharm"}
gate = {"event": None}

def fake_sapbert(texts, lookup, service, progress=None, min_score=None, **kw):
    if gate["event"] is not None:
        gate["event"].wait(20)
    res = []
    for t in texts:
        row = next((v for k, v in MATCHES.items() if k in t), [])
        res.append({"matches": [{"note_id": n, "score": s, "system": SYSTEM[n]} for n, s in row]})
    return af.reselect({"results": res, "concept_scores": {}, "concept_dropped": 0, "concept_unmatched": [],
                        "engine": "sapbert", "seconds": 1}, min_score)
af.sapbert_matches = fake_sapbert
af._sapbert_service = lambda: (lambda: ("https://sapbert.example", "k"))
af._anking_all = lambda c, ids: {A: "AnKing A", B: "AnKing B", C: "AnKing C", D: "AnKing D"}
af._anking_tags = lambda c, ids: {}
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


def fingerprint():
    """Everything a move could touch: every card's deck, original deck, queue, type, due and interval; every deck;
    every note's fields and tags."""
    return (col.db.all("select id, nid, did, odid, queue, type, due, ivl, mod from cards order by id"),
            sorted((d.id, d.name) for d in col.decks.all_names_and_ids()),
            col.db.all("select id, mod, tags, flds from notes order by id"))

def anking_state():
    return col.db.all(f"select id, did, queue from cards where nid in ({A},{B},{C},{D}) order by id")

# An earlier move's revert snapshot: cancelling must leave it as it was (not replace it, not delete it).
os.makedirs(os.path.dirname(af.SNAPSHOT_FILE), exist_ok=True)
EARLIER = '{"collection":"elsewhere","cards":{"1":2},"created":[],"suspended":[],"unsuspended":[]}'
with open(af.SNAPSHOT_FILE, "w") as f:
    f.write(EARLIER)
snapshot_text = lambda: open(af.SNAPSHOT_FILE).read() if os.path.exists(af.SNAPSHOT_FILE) else None

seen = {}

def the_dialog():
    return next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible()
                and w.windowTitle().startswith("AIConnector: Find matching"))

def open_and_find():
    d = the_dialog()
    table = d.findChild(QTableWidget)
    buttons = {b.text(): b for b in d.findChildren(QPushButton)}
    d.findChild(QComboBox).setCurrentText("Mine")
    pump(lambda: buttons["Find matches"].isEnabled())
    buttons["Find matches"].click()
    pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
    return d, table, buttons

def select_everything(table, buttons):
    """Every kind of click: each AnKing match selected, a note of yours kept green, then Cram picks and the matches
    again on top."""
    for r in range(table.rowCount()):
        if table.item(r, 1).text().startswith("AnKing"):
            table.cellClicked.emit(r, 1); app.processEvents()
    r1 = next(r for r in range(table.rowCount()) if table.item(r, 0).text().startswith("mine one"))
    table.cellClicked.emit(r1, 0); app.processEvents()
    buttons["Cram picks"].click(); app.processEvents()
    for r in range(table.rowCount()):
        if table.item(r, 1).text().startswith("AnKing"):
            table.cellClicked.emit(r, 1); app.processEvents()

def headline(d):
    return " ".join(l.text() for l in d.findChildren(QLabel))

before = fingerprint()
before_anking = anking_state()


# 1. No on the Move to subdeck question.
def cancel_at_question():
    d = None
    try:
        d, table, buttons = open_and_find()
        select_everything(table, buttons)
        asked = []
        af.ask_move = lambda text: (asked.append(text), False)[1]
        buttons["Move to subdeck"].click(); app.processEvents()
        af.ask_move = None
        seen["asked"] = asked[0] if asked else ""
        seen["after_no"] = fingerprint()
        seen["move_still_on"] = buttons["Move to subdeck"].isEnabled()
    finally:
        if d is not None:
            d.reject()

print("== No on the Move to subdeck question")
QTimer.singleShot(50, cancel_at_question)
af.show_window()
check("the question was asked (so the move would have changed things)",
      "Move" in seen.get("asked", "") and "AnKing Step Deck::Mine" in seen.get("asked", ""))
check("after No nothing in the collection changed (cards, decks, notes)", seen.get("after_no") == before)
check("no AnKing card moved, was suspended or unsuspended, and no subdeck was made",
      anking_state() == before_anking and col.decks.id_for_name("AnKing Step Deck::Mine") is None)
check("the suspended AnKing cards are still suspended, the buried one still buried",
      all(col.get_card(c).queue == -1 for c in cids(B)) and all(col.get_card(c).queue == -3 for c in cids(C)))
check("the last move's revert snapshot is untouched", snapshot_text() == EARLIER)
check("Move to subdeck can still be clicked afterwards", seen.get("move_still_on") is True)


# 2. Esc on Anki's own question (the real askUser, not the test hook): Esc means No.
def press_escape_on_question():
    def reject_box():
        box = app.activeModalWidget()
        if isinstance(box, QMessageBox):
            seen["real_box"] = box.text()
            box.reject()
        else:
            QTimer.singleShot(30, reject_box)
    d = None
    try:
        d, table, buttons = open_and_find()
        select_everything(table, buttons)
        af.ask_move = None
        QTimer.singleShot(30, reject_box)
        buttons["Move to subdeck"].click(); app.processEvents()
        seen["after_esc"] = fingerprint()
    finally:
        if d is not None:
            d.reject()

print("== Esc on the real Move to subdeck question")
QTimer.singleShot(50, press_escape_on_question)
af.show_window()
check("Anki's question box came up", "AnKing Step Deck::Mine" in seen.get("real_box", ""))
check("after Esc nothing in the collection changed", seen.get("after_esc") == before)
check("the last move's revert snapshot is untouched", snapshot_text() == EARLIER)


# 3. Close / the window's X after selecting everything, without clicking Move to subdeck.
def close_after_selecting():
    d, table, buttons = open_and_find()
    select_everything(table, buttons)
    buttons["Close"].click(); app.processEvents()

print("== Close after selecting matches")
QTimer.singleShot(50, close_after_selecting)
af.show_window()
check("closing the window changed nothing in the collection", fingerprint() == before)

def x_after_selecting():
    d, table, buttons = open_and_find()
    select_everything(table, buttons)
    d.close(); app.processEvents()

QTimer.singleShot(50, x_after_selecting)
af.show_window()
check("the window's X changed nothing in the collection", fingerprint() == before)


# 4. Closing the window while matching is still running, then the matching finishing.
def close_while_matching():
    d = the_dialog()
    table = d.findChild(QTableWidget)
    buttons = {b.text(): b for b in d.findChildren(QPushButton)}
    d.findChild(QComboBox).setCurrentText("Mine")
    pump(lambda: buttons["Find matches"].isEnabled())
    gate["event"] = threading.Event()
    buttons["Find matches"].click(); app.processEvents()
    seen["was_running"] = not buttons["Find matches"].isEnabled()
    d.reject()

print("== Closing the window while matching runs")
QTimer.singleShot(50, close_while_matching)
af.show_window()
gate["event"].set()                                   # the matching finishes after the window closed
pump(lambda: False, 1.0)
gate["event"] = None
check("matching was running when the window closed", seen.get("was_running") is True)
check("the matching finishing afterwards changed nothing in the collection", fingerprint() == before)
check("the last move's revert snapshot is untouched", snapshot_text() == EARLIER)


# 5. A move that fails partway is put back completely (a move that doesn't finish changes nothing).
plan = af.plan_move(col, "Mine", ["AnKing Step Deck"], [A, B, C, D])
af.add_ticked(col, plan, list(af.plan_subdeck_moves(col, "Mine", ["AnKing Step Deck"], [A, B, C, D]).values()))
plan["move"]["AnKing Step Deck::Second"] = cids(C)    # two targets, so the failure lands between them
plan["move"]["AnKing Step Deck::Mine"] = [c for c in plan["move"]["AnKing Step Deck::Mine"] if c not in cids(C)]
plan.update(af.plan_suspend(col, ["Mine"], [M0, M1, M2, M3], {M0, M1, M2}))
real_set_deck, real_suspend = col.set_deck, col.sched.suspend_cards
calls = []
def failing_set_deck(card_ids, deck_id):
    calls.append(list(card_ids))
    if len(calls) == 2:
        raise RuntimeError("disk full")
    return real_set_deck(card_ids, deck_id)

print("== A move that fails partway")
col.set_deck = failing_set_deck
try:
    af.move_and_remember(col, plan)
    raised = False
except RuntimeError:
    raised = True
col.set_deck = real_set_deck
check("the failure was passed on (after the first target had already moved)", raised and len(calls) >= 2)
check("the AnKing cards already moved went back; nothing else changed", fingerprint() == before)
check("the subdecks it created were removed again",
      col.decks.id_for_name("AnKing Step Deck::Mine") is None and col.decks.id_for_name("AnKing Step Deck::Second") is None)
check("the last move's revert snapshot was not replaced by the failed move", snapshot_text() == EARLIER)

def failing_suspend(card_ids):
    raise RuntimeError("suspend failed")
col.sched.suspend_cards = failing_suspend
try:
    af.execute_move(col, plan)
    raised = False
except RuntimeError:
    raised = True
col.sched.suspend_cards = real_suspend
check("a failure while suspending your cards also puts back every AnKing card moved before it",
      raised and fingerprint() == before)

# When Anki's undo can't be used, the fallback still puts every card's deck and queue back and removes the subdecks.
def state_no_mod():
    return (col.db.all("select id, nid, did, odid, queue, type from cards order by id"),
            sorted((d.id, d.name) for d in col.decks.all_names_and_ids()))
plain_before = state_no_mod()
real_undo = col.undo
def broken_undo(*a, **k):
    raise RuntimeError("undo unavailable")
for label, breaker in (("set_deck", "deck"), ("suspend", "suspend")):
    calls.clear()
    col.undo = broken_undo
    if breaker == "deck":
        col.set_deck = failing_set_deck
    else:
        col.sched.suspend_cards = failing_suspend
    try:
        af.execute_move(col, plan)
        raised = False
    except RuntimeError:
        raised = True
    col.undo, col.set_deck, col.sched.suspend_cards = real_undo, real_set_deck, real_suspend
    check(f"without Anki's undo, a failed {label} still puts back every deck and queue (suspended, buried) "
          "and removes the new subdecks", raised and state_no_mod() == plain_before
          and anking_state() == before_anking and col.decks.id_for_name("AnKing Step Deck::Mine") is None
          and col.decks.id_for_name("AnKing Step Deck::Second") is None)
before = fingerprint()   # the fallback may touch cards' modified time; the checks below compare against now

def failing_in_window():
    d = None
    try:
        d, table, buttons = open_and_find()
        select_everything(table, buttons)
        af.ask_move = lambda text: True
        col.set_deck = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk full"))
        buttons["Move to subdeck"].click(); app.processEvents()
        col.set_deck = real_set_deck
        af.ask_move = None
        seen["fail_headline"] = headline(d)
    finally:
        col.set_deck = real_set_deck
        if d is not None:
            d.reject()

QTimer.singleShot(50, failing_in_window)
af.show_window()
check("in the window, a failed move says nothing was changed (no crash)",
      "Nothing was changed" in seen.get("fail_headline", ""))
check("... and nothing was", fingerprint() == before and snapshot_text() == EARLIER)


# 6. No on Revert last AnKing subdeck move (after a real move).
af.ask_move = lambda text: True
moved = af.move_and_remember(col, af.plan_move(col, "Mine", ["AnKing Step Deck"], [A]))
af.ask_move = None
after_move, snap_after_move = fingerprint(), snapshot_text()
print("== No on Revert last AnKing subdeck move")
af.ask_move = lambda text: False
af.revert_last_move()
af.ask_move = None
check("a real move happened first", moved == 1 and after_move != before)
check("after No on Revert nothing changed", fingerprint() == after_move)
check("... and its snapshot is still there to revert later", snapshot_text() == snap_after_move)

col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
