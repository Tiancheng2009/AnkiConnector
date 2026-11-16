# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Accent Hunt Tag Sweep
**The weird part:** you clean up tags typed on a phone keyboard that spells "café" as e + a combining accent.
**Steps:**
1. `add_notes` a few notes tagged `café` and `caféx`.
2. `remove_tags` `caféx` typed in decomposed Unicode (NFD).
3. `rename_tag` NFD `café` to `coffee`; `update_notes` with an NFD `remove_tags`.
4. `get_cards` before and after to confirm no card attribute moved.
**Payoff:** one tidy, accent-proof tag list.
**Weirdness:** 2 🌀
**Strategies:** C5, S9

## 2. Field Twin Census
**The weird part:** you take a census of fields by calling them by their lowercase nicknames.
**Steps:**
1. `find_replace` with `field: "front"` (the field is "Front"), then with a typo `"Frnt"`.
2. `find_duplicates` with `field: "back"`.
3. `note_type_fields` `add: ["front"]` next to "Front".
4. `get_note_type` to see what Anki really kept.
**Payoff:** you learn which tools hear nicknames.
**Weirdness:** 2 🌀
**Strategies:** S9

## 3. Empty Suitcase Preset Swap
**The weird part:** you pack a new options preset for a trip with no decks in the suitcase.
**Steps:**
1. `set_deck_preset` with `decks: []` and a brand-new preset name.
2. Repeat with an existing preset name.
3. Repeat with deck ids as strings.
**Payoff:** a preset tool that says "pack something first".
**Weirdness:** 2 🌀
**Strategies:** S4

## 4. Shuffle Without Neighbours
**The weird part:** you reorder the new-card queue and check that the neighbours never noticed.
**Steps:**
1. Snapshot every card with `get_cards`.
2. `cards_reposition` two cards to position 0 without `shift_existing`, then one card with it.
3. Diff the snapshot against the description's promises.
4. `study_stats` with an `or` query and a negated query.
**Payoff:** a queue reshuffled exactly as described.
**Weirdness:** 3 🌀
**Strategies:** S7, C5

## 5. Tag Ledger Audit
**The weird part:** you audit tag tools like an accountant, checking each receipt against the till.
**Steps:**
1. `clear_unused_tags` on a tidy collection; `rename_tag` a tag that doesn't exist.
2. `cards_suspend` false / `cards_bury` false on cards in neither state.
3. `find_replace` with a search that matches nothing; `add_tags` a tag the notes already have.
4. Compare every count with what changed.
**Payoff:** books that balance.
**Weirdness:** 3 🌀
**Strategies:** S8

## 6. Preset Photocopy Return
**The weird part:** you photocopy a deck's options preset and hand the copy back with one number changed.
**Steps:**
1. `get_deck_options` for a deck.
2. Drop the FSRS keys, change `new.perDay`, send the rest back with `update_deck_options`.
3. Try again with another preset's `id` in the copy.
4. Re-read every preset from the backend.
**Payoff:** a read-modify-write that works and touches only its own preset.
**Weirdness:** 3 🌀
**Strategies:** S11

## 7. Stringly Filtered Detour
**The weird part:** you plan a filtered-deck trip with every number written out as a string.
**Steps:**
1. `study_stats` with `days: "7"`.
2. `filtered_deck` with `limit: "2"`, `order: "0"`; `filtered_deck_action` with a string id.
3. `cards_edit` and `cards_reposition` with string ids, start and step.
4. `answer_card` with a string card id and rating.
**Payoff:** a detour that arrives anyway.
**Weirdness:** 3 🌀
**Strategies:** S4

## 8. Flag, Peek, Unflag
**The weird part:** you flag cards green just to glance at nine reports, then take the flag back.
**Steps:**
1. `cards_flag` two cards green.
2. Call one read tool (`study_stats`, `review_history`, `find_duplicates`, `count`, `list_tags`, `get_deck_options`, `list_note_types`, `list_decks`, `get_due_cards` for another deck).
3. `undo` and diff every card.
4. Repeat for each read tool.
**Payoff:** proof that looking never costs an undo.
**Weirdness:** 4 🌀
**Strategies:** C5, S1

## 9. Three Names, One Deck Preset
**The weird part:** you introduce the same deck three times at the preset party, under three names.
**Steps:**
1. `set_deck_preset` with `decks: ["Default", "default", "1"]`.
2. Compare the returned `decks` count with `list_decks`.
**Payoff:** a guest list that counts heads, not names.
**Weirdness:** 4 🌀
**Strategies:** S12

## 10. Field Add Echo Chamber
**The weird part:** you shout "Extra2!" into a note type twice and listen for an echo field.
**Steps:**
1. `note_type_fields` rename + an unknown reposition (bad item last), then make an unrelated CSS edit and reload.
2. `note_type_fields` `add: ["X", "X"]`.
3. `add: ["Extra2"]` twice; rename Back there and back, then twice.
4. `get_note_type` after a cache clear.
**Payoff:** a note type that hears each field once.
**Weirdness:** 5 🌀
**Strategies:** S10, S6
