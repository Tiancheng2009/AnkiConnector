# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Amnesiac Archivist's Second Visit
**The weird part:** you change eight things, undo each at once, then politely ask the collection about the world that no longer exists.
**Steps:**
1. Note `scm` with `sql_query`, then `rename_deck` "Lab" -> "Attic", `rename_tag`, `update_note_type`, `note_type_fields`, `cards_move`, `filtered_deck`, `delete_note_type`, `cards_edit`, each followed by `undo`.
2. After every `undo`, ask for the old and the new name (`list_decks`, `get_due_cards`, `count`, `get_note_type`, `find_duplicates`).
3. Mark which changes moved `scm`: only the two that ask for a full sync may.
**Payoff:** proof that forgetting is complete.
**Weirdness:** 2 🌀
**Strategies:** S26, C41

## 2. The Nameplate Shop That Sells Nothing
**The weird part:** every nameplate you order is empty, in four different kinds of emptiness.
**Steps:**
1. `create_note_type` with a field or template named "", " ", an ideographic space and a zero-width space.
2. Use the same four as a preset name, a `field_map` target, a `sort_field`, a `remove_templates` entry and a `find_replace` field.
3. List what exists afterwards.
**Payoff:** a catalogue of nothing, correctly labelled.
**Weirdness:** 2 🌀
**Strategies:** S17

## 3. The Parcel Too Long for the Letterbox
**The weird part:** you post a lecture recording through a slot made for text and check how much of it falls out on the other side.
**Steps:**
1. `store_media` a 900 KB file; `get_media` it back through the server and decode the base64.
2. `sql_query` blobs, infinities and half emoji; encode the whole reply strictly.
3. Compare the bytes with the file in the media folder.
**Payoff:** you learn where the slot ends.
**Weirdness:** 2 🌀
**Strategies:** C46

## 4. The Interpreter at the Card-Type Border
**The weird part:** notes emigrate to another note type while their papers are spelled in broken-apart accents.
**Steps:**
1. `create_note_type` with fields "Größe" and "Länge"; `change_note_type` with a `field_map` typed in NFD, both directions.
2. Make a probe write, then hand Anki things it refuses (`cards_edit` custom_data that isn't an object, twins of deck names).
3. After each refusal, `undo` must still offer the probe.
**Payoff:** everyone crosses with their luggage.
**Weirdness:** 3 🌀
**Strategies:** S31, S9

## 5. The Two Doorbells of the Review Room
**The weird part:** the same answer is rung at two doors, and you compare who opens.
**Steps:**
1. Give `answer_card` and `gui_answer` the ratings 0, 5, -1, "4".
2. Give `add_notes` and `gui_add_cards` the same unknown deck, unknown note type and filtered deck.
3. Bury a suspended card and suspend a buried one with `cards_bury`/`cards_suspend`; compare the replies with `get_cards`.
**Payoff:** two doors, one doorman.
**Weirdness:** 3 🌀
**Strategies:** S14, S15

## 6. The Redo Button Under a Glass Bell
**The weird part:** you undo something only so that you can watch nobody touch Redo.
**Steps:**
1. `add_tags`, `undo`, then nine read tools; Redo must still say `add_tags`.
2. Send NUL-only searches and names to `study_stats`, `count`, `filtered_deck`, `create_deck` and `cards_suspend`.
3. Check that the writes among them refused and the reads read NUL as blank.
**Payoff:** a button that stays pressable.
**Weirdness:** 3 🌀
**Strategies:** C52, S38

## 7. The Immigrant From Another Add-on
**The weird part:** an assistant that learned Anki from AnkiConnect fills in this add-on's forms in its old handwriting.
**Steps:**
1. `add_notes` with `deckName`/`modelName`; `update_note_type` templates with `qfmt`/`afmt`; `update_notes` with `Tags`.
2. Read back with `get_notes` and send that, bookkeeping keys and all, to `update_notes` and `add_notes`.
3. Look at where the notes went and what really changed.
**Payoff:** forms that say which box is wrong.
**Weirdness:** 4 🌀
**Strategies:** S4, S13

## 8. The Search Party Sent Out With a Blank Map
**The weird part:** thirteen writers wait for a search that finds no one, spelled twelve ways.
**Steps:**
1. Snapshot every note and card.
2. Give 13 write tools the queries "", " ", tab, null, `-`, `nid:1`, `rated:1`, `deck:nope` and more.
3. Send ids, limits and orders as text to `cards_reposition`, `filtered_deck`, `answer_card`; compare snapshots.
**Payoff:** an uneventful evening, documented.
**Weirdness:** 4 🌀
**Strategies:** C33, S4

## 9. The Roll Call Where Absence Is Contagious
**The weird part:** you ask an empty group to do something and make sure the absentees aren't replaced by everybody.
**Steps:**
1. Queries that parse and match nothing (`-deck:*`, `flag:3`, `cid:1`) into the tag, card, `find_replace` and `delete_notes` tools.
2. Compare the refusals and counts of sibling tools side by side.
3. `cards_reposition` with `shift_existing` on nobody: nobody may move.
**Payoff:** nobody, reliably.
**Weirdness:** 4 🌀
**Strategies:** S14, S37

## 10. The Census That Asks Everyone Their Own Name
**The weird part:** each deck, tag and note type is asked to find itself, then the totals are counted five ways.
**Steps:**
1. Decks `Hall_*`, `C [1]`, `ß`, tags `x`, `x::y`, `x_y`, a note whose cloze sits on two cards at once (`{{c1,2::two}}`).
2. Suspend, bury and answer a few; compare `count`, `search_*`, `list_decks`, `study_stats`, `get_due_cards` and SQL.
3. Hand every listed name back to its own `filter`; read the two-card cloze with `grammar_check_cards`.
**Payoff:** a population that agrees it exists.
**Weirdness:** 5 🌀
**Strategies:** C43, C45
