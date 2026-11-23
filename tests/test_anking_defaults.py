"""Find matching AnKing cards, default mode: the two cutoffs (matches kept from 0.70; matches already in another
AnKing subdeck shown too, and ticked to move from 0.90) and the AIConnector menu item, which is only in the menu while
the computer can reach SapBERT in the cloud. Real collection, Anki's Qt with no screen; no real network.
Needs `pip install anki aqt==<Anki version>` and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, sys, tempfile, threading, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from anki.collection import Collection
from aqt.qt import QApplication, QMainWindow, QObject, QTimer, pyqtSignal

app = QApplication.instance() or QApplication(["test"])
ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

def pump(until, seconds=10):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.processEvents(); time.sleep(0.01)
    return until()

# ---------------------------------------------------------------- Anki's main window, stood in for
class Invoker(QObject):
    call = pyqtSignal(object)
    def __init__(self):
        super().__init__(); self.call.connect(lambda f: f())
invoker = Invoker()
config = {"remote_access": False, "relay_url": "https://relay.example", "sapbert_url": "relay"}
mw = QMainWindow()
bar = mw.menuBar()
mw.form = types.SimpleNamespace(menubar=bar, menuTools=bar.addMenu("&Tools"), menuHelp=bar.addMenu("&Help"))
mw.addonManager = types.SimpleNamespace(getConfig=lambda k: dict(config), writeConfig=lambda k, c: config.update(c))
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f))
mw.progress = types.SimpleNamespace(timer=lambda delay, func, repeat, *a, **k: QTimer.singleShot(delay, func))
aqt.mw = mw

pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"claude_anki_mcp.{name}", os.path.join(ROOT, f"{name}.py"))
    m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m; spec.loader.exec_module(m); return m
load("tools"); load("server"); load("remote"); setup = load("setup")

print("== the menu item needs internet (SapBERT is the default)")
reachable = {"now": False}
dialed = []
setup._can_reach = lambda address: (dialed.append(address), reachable["now"])[1]
menu = setup.add_menu()
action = next(a for a in menu.actions() if a.text() == "Find matching AnKing cards...")
check("until the first check answers, it isn't in the menu", not action.isVisible() or dialed)
pump(lambda: setup._online_check is not None and not setup._online_check.is_alive())
app.processEvents()
check("it checks the SapBERT service's own host (the relay), nothing else",
      dialed and set(dialed) == {("relay.example", 443)})
check("offline: it disappears from the menu", not action.isVisible())
reachable["now"] = True
menu.aboutToShow.emit()
pump(lambda: action.isVisible())
check("back online: opening the menu checks again and it's back, clickable",
      action.isVisible() and action.isEnabled() and action.text() == "Find matching AnKing cards...")
reachable["now"] = False
menu.aboutToShow.emit()
pump(lambda: not action.isVisible())
check("losing the connection removes it again the next time the menu opens", not action.isVisible())
n = len(dialed)
started = threading.Event()
def slow(address):
    started.set(); time.sleep(0.3); return True
setup._can_reach = slow
menu.aboutToShow.emit(); started.wait(2); menu.aboutToShow.emit(); menu.aboutToShow.emit()
check("the menu never waits for the check, and checks don't pile up",
      len([t for t in threading.enumerate() if t.name == "aiconnector-online-check"]) <= 1)
pump(lambda: action.isVisible())
revert = next(a for a in menu.actions() if a.text().startswith("Revert last AnKing subdeck move"))
setup._can_reach = lambda address: False
menu.aboutToShow.emit()
pump(lambda: not action.isVisible())
check("Revert last AnKing subdeck move doesn't need internet (it stays in the menu offline)", revert.isVisible())
check("the PDF finder is gone from the menu", not any("PDF" in a.text() for a in menu.actions()))

print("== no SapBERT set up: the offline matcher needs no internet")
config["sapbert_url"] = ""
dialed.clear()
setup._can_reach = lambda address: (dialed.append(address), False)[1]
menu.aboutToShow.emit()
app.processEvents()
check("always in the menu, and nothing is dialed", action.isVisible() and dialed == [])
config.update(sapbert_url="http://localhost:8080")
check("a SapBERT service of your own: its host is checked", setup._sapbert_address() == ("localhost", 8080))
config.update(sapbert_url="relay", relay_url="")
check("relay mode without a relay address: not set up", setup._sapbert_address() is None)

print("== two cutoffs")
af = sys.modules.get("claude_anki_mcp.anking_finder") or load("anking_finder")
check("defaults: keep matches from 0.70, tick ones already in a subdeck from 0.90",
      (af.NEW_CUTOFF, af.SUBDECK_CUTOFF) == (0.70, 0.90))
col = Collection(os.path.join(tempfile.mkdtemp(), "c.anki2"))
cloze = col.models.by_name("Cloze")
top = col.decks.id("AnKing Step Deck")
cardio = col.decks.id("AnKing Step Deck::Cardio")
own = col.decks.id("AnKing Step Deck::Pharm")   # this deck's own subdeck
def add(deck, text="{{c1::x}} {{c2::y}}"):
    n = col.new_note(cloze); n["Text"] = text; col.add_note(n, deck); return n.id
master, other_sub, own_sub, split = add(top), add(cardio), add(own), add(cardio)
col.set_deck([col.get_note(split).card_ids()[0]], top)   # one card in the master deck, one in Cardio
in_sub = af.notes_in_other_subdecks(col, "Pharm", ["AnKing Step Deck"], [master, other_sub, own_sub, split])
check("only notes sitting wholly in another subdeck count as already in a subdeck", in_sub == {other_sub})
check("this deck's own subdeck, the master deck, and a note split between them count as new",
      not {master, own_sub, split} & in_sub)
check("no AnKing deck: nothing in a subdeck", af.notes_in_other_subdecks(col, "Pharm", [], [other_sub]) == set())

found = {"engine": "sapbert", "results": [
    {"matches": [{"note_id": other_sub, "score": 0.85, "system": "Cardio"},    # best first, as SapBERT sends them
                 {"note_id": master, "score": 0.75, "system": "Cardio"}]},
    {"matches": [{"note_id": other_sub, "score": 0.93, "system": "Cardio"},
                 {"note_id": master, "score": 0.65, "system": "Cardio"}]},
    {"matches": [{"note_id": master, "score": 0.60, "system": "Renal"}]}]}
kept = af.apply_cutoffs(found, in_sub, af.NEW_CUTOFF, af.SUBDECK_CUTOFF)
per = kept["selection"]["per_card"]
check("matches at 0.70 and up are kept, including one already in a subdeck below 0.90 (nothing is hidden for that)",
      per[0] == [other_sub, master])
check("a match at 0.65 isn't kept, new or not", per[1] == [other_sub])
check("a card with nothing above its cutoff is unmatched", per[2] == [] and kept["selection"]["unmatched"] == [2])
check("both cutoffs are reported for the headline", kept["min_score"] == 0.70 and kept["subdeck_min_score"] == 0.90
      and "0.70+. Ones already in another subdeck are ticked to move from 0.90" in af.deck_note(0.70, 0.90))
check("the results themselves are kept whole (the cutoffs can change without asking SapBERT again)",
      len(kept["results"][0]["matches"]) == 2 and kept["results"] is found["results"])
looser = af.apply_cutoffs(found, in_sub, 0.60, 0.80)
check("a lower cutoff (Advanced) keeps more", looser["selection"]["per_card"] == [[other_sub, master], [other_sub, master], [master]])
low_tick = af.apply_cutoffs(found, in_sub, 0.95, 0.80)
check("a subdeck cutoff below the main one still shows every match that would be ticked",
      low_tick["selection"]["per_card"] == [[other_sub], [other_sub], []])
check("the subdeck cutoff only changes ticks, never what new matches are kept",
      af.apply_cutoffs(found, in_sub, 0.70, 0.99)["selection"]["per_card"] == per)
check("SapBERT matches already in a subdeck start ticked at or above the subdeck cutoff",
      af.ticked_by_default(kept, 0.93) and not af.ticked_by_default(kept, 0.85))
check("offline matches start unticked (their scores aren't SapBERT's)",
      not af.ticked_by_default({"engine": "offline"}, 0.99) and not af.ticked_by_default({}, 0.99))
col.close()

print("== plain words")
for mode in ("online", "offline", "fallback"):
    text, _ = af.banner(mode, "timed out")
    check(f"the {mode} banner has no jargon and is short", "SapBERT" not in text and "bundled" not in text
          and len(text) < 160)
check("the summary is short and plain", af.summary_text([("Cardio", 2), ("Renal", 1)], 4, 1, 3, 3)
      == "3 of 4 cards matched 3 AnKing cards (1 had no match).\nTop systems: Cardio (2), Renal (1).")

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
