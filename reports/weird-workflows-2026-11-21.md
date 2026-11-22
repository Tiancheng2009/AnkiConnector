# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Note Type by Badge Number
**The weird part:** You never call a note type by its name, only by the id badge `get_note_type` printed, the way a clerk reads it back to you (with spaces, or as 1.7e12).
**Steps:**
1. `list_note_types` and copy the `id` of "Basic".
2. `get_note_type` with that id as a number, as `" <id> "` with stray spaces, and as `<id>.0`.
3. Repeat with the look-alikes " Basic", "basic" and a full-width "１".
4. Compare each answer with the deck tools, which accept the same spellings for deck ids.
**Payoff:** A note type that answers to its badge number however it is read out.
**Weirdness:** 🌀
**Strategies:** S2, S9

## 2. The Last Row Always Leaves
**The weird part:** You ask for "everything but nothing less" by passing a limit of -1, the way some APIs spell "no limit".
**Steps:**
1. Add four notes and three media files.
2. `sql_query "select id from notes"` with `limit` 0, then -1, then -2.
3. `list_media` with `limit` -1 and -2.
4. Compare with `search_notes limit -1`, which returns everything.
**Payoff:** You learn whether "-1" means "all" or "all but one" in each tool.
**Weirdness:** 🌀🌀
**Strategies:** S5

## 3. Musical Chairs for Fields
**The weird part:** You rearrange a note type's fields by shouting seat numbers that don't exist ("go to seat 9", "go to seat -1").
**Steps:**
1. `note_type_fields` on "Basic" with `reposition {"Front": 1}` (a real seat) and confirm_full_sync.
2. Then `reposition {"Front": 9}` and `reposition {"Front": -1}`.
3. On "Basic (and reversed card)", `reposition {"Back": -5}`.
4. `get_note_type` after each and compare the field order with what was asked.
**Payoff:** Fields only sit where a seat exists, or you're told there is no such seat.
**Weirdness:** 🌀🌀
**Strategies:** S10

## 4. Two Spellings at the Tag Desk
**The weird part:** Every tag is handed in twice, once in each case, like a guest who signs the register as "EXAM::Heart" and "exam::heart".
**Steps:**
1. `add_tags` "Exam::Cardio" to a note.
2. `rename_tag` from "exam::cardio" to "Exam::Heart".
3. `remove_tags` with ["EXAM::heart", "exam::HEART"] and note ids `[id, "id"]`.
4. `list_tags with_counts` and compare with `get_notes`.
**Payoff:** One tag, one count, whatever the spelling.
**Weirdness:** 🌀🌀
**Strategies:** S12, S14

## 5. Media Lint Roller
**The weird part:** You roll a lint roller over the media folder and the tag list, using names full of `_`, `*`, `\` and accents, and count what comes off.
**Steps:**
1. Store "a b_*.txt" and add/remove tags `a_b*`, `c\d`, `é::x`.
2. `clear_unused_tags` twice; compare `removed` with `list_tags`.
3. `delete_media` with the name, its case twin and "./" in front; compare `trashed` with `list_media`.
**Payoff:** Honest counts from the cleanup tools.
**Weirdness:** 🌀🌀🌀
**Strategies:** S8, S2

## 6. The Study Room That Never Opened
**The weird part:** You book a cram room (filtered deck) for a subject you have no cards in, in the middle of an edit you may want to undo.
**Steps:**
1. `add_tags` "real" to a note (a write you might regret).
2. `filtered_deck` "New" with `search: "deck:Nope"` (matches nothing), and again updating an existing filtered deck.
3. `undo`: the tag should come off.
**Payoff:** A failed booking doesn't cost you your undo.
**Weirdness:** 🌀🌀🌀
**Strategies:** S10, S1

## 7. The Infinite Cram Session
**The weird part:** You ask for a filtered deck of ten billion cards, and one with a blank search.
**Steps:**
1. `filtered_deck` with `limit` 10**10, then `limit2` 2**33.
2. `filtered_deck` with `limit` 2**31 and `search ""`.
3. Compare with Anki's own Filtered Deck window, which allows 1 to 99999.
**Payoff:** A clear "too many" instead of Anki's bare "Value out of range".
**Weirdness:** 🌀🌀🌀
**Strategies:** S5, S17

## 8. Undo Insurance Audit
**The weird part:** After every real change you deliberately ask Anki for something it will refuse, then cash in your undo.
**Steps:**
1. `add_tags` "real" to a note.
2. One of: `create_deck "Filt::Kid"` under a filtered deck, `rename_deck` into it, `rename_tag` to "a b", `find_replace` with regex "(", `cards_move` into the filtered deck, `cards_flag 9`.
3. `undo` and check the tag "real" is gone; repeat for each refusal.
**Payoff:** A map of which refusals keep your undo and which silently burn it.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S16

## 9. One Card, Three Name Tags at the Review Desk
**The weird part:** The same card asks for its history three times in one breath, as a number, a string and a padded string.
**Steps:**
1. `review_history` with `card_ids [cid, "cid", " cid"]`.
2. `get_cards` with `[cid, "cid"]`.
3. Compare entry counts with the same call made with one spelling.
**Payoff:** No phantom double history.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S12

## 10. Peek at the Shelf With a Negative Ruler
**The weird part:** Between a write and its undo you measure the media shelf and the database with rulers that start below zero.
**Steps:**
1. `add_tags` "probe" to a note.
2. `list_media limit -1`, `sql_query limit -1`, `list_tags with_counts filter "*"`.
3. `undo` and check the tag is gone and nothing else moved; compare row/file counts with `total`/`row_count`.
**Payoff:** Reads that neither break undo nor quietly hide the last item.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S1, S5
