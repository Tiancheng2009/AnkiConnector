"""AIConnector > Revert last AnKing subdeck move: before each Move to subdeck the add-on saves how the AnKing deck
looked (each moving card's deck, and which subdecks the move creates), keeps only the most recent such snapshot, and
the menu item puts the cards back. Real collection, Anki's Qt with no screen.
Needs `pip install anki aqt==<Anki version>` and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, json, sys, tempfile, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
import aqt.utils
from anki.collection import Collection
from aqt.qt import QApplication, QMainWindow

app = QApplication.instance() or QApplication(["test"])

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.anking_finder", os.path.join(ROOT, "anking_finder.py"))
af = importlib.util.module_from_spec(spec); sys.modules[spec.name] = af; spec.loader.exec_module(af)
snap_dir = tempfile.mkdtemp()
af.SNAPSHOT_FILE = os.path.join(snap_dir, "user_files", "anking_last_move.json")

col = Collection(os.path.join(tempfile.mkdtemp(), "c.anki2"))
cloze = col.models.by_name("Cloze")
top = col.decks.id("AnKing Step Deck")
cardio = col.decks.id("AnKing Step Deck::Cardio")
notes = []
for i, deck in enumerate([top, top, top, cardio]):
    n = col.new_note(cloze); n["Text"] = f"{{{{c1::fact {i}}}}} and {{{{c2::more {i}}}}}"; col.add_note(n, deck)
    notes.append(n.id)
mine = col.decks.id("My deck")
n = col.new_note(cloze); n["Text"] = "{{c1::mine}}"; col.add_note(n, mine)
my_note = n.id

def decks_of(nid):
    return sorted({col.decks.name(col.get_card(c).did) for c in col.get_note(nid).card_ids()})
def snapshot_files():
    folder = os.path.dirname(af.SNAPSHOT_FILE)
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

print("== nothing to revert yet")
check("no snapshot before any move", af.load_snapshot(col) is None and snapshot_files() == [])

print("== Move to subdeck saves how the AnKing deck looked first")
plan = af.plan_move(col, "Pharm", ["AnKing Step Deck"], notes[:2])
moved = af.move_and_remember(col, plan)
snap = af.load_snapshot(col)
moved_cards = [c for nid in notes[:2] for c in col.get_note(nid).card_ids()]
check("the cards moved into the new subdeck", moved == 4 and decks_of(notes[0]) == ["AnKing Step Deck::Pharm"])
check("the snapshot has each moved card's deck before the move", snap is not None
      and sorted(int(c) for c in snap["cards"]) == sorted(moved_cards) and set(snap["cards"].values()) == {top})
check("... and the subdeck the move created", snap["created"] == ["AnKing Step Deck::Pharm"])
check("only card and deck ids are kept: one small file", snapshot_files() == ["anking_last_move.json"]
      and os.path.getsize(af.SNAPSHOT_FILE) < 1024)

print("== a new move replaces the snapshot (only the most recent one is kept)")
col.set_deck(list(col.get_note(notes[3]).card_ids()), cardio)
plan2 = af.plan_move(col, "Peds", ["AnKing Step Deck"], [notes[2]])
af.add_ticked(col, plan2, list(af.plan_subdeck_moves(col, "Peds", ["AnKing Step Deck"], [notes[3]]).values()))
af.move_and_remember(col, plan2)
snap2 = af.load_snapshot(col)
second_cards = [c for nid in notes[2:] for c in col.get_note(nid).card_ids()]
check("the snapshot is now the second move's only", sorted(int(c) for c in snap2["cards"]) == sorted(second_cards)
      and not set(map(str, moved_cards)) & set(snap2["cards"]) and snap2["created"] == ["AnKing Step Deck::Peds"])
check("a card that came from another subdeck remembers that subdeck",
      {snap2["cards"][str(c)] for c in col.get_note(notes[3]).card_ids()} == {cardio})
check("still one file, no leftovers", snapshot_files() == ["anking_last_move.json"])
check("moving nothing leaves the snapshot alone", af.move_and_remember(col, {"move": {}}) == 0
      and af.load_snapshot(col) == snap2)

print("== reverting from the menu")
mw = QMainWindow(); mw.col = col; aqt.mw = mw
shown, asked = [], []
aqt.utils.showInfo = lambda text, **kw: shown.append(text)
check("the menu item is clickable now", af.can_revert())
af.ask_move = None
_ask_kw = []
aqt.utils.askUser = lambda text, **kw: (_ask_kw.append(kw), False)[1]
af.revert_last_move()
check("the real question defaults to No (Enter never reverts by accident)", _ask_kw and _ask_kw[-1].get("defaultno") is True)
af.ask_move = lambda text: (asked.append(text), False)[1]
af.revert_last_move()
check("it asks first; No changes nothing", asked and "Put 4 AnKing cards back" in asked[-1]
      and '"AnKing Step Deck::Peds"' in asked[-1] and decks_of(notes[2]) == ["AnKing Step Deck::Peds"]
      and af.load_snapshot(col) is not None)
af.ask_move = lambda text: True
af.revert_last_move()
check("Yes puts the cards back where they were before the last move",
      decks_of(notes[2]) == ["AnKing Step Deck"] and decks_of(notes[3]) == ["AnKing Step Deck::Cardio"])
check("the subdeck that move created is removed (it is empty now)", col.decks.id_for_name("AnKing Step Deck::Peds") is None)
check("the earlier move is not touched (it was purged from the cache)", decks_of(notes[0]) == ["AnKing Step Deck::Pharm"]
      and col.decks.id_for_name("AnKing Step Deck::Pharm"))
check("your own deck is never touched", decks_of(my_note) == ["My deck"])
check("it says what it did", shown and "Put 4 cards back" in shown[-1] and "Removed AnKing Step Deck::Peds" in shown[-1])
check("one Edit > Undo step", col.undo_status().undo == af.REVERT_LABEL)
check("the snapshot is deleted after reverting", snapshot_files() == [] and not af.can_revert())
af.revert_last_move()
check("clicking again: says there is nothing to revert", "no Move to subdeck to revert" in shown[-1])

col.undo()
check("Edit > Undo undoes the revert in one step", decks_of(notes[2]) == ["AnKing Step Deck::Peds"]
      and decks_of(notes[3]) == ["AnKing Step Deck::Peds"] and col.decks.id_for_name("AnKing Step Deck::Peds"))

print("== a subdeck that isn't empty any more stays")
col.set_deck(list(col.get_note(notes[1]).card_ids()), top)
plan3 = af.plan_move(col, "Neuro", ["AnKing Step Deck"], [notes[1]])
af.move_and_remember(col, plan3)
neuro = col.decks.id_for_name("AnKing Step Deck::Neuro")
col.set_deck(list(col.get_note(my_note).card_ids()), neuro)   # something else was put in it since
result = af.revert_move(col, af.load_snapshot(col))
check("the cards go back, but the subdeck holding other cards is kept",
      decks_of(notes[1]) == ["AnKing Step Deck"] and result["removed"] == [] and col.decks.id_for_name("AnKing Step Deck::Neuro"))
col.set_deck(list(col.get_note(my_note).card_ids()), mine)

print("== cards deleted since are skipped")
plan4 = af.plan_move(col, "Renal", ["AnKing Step Deck"], [notes[1]])
af.move_and_remember(col, plan4)
col.remove_notes([notes[1]])
result = af.revert_move(col, af.load_snapshot(col))
check("no error; the deleted cards are counted as skipped", result["moved"] == 0 and result["skipped"] == 2
      and "deleted" in af.reverted_text(result))
check("... and the now-empty subdeck is removed", result["removed"] == ["AnKing Step Deck::Renal"])

print("== a snapshot from another profile, or a broken file, is ignored")
af.save_snapshot({"collection": "/somewhere/else/collection.anki2", "cards": {"1": 1}, "created": []})
check("another collection's snapshot can't be reverted here", af.load_snapshot(col) is None and not af.can_revert())
with open(af.SNAPSHOT_FILE, "w") as f:
    f.write("{not json")
check("a broken file counts as nothing to revert", af.load_snapshot(col) is None)
af.clear_snapshot(); af.clear_snapshot()
check("clearing twice is fine", snapshot_files() == [])

print("== a failed snapshot never leaves an older one behind")
real_snapshot = af.snapshot_move
af.snapshot_move = lambda col, plan: (_ for _ in ()).throw(RuntimeError("disk full"))
col.set_deck(list(col.get_note(notes[0]).card_ids()), top)
af.save_snapshot({"collection": os.path.abspath(col.path), "cards": {"1": 1}, "created": []})
moved = af.move_and_remember(col, af.plan_move(col, "Pharm", ["AnKing Step Deck"], [notes[0]]))
af.snapshot_move = real_snapshot
check("the move still happens", moved == 2 and decks_of(notes[0]) == ["AnKing Step Deck::Pharm"])
check("and the old snapshot is gone, so the menu can't revert the wrong move", af.load_snapshot(col) is None)

col.close()
af.ask_move = None
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
