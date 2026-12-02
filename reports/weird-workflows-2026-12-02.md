# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Empty Toolbox Tune-Up
**The weird part:** You "service" every note type and card by handing each editing tool an empty to-do list, then hand two card types the same new name in two spellings.
**Steps:**
1. `add_tags` a probe tag to one note so there is a real change to undo.
2. Call `update_note_type` with `templates: []` and `remove_templates: []`, `note_type_fields` with every list empty, `cards_edit` with `set: {}` and `update_deck_options` with `changes: {}`.
3. After each, read `undo_status` and the card/preset `mod`/`usn`: the probe must still be the undo step and nothing may be marked for sync.
4. Rename "Card 1" to "X" and "Card 2" to "x " in one `update_note_type` call, and rename field Front onto "back ".
**Payoff:** A collection that has been "maintained" and is byte-for-byte what it was.
**Weirdness:** 2 🌀
**Strategies:** S24, S21

## 2. The Silent Roll Call
**The weird part:** Every name-taking tool is asked for the deck, preset, field or file called nothing at all.
**Steps:**
1. Make a deck "Bio" and a filtered deck "Cram" from it.
2. Give " " and "" as the name to `filtered_deck_action`, `filtered_deck`, `get_deck_options`, `set_deck_preset`, `find_replace` field, `search_notes` fields, `update_note_type` sort_field, `change_note_type` field_map, `list_media` and `rename_deck`.
3. After each, check the probe undo step is still on top and list decks and presets.
**Payoff:** A list of which tools say "nobody's here" and which quietly invent someone.
**Weirdness:** 2 🌀
**Strategies:** S17

## 3. The Badge Swap at the Front Desk
**The weird part:** Every visitor shows the wrong kind of ID card — a deck's number at the note-type desk, a preset's number at the deck desk.
**Steps:**
1. Collect one id each of a deck, a note type, a preset, a note and a card (with `time.sleep` between creations so none collide).
2. Pass each id to every id argument: `get_deck_options`, `get_note_type`, `get_notes`, `get_cards`, `set_deck_preset` preset, `update_deck_options`, `filtered_deck_action`, `answer_card`, `add_notes` deck and note_type.
3. Anything other than "not found" (or the right object) is a find.
**Payoff:** A front desk that never lets a deck in as a note type.
**Weirdness:** 3 🌀
**Strategies:** C20

## 4. The Family That Moved Into the Kids' Room
**The weird part:** A parent deck is renamed so that it lives inside its own child.
**Steps:**
1. Make `Par` and `Par::Kid` with one card each.
2. `rename_deck` "Par" to "Par::Kid::Par", then the new "Par" to "Par::Kid", then "Par::Kid" to "par".
3. After each, check the undo step and `list_decks include_stats` totals for the whole tree.
**Payoff:** A family tree drawn by M. C. Escher, with every card still accounted for.
**Weirdness:** 4 🌀
**Strategies:** C16

## 5. The Fine-Print Deck Census
**The weird part:** You audit the deck list's own promises like a tax inspector.
**Steps:**
1. Make `Par` (one card) and `Par::Kid` (one card).
2. Call `list_decks` with `include_stats` and check `total_cards` counts children as promised.
3. Check `create_deck` on an existing name leaves it as it is and reports its real name.
**Payoff:** Totals you can quote.
**Weirdness:** 1 🌀
**Strategies:** S7

## 6. The Quiet Sync Detector
**The weird part:** You watch the collection's schema stamp like a seismograph while making "harmless" note type edits.
**Steps:**
1. Read `scm` from the `col` table.
2. Through the tools, rename a note type, change its CSS, edit template HTML, rename a template, change the `sort_field`, add a preset, change deck options, rename a deck and a tag.
3. After each, compare `scm`: any edit the description calls "syncs normally" (or that ran without `confirm_full_sync`) must leave it alone.
**Payoff:** No surprise "upload or download everything?" dialog at the next sync.
**Weirdness:** 3 🌀
**Strategies:** S7

## 7. The Hiccup Handshake
**The weird part:** You sign an app in, then pretend the connection dropped while its fresh keys were in the post, twice.
**Steps:**
1. Issue a token pair for an app with `remote._issue`.
2. Refresh with the refresh token (answer "lost"), then refresh again with the same token, as a client does after a relay restart.
3. Use both new refresh tokens, then retry the old one 20 times and count the stored tokens.
**Payoff:** Proof that a blip never signs you out and a retry storm stays bounded.
**Weirdness:** 3 🌀
**Strategies:** S25, S6

## 8. The Honest Till After Closing Time
**The weird part:** Every count a write tool gives is checked against the till after the shop is shut and reopened.
**Steps:**
1. Make four cards; suspend one and bury another.
2. Unsuspend/unbury all four, suspend twice, flag twice, tag twice, `delete_decks` a deck with a child, `clear_unused_tags`, `cards_forget`, `find_replace`, `delete_notes`, `change_note_type`, `filtered_deck` and `cards_move` to the deck they're in.
3. Close and reopen the collection and re-read the cards with `get_cards` and `study_stats`.
**Payoff:** Receipts that match the stock.
**Weirdness:** 3 🌀
**Strategies:** S8, S11

## 9. The Pen Pal With Bad Handwriting
**The weird part:** Every letter is addressed to a look-alike name, and one line in each letter is scribbled in the wrong kind of ink.
**Steps:**
1. Make decks "Biologie" and "Größe".
2. Send `set_deck_preset` ["biologie", None], `delete_decks` [NFD "größe", {}], `update_notes` with a string entry after a good one, `note_type_fields` rename {"Back": None}, `change_note_type` field_map {"Front": ["Back"]}, `store_media` with a list filename.
3. Check every refusal leaves the note, decks, presets and undo exactly as they were.
**Payoff:** A post office that returns bad letters unopened.
**Weirdness:** 4 🌀
**Strategies:** S9, C26

## 10. The Separator Smuggler
**The weird part:** You try to smuggle Anki's own invisible field separator (U+001F) into a field, a tag and a deck name, as if hiding a trapdoor in a note.
**Steps:**
1. `add_notes` with Front "a\x1fb" and `update_notes` with Back "x\x1fy".
2. `add_tags` "t\x1fu", `create_deck` "D\x1fE" and `find_replace` a word with "\x1f".
3. Read the raw `flds`/`tags` columns and run Check Database: the note must still have exactly two fields.
4. Also send one malformed entry (`add_notes` tags as an object, `cards_edit` set as a list) and check nothing half-applies.
**Payoff:** Notes that can't be split from the inside.
**Weirdness:** 5 🌀
**Strategies:** C26
