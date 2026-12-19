# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Tape Measure Read Aloud From the Manual
**The weird part:** you measure your due queue with every number the tool descriptions mention, then with the numbers they don't.
**Steps:**
1. Grep `tools.py` for every "default N" and example value in `get_due_cards`, `review_history`, `list_media`, `search_cards`.
2. Call each tool with exactly those values.
3. Call each again with `limit` 0, -1, 1 and 10**9, and `offset` past the end.
4. Compare every count with `count` for the same query.
**Payoff:** a page of numbers that all agree, pinned to the fridge.
**Weirdness:** 1 🌀
**Strategies:** S5, S3

## 2. The Rename Into the Neighbour's Accent
**The weird part:** each deck, tag and card type is renamed onto its sibling's name spelt with a French accent typed the slow way.
**Steps:**
1. Make decks "Café" and "Cafe", tags "café"/"cafe", templates "Récto"/"Recto" on one note type.
2. Rename "Cafe" to "cafe\u0301 " (NFD, trailing space) with `rename_deck`, `rename_tag`, `update_note_type`.
3. List each kind and count the objects.
4. Rename everything back.
**Payoff:** you find out whether your café merges with the plain one or keeps its accent.
**Weirdness:** 2 🌀
**Strategies:** S21, S9

## 3. The Study Room Used as a Mailbox, Again
**The weird part:** a filtered deck with an emoji name is used as the address for every delivery the tools can make.
**Steps:**
1. `filtered_deck` "📦 Cram" with a search that catches two cards.
2. Pass it by name, NFD/case twin and id to `add_notes`, `cards_move`, `create_deck` (child), `rename_deck` (child), `set_deck_preset`, `update_deck_options`.
3. Check each refusal is plain and the cards still sit where they were.
**Payoff:** the study room stays a study room.
**Weirdness:** 2 🌀
**Strategies:** S18

## 4. The Dollar Bill Between the Pen and the Eraser
**The weird part:** you write dollar signs into your notes, read the whole collection, then rub the dollars out with Undo.
**Steps:**
1. `find_replace` "q" -> "$1 ${0} \\1 $$" in plain mode.
2. Call 15 read tools (`search_notes`, `get_notes`, `count`, `list_tags`, `study_stats`, `find_duplicates`, ...).
3. Check the field holds the dollars literally and `undo_status().undo` is still the find_replace.
4. `undo` and check the field is back.
**Payoff:** proof that reading never pockets the change.
**Weirdness:** 3 🌀
**Strategies:** S1, C37

## 5. The Preset's Haircut and the Long Nap
**The weird part:** you give a preset a haircut, put the whole collection to sleep, and see if the haircut survived the night.
**Steps:**
1. `update_deck_options` new perDay 33, learning steps [2, 20], maximumReviewsPerDay 777, a new name.
2. `set_deck_preset` two decks onto it.
3. Close and reopen the collection.
4. `get_deck_options` for both decks and compare every requested value.
**Payoff:** a preset that remembers its haircut.
**Weirdness:** 3 🌀
**Strategies:** S11

## 6. Reciting the Manual Between Brushstrokes
**The weird part:** between painting a tag on a card and scraping it off, you read every documented example aloud.
**Steps:**
1. `add_tags` "brush" to one note.
2. Run every example quoted in the read tools' descriptions (`search_cards` order values, `list_decks` globs, `list_media` patterns, `sql_query`).
3. Check `undo_status().undo` is still the `add_tags` and no note or card mod changed.
4. `undo`.
**Payoff:** the manual is safe to read in the middle of a job.
**Weirdness:** 3 🌀
**Strategies:** S3, S1

## 7. The Permit Slip Torn Up at the Door
**The weird part:** you ask permission for every destructive thing, say no every time, and audit the building afterwards.
**Steps:**
1. Make a probe write, wait a second, snapshot col mod/scm, undo top, deck/note type/preset names, note and card mod sums.
2. Deny `delete_decks` (with a not-yet-existing deck too), `delete_notes`, `delete_note_type`, `change_note_type`, `update_note_type` (template add with confirm), `note_type_fields` remove, `filtered_deck_action` empty.
3. Compare every snapshot value.
**Payoff:** "no" really means nothing happened.
**Weirdness:** 4 🌀
**Strategies:** C39

## 8. The Rubber Stamp Pressed Twice, Then Peeled
**The weird part:** every stamp is pressed twice and then peeled off, and you check the paper is as it was.
**Steps:**
1. `cards_flag` 3 twice, then 0.
2. `cards_set_due` "5" twice, `cards_forget` twice.
3. `rename_tag` A->B->A, `note_type_fields` rename Back->Rear->Back, `set_deck_preset` P2 then Default.
4. Compare cards, tags, fields and presets with the start.
**Payoff:** stamps that come off clean.
**Weirdness:** 4 🌀
**Strategies:** S6

## 9. The Seismograph at the Menu Board
**The weird part:** you order off-menu at every tool that has a menu while a seismograph listens for a full sync.
**Steps:**
1. Walk `tools.specs()` for enums.
2. Call each with other case, spaces, "", null, a number and a made-up word.
3. Read `scm` after each call (1.1 s apart).
**Payoff:** off-menu orders never shake the building.
**Weirdness:** 5 🌀
**Strategies:** S26, S30

## 10. The Turnstile Under the Seismograph
**The weird part:** each write must pass through its own turnstile while the seismograph stays flat.
**Steps:**
1. For every everyday write tool, make a probe write, then the tool call.
2. Check `undo_status().undo` names the tool, and one `undo` leaves the probe on top.
3. Check `scm` didn't move for any write made without `confirm_full_sync`.
**Payoff:** one click, one rewind, no surprise full sync.
**Weirdness:** 5 🌀
**Strategies:** S26, S22

## Extra check (new candidate C49): The Collection Born in Another Language
Make the test collection with `anki.lang.set_lang("de")` (Default deck "Standard", note type "Einfach"), or rename the Default deck, then call every
tool with its optional arguments left out: anything that quietly falls back to an English name ("Default", "Basic") is a find.
