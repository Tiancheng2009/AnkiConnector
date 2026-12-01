# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Template Typo Tasting
**The weird part:** Hand-write broken card templates and searches to the engine and see if it flinches.
**Steps:**
1. `update_note_type` Basic with front `{{Front`, `{{#Front}}x`, `{{Nope}}`.
2. `add_tags` probe before each, then `undo_status`-style check via `undo`.
3. Send bad searches (`(`, `"x`, `is:foo`) to `count`, `find_duplicates`, `study_stats`.
**Payoff:** Refusals come with plain messages and keep the undo history.
**Weirdness:** 🌀🌀
**Strategies:** C22

## 2. Same Note, Four Spellings
**The weird part:** Name one note as 5, "5", 5.0 and " 5" in the same read/write.
**Steps:**
1. `get_cards` with [id, "id"].
2. `find_replace` with note_ids repeated.
3. `review_history` with the card twice.
4. Compare counts with a single call.
**Payoff:** Each target is handled once.
**Weirdness:** 🌀🌀
**Strategies:** S12

## 3. Honest Receipt From the Tag Shelf
**The weird part:** Audit every count the tag/note-type tools print.
**Steps:**
1. `rename_tag` onto itself and a missing tag.
2. `remove_tags`/`add_tags` with an already-present tag.
3. `delete_note_type` with notes, `clear_unused_tags`.
4. Compare each count with the notes whose `mod` changed.
**Payoff:** Receipts that match the shelf.
**Weirdness:** 🌀🌀🌀
**Strategies:** S8, S7

## 4. Mirror After Reboot
**The weird part:** Close and reopen the collection after deck, filtered deck and preset edits.
**Steps:**
1. `create_deck`, `filtered_deck`, `update_deck_options`.
2. Close and reopen the collection.
3. `get_deck_options`, `list_decks` and compare every value.
**Payoff:** What you wrote is what is stored.
**Weirdness:** 🌀🌀🌀
**Strategies:** S11

## 5. Giant Calendar Window
**The weird part:** Ask stats for a window of a trillion days.
**Steps:**
1. `study_stats` days 10**12.
2. `review_history` limit 2**63.
3. Other limits at 10**30.
**Payoff:** Clear answer or clear refusal, never a raw crash.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S5

## 6. Reboot After the Edge of the Map
**The weird part:** Huge values, then reopen.
**Steps:**
1. `answer_card` seconds, `cards_reposition` start 10**30.
2. `store_media` empty data.
3. Reopen and re-read.
**Payoff:** No half-saved values.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S5, S11

## 7. Rotten Item Roulette
**The weird part:** Put the bad item in the middle of a batch.
**Steps:**
1. `add_notes` with a bad note type last.
2. `update_notes` with an unknown id in the middle.
3. `cards_edit` with a bad id last.
4. Re-read all notes and decks.
**Payoff:** Bad batches leave nothing behind.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S10, S5

## 8. Zero-Width Tag Archaeology
**The weird part:** Blank, nbsp, zero-width and `::` tag/deck names.
**Steps:**
1. `add_tags`/`rename_tag`/`create_deck` with "", " ", nbsp, `x::`, `::x`, `a::::b`.
2. After each, check `undo`.
3. List tags and decks.
**Payoff:** Names Anki cleans are reported honestly.
**Weirdness:** 🌀🌀🌀🌀🌀🌀
**Strategies:** C21, S17

## 9. Twin Decks, Reloaded
**The weird part:** Case/NFD deck twins then a cache drop.
**Steps:**
1. `create_deck` Bio and bio.
2. `rename_deck`, `delete_decks` by twin.
3. Reload and `list_decks`.
**Payoff:** One deck per name.
**Weirdness:** 🌀🌀🌀🌀🌀🌀🌀
**Strategies:** S11, S9

## 10. Sibling Tools Index Hunt
**The weird part:** Same name and index to every sibling tool.
**Steps:**
1. `search_notes` fields in twins.
2. `list_tags`/`list_media` limit -1.
3. `note_type_fields` reposition -1.
**Payoff:** Siblings agree.
**Weirdness:** 🌀🌀🌀🌀🌀🌀🌀🌀
**Strategies:** S14, S20

