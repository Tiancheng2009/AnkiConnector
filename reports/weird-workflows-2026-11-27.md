# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Grandparent by Badge Number
**The weird part:** you address a three-level deck tree only by numbers, and some of the numbers belong to the wrong kind of thing.
**Steps:**
1. `create_deck` "Par::Kid::Grand", "Par::Kiddo" and the look-alike "Parallel".
2. Collect one id of each kind: deck, note type (`list_note_types`), preset (`get_deck_options`), note and card.
3. Hand every id to `get_deck_options`, `rename_deck`, `cards_move`, `get_due_cards`, `update_deck_options` and `filtered_deck_action`.
4. `delete_decks` "Par::Kid" by its id and `list_decks` to see which branches fell.
**Payoff:** a map of which tools tell a deck id from a note-type id, and which grandchildren survive.
**Weirdness:** 2 🌀
**Strategies:** C16, C20

## 2. Prefix Twin Tag Pruning
**The weird part:** you prune a tag tree with garden shears that might also snip the neighbour's hedge called "medic".
**Steps:**
1. Tag notes `med::cardio::ecg`, `med`, `Med::Cardio` and the prefix twin `medic`.
2. `list_tags` with filter "med*" and "med::*" and `with_counts`.
3. `count` "tag:med", then `rename_tag` "med" to "bio".
4. `list_tags` again, check `medic` is untouched, then `undo`.
**Payoff:** a pruned tree and a neighbour who never noticed.
**Weirdness:** 2 🌀
**Strategies:** C16

## 3. Rename There and Back With a Twin
**The weird part:** every object is renamed onto its sibling's look-alike name and then marched straight back.
**Steps:**
1. `rename_deck` "Bio" to "chem" (Chem exists), then the result back to "Bio", then "Bio" to "bio" twice.
2. `rename_tag` "Exam" to "EXAM2" while "exam2" exists, then back.
3. `update_note_type` rename a note type to "basic", then back.
4. `note_type_fields` swap Front/Back through two renames in one call, then swap back and compare the note's text.
**Payoff:** proof that a round trip ends where it started.
**Weirdness:** 3 🌀
**Strategies:** S21, S6

## 4. Roll Call of Twins
**The weird part:** you take attendance in a class where half the pupils are named "Exam", "exam::sub" and "Exams".
**Steps:**
1. Add three notes tagged `Exam`, `exam::sub` and `Exams`.
2. `count` "tag:Exam" and `list_tags` "exam*" with counts.
3. `review_history` and `delete_notes` with one real id, the same id as text and one bogus id.
4. Compare each count with the notes that really exist.
**Payoff:** an honest register.
**Weirdness:** 2 🌀
**Strategies:** S8, S9

## 5. Undo Ledger at the Photo Lab
**The weird part:** every trip to the media darkroom is checked against the undo ledger, even the trips that were turned away at the door.
**Steps:**
1. `add_tags` a probe tag.
2. Call `store_media` with no source, with a missing file and with broken base64.
3. Call `undo` after each refusal.
4. Check the probe tag is gone after one `undo`.
**Payoff:** an undo button that never "undoes" a refused errand.
**Weirdness:** 3 🌀
**Strategies:** C15

## 6. Deepest Grandchild Limits
**The weird part:** you set the strictest and loosest daily limits on the deepest deck and watch whether the grandparents feel it.
**Steps:**
1. Build "Par::Kid::Grand" with a card in each level.
2. `set_deck_preset` the grandchild to a new preset and `update_deck_options` its `new.perDay` to 0, then 9999.
3. `list_decks` with `include_stats` and `get_due_cards` for "Par".
4. `filtered_deck` "deck:Par" with limit 1 and 99999.
**Payoff:** limits that stay where they were put.
**Weirdness:** 3 🌀
**Strategies:** C16, S5

## 7. One Rotten Label in the Tag Bag
**The weird part:** every batch you hand over has one item that isn't even a word.
**Steps:**
1. `add_tags` a probe tag.
2. Call `add_tags`, `remove_tags`, `delete_media`, `review_history`, `note_type_fields` and `create_note_type` with one `None` or number last in the list.
3. After each, read `undo_status` and call `undo`.
4. Check the probe tag is what `undo` removed.
**Payoff:** a bag that is refused whole, with nothing left behind in the undo history.
**Weirdness:** 3 🌀
**Strategies:** S10, C15

## 8. Neighbour Watch for a Note Type Swap
**The weird part:** you photograph every other card on the street before and after one note changes its type.
**Steps:**
1. Add three reversed-card notes; answer one card and flag another.
2. Snapshot queue, due, flag, deck and interval of every card.
3. `change_note_type` one note to Basic, `note_type_fields` reposition a field, `cards_set_due` one card, `update_note_type` remove a template.
4. Diff the snapshots after each call.
**Payoff:** only the cards you named changed.
**Weirdness:** 2 🌀
**Strategies:** C5

## 9. Honest Receipt From the Review Desk
**The weird part:** you ask for a receipt for cards that were never bought.
**Steps:**
1. Answer a card with `answer_card`.
2. `review_history` with that card and a made-up id.
3. `cards_bury` with `bury: false` on cards that aren't buried.
4. `find_duplicates` on the Back field and compare with what you know is there.
**Payoff:** counts you can trust.
**Weirdness:** 2 🌀
**Strategies:** S8

## 10. Straße and STRASSE at the Deck Desk
**The weird part:** you name decks, tags, fields and templates with letters whose upper and lower case are different lengths (ß/SS, final sigma, Kelvin sign).
**Steps:**
1. `create_deck` "Straße", then "STRASSE"; "ΟΔΟΣ", then "οδοσ"; "KelvinK", then "kelvink".
2. `list_decks` with filter "STRASSE" and "οδοσ".
3. `add_tags` "Straße" and "STRASSE", then `remove_tags` "strasse".
4. `create_note_type` with fields and templates "Straße"/"STRASSE"; `note_type_fields`, `add_notes`, `get_notes` with "STRASSE".
**Payoff:** every tool agrees with Anki on which names are the same.
**Weirdness:** 4 🌀
**Strategies:** S2, S14 (+ new C24)
