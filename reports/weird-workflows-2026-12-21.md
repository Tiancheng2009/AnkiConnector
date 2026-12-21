# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Fortune Teller Who Reads Card Numbers Aloud
**The weird part:** the card ids are read out as a number, as text, padded with spaces and as a decimal, and each fortune is checked against Anki's own almanac.
**Steps:**
1. Make one card per state: new, learning, relearning, review, overdue, suspended, buried, suspended new.
2. `get_cards` each one with its id as 5, "5", " 5 " and 5.0.
3. Put `due_date`, `due_in_days`, `interval_days` and `ease` next to `col.card_stats_data(cid)`.
4. Check `search_cards` gives the same dict as `get_cards` for every card.
**Payoff:** a fortune that agrees with the almanac however the number is spoken.
**Weirdness:** 1 🌀
**Strategies:** S4, S42

## 2. The Archivist Who Counts Backwards
**The weird part:** every page request starts from the wrong end of the shelf.
**Steps:**
1. Make 7 notes, review 3 of them, turn the grammar check on.
2. Call `search_cards`, `search_notes`, `sql_query`, `review_history`, `list_media`, `grammar_check_cards` with limit -1, -2, 0, 1, 10**6.
3. Repeat with offset -1, -2, past the end.
4. Compare `returned` with `total` each time.
**Payoff:** proof the last book on the shelf is never left behind.
**Weirdness:** 2 🌀
**Strategies:** S20

## 3. The Undertaker's Honest Receipt
**The weird part:** every write is handed one real body, one twin and one ghost, and the receipt is checked against the graveyard.
**Steps:**
1. `find_replace` with a note id listed twice and a field filter.
2. `rename_tag` onto itself in other case; `clear_unused_tags`.
3. `add_tags` with one note as 5 and "5"; `remove_tags` with a tag nobody has.
4. `delete_media` ["a.txt", "A.txt", "a.txt", "nope.txt"].
5. Compare each count with the notes whose `mod` really moved.
**Payoff:** a receipt you could hand to an auditor.
**Weirdness:** 2 🌀
**Strategies:** S8

## 4. The Template Workshop Anki Sends Back
**The weird part:** you deliberately hand the factory blueprints it will refuse, and watch whether the factory's logbook survives.
**Steps:**
1. Probe write (`add_tags`).
2. Send 56 calls Anki itself refuses or rewrites: last field removed, `{{#A}}` unclosed, cloze with two templates, deck renamed into its own child, filtered deck under a normal deck, `cards_set_due` "1-".
3. After each, read `undo_status().undo`.
**Payoff:** a logbook that still says what you did last.
**Weirdness:** 3 🌀
**Strategies:** S31

## 5. The Cram Room's Backward Queue
**The weird part:** you ask a study room for its next cards counting from the back.
**Steps:**
1. `filtered_deck` "Cram 🧪" borrowing 6 cards (3 reviewed).
2. `get_due_cards` deck "Cram 🧪" with limit -1, -2, 0, 1, 10**6.
3. `list_decks` and compare the counts with what is in the room.
**Payoff:** the study room hands out cards in the right order, or says no.
**Weirdness:** 3 🌀
**Strategies:** S18, S20

## 6. The Empty Envelope at the Card Info Desk
**The weird part:** you post empty envelopes to the card-info desk and expect a polite empty reply, not a guess.
**Steps:**
1. `get_cards` [], `get_notes` [], `review_history` card_ids [].
2. `study_stats` and `review_history` with a query that matches nothing (`cid:0`).
3. Compare the derived numbers (retention, counts) with Anki's for an empty collection slice.
**Payoff:** nothing in, nothing (and nothing made up) out.
**Weirdness:** 3 🌀
**Strategies:** S24, S42

## 7. The Photocopy Pinned Between Pen and Eraser
**The weird part:** every read tool's output is photocopied straight back into its writer, then 13 readers gawk before the eraser comes.
**Steps:**
1. `get_note_type` -> `update_note_type` and `create_note_type`; `get_notes` -> `update_notes` and `add_notes`; `get_deck_options` -> `update_deck_options`; `get_cards` -> `cards_edit`.
2. After each write, run 13 read tools.
3. Check the undo step and every note, card and note type `mod` are unchanged by the reads; `undo` three times.
**Payoff:** photocopies that fit their originals and an eraser that still works.
**Weirdness:** 3 🌀
**Strategies:** S13, S1

## 8. Reading the Manual Into an Empty Room
**The weird part:** each "what to look for" slot gets a needle made of invisible thread.
**Steps:**
1. `rename_tag` with old "\x00", zero-width space, BOM, U+001F, no-break space, ideographic space, `*`, `_`, `::`.
2. `find_replace` with field "\x00", " ", "Front\x00", zero-width "Front".
3. `find_duplicates`, `count`, `filtered_deck` with query "\x00" and "deck:\x00".
4. `get_media`, `delete_media`, `list_media` with "\x00" and " ".
5. Compare notes' `mod`/fields before and after.
**Payoff:** an invisible needle finds nothing, or exactly what the manual says.
**Weirdness:** 4 🌀
**Strategies:** S3, C33

## 9. The Contract Lawyer at the Review Log
**The weird part:** you study under two schedulers and have a lawyer read the review log's description line by line.
**Steps:**
1. Review cards under SM-2 (one failed first, then learned), then turn FSRS on and review another.
2. `review_history` for each; read "ease/difficulty factor" and check it against Anki's card info (`card_stats_data(...).revlog`, which shows FSRS entries as "D:42%").
3. `study_stats`: compare reviews and new cards learned with `col.studied_today()`.
**Payoff:** each number in the log means what its label says.
**Weirdness:** 4 🌀
**Strategies:** S7

## 10. The Renamed Ghost With Half a Smile
**The weird part:** fields are renamed and then called by their new names in the same breath, some with half an emoji.
**Steps:**
1. Fresh note type per case (Front/Back/Extra) with one note.
2. `note_type_fields` add+reposition, add+rename, add+remove, remove+add, rename swap, rename chain, rename+remove of old and new name, rename+reposition.
3. Same with "F\ud83d" and "\ud83dX" as names.
4. Read the stored fields, note contents and templates.
**Payoff:** the ghost answers to its new name or the call is refused whole.
**Weirdness:** 5 🌀
**Strategies:** S39, S36
