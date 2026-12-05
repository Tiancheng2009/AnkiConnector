# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Café Passport Office
**The weird part:** A note type is born as "Café", cloned with an accent-decomposed twin, and the twin is deleted twice.
**Steps:**
1. `create_note_type` "Café" with fields Front/Back, then `create_note_type` with the same name written in NFD.
2. `change_note_type` two notes into "Café", then back into "Basic".
3. `delete_note_type` with the NFD spelling, then again with the NFC spelling.
4. `list_note_types` and `get_notes` to see what is left.
**Payoff:** A note type that came and went without a trace.
**Weirdness:** 🌀
**Strategies:** S6, S9

## 2. The Fine-Print Enforcer
**The weird part:** Every rule a tool's JSON schema declares (enum, minimum, maximum, required) is deliberately broken, one by one.
**Steps:**
1. Walk `tools.specs()` and collect every `enum`, `minimum`, `maximum`, `required` and `default`.
2. Call each tool with one value just outside its declared rule.
3. Note which calls are refused plainly and which are accepted or crash raw.
**Payoff:** A list of promises the schema makes that the handlers don't keep.
**Weirdness:** 🌀🌀
**Strategies:** C31

## 3. Backup Between the Blips
**The weird part:** A safety backup is taken in the middle of an edit session, and the "connection" hiccups before the undo.
**Steps:**
1. `add_tags` a probe tag.
2. `create_backup`, `collection_info`, `list_decks`.
3. Drop the remote connection and let it return (as a relay restart does).
4. `undo` and check the probe tag is gone and nothing else moved.
**Payoff:** Proof that a backup and a blip cannot eat your undo.
**Weirdness:** 🌀🌀
**Strategies:** S1, S25

## 4. The Second Funeral
**The weird part:** Everything is deleted twice, and a deleted note type's notes are checked afterwards.
**Steps:**
1. `add_notes` into a deck, `delete_notes`, `delete_notes` again.
2. `delete_decks` the deck twice.
3. `delete_note_type` on a type in use, then `undo`.
4. `clear_unused_tags` twice.
**Payoff:** Idempotent graveyards.
**Weirdness:** 🌀🌀
**Strategies:** S6

## 5. Wrong Passport at the Review Desk
**The weird part:** A note id is shown to every card tool and a card id to every note tool.
**Steps:**
1. Make notes and cards in different milliseconds.
2. Give a note id to `answer_card`, `get_cards`, `cards_flag`-style card arguments.
3. Give a card id to `get_notes`, `update_notes`, `delete_notes`.
4. Compare each sibling's verdict.
**Payoff:** Every tool says "not found" the same way.
**Weirdness:** 🌀🌀🌀
**Strategies:** C20, S14

## 6. Photocopier With Cloze and Media
**The weird part:** Notes with cloze deletions, HTML, tags and a media reference are photocopied through `get_notes`/`add_notes` and cards through `get_cards`/`cards_edit`.
**Steps:**
1. `add_notes` a cloze and a Basic note with `<img src>` and tags.
2. `get_notes` them and feed the output to `add_notes` into another deck.
3. Reload the collection and compare fields, tags and card counts.
4. `get_cards` -> `cards_edit` echo, reload and compare.
**Payoff:** A copy machine that changes nothing.
**Weirdness:** 🌀🌀🌀
**Strategies:** S11, S13

## 7. The Manual for the Back Rooms
**The weird part:** The examples in the least-read tool descriptions (note types, filtered decks, sql, find_replace, GUI) are executed word for word.
**Steps:**
1. Grep descriptions of the tools not yet recited for examples.
2. Run each one on a scratch collection.
3. Report any that fail.
**Payoff:** Documentation that has been proofread by running it.
**Weirdness:** 🌀🌀
**Strategies:** S3

## 8. Tag Tree in the Wrong Soil
**The weird part:** Tag branches are renamed onto their own parents and children.
**Steps:**
1. Tag notes `med::cardio::ecg`, `med::cardio`, `medic`.
2. `rename_tag` `med::cardio` -> `med`, then `med` -> `med::cardio::ecg`.
3. `remove_tags` a child, `clear_unused_tags`, `list_tags`.
**Payoff:** A tag tree that survives being re-planted.
**Weirdness:** 🌀🌀🌀
**Strategies:** C16

## 9. The Batch That Read Its Own Diary
**The weird part:** Three notes are read, edited in the echo with one poisoned entry in the middle, and written back.
**Steps:**
1. `get_notes` three notes.
2. `update_notes` with entries 1 and 3 valid and 2 with a renamed field key.
3. Reload and compare every note and the undo stack.
4. Same with `add_notes` echo containing a duplicate.
**Payoff:** All-or-nothing writes.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S13, S10

## 10. Sync Seismograph With Truthy Impostors
**The weird part:** `confirm_full_sync` is given as 1, "false", [] and "0" while the schema stamp is watched.
**Steps:**
1. Read `select scm from col`.
2. Call `update_note_type`, `note_type_fields`, `change_note_type`, `delete_note_type` with look-alike truthy values.
3. Compare the stamp after each call.
**Payoff:** No full sync forced by a value that merely looks like "yes".
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S26, C27
