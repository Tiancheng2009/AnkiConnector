# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Recital at the Crooked Post Office
**The weird part:** You read every example out of the tool descriptions aloud, word for word, while slipping a junk envelope into each batch.
**Steps:**
1. Run `search_notes` with 'deck:Bio tag:exam front:*cell*' and `search_cards` with each `order` example ('c.due', 'c.ivl desc', 'n.sfld').
2. Run `list_tags` 'bio::*' and `find_duplicates` Front with 'note:Basic'.
3. Send `add_notes` with a good note, the string "junk", `None` and another good note.
4. Send `update_notes`, `create_note_type` and `update_note_type` each with one malformed entry after a good one.
**Payoff:** A list of which examples still work and which batches survive a junk envelope.
**Weirdness:** 1 🌀
**Strategies:** S3, C26

## 2. The Family Tree Read Over a Crackling Line
**The weird part:** Every family-tree change is sent twice, as a phone app does when the first answer was lost.
**Steps:**
1. Make decks `Par::Kid::Grand` and the look-alike `Parallel`, one note each.
2. Send `rename_deck` Par::Kid -> Par::Child twice, then `set_deck_preset` ["Par"] "Fam" twice.
3. Read `get_due_cards` for "Par".
4. Send `delete_decks` ["Par::Child"] twice and `rename_tag` med -> medicine twice.
**Payoff:** Proof that a retried family change never touches the cousins or does it twice.
**Weirdness:** 2 🌀
**Strategies:** C16, S25

## 3. Typos Fed to the Engines
**The weird part:** You feed every parser in Anki a sentence it can't read, one per tool, and keep a receipt of the undo button.
**Steps:**
1. Make a probe `add_tags` write.
2. Give "deck:(" to `count`, `study_stats`, `review_history`, `find_duplicates`, `filtered_deck`, `cards_flag`, `add_tags`.
3. Give `search_cards` the order "c.nope", `create_note_type` the template "{{#A}}", `update_note_type` "{{Nope}}", `find_replace` regex "(".
4. After each, check the undo step is still the probe.
**Payoff:** Every engine refusal is plain and keeps your undo.
**Weirdness:** 2 🌀
**Strategies:** S32

## 4. The Clerk Who Names the Wrong Form
**The weird part:** You hand every desk an empty form and only read which other desks' forms the clerk mentions.
**Steps:**
1. Collect every argument name of every tool from `tools.specs()`.
2. Call each tool with `{}`, then with each argument as `[]`, `""` and `{}`.
3. Flag any refusal that names an argument the tool doesn't have.
**Payoff:** No refusal sends the assistant hunting for an argument that doesn't exist.
**Weirdness:** 2 🌀
**Strategies:** S29

## 5. Answer the Card That Was Moved Mid-Call
**The weird part:** A learning card borrowed by a filtered deck is answered three times as if the phone kept resending, then forgotten and moved.
**Steps:**
1. Add a note in Bio and pull it into filtered deck "Cram".
2. `answer_card` it with Again three times.
3. `cards_forget` it, then `cards_move` it to Chem and `cards_set_due` "0".
4. Read `get_cards` after each step.
**Payoff:** The card always says where it lives and what state it's in.
**Weirdness:** 3 🌀
**Strategies:** S25, C2

## 6. The Moving Company's Inventory Slip
**The weird part:** Before the movers convert your notes to a new note type, you read their inventory slip (the Allow/Deny prompt) and compare it with what actually arrives.
**Steps:**
1. Add a Basic note and pick "Basic (and reversed card)" as the destination.
2. Call `change_note_type` with `field_map` {"front": "Front", "back": "Back"} (lower case), Deny, and read which fields the prompt says would be emptied.
3. Call it again with {"Front": "Front", "Back": null} and {"Back": ""}, Deny, read the slip; then Allow and read the note.
4. Diff every tool's declared arguments with the keys its handler reads.
**Payoff:** The slip you sign lists what really gets thrown away.
**Weirdness:** 3 🌀
**Strategies:** S7, C31

## 7. Blank Search Into the Study Room
**The weird part:** You aim blank, tab and no-break-space searches at the doors of a filtered deck named with quotation marks.
**Steps:**
1. Make filtered deck `Cram "q"` from deck:Bio.
2. Rebuild it with `filtered_deck` search " " and search2 " ".
3. Send `cards_move`, `review_history`, `cards_suspend`, `cards_flag` with "\t", " ", no-break space and zero-width space as the query.
4. Try `cards_move`/`add_notes` into `cram "Q"`.
**Payoff:** No blank needle touches every card; the study room never takes mail.
**Weirdness:** 3 🌀
**Strategies:** C33, S18

## 8. The Cloze Blueprint Photocopy
**The weird part:** You photocopy the Cloze note type by feeding `get_note_type`'s answer straight into `create_note_type`.
**Steps:**
1. `get_note_type` "Cloze".
2. Pass its fields, templates, css and cloze flag to `create_note_type` as "Cloze copy".
3. `add_notes` a two-cloze note to the copy and count its cards.
4. Echo Basic's own templates, css and sort_field back into `update_note_type`.
**Payoff:** A working cloze twin built only from what the tools told you.
**Weirdness:** 4 🌀
**Strategies:** S13

## 9. The Café With a Capital Sign
**The weird part:** You hang the café's sign in every spelling (lower case, spaced, NFD, capital) and see which desks still find the café.
**Steps:**
1. `get_due_cards` for "bio", " Bio ", "BIO::"; `study_stats` "deck:bio"; `get_deck_options` "bio ".
2. `store_media` "Café.txt", then `get_media`, `list_media` and `delete_media` with NFD and capitalised spellings.
3. `list_tags` "EXAM" with counts, then `remove_tags` "EXAM".
**Payoff:** A map of which name twins every desk accepts.
**Weirdness:** 4 🌀
**Strategies:** S9

## 10. One Note Type, Four Badges
**The weird part:** The same note type shows its id badge as a number, text, padded text and a float at four different desks.
**Steps:**
1. Read the id of "Basic (and reversed card)".
2. Give it as 123, "123", " 123 " and 123.0 to `get_note_type`, `add_notes` note_type, `change_note_type` new_note_type and `update_note_type`.
3. Compare: every desk finds the same note type or refuses the same way.
**Payoff:** One note type, recognised whatever badge it wears.
**Weirdness:** 5 🌀
**Strategies:** S14, S4
