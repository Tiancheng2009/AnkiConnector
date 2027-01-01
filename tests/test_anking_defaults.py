"""Find matching AnKing cards, default mode: the two cutoffs on the match chance (matches kept from 0.15; matches
already in another AnKing subdeck shown too, also from 0.50 when that is lower; nothing starts selected) and the AIConnector menu item, which is only in the menu while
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
check("it's in the menu from the start (found even before the first check answers)", action.isVisible())
check("the menu shows tooltips (they explain greyed-out items)", menu.toolTipsVisible())
pump(lambda: setup._online_check is not None and not setup._online_check.is_alive())
app.processEvents()
check("it checks the SapBERT service's own host (the relay), nothing else",
      dialed and set(dialed) == {("relay.example", 443)})
check("offline: it stays in the menu, greyed out, saying it needs internet",
      action.isVisible() and not action.isEnabled() and action.text() == "Find matching AnKing cards... (needs internet)"
      and "internet" in action.toolTip())
reachable["now"] = True
menu.aboutToShow.emit()
pump(lambda: action.isEnabled())
check("back online: opening the menu checks again and it's clickable again",
      action.isVisible() and action.isEnabled() and action.text() == "Find matching AnKing cards...")
reachable["now"] = False
menu.aboutToShow.emit()
pump(lambda: not action.isEnabled())
check("losing the connection greys it out again the next time the menu opens",
      action.isVisible() and not action.isEnabled())
n = len(dialed)
started = threading.Event()
def slow(address):
    started.set(); time.sleep(0.3); return True
setup._can_reach = slow
menu.aboutToShow.emit(); started.wait(2); menu.aboutToShow.emit(); menu.aboutToShow.emit()
check("the menu never waits for the check, and checks don't pile up",
      len([t for t in threading.enumerate() if t.name == "aiconnector-online-check"]) <= 1)
pump(lambda: action.isEnabled())
revert = next(a for a in menu.actions() if a.text().startswith("Revert last AnKing subdeck move"))
setup._can_reach = lambda address: False
menu.aboutToShow.emit()
pump(lambda: not action.isEnabled())
check("Revert last AnKing subdeck move doesn't need internet (it stays in the menu offline)", revert.isVisible())
af_menu = sys.modules.get("claude_anki_mcp.anking_finder") or load("anking_finder")
_saved_can = af_menu.can_revert
af_menu.can_revert = lambda: False
menu.aboutToShow.emit(); app.processEvents()
check("with nothing to revert, Revert is greyed out and says why",
      not revert.isEnabled() and revert.text() == "Revert last AnKing subdeck move (nothing to revert yet)")
af_menu.can_revert = lambda: True
menu.aboutToShow.emit(); app.processEvents()
check("after a move it's clickable, with its normal name", revert.isEnabled() and revert.text() == "Revert last AnKing subdeck move...")
af_menu.can_revert = _saved_can
check("the PDF finder is gone from the menu", not any("PDF" in a.text() for a in menu.actions()))

print("== no SapBERT set up: the offline matcher needs no internet")
config["sapbert_url"] = ""
dialed.clear()
setup._can_reach = lambda address: (dialed.append(address), False)[1]
menu.aboutToShow.emit()
app.processEvents()
check("always in the menu and clickable, and nothing is dialed", action.isVisible() and action.isEnabled() and dialed == [])
# A check started while SapBERT was set up (and offline) can finish after it's switched off: its stale "offline"
# must not grey the item out again (the Daily tests once failed on exactly this race).
config["sapbert_url"] = "relay"
release = threading.Event()
setup._online_check = None
setup._can_reach = lambda address: (release.wait(5), False)[1]
menu.aboutToShow.emit()
in_flight = setup._online_check
config["sapbert_url"] = ""
menu.aboutToShow.emit()
release.set(); in_flight.join(5)
pump(lambda: False, seconds=0.3)
check("a check still running when SapBERT is switched off doesn't grey it out afterwards",
      action.isEnabled() and action.text() == setup.ANKING_TITLE)
config.update(sapbert_url="http://localhost:8080")
check("a SapBERT service of your own: its host is checked", setup._sapbert_address() == ("localhost", 8080))
config.update(sapbert_url="relay", relay_url="")
check("relay mode without a relay address: not set up", setup._sapbert_address() is None)

print("== two cutoffs")
af = sys.modules.get("claude_anki_mcp.anking_finder") or load("anking_finder")
check("defaults: keep matches from a match chance of 0.15, the subdeck cutoff at 0.50",
      (af.NEW_CUTOFF, af.SUBDECK_CUTOFF) == (0.15, 0.50))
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

found = {"engine": "sapbert", "results": [   # "score" = match chance, best first, as sapbert_client sends them
    {"matches": [{"note_id": other_sub, "score": 0.45, "system": "Cardio"},
                 {"note_id": master, "score": 0.30, "system": "Cardio"}]},
    {"matches": [{"note_id": other_sub, "score": 0.80, "system": "Cardio"},
                 {"note_id": master, "score": 0.10, "system": "Cardio"}]},
    {"matches": [{"note_id": master, "score": 0.05, "system": "Renal"}]}]}
kept = af.apply_cutoffs(found, in_sub, af.NEW_CUTOFF, af.SUBDECK_CUTOFF)
per = kept["selection"]["per_card"]
check("matches at 0.15 and up are kept, including one already in a subdeck below 0.50 (nothing is hidden for that)",
      per[0] == [other_sub, master])
check("a match at 0.10 isn't kept, new or not", per[1] == [other_sub])
check("a card with nothing above its cutoff is unmatched", per[2] == [] and kept["selection"]["unmatched"] == [2])
check("both cutoffs are reported for the headline", kept["min_score"] == 0.15 and kept["subdeck_min_score"] == 0.50)
check("the headline names only the match cutoff when the subdeck one is higher (it shows nothing extra then)",
      af.deck_note(0.15, 0.50) == "Showing match chance 0.15 and up." and af.deck_note(0.30, 0.30) == "Showing match chance 0.30 and up.")
check("... and names the subdeck cutoff too when it is lower (it shows more then)",
      af.deck_note(0.50, 0.15) == "Showing match chance 0.50 and up (0.15 and up if already in another subdeck).")
check("the headline says when matches weren't checked with MedCPT, and why",
      af.deck_note(0.15, 0.50, "the service can't yet").endswith("Not checked with MedCPT: the service can't yet."))
tag_kept = af.apply_cutoffs({"results": [{"matches": [{"note_id": 1, "score": 0.6, "system": "S", "found_by": "tags"},
                                                      {"note_id": 2, "score": 0.10, "system": "S", "found_by": "tags"}]}]},
                            set(), 0.15, 0.50)
check("the headline counts the kept matches only the AnKing tag search found (at the window's cutoff)",
      af.tag_found_count(tag_kept) == 1 and "1 found through AnKing tags." in af.deck_note(0.15, 0.50, "", 1)
      and "AnKing tags" not in af.deck_note(0.15, 0.50))
check("no ticked_by_default / ticked_selection any more: nothing starts selected, the headline counts every match",
      not hasattr(af, "ticked_by_default") and not hasattr(af, "ticked_selection"))
check("the results themselves are kept whole (the cutoffs can change without asking SapBERT again)",
      len(kept["results"][0]["matches"]) == 2 and kept["results"] is found["results"])
looser = af.apply_cutoffs(found, in_sub, 0.05, 0.40)
check("a lower cutoff (Advanced) keeps more", looser["selection"]["per_card"] == [[other_sub, master], [other_sub, master], [master]])
low_tick = af.apply_cutoffs(found, in_sub, 0.95, 0.40)
check("a subdeck cutoff below the main one shows matches already in a subdeck from that cutoff",
      low_tick["selection"]["per_card"] == [[other_sub], [other_sub], []])
check("a subdeck cutoff above the main one hides nothing, and never changes what new matches are kept",
      af.apply_cutoffs(found, in_sub, 0.15, 0.99)["selection"]["per_card"] == per)
col.close()

print("== config.md describes the menu item the way it behaves")
config_md = open(os.path.join(ROOT, "config.md"), encoding="utf-8").read()
sapbert_doc = config_md.split("**sapbert_url**", 1)[1].split("\n\n", 1)[0]
check("config.md's sapbert_url says the menu item is greyed out, marked (needs internet), while unreachable",
      "greyed out" in sapbert_doc and "**(needs internet)**" in sapbert_doc
      and "(needs internet)" in open(os.path.join(ROOT, "setup.py"), encoding="utf-8").read())
check("config.md no longer says the item is left out of the menu, and says it's clickable offline (empty)",
      "left out of the" not in sapbert_doc and "always clickable" in sapbert_doc)

print("== plain words")
for mode in ("online", "offline", "fallback"):
    text, _ = af.banner(mode, "timed out")
    check(f"the {mode} banner has no jargon and is short", "SapBERT" not in text and "bundled" not in text
          and len(text) < 160)
check("the summary is short and plain", af.summary_text([("Cardio", 2), ("Renal", 1)], 4, 1, 3, 3)
      == "3 of your 4 notes matched 3 AnKing notes · mostly Cardio (2), Renal (1)")
check("summary_text says All when every note matched, and counts one note in the singular",
      af.summary_text([("Cardio", 2)], 2, 0, 2, 2).startswith("All 2 of your notes matched 2 AnKing notes")
      and af.summary_text([("Cardio", 1)], 1, 0, 1, 1).startswith("1 of your 1 note matched 1 AnKing note ·"))
check("the deck's count names notes and cards", af.deck_count_text(8, 9) == "8 notes (9 cards)"
      and af.deck_count_text(1, 1) == "1 note (1 card)")

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
