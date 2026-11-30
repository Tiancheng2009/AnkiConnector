# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Tag Salad Spinner
**The weird part:** Tags named like wildcards (`a_b`, `a*b`, `a\b`, `a"b`) are put through every tag tool in turn.
**Steps:**
1. `add_notes` with notes tagged `a_b`, `axb`, `a*b`, `a\b`, `a"b`.
2. `list_tags` with counts, then `rename_tag` `a_b` -> `renamed`.
3. `remove_tags` `a*b` from one note, then `search_notes` for `tag:a_b`.
4. `clear_unused_tags`, then `list_tags` again.
**Payoff:** A tag shelf where every awkward label stays itself.
**Weirdness:** 1 🌀
**Strategies:** S2, S14

## 2. Note Type Name Twins at the Delete Desk
**The weird part:** Note types are addressed by case, spacing and Unicode twins of their names, ending in a delete.
**Steps:**
1. `create_note_type` "Größe Karte" (NFC) with two fields.
2. `get_note_type`, `change_note_type`, `delete_note_type` with "GRÖSSE karte", an NFD twin and a spaced twin.
3. `list_note_types` after each call.
**Payoff:** Learn which spelling deletes which note type.
**Weirdness:** 2 🌀
**Strategies:** S9

## 3. Half-Eaten Grammar Sandwich
**The weird part:** A grammar-fix batch where the bad fix sits in the middle of good ones.
**Steps:**
1. `add_notes` with typos on cards due tomorrow, `cards_set_due` "1".
2. `grammar_check_cards`.
3. `grammar_fix_words` with a good fix, a fix whose field is a list, a fix whose note id is junk, and another good fix.
4. `get_notes` to compare with what was returned.
**Payoff:** A proofreading pass that either fully lands or says exactly what it refused.
**Weirdness:** 2 🌀
**Strategies:** S10

## 4. Reading the Manual to the Due Queue
**The weird part:** Every example in the descriptions of the study and stats tools is typed in word for word.
**Steps:**
1. Collect each "e.g." and quoted value in the descriptions of `get_due_cards`, `answer_card`, `study_stats`, `list_note_types`, `create_backup`, `collection_info`.
2. Run each once on a small collection.
3. Compare the return fields with the ones promised.
**Payoff:** The manual and the machine agree, or a footnote gets written.
**Weirdness:** 2 🌀
**Strategies:** S3

## 5. Neighbour Watch for a Tag Rewrite
**The weird part:** Photograph every card and every other note before and after each tag and text rewrite.
**Steps:**
1. Build 6 notes, some suspended, buried, flagged, in a subdeck.
2. Snapshot `get_cards` and `get_notes`.
3. Run `rename_tag`, `add_tags`, `remove_tags`, `find_replace`, `clear_unused_tags`.
4. Diff: only the named notes change, no card state moves.
**Payoff:** Proof that a tag rewrite is only a tag rewrite.
**Weirdness:** 3 🌀
**Strategies:** C5

## 6. Slash Spacing Study Room
**The weird part:** Deck names written with spaces around the `::` separators and doubled colons are given to every deck tool.
**Steps:**
1. `create_deck` "Par :: Kid".
2. `list_decks` filter, `get_due_cards`, `set_deck_preset`, `rename_deck`, `delete_decks` with "Par::Kid", "Par :: Kid", "Par::::Kid".
3. `filtered_deck` named "Cram :: Sub" and `cards_move` into "Cram::  Sub".
**Payoff:** Learn whether a sloppy typist still reaches the same room.
**Weirdness:** 3 🌀
**Strategies:** C21

## 7. Study Room in the Study Room, in a Batch
**The weird part:** A filtered deck is placed last in batches that should refuse as a whole.
**Steps:**
1. `filtered_deck` "Cram" and normal decks "Bio", "Chem".
2. `set_deck_preset` with [Bio, Chem, Cram], `delete_decks` [Bio, Cram], `get_due_cards` for Cram.
3. After each refusal, `get_deck_options` for Bio and Chem and `undo_status`-style `undo`.
**Payoff:** A refused batch leaves everything as it was.
**Weirdness:** 4 🌀
**Strategies:** S18, S10

## 8. Peek at the Note Types Between Writes
**The weird part:** Every note-type read is sandwiched between a write and an undo.
**Steps:**
1. `add_tags` as the probe write.
2. Run `list_note_types`, `get_note_type`, `collection_info`, `grammar_check_cards`, `get_due_cards`, `study_stats`.
3. `undo` and confirm the probe tag is gone and nothing else is.
**Payoff:** A read-only tour that leaves the undo history alone.
**Weirdness:** 4 🌀
**Strategies:** S1

## 9. Blank Drawer Spring Cleaning
**The weird part:** Empty and whitespace-only names are fed to every name argument, with awkward neighbours present.
**Steps:**
1. Create a deck, preset and note type with names containing `_`, `*` and a quote.
2. Call `create_note_type`, `delete_note_type`, `create_deck`, `set_deck_preset`, `filtered_deck`, `rename_deck` with "" and " ".
3. List everything and compare with before.
**Payoff:** Nothing nameless sneaks onto the shelves.
**Weirdness:** 4 🌀
**Strategies:** S17, S2

## 10. Template Name Choir
**The weird part:** Card template names are sung in twin spellings to every tool that takes one.
**Steps:**
1. `create_note_type` with templates "Card 1" and "Ümlaut".
2. `update_note_type` edits by "card 1", " Card 1", NFD "Ümlaut"; remove by twin.
3. `get_note_type` after each call and count templates.
**Payoff:** A template list with exactly the templates asked for.
**Weirdness:** 5 🌀
**Strategies:** S14
