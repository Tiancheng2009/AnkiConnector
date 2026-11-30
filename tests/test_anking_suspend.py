"""Find matching AnKing cards > Move to subdeck also tidies the deck you picked: your cards that have a matching
AnKing card are suspended (AnKing covers them), your cards with no matching AnKing card are unsuspended. Only cards in
the picked deck(s) change, a buried card is never released, it is one Edit > Undo step together with the move, and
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
check("cards of yours with no matching AnKing card are unsuspended (only those suspended now)",
      sorted(plan["unsuspend"]) == sorted(cids(unmatched_susp)))
check("cards outside the picked deck are left out", split_out not in plan["suspend"]
      and not set(cids(elsewhere)) & set(plan["suspend"] + plan["unsuspend"]))
check("planning changes nothing", queues() == start)
check("a card in the picked deck whose note wasn't matched at all is still unsuspended (the deck is reset first)",
      af.plan_suspend(col, ["Pharm"], [], set()) == {"suspend": [], "unsuspend": sorted(cids(matched_susp) + cids(unmatched_susp))})
check("... and one only counts as matched if it was part of the match",
      af.plan_suspend(col, ["Pharm"], [], hits)["suspend"] == [])

print("== the confirmation and the result")
full = af.plan_move(col, "Pharm", ["AnKing Step Deck"], [ank.id]); full.update(plan)
text = af.move_text(full)
check("asks about the move and the suspensions",
      'Move 1 AnKing card (the cards of the matched AnKing notes) into "AnKing Step Deck::Pharm"?' in text
      and "Also suspend 3 matched cards of yours and unsuspend 2 unmatched cards of yours." in text)
only = {"move": {}, "already": [], "filtered": [], "existing": [], **plan}
check("with nothing to move, it asks only about the suspensions",
      af.move_text(only).startswith("Suspend 3 matched cards of yours and unsuspend 2"))
check("has_changes: suspending alone is something to do", af.has_changes(only)
      and not af.has_changes({"move": {}, "suspend": [], "unsuspend": []}))

print("== Move to subdeck: move + suspend + unsuspend, one undo step, and it can be reverted")
moved = af.move_and_remember(col, full)
after = queues()
check("the AnKing card moved", moved == 1 and col.decks.name(col.get_card(ank.cards()[0].id).did) == "AnKing Step Deck::Pharm")
check("matched cards are suspended", all(after[c] == -1 for c in plan["suspend"]))
check("unmatched suspended cards are unsuspended", all(after[c] >= 0 for c in plan["unsuspend"]))
check("a buried card stays buried, an active one stays active",
      all(after[c] == start[c] for c in cids(unmatched_buried) + cids(unmatched_free)))
check("cards outside the picked deck are untouched", after[split_out] == start[split_out]
      and all(after[c] == -1 for c in cids(elsewhere)))
check("done text says what happened", "Suspended 3 matched cards of yours" in af.done_text(moved, full)
      and "unsuspended 2 unmatched cards of yours" in af.done_text(moved, full))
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
check("the revert question mentions the suspensions", asked and "unsuspend the 3 cards of yours it suspended and "
      "suspend again the 2 cards of yours it unsuspended" in asked[0])
check("revert puts every card's suspension back", queues() == start)
check("... and says so", shown and "Unsuspended 3 cards of yours again." in shown[0]
      and "Suspended 2 cards of yours again." in shown[0])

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
check("matched_after_move: unticked / unmovable / no match don't count", hit == {m_move.id, m_there.id})
sus = af.plan_suspend(col, ["Neuro"], mine_n, hit)
check("your cards whose match lands in the subdeck are suspended",
      sorted(sus["suspend"]) == sorted(cids(m_move) + cids(m_there)))
check("your cards with nothing moving to the subdeck are unsuspended (stay unsuspended)",
      sorted(sus["unsuspend"]) == sorted(cids(m_untick) + cids(m_side) + cids(m_none)))
af.add_ticked(col, plan_n, [boxes[a_side.id]])                     # ticking the side match moves it after all
check("ticking a match in another subdeck makes it count",
      af.matched_after_move(col, plan_n, anking, "Neuro", picks) == {m_move.id, m_there.id, m_side.id})

col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
