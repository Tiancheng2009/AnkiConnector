exec(open(__file__.replace("test_2am.py", "test_safety.py")).read().split('print("== raw access")')[0])
"""Ten odd workflows a sleepy user (and their assistant) might run at 2 AM. Each one pokes at inputs that are easy
to get wrong when tired: numeric deck names, whitespace-only searches, wildcard characters in tags, negative
paging, emoji everywhere, studying in circles, and so on. Uses the same harness as test_safety.py."""
import contextlib


def mk(front, back="b", deck=1, tags=()):
    note = col.new_note(col.models.by_name("Basic")); note["Front"], note["Back"] = front, back
    note.tags = list(tags); col.add_note(note, deck); return note


n_count = lambda: col.db.scalar("select count() from notes")
must = lambda cond: cond or 1 / 0


def refused(fn):
    """Passes when fn raises anything (for errors worded by Anki's backend, whose text may change)."""
    try:
        fn()
    except Exception:
        return True
    raise AssertionError("expected an error")

print("== 1. Numeric deck names: the user's decks are called '1', '2024' and '3am'")
default_id = col.decks.id_for_name("Default")
call("create_deck", {"name": "2024"}); call("create_deck", {"name": str(default_id)})
call("create_deck", {"name": "3am"})
n1 = mk("numeric deck card")
c1 = n1.cards()[0].id
named_like_default = col.decks.id_for_name(str(default_id))
check("moving to the deck NAMED like Default's id goes to that deck, not Default",
      lambda: must(call("cards_move", {"card_ids": [c1], "deck": str(default_id)})["deck"] == str(default_id)
                   and col.get_card(c1).did == named_like_default))
check("a numeric id passed as a number still means the id",
      lambda: must(call("cards_move", {"card_ids": [c1], "deck": default_id})["deck"] == "Default"))
check("deck '2024' (no deck has that id) is found by name",
      lambda: must(call("cards_move", {"card_ids": [c1], "deck": "2024"})["deck"] == "2024"))
check("get_deck_options on deck named '2024' works", lambda: call("get_deck_options", {"deck": "2024"}))
check("rename deck '3am' to '4am'", lambda: must(call("rename_deck", {"deck": "3am", "new_name": "4am"})["name"] == "4am"))

print("== 2. Whitespace-only search on a destructive tool (a blank line pasted at 2 AM)")
before = n_count()
for q in (" ", "\n", "\t  "):
    check(f"delete_notes query={q!r} refused, not 'delete everything'",
          lambda: call("delete_notes", {"query": q}), "non-empty query")
check("no notes were deleted", lambda: must(n_count() == before))
check("cards_forget query='  ' refused", lambda: call("cards_forget", {"query": "  "}), "non-empty query")
check("explicit whole-collection search still works for reads", lambda: must(call("count", {"query": ""})["notes"] == before))

print("== 3. Tags with Anki wildcard characters: 'a_b', 'a*b', 'x'")
ta = mk("tag underscore", tags=["a_b"]); tb = mk("tag other", tags=["axb"]); tc = mk("tag star", tags=["a*b"])
counts = {r["tag"]: r["notes"] for r in call("list_tags", {"with_counts": True})}
check("list_tags counts 'a_b' exactly (not 'axb' too)", lambda: must(counts.get("a_b") == 1))
check("list_tags counts 'a*b' exactly", lambda: must(counts.get("a*b") == 1))
check("list_tags counts 'axb'", lambda: must(counts.get("axb") == 1))

print("== 4. Odd paging: negative limits/offsets, strings, huge offsets")
for i in range(5):
    mk(f"page {i}", tags=["paging"])
check("limit as string '2'", lambda: must(call("search_notes", {"query": "tag:paging", "limit": "2"})["returned"] == 2))
check("huge offset returns nothing", lambda: must(call("search_notes", {"query": "tag:paging", "offset": 10**9})["returned"] == 0))
check("negative offset doesn't wrap around to the end",
      lambda: must(call("search_notes", {"query": "tag:paging", "offset": -2, "limit": 5})["returned"] == 5))
check("negative limit doesn't silently drop results from the end",
      lambda: must(call("search_notes", {"query": "tag:paging", "limit": -1})["returned"] in (0, 5)))

print("== 5. Emoji, RTL, zero-width and very long text")
weird = ["🦉 night owl 🌙", "مرحبا بالعالم", "zero​width", "x" * 50000, "<b>bold</b> & <i>it</i>", "🧪" * 200]
r = call("add_notes", {"notes": [{"deck": "🌙 Night::🦉 Owls", "fields": {"Front": w, "Back": w}, "tags": ["🌙", "عربى"]}
                                 for w in weird]})
check("all weird notes added", lambda: must(r["added"] == len(weird)))
check("emoji deck nested correctly", lambda: must(col.decks.id_for_name("🌙 Night::🦉 Owls")))
check("search by emoji tag", lambda: must(call("count", {"query": "tag:🌙"})["notes"] == len(weird)))
check("list_tags counts emoji tag", lambda: must({t["tag"]: t["notes"] for t in call("list_tags", {"with_counts": True})}.get("🌙") == len(weird)))
check("find_replace emoji -> text", lambda: must(call("find_replace", {"query": "tag:🌙", "search": "🦉", "replacement": "owl"})["notes_changed"] >= 1))
check("rename emoji deck", lambda: call("rename_deck", {"deck": "🌙 Night", "new_name": "☀️ Day"}))
check("list_decks glob with emoji", lambda: must(len(call("list_decks", {"filter": "☀️*"})) == 2))

print("== 6. Studying in circles: answer, undo, answer, with odd ratings and times")
sn = mk("study me"); sc = sn.cards()[0].id
for rating in (3, 1, 4, 2):
    check(f"answer rating {rating}", lambda: call("answer_card", {"card_id": sc, "rating": rating}))
check("rating '3' as a string accepted", lambda: call("answer_card", {"card_id": sc, "rating": "3"}))
check("rating 0 refused", lambda: call("answer_card", {"card_id": sc, "rating": 0}), "rating must be 1-4")
check("rating 5 refused", lambda: call("answer_card", {"card_id": sc, "rating": 5}), "rating must be 1-4")
check("rating 2.9 refused (not truncated to HARD)", lambda: call("answer_card", {"card_id": sc, "rating": 2.9}), "rating must be 1-4")
for bad in ("2.9", "good", None, float("nan"), float("inf")):
    check(f"rating {bad!r} refused clearly", lambda: call("answer_card", {"card_id": sc, "rating": bad}), "rating must be 1-4")
check("negative seconds refused", lambda: call("answer_card", {"card_id": sc, "rating": 3, "seconds": -50}),
      "seconds must be between 0 and 3600")
check("only the five good answers were logged, none with negative time",
      lambda: must(col.db.first("select count(), min(time) >= 0 from revlog where cid=?", sc) == [5, 1]))
check("rating 3.0 is 3", lambda: (call("answer_card", {"card_id": sc, "rating": 3.0}),
      must(col.db.scalar("select ease from revlog where cid=? order by id desc limit 1", sc) == 3)))
check("flag 2.9 refused (not truncated to orange)", lambda: call("cards_flag", {"card_ids": [sc], "flag": 2.9}), "flag must be 0-7 (got 2.9)")
check("the refused flag changed nothing", lambda: must(col.get_card(sc).user_flag() == 0))
check("undo the last answer", lambda: must(call("undo", {})["undone"] == "AI assistant: answer_card"))
check("study_stats days=-3 refused clearly", lambda: call("study_stats", {"days": -3}), "days must be 1 or more")
check("study_stats days=0 still means today", lambda: must(call("study_stats", {"days": 0})["days"] >= 1))
check("review_history for the card", lambda: must(len(call("review_history", {"card_ids": [sc]})) >= 4))

print("== 7. Deck shuffles: nest a deck under itself, filtered decks with a normal deck's name")
call("create_deck", {"name": "Loop"})
mk("loop card", deck=col.decks.id_for_name("Loop"))
check("rename deck into its own child keeps its cards",
      lambda: (call("rename_deck", {"deck": "Loop", "new_name": "Loop::Loop"}),
               must(call("count", {"query": '"deck:Loop::Loop"'})["cards"] == 1)))
check("filtered deck over an existing regular deck name refused clearly",
      lambda: call("filtered_deck", {"name": "2024", "search": "deck:4am"}), "normal deck")
check("deck '2024' is still a normal deck", lambda: must(not col.decks.is_filtered(col.decks.id_for_name("2024"))))
fid = call("filtered_deck", {"name": "Insomnia", "search": "tag:paging"})["deck_id"]
check("moving cards INTO a filtered deck refused", lambda: call("cards_move", {"query": "tag:🌙", "deck": "Insomnia"}), "filtered")
check("filtered_deck_action on a normal deck refused clearly",
      lambda: call("filtered_deck_action", {"deck": "2024", "action": "empty"}), "is a normal deck, not a filtered deck")
check("filtered deck with zero matches explains why", lambda: call("filtered_deck", {"name": "Nothing", "search": "tag:nonexistent_zzz"}), "No cards matched")

print("== 8. Bulk at 2 AM: 1500 notes in one call, one regex across all, one undo")
before = n_count()
r = call("add_notes", {"notes": [{"deck": "Bulk", "fields": {"Front": f"bulk {i}", "Back": "zzz"}, "tags": ["bulk"]}
                                 for i in range(1500)]})
check("1500 added", lambda: must(r["added"] == 1500))
check("regex replace across all", lambda: must(call("find_replace", {"query": "tag:bulk", "search": r"z+", "replacement": "sleep",
                                                                      "regex": True})["notes_changed"] == 1500))
check("one undo reverts the replace", lambda: (call("undo", {}), must(col.get_note(col.find_notes("tag:bulk")[0])["Back"] == "zzz")))
check("one undo reverts the 1500 adds", lambda: (call("undo", {}), must(n_count() == before)))
r = call("add_notes", {"notes": [{"deck": f"Many::D{i}", "fields": {"Front": f"many {i}"}} for i in range(40)]})
check("40 new decks in one call: still one undo step, or the assistant is told",
      lambda: must(col.undo_status().undo == "AI assistant: add_notes" or "undo_warning" in r))
check("same front twice in one call: the second is a duplicate",
      lambda: must([("error" in x) for x in call("add_notes", {"notes": [{"fields": {"Front": "twin"}},
                                                                          {"fields": {"Front": "twin"}}]})["results"]]
                   == [False, True]))
check("...unless duplicates are allowed",
      lambda: must(call("add_notes", {"notes": [{"fields": {"Front": "twin2"}}, {"fields": {"Front": "twin2"}}],
                                      "allow_duplicates": True})["added"] == 2))
check("mixed good and bad notes: good ones added, ids line up",
      lambda: (lambda r: must(r["added"] == 2 and "error" in r["results"][1]
                              and col.get_note(r["results"][2]["note_id"])["Front"] == "good 2"))(
          call("add_notes", {"notes": [{"fields": {"Front": "good 1"}}, {"fields": {"Nope": "x"}},
                                       {"fields": {"Front": "good 2"}}]})))

print("== 9. Self-referencing edits: same note twice in one batch, tag renamed to itself / to nothing")
dn = mk("dup update")
check("same note twice: last write wins",
      lambda: (call("update_notes", {"updates": [{"note_id": dn.id, "fields": {"Back": "one"}},
                                                  {"note_id": dn.id, "fields": {"Back": "two"}}]}),
               must(col.get_note(dn.id)["Back"] == "two")))
check("unknown note in a batch changes nothing",
      lambda: call("update_notes", {"updates": [{"note_id": dn.id, "fields": {"Back": "three"}}, {"note_id": 1, "fields": {}}]}),
      "Note not found")
check("...and the first update was not applied", lambda: must(col.get_note(dn.id)["Back"] == "two"))
check("rename tag to itself", lambda: call("rename_tag", {"old": "paging", "new": "paging"}))
check("rename tag to empty string refused", lambda: refused(lambda: call("rename_tag", {"old": "paging", "new": ""})))
check("paging tag still on its notes", lambda: must(call("count", {"query": "tag:paging"})["notes"] == 5))
check("add_tags with an empty tag list refused or harmless", lambda: call("add_tags", {"query": "tag:paging", "tags": []}))

print("== 10. Sleepy SQL-ish order strings and searches")
check("order that already says 'order by' works",
      lambda: must(call("search_cards", {"query": "", "order": "ORDER BY c.id desc", "limit": 1})["returned"] == 1))
check("plain order works", lambda: must(call("search_cards", {"query": "", "order": "c.id desc", "limit": 1})["returned"] == 1))
check("stacked statement in order refused",
      lambda: refused(lambda: call("search_cards", {"query": "", "order": "c.id; delete from notes"})))
check("notes still there", lambda: must(n_count() > 0))
check("unbalanced quote search gives a readable error", lambda: call("search_notes", {"query": '"unclosed'}), "Invalid search")
check("search with only a minus doesn't crash", lambda: call("count", {"query": "-"}) or True)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
