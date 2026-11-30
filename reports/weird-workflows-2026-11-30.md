# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Photocopy the Options Back Into the Drawer
**The weird part:** You "change" a deck's options by handing back exactly what the tool just showed you.
**Steps:**
1. `get_deck_options` for "Default" and keep the whole `preset` object it returns.
2. `update_deck_options` with that same object as `changes`, untouched.
3. `get_deck_options` again and diff it with step 1.
4. `undo` and check the preset is the step-1 copy.
**Payoff:** Proof that the options drawer round-trips without drifting.
**Weirdness:** 1 🌀
**Strategies:** S13

## 2. Read the Card, Write the Card
**The weird part:** Every raw card field you read is immediately written back as an "edit".
**Steps:**
1. Add a note, answer its card once with `answer_card` so it has real scheduling.
2. `get_cards` for that card.
3. `cards_edit` with every editable value exactly as `get_cards` reported it.
4. `get_cards` again and compare; then `undo`.
**Payoff:** A card that has been "edited" into itself, and a check that the read and write shapes agree.
**Weirdness:** 2 🌀
**Strategies:** S13

## 3. Reading the Manual to the Grammar Desk
**The weird part:** You read each tool's description aloud and make the tool do exactly and only what it promises.
**Steps:**
1. Read the descriptions of `clear_unused_tags`, `list_tags`, `find_duplicates`, `count`, `study_stats`.
2. Build a collection where each promise can be checked (an unused tag, a tag used once, two duplicate fronts).
3. Call each tool and compare its answer with what the description says it returns.
**Payoff:** A list of fine-print promises, each ticked or crossed.
**Weirdness:** 2 🌀
**Strategies:** S7

## 4. Receipt for the Zero Day
**The weird part:** You schedule everything for "today, exactly" and collect one undo receipt per desk.
**Steps:**
1. Make a probe `add_tags` write.
2. `cards_set_due` with "0", `cards_reposition` with start 0 and step 0, `cards_forget`, `cards_bury`, `cards_flag` 0.
3. After each, check `undo_status` names that tool, `undo` once and see the previous step come back.
**Payoff:** A stack of tidy one-line receipts for zero-sized changes.
**Weirdness:** 3 🌀
**Strategies:** S22, S5

## 5. Undo Ledger at the Note Type Workshop
**The weird part:** You remodel a note type's fields one plank at a time and insist each plank is its own receipt.
**Steps:**
1. Probe write with `add_tags`.
2. `create_note_type`, `note_type_fields` (add, rename, reposition, remove), `update_note_type` (CSS), `change_note_type`, `delete_note_type`.
3. After each, read the undo step's name and `undo` once to see the previous one.
**Payoff:** A ledger showing every workshop change can be taken back alone.
**Weirdness:** 3 🌀
**Strategies:** S22

## 6. Edge-of-the-Map Deck With a Wobbly Slash
**The weird part:** Decks are named at the edge of what a name can be, and their children are spelled with wobbly `::`.
**Steps:**
1. `create_deck` "A" (one letter), a 300-letter name, and "A :: B".
2. `get_due_cards`, `list_decks`, `cards_move`, `rename_deck` using the spellings "A::B", "A ::B", "A::  B".
3. `get_due_cards` with limit 0, 1 and a huge number.
**Payoff:** A deck tree that survives the shortest, longest and wobbliest names.
**Weirdness:** 3 🌀
**Strategies:** S5, C21

## 7. Typed Postcards to Every Free-Form Box
**The weird part:** Every free-form object gets a postcard written in the wrong type.
**Steps:**
1. `add_notes` with a field value given as a number, a list and `null`.
2. `update_notes` with the same.
3. `cards_edit` with `due` as a string and `flags` as a float.
4. `update_note_type` with `css` as a number.
**Payoff:** Each box either accepts the postcard sensibly or returns it with a clear note.
**Weirdness:** 3 🌀
**Strategies:** S15

## 8. Blank Signature at the Refusal Desk
**The weird part:** You sign every form with a blank name, expecting refusals, and check the refusals leave no mess.
**Steps:**
1. Probe write with `add_tags`.
2. Blank (`""`, `"  "`) names to `create_note_type`, `note_type_fields` add/rename, `set_deck_preset`, `filtered_deck`, `rename_tag`, `find_duplicates` field.
3. After each, check `undo_status` still names the probe.
**Payoff:** A pile of blank forms, all politely refused, with the probe still undoable.
**Weirdness:** 4 🌀
**Strategies:** S16, S17

## 9. Cloze Syntax Taste Test
**The weird part:** You feed Anki's parsers dishes they can't digest: half-open clozes, unclosed template sections, bad searches.
**Steps:**
1. Probe write.
2. `update_note_type` with a template `{{#Front}}` never closed, a template `{{Nope}}`, and CSS with `{{`.
3. `filtered_deck` and `find_duplicates` with searches `(`, `"`, `prop:ivl>`.
4. `find_replace` with a regex `(?<x`.
5. After each, check the refusal is plain and undo still has the probe.
**Payoff:** A menu of dishes each engine politely sends back.
**Weirdness:** 4 🌀
**Strategies:** C22

## 10. Rotten Item in the Field Order
**The weird part:** One spoiled item sits in the middle of every list of objects.
**Steps:**
1. `note_type_fields` with operations [good, `"add"` (a string), good].
2. `add_notes` with notes [good, `null`, good].
3. `answer_card`/`grammar_fix_words`/`update_notes` with a list where one item has a list as its id.
4. Check each call refuses plainly or reports per-item, and nothing half-applied.
**Payoff:** Batches that spit out the rotten item instead of choking on it.
**Weirdness:** 5 🌀
**Strategies:** C26
