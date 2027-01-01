"""Find matching AnKing cards > Move to subdeck changes only the notes of yours you clicked: your cards with an
AnKing match you selected are suspended (AnKing covers them), your green notes are unsuspended, and every other card
of yours keeps the state it has (a card with no match, or whose matches you didn't select, is never unsuspended or
suspended). Only cards in the picked deck(s) change, a buried card is never released, it is one Edit > Undo step together with the move, and
AIConnector > Revert last AnKing subdeck move puts the suspensions back too. Real collection, Anki's Qt with no screen.
Needs `pip install anki aqt==<Anki version>` and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, sys, tempfile, types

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
af.SNAPSHOT_FILE = os.path.join(tempfile.mkdtemp(), "user_files", "anking_last_move.json")

col = Collection(os.path.join(tempfile.mkdtemp(), "c.anki2"))
basic = col.models.by_name("Basic")
reverse = col.models.by_name("Basic (and reversed card)")
top = col.decks.id("AnKing Step Deck")
pharm, cardio, other = col.decks.id("Pharm"), col.decks.id("Pharm::Cardio"), col.decks.id("Other")

def add(model, deck, front):
    n = col.new_note(model); n["Front"] = front; n["Back"] = "b"; col.add_note(n, deck); return n
ank = add(basic, top, "AnKing fact")
matched = add(reverse, pharm, "matched, two cards")                # has a matching AnKing card, not suspended
matched_susp = add(basic, cardio, "matched, already suspended")     # in a subdeck of the picked deck
unmatched_susp = add(reverse, pharm, "unmatched, suspended")       # no match, suspended: gets unsuspended
unmatched_free = add(basic, pharm, "unmatched, not suspended")      # no match, active: stays as it is
unmatched_buried = add(basic, pharm, "unmatched, buried")           # no match, buried: stays buried
elsewhere = add(basic, other, "unmatched, suspended, other deck")   # not in the picked deck: never touched
# A note with one card in the picked deck and one elsewhere: only the picked deck's card changes.
split = add(reverse, pharm, "matched, one card in another deck")
split_out = split.cards()[1].id
col.set_deck([split_out], other)

cids = lambda n: list(col.get_note(n.id).card_ids())
col.sched.suspend_cards(cids(matched_susp) + cids(unmatched_susp) + cids(elsewhere))
col.sched.bury_cards(cids(unmatched_buried))
queues = lambda: {c: col.get_card(c).queue for c in col.db.list("select id from cards")}
start = queues()

mine = [n.id for n in (matched, matched_susp, unmatched_susp, unmatched_free, unmatched_buried, split)]
hits = {matched.id, matched_susp.id, split.id}

print("== what would be suspended / unsuspended (nothing changes yet)")
plan = af.plan_suspend(col, ["Pharm"], mine, hits)
check("cards of yours with a matching AnKing card are suspended (not those already suspended)",
      sorted(plan["suspend"]) == sorted(cids(matched) + [split.cards()[0].id]))
check("cards of yours with no matching AnKing card keep their state (a suspended one stays suspended)",
      plan["unsuspend"] == [])
check("cards outside the picked deck are left out", split_out not in plan["suspend"]
      and not set(cids(elsewhere)) & set(plan["suspend"] + plan["unsuspend"]))
check("planning changes nothing", queues() == start)
check("no clicks: nothing in the deck changes, suspended cards stay suspended (the deck is not reset)",
      af.plan_suspend(col, ["Pharm"], [], set()) == {"suspend": [], "unsuspend": [], "kept": []}
      and af.plan_suspend(col, ["Pharm"], mine, set()) == {"suspend": [], "unsuspend": [], "kept": []})
check("... and one only counts as matched if it was part of the match",
      af.plan_suspend(col, ["Pharm"], [], hits)["suspend"] == [])

print("== the confirmation and the result")
full = af.plan_move(col, "Pharm", ["AnKing Step Deck"], [ank.id]); full.update(plan)
text = af.move_text(full)
check("asks about the move and the suspensions",
      'Move 1 AnKing card (the cards of the AnKing notes you selected) into "AnKing Step Deck::Pharm"?' in text
      and "Also suspend 3 matched cards of yours." in text and "unsuspend" not in text.lower().replace("undo", ""))
only = {"move": {}, "already": [], "filtered": [], "existing": [], **plan}
check("with nothing to move, it asks only about the suspensions",
      af.move_text(only).startswith("Suspend 3 matched cards of yours?"))
check("has_changes: suspending alone is something to do", af.has_changes(only)
      and not af.has_changes({"move": {}, "suspend": [], "unsuspend": []}))

print("== Move to subdeck: move + suspend + unsuspend, one undo step, and it can be reverted")
moved = af.move_and_remember(col, full)
after = queues()
check("the AnKing card moved", moved == 1 and col.decks.name(col.get_card(ank.cards()[0].id).did) == "AnKing Step Deck::Pharm")
check("matched cards are suspended", all(after[c] == -1 for c in plan["suspend"]))
check("unmatched suspended cards stay suspended", all(after[c] == -1 for c in cids(unmatched_susp)))
check("a buried card stays buried, an active one stays active",
      all(after[c] == start[c] for c in cids(unmatched_buried) + cids(unmatched_free)))
check("cards outside the picked deck are untouched", after[split_out] == start[split_out]
      and all(after[c] == -1 for c in cids(elsewhere)))
check("done text says what happened", "Suspended 3 matched cards of yours." in af.done_text(moved, full)
      and "unsuspended" not in af.done_text(moved, full))
check("a single Edit > Undo step", col.undo_status().undo == af.UNDO_LABEL)
snap = af.load_snapshot(col)
check("the snapshot remembers what was suspended / unsuspended", snap is not None
      and sorted(snap["suspended"]) == sorted(plan["suspend"]) and sorted(snap["unsuspended"]) == sorted(plan["unsuspend"]))
col.undo()
check("Edit > Undo puts the suspensions back too", queues() == start)

print("== revert from the menu")
af.move_and_remember(col, full)
mw = QMainWindow(); mw.col = col; aqt.mw = mw
shown, asked = [], []
aqt.utils.showInfo = lambda text, **kw: shown.append(text)
af.ask_move = lambda text: (asked.append(text), True)[1]
af.revert_last_move()
check("the revert question mentions the suspensions", asked and "unsuspend the 3 cards of yours it suspended."
      in asked[0] and "suspend again" not in asked[0])
check("revert puts every card's suspension back", queues() == start)
check("... and says so", shown and "Unsuspended 3 cards of yours again." in shown[0]
      and "Suspended" not in shown[0].replace("Unsuspended", ""))

print("== suspending only (nothing to move) is remembered and revertable on its own")
af.move_and_remember(col, only)
snap = af.load_snapshot(col)
check("snapshot without moved cards still loads", snap is not None and snap["cards"] == {} and snap["suspended"])
asked.clear(); shown.clear()
af.revert_last_move()
check("its question starts with the suspensions", asked and asked[0].startswith("Unsuspend the 3 cards of yours"))
check("and reverting restores them", queues() == start)
af.ask_move = None

print("== only matches that end up in the AnKing subdeck (after your ticks) suspend your card")
neuro, side = col.decks.id("Neuro"), col.decks.id("AnKing Step Deck::Other topic")
target = col.decks.id("AnKing Step Deck::Neuro")
a_move = add(basic, top, "AnKing, ticked, moves")
a_untick = add(basic, top, "AnKing, unticked by you")
a_side = add(basic, side, "AnKing, stays in another subdeck")
a_there = add(basic, target, "AnKing, already in the target subdeck")
m_move, m_untick, m_side, m_there, m_none = (add(basic, neuro, t) for t in
                                             ("mine: ticked match", "mine: unticked match", "mine: match can't move",
                                              "mine: match already there", "mine: no match"))
mine_n = [n.id for n in (m_move, m_untick, m_side, m_there, m_none)]
col.sched.suspend_cards(cids(m_untick) + cids(m_side) + cids(m_none))
picks = {m_move.id: [a_move.id], m_untick.id: [a_untick.id], m_side.id: [a_side.id], m_there.id: [a_there.id],
         m_none.id: []}
anking = ["AnKing Step Deck"]
plan_n = af.plan_move(col, "Neuro", anking, [a_move.id, a_untick.id, a_side.id, a_there.id])
boxes = af.plan_subdeck_moves(col, "Neuro", anking, [a_move.id, a_untick.id, a_side.id, a_there.id])
af.drop_unticked(plan_n, [boxes[a_untick.id], boxes[a_side.id]])   # you untick these two
check("landing_notes: the ticked match and the one already in the subdeck land there",
      af.landing_notes(col, plan_n, anking, "Neuro", [a_move.id, a_untick.id, a_side.id, a_there.id])
      == {a_move.id, a_there.id})
hit = af.matched_after_move(col, plan_n, anking, "Neuro", picks)
check("matched_after_move (no clicks given): unticked / unmovable / no match don't count", hit == {m_move.id, m_there.id})
hit = af.matched_after_move(col, plan_n, anking, "Neuro", picks, selected={a_move.id})
check("matched_after_move with your clicks: only a match you selected counts, not one already in the subdeck "
      "(its row is hidden, so it can't be unselected)", hit == {m_move.id})
check("... nothing selected: nothing counts", af.matched_after_move(col, plan_n, anking, "Neuro", picks, selected=set()) == set())
sus = af.plan_suspend(col, ["Neuro"], mine_n, hit)
check("your cards whose selected match lands in the subdeck are suspended", sorted(sus["suspend"]) == sorted(cids(m_move)))
check("your other cards keep their state: none is unsuspended", sus["unsuspend"] == [])
utext = af.move_text({**plan_n, **sus})
check("the question mentions only the suspension", "Also suspend 1 matched card of yours." in utext
      and "unmatched" not in utext and "other card" not in utext)
af.add_ticked(col, plan_n, [boxes[a_side.id]])                     # ticking the side match moves it after all
check("ticking a match in another subdeck makes it count",
      af.matched_after_move(col, plan_n, anking, "Neuro", picks, selected={a_move.id, a_side.id}) == {m_move.id, m_side.id})

print("== kept unsuspended (green): a note of yours you clicked green is never suspended, and is unsuspended")
keep = {matched.id, matched_susp.id}
kstart = queues()
kp = af.plan_suspend(col, ["Pharm"], mine, hits, keep=keep)
check("a kept matched note is never suspended (only the other matched card is)",
      sorted(kp["suspend"]) == [split.cards()[0].id])
check("a kept matched note that is suspended now is unsuspended (and nothing else is)",
      sorted(kp["unsuspend"]) == sorted(cids(matched_susp)))
check("every card of a kept matched note is listed under kept (changing or not)",
      sorted(kp["kept"]) == sorted(cids(matched) + cids(matched_susp)))
check("no keep: the plan is as before, with an empty kept list",
      af.plan_suspend(col, ["Pharm"], mine, hits) == {**plan, "kept": []})
check("keeping a note that has no match unsuspends it too: it was clicked",
      af.plan_suspend(col, ["Pharm"], mine, hits, keep=[unmatched_susp.id, unmatched_free.id])
      == {**plan, "unsuspend": sorted(cids(unmatched_susp)), "kept": sorted(cids(unmatched_susp) + cids(unmatched_free))})
check("keeping a matched note outside the picked deck changes nothing", af.plan_suspend(
      col, ["Pharm"], mine, hits, keep=[elsewhere.id]) == {**plan, "kept": []})
check("keep may be a list of ids", af.plan_suspend(col, ["Pharm"], mine, hits, keep=list(keep)) == kp)
check("planning with keep changes nothing", queues() == kstart)

print("== kept unsuspended (green): the confirmation and the result say so")
kfull = af.plan_move(col, "Pharm", ["AnKing Step Deck"], [ank.id]); kfull.update(kp)
ktext = af.move_text(kfull)
check("asks to keep the kept cards unsuspended, and doesn't count them as unmatched",
      "Also suspend 1 matched card of yours and keep 3 cards of yours unsuspended (your green notes)." in ktext)
konly = {"move": {}, "already": [], "filtered": [], "existing": [], **kp}
check("with nothing to move, the question starts with the suspensions",
      af.move_text(konly).startswith("Suspend 1 matched card of yours and keep 3 cards of yours unsuspended"))
check("only kept cards (nothing else changes): just the keep part, singular",
      af._suspend_note({"suspend": [], "unsuspend": [], "kept": [1]}) ==
      ["Also keep 1 card of yours unsuspended (your green notes)."])
check("... asked on its own", af._suspend_note({"suspend": [], "unsuspend": [], "kept": [1, 2]}, ask=True) ==
      ["Keep 2 cards of yours unsuspended (your green notes)?"])
check("two parts still read 'X and Y'", af._suspend_note({"suspend": [5], "unsuspend": [6], "kept": [6]}) ==
      ["Also suspend 1 matched card of yours and keep 1 card of yours unsuspended (your green notes)."])
check("a kept card being unsuspended counts only under keep",
      af._suspend_note({"suspend": [], "unsuspend": [7], "kept": [7]}, done=True) ==
      ["Kept 1 card of yours unsuspended (your green notes)."])
check("no kept key (an older plan) still works", af._suspend_note({"suspend": [1], "unsuspend": []}) ==
      ["Also suspend 1 matched card of yours."])
check("nothing at all: no text", af._suspend_note({"suspend": [], "unsuspend": [], "kept": []}) == [])

print("== kept unsuspended (green): Move to subdeck leaves kept cards unsuspended, and it can be reverted")
before = queues()
moved = af.move_and_remember(col, kfull)
after = queues()
check("the kept notes' cards are all unsuspended (the suspended one too)",
      all(after[c] >= 0 for c in cids(matched) + cids(matched_susp)))
check("the other matched card is suspended", after[split.cards()[0].id] == -1)
check("unmatched suspended cards stay suspended", all(after[c] == -1 for c in cids(unmatched_susp)))
kdone = af.done_text(moved, kfull)
check("done text says the kept cards were kept unsuspended",
      "Suspended 1 matched card of yours and kept 3 cards of yours unsuspended (your green notes)." in kdone)
asked.clear(); shown.clear()
af.ask_move = lambda text: (asked.append(text), True)[1]
af.revert_last_move()
af.ask_move = None
check("revert suspends the kept card again that the move unsuspended", queues() == before
      and all(queues()[c] == -1 for c in cids(matched_susp)))

print("== the green (kept) notes are saved per collection")
af.KEEP_FILE = os.path.join(tempfile.mkdtemp(), "user_files", "anking_keep_unsuspended.json")
check("nothing saved yet: nothing kept", af.load_keep(col) == set())
af.save_keep(col, {matched.id, matched_susp.id})
check("save_keep makes the folder and the file", os.path.isfile(af.KEEP_FILE))
check("load_keep reads them back", af.load_keep(col) == {matched.id, matched_susp.id})
import json
saved = json.load(open(af.KEEP_FILE))
check("keyed by the collection's full path, note ids only (sorted)",
      saved == {os.path.abspath(col.path): sorted([matched.id, matched_susp.id])})
other_col = types.SimpleNamespace(path=os.path.join(tempfile.mkdtemp(), "other.anki2"))
check("another collection has no ticks", af.load_keep(other_col) == set())
af.save_keep(other_col, [42])
check("saving another collection's ticks keeps this one's", af.load_keep(col) == {matched.id, matched_susp.id}
      and af.load_keep(other_col) == {42})
af.save_keep(col, set())
check("unticking all saves an empty list (and leaves the other collection)",
      af.load_keep(col) == set() and af.load_keep(other_col) == {42})
check("no temporary file is left behind", not os.path.exists(af.KEEP_FILE + ".tmp"))
check("an explicit path is used instead of KEEP_FILE", (af.save_keep(col, [7], path=af.KEEP_FILE + ".x"),
      af.load_keep(col, path=af.KEEP_FILE + ".x"))[1] == {7} and af.load_keep(col) == set())
open(af.KEEP_FILE, "w").write("not json")
check("an unreadable file counts as nothing kept", af.load_keep(col) == set())
af.save_keep(col, [9])
check("... and saving over it starts afresh", af.load_keep(col) == {9})
open(af.KEEP_FILE, "w").write("[1, 2]")
check("a file that isn't a mapping counts as nothing kept", af.load_keep(col) == set())
af.save_keep(col, [3])
check("... and saving over it replaces it", json.load(open(af.KEEP_FILE)) == {os.path.abspath(col.path): [3]})

col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
