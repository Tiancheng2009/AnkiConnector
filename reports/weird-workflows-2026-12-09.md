# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Understudy Who Never Gets a Line
**The weird part:** every batch you send has a perfect lead actor and a hopeless understudy in the second slot, to see whether the understudy ever sneaks on stage.
**Steps:**
1. `add_notes` twelve cards into a deck called "Pg" and tag one note "probe" with `add_tags`.
2. `update_notes` with a good first update and a second update naming a field "Nope".
3. `cards_edit` with `{"ivl": 9, "memory_state": null}` (a good key, then a forbidden one).
4. `delete_decks ["Pg", "NoSuch"]`, `set_deck_preset` with a missing second deck, `cards_move` with a missing second id.
5. `update_deck_options` with a good "new" section and a bad "rev"/"lapse" section; `undo_status` after each.
**Payoff:** proof that the understudy is always sent home before the curtain rises.
**Weirdness:** 🌀
**Strategies:** S33

## 2. The Negative Ruler Archive
**The weird part:** you measure every list in the collection with a ruler that starts at -1.
**Steps:**
1. `sql_query` "select id from cards order by id" with `limit` -1, -2 and 10**6.
2. `review_history` for one card with three reviews, `limit` 2, -1 and 0.
3. `grammar_check_cards` and `list_media` with `limit` -1 and `offset` -2.
4. Compare each `returned`/row count with its `total`.
**Payoff:** a ruler that never hides the last centimetre.
**Weirdness:** 🌀
**Strategies:** S20

## 3. The Stranger's Passport at the Zero Gate
**The weird part:** a border guard who is handed someone else's passport, stamped with the number zero.
**Steps:**
1. Collect one id of each kind: deck, note type, note, card.
2. `cards_move` with a note type id as the deck; `get_note_type` with a deck id; `get_due_cards` and `filtered_deck_action` with a note type id.
3. Repeat with `limit` 0 and `offset` 0 on the read tools.
4. Check every refusal says "not found" and nothing was created.
**Payoff:** a border that turns away every forged passport.
**Weirdness:** 🌀🌀
**Strategies:** S5, C20

## 4. The Rotten Apple at the End of the Shelf
**The weird part:** you put the one bad item exactly where Python's `-1` would point.
**Steps:**
1. `note_type_fields` with a good rename and a removal of a field that doesn't exist, last in the list.
2. `update_note_type` with a good template edit and a bad template last.
3. `search_notes` with `limit` -1 and `offset` -1 while the batch is refused.
4. Drop Anki's caches and re-read the note type.
**Payoff:** the last apple on the shelf can't spoil the others.
**Weirdness:** 🌀🌀
**Strategies:** S10, S20

## 5. The Menu Board in the Wrong Alphabet
**The weird part:** you order from the two enum menus in every shape except the one printed on the board.
**Steps:**
1. `filtered_deck_action` with action "REBUILD ", "Empty", ["empty"], null, 1 and true.
2. `gui_show` with screen "Decks", "review ", null and 5.
3. `add_notes` with a batch `[null, "x", {fields}]`; `update_deck_options` with `changes` as a list.
4. Check what the deck and queue look like after each call.
**Payoff:** a waiter who never brings the wrong dish.
**Weirdness:** 🌀🌀
**Strategies:** C26, S30

## 6. The Seismograph at the Enum Kiosk
**The weird part:** you leave a seismograph on the counter while shouting enum values at the kiosk.
**Steps:**
1. Read `select scm from col` with `sql_query`.
2. Create a filtered deck "FK" and call `filtered_deck_action` with eight spellings of its two actions, one second apart.
3. Re-read `scm` after each call.
4. Check the undo step after each refusal.
**Payoff:** no surprise full sync for a misspelt button.
**Weirdness:** 🌀🌀🌀
**Strategies:** S30, S26

## 7. The Zero-Second Speed Reader
**The weird part:** you claim to answer cards in no time at all, and check the stopwatch believes you.
**Steps:**
1. `add_notes` six cards.
2. `answer_card` each with `seconds` 0, 0.0, "0", 0.4, 3600 and left out.
3. Read the revlog `time` for each with `sql_query`.
4. Compare: 0 seconds must be recorded as 0, not as the default 10.
**Payoff:** an honest stopwatch for the speed reader.
**Weirdness:** 🌀🌀🌀
**Strategies:** S19

## 8. The Telegram Typed in Quotation Marks
**The weird part:** every number and flag arrives as a quoted string, as a chat app might send it.
**Steps:**
1. `cards_flag` with `flag` "3" and a string card id.
2. `answer_card` with rating "3" and seconds "5"; `study_stats` days "7".
3. `get_due_cards` limit "3", `cards_reposition` start "2" step "0", `search_notes` limit "2" offset "1".
4. `sql_query` limit "2" and `list_media` limit "0".
**Payoff:** a telegraph office that reads quotes as numbers.
**Weirdness:** 🌀🌀🌀
**Strategies:** S4

## 9. The Permit Office That Asks About Nothing
**The weird part:** you bring the permit office empty forms and forms missing a signature, and count how often the clerk rings the homeowner.
**Steps:**
1. Hook the Allow/Deny prompt so each question is recorded.
2. `delete_decks` with `decks: []`.
3. `update_note_type` removing "Card 2", adding a template and changing the sort field, each without `confirm_full_sync`.
4. `note_type_fields`, `delete_notes` and `change_note_type` with empty or unconfirmed arguments, for comparison.
5. Count the prompts: a call that will be refused anyway must not ring the person first.
**Payoff:** the homeowner is only disturbed for a permit that can actually be granted.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S24, S35

## 10. The Page-Turner With a Blank Bookmark
**The weird part:** you read the collection one five-card page at a time, using a bookmark that is a single space.
**Steps:**
1. `add_notes` twelve notes into "Pg".
2. Walk `search_notes` and `search_cards` (default order, `c.due`, `n.sfld desc`) with `limit` 5 and offsets 0, 5, 10; join the pages.
3. Check the pages hold every card once and `total` never changes.
4. Call `study_stats`, `count` and `search_notes` with `query` " " (a blank bookmark).
**Payoff:** a book that reads the same however you turn its pages.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S5, C38
