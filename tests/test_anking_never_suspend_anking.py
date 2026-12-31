"""Find matching AnKing cards > Move to subdeck never suspends an AnKing card, whatever deck you pick: not an AnKing
card you moved into your own deck (a note with one card in the AnKing deck and one in yours, or a card of an AnKing note
type moved out of the AnKing deck altogether), not one a filtered deck you picked holds, and not one a plan lists by
mistake (set_suspended refuses it too). Your own matched cards are still suspended. Real collection (needs
`pip install anki`). Run from the repo root."""
import importlib.util, os, sys, tempfile, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.anking_finder", os.path.join(ROOT, "anking_finder.py"))
af = importlib.util.module_from_spec(spec); sys.modules[spec.name] = af
try:
    spec.loader.exec_module(af)
except ImportError as e:
    print(f"SKIP: {e}"); sys.exit(0)
from anki.collection import Collection

ok = fail = 0
def check(label, cond, extra=""):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label + (f"  [{extra}]" if not cond and extra != "" else ""))

af.SNAPSHOT_FILE = os.path.join(tempfile.mkdtemp(), "user_files", "anking_last_move.json")
col = Collection(os.path.join(tempfile.mkdtemp(), "c.anki2"))
basic, reverse = col.models.by_name("Basic"), col.models.by_name("Basic (and reversed card)")
overhaul = col.models.copy(basic); overhaul["name"] = "AnKingOverhaul"; col.models.update_dict(overhaul)
overhaul = col.models.by_name("AnKingOverhaul")
top, sub, mine = col.decks.id("AnKing Step Deck"), col.decks.id("AnKing Step Deck::Cardio"), col.decks.id("Mine")
anking = ["AnKing Step Deck"]
def add(model, deck, front):
    n = col.new_note(model); n["Front"] = front; n["Back"] = "b"; col.add_note(n, deck); return n
cids = lambda n: list(col.get_note(n.id).card_ids())
queue = lambda c: col.get_card(c).queue

split = add(reverse, top, "AnKing note, one card moved into your deck")   # card 1 in AnKing, card 2 in Mine
col.set_deck([cids(split)[1]], mine)
moved_out = add(overhaul, mine, "AnKing note type, every card moved into your deck")
in_sub = add(basic, sub, "AnKing card in a subdeck, studied in a filtered deck")
own = add(basic, mine, "your own card")
ank = add(basic, top, "AnKing match of your own card")

print("== anking_card_ids: which cards belong to an AnKing note")
got = af.anking_card_ids(col, [c for n in (split, moved_out, in_sub, own, ank) for c in cids(n)], anking)
check("an AnKing note's card in your deck, an AnKing note type's card, AnKing cards: all AnKing",
      got == set(cids(split) + cids(moved_out) + cids(in_sub) + cids(ank)), got)
check("your own card is not", not set(cids(own)) & got)
check("without the deck list it finds the AnKing deck by name", af.anking_card_ids(col, cids(split)) == set(cids(split)))
check("no cards: none", af.anking_card_ids(col, []) == set())

tagged = col.new_note(basic); tagged["Front"] = "AnKing note on a plain note type, moved out, with its AnKing tag"
tagged.tags = ["#AK_Step1_v12::Pharm"]; col.add_note(tagged, mine)
check("an AnKing note on a plain note type with every card moved out is still AnKing by its #AK_ tag",
      af.anking_card_ids(col, list(tagged.card_ids()), anking) == set(tagged.card_ids()))
other_tag = col.new_note(basic); other_tag["Front"] = "your card, tagged"; other_tag.tags = ["my_AK_notes", "AKA"]
col.add_note(other_tag, mine)
check("... but a tag of yours that only contains AK isn't", af.anking_card_ids(col, list(other_tag.card_ids()), anking) == set())

print("== plan_suspend never lists an AnKing card, even when it sits in the deck you picked")
nids = [split.id, moved_out.id, own.id]
plan = af.plan_suspend(col, ["Mine"], nids, set(nids), anking=anking)
check("only your own card is suspended", plan["suspend"] == cids(own), plan["suspend"])

dyn = col.decks.new_filtered("Filtered study")
fd = col.decks.get(dyn); fd["terms"] = [[f'"deck:AnKing Step Deck::Cardio"', 100, 0]]; col.decks.save(fd)
col.sched.rebuild_filtered_deck(dyn)
check("(the AnKing card is in the filtered deck now)", col.get_card(cids(in_sub)[0]).odid == sub)
fplan = af.plan_suspend(col, ["Filtered study"], [in_sub.id], {in_sub.id}, anking=anking)
check("a filtered deck you picked: its AnKing cards are never suspended", fplan["suspend"] == [], fplan)
col.sched.empty_filtered_deck(dyn)

print("== Move to subdeck itself")
full = af.plan_move(col, "Mine", anking, [ank.id, split.id])
full.update(af.plan_suspend(col, ["Mine"], nids, set(nids), anking=anking))
af.move_and_remember(col, full)
check("your own matched card is suspended", all(queue(c) == -1 for c in cids(own)))
check("no AnKing card is suspended", all(queue(c) != -1 for n in (split, moved_out, in_sub, ank) for c in cids(n)),
      {n.id: [queue(c) for c in cids(n)] for n in (split, moved_out, in_sub, ank)})
col.undo()

print("== set_suspended refuses an AnKing card a plan lists by mistake")
af.set_suspended(col, cids(split) + cids(moved_out) + cids(own), [])
check("the AnKing cards stay unsuspended", all(queue(c) != -1 for n in (split, moved_out) for c in cids(n)))
check("your own card is suspended", all(queue(c) == -1 for c in cids(own)))
af.set_suspended(col, [], cids(split))
check("unsuspending an AnKing card still works (only suspending is refused)", all(queue(c) != -1 for c in cids(split)))
col.close()

print("== a collection with no AnKing deck: the note type alone (any case) marks an AnKing card")
col = Collection(os.path.join(tempfile.mkdtemp(), "c.anki2"))
basic = col.models.by_name("Basic")
lower = col.models.copy(basic); lower["name"] = "my anking cards"; col.models.update_dict(lower)
lower = col.models.by_name("my anking cards")
mine = col.decks.id("Mine")
typed = add(lower, mine, "lowercase AnKing note type")
own = add(basic, mine, "your own card")
check("no AnKing deck: the note type still counts, case-insensitively",
      af.anking_card_ids(col, cids(typed) + cids(own)) == set(cids(typed)))
plan = af.plan_suspend(col, ["Mine"], [typed.id, own.id], {typed.id, own.id})
check("... and plan_suspend leaves it out", plan["suspend"] == cids(own), plan["suspend"])

print("== many cards (more than one 500-card batch): AnKing ones are still found")
col2 = Collection(os.path.join(tempfile.mkdtemp(), "c.anki2"))
col, keep_col = col2, col
basic = col.models.by_name("Basic")
top, mine = col.decks.id("AnKing Step Deck"), col.decks.id("Mine")
many = [add(basic, mine, f"own {i}") for i in range(520)]
late = add(col.models.by_name("Basic (and reversed card)"), top, "AnKing note, one card moved into your deck")
col.set_deck([cids(late)[1]], mine)
ids = [c for n in many for c in cids(n)] + [cids(late)[1]]
check("an AnKing card past the first batch is found",
      af.anking_card_ids(col, ids, ["AnKing Step Deck"]) == {cids(late)[1]})
plan = af.plan_suspend(col, ["Mine"], [n.id for n in many] + [late.id], {n.id for n in many} | {late.id})
check("... and plan_suspend lists every own card but not it",
      len(plan["suspend"]) == 520 and cids(late)[1] not in plan["suspend"], len(plan["suspend"]))
col.close(); keep_col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
