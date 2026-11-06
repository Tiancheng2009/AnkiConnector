# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Tag Compost Heap
**The weird part:** You garden your tags like a vegetable patch, with thinning, grafting and composting.
**Steps:**
1. Call `list_tags` with `with_counts: true` and sort the result by `notes`.
2. Graft synonyms together: call `rename_tag` (e.g. `old: "bio"`, `new: "biology"`) for each pair you find.
3. Compost the dead ones: call `remove_tags` on the tags with one note, then `clear_unused_tags`.
4. Call `list_tags` with `with_counts: true` again and write the before/after counts in a note tagged `garden::log`.
**Payoff:** A tidy tag list, plus a small diary of how your topics grew and died.
**Weirdness:** 🌀

## 2. Collection Census Day
**The weird part:** Once a year your collection fills in a census form about itself.
**Steps:**
1. Call `collection_info` for the headline counts (notes, cards, decks, note types).
2. Call `count` with `is:new`, `is:suspended`, `prop:lapses>=5` and `added:365` for the finer questions.
3. Call `add_notes` into deck `Census` with a note whose front is the year and whose back is the numbers in a table.
4. Call `cards_set_due` on that card with `days: "365"` so next year's census day reminds you.
**Payoff:** A yearly snapshot you can compare to last year's, one card at a time.
**Weirdness:** 🌀🌀

## 3. Bury the Hatchet
**The weird part:** After a real argument, you call a 24-hour truce with the cards on that topic too.
**Steps:**
1. Call `search_cards` with `query: "tag:<topic of the argument>"` to see who is involved.
2. Call `cards_bury` on them (`bury: true`) so none of them shows up today.
3. Call `get_due_cards` for the deck to check that the truce holds.
4. The next morning, call `cards_bury` with `bury: false` to make peace and study them again.
**Payoff:** A peaceful study day, and a small ritual for letting things go.
**Weirdness:** 🌀🌀

## 4. Deck Family Tree
**The weird part:** Your decks get sorted into generations by the year they were born.
**Steps:**
1. Call `list_decks`; each `deck_id` is the creation time in milliseconds, so work out each deck's birth year.
2. Call `rename_deck` to move each top-level deck under `Generations::<year>` (e.g. `Generations::2024::Spanish`).
3. Call `list_decks` again and admire the family tree.
4. Call `rename_deck` again to send everyone home when the reunion is over.
**Payoff:** You see at a glance which study eras you lived through.
**Weirdness:** 🌀🌀

## 5. Preset Swap Meet
**The weird part:** Two decks swap their study habits for a week, like a house swap.
**Steps:**
1. Call `get_deck_options` on deck A and deck B and save both presets.
2. Call `set_deck_preset` with `decks: ["A"]` and the name of B's preset, and the other way round.
3. Study both decks for a week, then call `study_stats` with `query: "deck:A"` and `query: "deck:B"`.
4. Call `set_deck_preset` again to send each deck home to its own preset.
**Payoff:** You learn whether a deck's settings or its content is what makes it hard.
**Weirdness:** 🌀🌀🌀

## 6. Media Lost & Found Office
**The weird part:** You run a lost-property office for the images and sounds in your collection.
**Steps:**
1. Call `check_media` to get the `missing` list (lost) and the `unused` list (found).
2. For each missing file, call `store_media` with a tiny placeholder ("LOST: please return") under the same name.
3. For each unused file, call `get_media` to look at it, then `delete_media` to move it to the media trash.
4. Call `check_media` again: the lost list should be empty, and the found list should be empty too.
**Payoff:** No more broken images in reviews, and a cleaner media folder.
**Weirdness:** 🌀🌀🌀

## 7. The Forgetting Ritual
**The weird part:** You deliberately forget your proudest cards to find out if you really knew them.
**Steps:**
1. Call `search_cards` with `query: "prop:ivl>=180"`, `order: "c.ivl desc"` and `limit: 5`.
2. Save their `review_history`, the record of their long careers.
3. Call `cards_forget` on them with `restore_position: true` and `reset_counts: false`.
4. Study them as new cards; if you pass them all first time, write yourself a congratulations note with `add_notes`.
**Payoff:** An honest test of long-term memory, at the cost of five cards.
**Weirdness:** 🌀🌀🌀🌀

## 8. Coin-Flip Sandbox
**The weird part:** You let a coin answer your cards to watch how the scheduler reacts to pure luck.
**Steps:**
1. Call `add_notes` with five notes into a new deck `Sandbox::Coin`.
2. Twenty times: flip a coin and call `answer_card` with `rating: 3` for heads, `rating: 1` for tails.
3. Call `review_history` for the five cards and chart how the intervals grow and crash.
4. Call `delete_decks` with `["Sandbox::Coin"]` to clear the sandbox away.
**Payoff:** An intuitive feel for how the scheduler punishes and rewards, without touching real cards.
**Weirdness:** 🌀🌀🌀🌀

## 9. Mirror Cards
**The weird part:** You build a note type that shows each card backwards, and switch a few notes into it.
**Steps:**
1. Call `create_note_type` named `Mirror` with fields `Front`, `Back` and two templates: Forward and Backward.
2. Pick five notes with `search_notes` and call `change_note_type` to `Mirror` (after the user agrees to `confirm_full_sync: true`).
3. Call `get_cards` with `render: true` on the new Backward cards to check they really show the answer side first.
4. Study the mirrored cards and see which facts you only know in one direction.
**Payoff:** You find the facts you only know one way round.
**Weirdness:** 🌀🌀🌀🌀🌀

## 10. Field-Name Poetry
**The weird part:** You write a poem in the field names of a note type, and read it in the editor.
**Steps:**
1. Call `create_note_type` named `Poem` with fields `Line1`, `Line2`, `Line3` and one simple template.
2. Call `note_type_fields` with `rename` to turn the fields into the three lines of your poem (with `confirm_full_sync: true`).
3. Call `note_type_fields` with `reposition` to change the order of the lines and find a better ending.
4. Call `get_note_type` to read the finished poem in its fields list, then `gui_add_cards` to see it in the Add window.
**Payoff:** A tiny poem hidden where nobody expects one.
**Weirdness:** 🌀🌀🌀🌀🌀
