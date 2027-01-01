# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Bouncer's Torn Clipboard
**The weird part:** Every batch handed to the door guard has one torn page (a bad entry), and the guard is told to say no to what is left.
**Steps:**
1. Make a probe write, then snapshot the collection (decks, note types, note/card mod sums, undo top).
2. Send each asking tool (`delete_decks`, `delete_notes`, `change_note_type`, `delete_note_type`, `update_note_type`) a batch whose second entry is malformed (`None`, a list, a number), answering Deny.
3. Repeat the same batches answering Allow.
4. Compare the snapshot after each round.
**Payoff:** Proof that a denied or torn call leaves no trace and no raw crash.
**Weirdness:** 3 🌀
**Strategies:** C26, C39

## 2. The Schema Stamp Meets the Slammed Door
**The weird part:** Read the sync schema stamp around calls Anki itself refuses, as if refusals could rewrite history.
**Steps:**
1. Read `scm` and the undo top after a probe write.
2. Make note type, template and field edits that Anki refuses (same names, last template, no front field), with and without `confirm_full_sync`.
3. Read `scm`, the undo top and the note type again after each.
**Payoff:** No refusal moves the schema stamp or eats the undo history.
**Weirdness:** 2 🌀
**Strategies:** S26, C18

## 3. Grep the Error Texts of a Family Tree
**The weird part:** Build a three-level deck and tag family and read only the error messages the tools give back.
**Steps:**
1. Make `Par::Kid::Grand`, a filtered child family and a look-alike `Parallel`.
2. Give every deck tool negative, huge and wrong-family values.
3. Grep each message for bare Anki or Python words ("out of range", "has no attribute", "KeyError", "Traceback").
**Payoff:** Every refusal names its argument.
**Weirdness:** 3 🌀
**Strategies:** S27, C16

## 4. The Promise on the Back of the List Tools
**The weird part:** Treat every description of a read/list tool as a signed contract and audit the receipts.
**Steps:**
1. Read the descriptions of `list_decks`, `list_tags`, `study_stats`, `list_media`, `get_due_cards`, `search_cards`, `get_cards`.
2. For each promise (field names, defaults, "children included") call the tool and compare with the database.
3. Note each broken promise.
**Payoff:** A contract audit of the read tools.
**Weirdness:** 2 🌀
**Strategies:** S7

## 5. Telegrams in a Foreign Alphabet of Numbers
**The weird part:** Send every number as a float, a padded string or a digit string and every ask as another app would phrase it.
**Steps:**
1. Make notes and cards in a few decks.
2. Call the card, note and stats tools with `5.0`, `" 5 "`, `"5"` for every id/limit/offset/days/start/step.
3. Compare each with the plain call.
**Payoff:** Siblings agree on number spellings.
**Weirdness:** 2 🌀
**Strategies:** S4

## 6. The Haunted Ward Round
**The weird part:** Doctor's rounds through a ward where every card is in a different odd state (learning, relearning, buried, suspended, borrowed by a filtered deck).
**Steps:**
1. Put one card in each state.
2. Run the note and note type tools (`change_note_type`, `update_note_type` remove a template, `delete_note_type`, `find_replace`, `delete_notes`) over the notes.
3. Check the cards come home, nothing is lost and states are described right.
**Payoff:** Odd card states don't break note-level tools.
**Weirdness:** 3 🌀
**Strategies:** C2

## 7. Rename Into the Twin, Peek, Rewind
**The weird part:** After each rename onto a look-alike, read through every read tool, then rewind.
**Steps:**
1. Make probe write, then rename a tag, deck, template and field onto a twin of a sibling.
2. Call the read tools in between.
3. `undo` and check the old world is back and the probe is next.
**Payoff:** Renames onto twins are single, readable, undoable steps.
**Weirdness:** 3 🌀
**Strategies:** S1, S21

## 8. The Mile-Long Field and the Zero-Inch Ruler
**The weird part:** Measure with extreme rulers: 2 MB field values, thousands of ids, zero- and one-element everything.
**Steps:**
1. Add a note with a 2 MB field and notes with 5000 tags/ids in one call.
2. Call searches, `get_notes`, `find_replace`, `sql_query` with limits 0, 1 and past-the-end.
3. Check each reply (not a crash, right count).
**Payoff:** Big and tiny inputs behave.
**Weirdness:** 2 🌀
**Strategies:** S5

## 9. The Understudy Who Gets the Second Line
**The weird part:** Put the bad value only in the second slot of every two-slot tool.
**Steps:**
1. For `filtered_deck` (`limit2`, `order2`, `reschedule`), `create_note_type` templates, `store_media`, `update_deck_options`, give a good first slot and bad second.
2. Check each refusal is plain and the probe write is still the undo step.
**Payoff:** No second slot bypasses a guard.
**Weirdness:** 2 🌀
**Strategies:** S33

## 10. Undo Turnstile at the Straße
**The weird part:** Names that fold differently (ß, final sigma, İ, Kelvin) pass through every write, each of which must be one undo step.
**Steps:**
1. Create decks, tags and note types with those names.
2. After a probe write, run each write with the twin spelling.
3. Check one undo step each and the reported names.
**Payoff:** Case-fold twins stay one step and one object.
**Weirdness:** 3 🌀
**Strategies:** S22, S23
