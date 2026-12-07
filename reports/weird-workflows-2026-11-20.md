# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Stats Between Breaths
**The weird part:** you only allow yourself to look at your statistics in the half-second between tagging a note and changing your mind.
**Steps:**
1. `add_tags` a note with `probe`.
2. Call one read tool with a field name in the wrong case (`search_notes` fields `["FRONT"]`, `find_duplicates` field `"front"`, `count` `FRONT:cell*`), or `study_stats`, `list_decks`, `get_deck_options`, `get_due_cards`.
3. `undo` and check the tag is gone and nothing else moved.
4. Repeat for 15 read tools.
**Payoff:** a statistics habit that never leaves a trace.
**Weirdness:** 1 🌀
**Strategies:** S1, S14

## 2. Midnight Odometer
**The weird part:** you drive every time-and-size dial past its end stop to see where the needle breaks.
**Steps:**
1. `cards_set_due` with days `-3`, `1000000000`, `2.5`, `0!`.
2. `cards_reposition` with start `10**12`, step `-1`, start `2.5`.
3. `answer_card` with seconds `0.5`, `"7"`, `3600.5`; `study_stats` with days `10**9`, `2.5`.
4. `filtered_deck` with limit `-5`, `10**9`, `2.5` and order `99`, `-1`, `9`.
**Payoff:** a map of which dials refuse clearly and which just give up.
**Weirdness:** 2 🌀
**Strategies:** C13

## 3. Deck by Three Names Choir
**The weird part:** one deck is called by its name, its id as a number, its id as text and its lower-case twin, all in one breath.
**Steps:**
1. `delete_decks ["Chem", "<id>", " chem", <id>]` and check one deck is counted.
2. `set_deck_preset` with `["Bio", "<id>", <id>, "BIO"]`.
3. `cards_move` the same card twice (number and string) to `" chem"`, then to `"CHEM::"`.
4. `get_due_cards`, `get_deck_options`, `filtered_deck_action` and `create_deck` with `" chem"`.
**Payoff:** proof that the tools agree on which deck you mean.
**Weirdness:** 2 🌀
**Strategies:** S12, S14

## 4. Filtered Peek-a-Boo
**The weird part:** you peek into a filtered deck named `Cram "now"_*` only between a write and its undo.
**Steps:**
1. Build the filtered deck with `filtered_deck`.
2. `add_tags` a probe, then call `get_due_cards` (by name twin and id), `list_decks` with stats, `get_deck_options`, `study_stats`, `search_cards deck:filtered`.
3. `undo` after each and check the tag, the current deck and the undo label.
**Payoff:** cramming without footprints.
**Weirdness:** 3 🌀
**Strategies:** S18, S1

## 5. Phone-Keypad Deck Names
**The weird part:** decks are addressed the way a phone keypad would type them: `007`, `7`, ` <id>`, `<id>.0`, `+<id>`, full-width `１`.
**Steps:**
1. Make decks `007` and `Bio`.
2. `cards_move` a card to each keypad spelling and list the decks after.
3. `get_deck_options`, `rename_deck`, `add_notes`, `set_deck_preset` with `" 1"` and `"1 "`.
4. `get_note_type` and `add_notes` with the note type id as text, with and without spaces.
**Payoff:** a deck list free of decks named after numbers you never meant as names.
**Weirdness:** 3 🌀
**Strategies:** S4, S9

## 6. Filtered Deck Family Tree
**The weird part:** you try to give a filtered deck children, parents and a preset, as if it were a normal deck.
**Steps:**
1. `create_deck`, `rename_deck` and `filtered_deck` a child under the filtered deck.
2. `add_notes` into a new child under it.
3. Make a filtered deck under a normal deck (`Bio::F3`).
4. `cards_move` into the filtered deck by id, `set_deck_preset` on it, then `delete_decks` it and check the cards went home.
**Payoff:** a family tree with no impossible branches.
**Weirdness:** 3 🌀
**Strategies:** S18

## 7. Note Type Photocopy Return
**The weird part:** you photocopy a note type with `get_note_type` and post every page back to the write tools.
**Steps:**
1. `get_note_type` "Basic (and reversed card)" and feed its fields, templates, css and cloze to `create_note_type`.
2. Send its templates, css and `sort_field` back to `update_note_type`.
3. Set the sort field to Back, read it, set it to Front, then write the read value back.
4. Echo `field_options` ords to `note_type_fields` reposition; photocopy Cloze too.
**Payoff:** a note type that survives a round trip through its own description.
**Weirdness:** 4 🌀
**Strategies:** S13

## 8. Reading the Manual to a Twin
**The weird part:** you read each tool's documented example aloud, but to the example's look-alike twin.
**Steps:**
1. `create_deck "Languages::Spanish"`, then `"languages::spanish"`; `list_decks` `Spanish*`, `spanish*`.
2. `list_tags` `bio::*` against a tag `BIO::x`; `search_notes` the example query in upper case.
3. `search_cards` every documented `order`, plus `C.DUE` and `order by c.ivl DESC`.
4. `update_deck_options` example on `"bio"`, `cards_set_due` with `'0'`, `'5'`, `'3-7'`, `'10!'`, `' 5 '`; `cards_edit` example and `Factor`.
**Payoff:** the manual still works when you mumble it.
**Weirdness:** 4 🌀
**Strategies:** S3, S9

## 9. Echo From the Filtered Room
**The weird part:** you shout a card's details from inside a filtered deck and use the echo to move it.
**Steps:**
1. Pull two of three Bio cards into a filtered deck.
2. `get_cards` and use its `deck` and `original_deck` as the `cards_move` target.
3. Use the filtered `deck` value as the `add_notes` deck; send `get_notes` output back to `update_notes` and `add_notes`.
4. `cards_edit` a card's `did` to the filtered deck id.
**Payoff:** cards that find their way home by their own voice.
**Weirdness:** 4 🌀
**Strategies:** S18, S13

## 10. Countdown Bakery
**The weird part:** you bake deck options at impossible temperatures: negative steps, a billion new cards a day, half a card.
**Steps:**
1. `update_deck_options` with `new.perDay` -5, 10**9 and 2.5.
2. `update_deck_options` with learning steps `[-1, 0]`, a relearning step `[0]`, `rev.maxIvl` -3, `maxTaken` -10.
3. Answer a new card with `answer_card` and see what the steps did.
4. `cards_flag` 7.9 and "3"; `get_due_cards`, `review_history`, `search_notes`, `list_media` with limit -1, 10**12, 2.5.
**Payoff:** a preset that only takes temperatures Anki could really bake at.
**Weirdness:** 5 🌀
**Strategies:** C13
