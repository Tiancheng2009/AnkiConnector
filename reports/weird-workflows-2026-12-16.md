# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Lighthouse Keeper's Rating Log
**The weird part:** Grades a card with every rating spelled in a different shape, as if each ship signalled in its own code.
**Steps:**
1. `add_notes` one Basic note; `cards_set_due` it to "0" so it is due.
2. `answer_card` with rating "3", then 3.0, then " 3 " on a freshly made twin card.
3. `review_history` for both cards and compare ratings and intervals.
4. `undo` once and re-read the card with `get_cards`.
**Payoff:** A logbook proving every spelling of "good" is the same grade.
**Weirdness:** 1 🌀
**Strategies:** S4

## 2. The Menu With Seven Flavours of Flag
**The weird part:** Walks the description's numbered lists (flags, filtered-deck orders) like a restaurant menu, ordering every number.
**Steps:**
1. Print `col.sched.filtered_deck_order_labels()` next to the `filtered_deck` description.
2. `filtered_deck` once per order number 0-9 on a small deck.
3. `cards_flag` 0-7 and `get_cards` after each.
4. Note every number whose meaning differs from Anki's.
**Payoff:** A table of menu item versus what arrived at the table.
**Weirdness:** 2 🌀
**Strategies:** S34

## 3. Wrong-Typed Fields on the Night Shift
**The weird part:** Feeds numbers, nulls, lists and booleans into every free-form box of the note tools, in the dark.
**Steps:**
1. `add_notes` with fields {"Front": 42, "Back": 1.5}, then True, None, ["a"].
2. `update_notes` the same values.
3. `get_notes` and compare with what was asked.
4. `undo` and confirm the earlier note is intact.
**Payoff:** A list of values stored sensibly versus refused plainly.
**Weirdness:** 2 🌀
**Strategies:** S15

## 4. The Blank-Query Eraser Race
**The weird part:** Races blank search text against a "nothing matches" search on every destructive tool, to see which one wipes the shelf.
**Steps:**
1. Build 6 notes in two decks; snapshot notes (fields, mod) and cards.
2. Call each query-taking write with `" "`, `"\t"`, then a parseable no-match query.
3. Compare the snapshot after every call.
4. `undo_status` after each refusal.
**Payoff:** Proof that nothing selected never means everything.
**Weirdness:** 3 🌀
**Strategies:** S17, S37

## 5. Promise Karaoke at the Tag Shelf
**The weird part:** Sings each tool description line by line and checks the tool can hit every note.
**Steps:**
1. Read the descriptions of `rename_tag`, `add_tags`, `remove_tags`, `clear_unused_tags`, `list_tags`.
2. Turn each promise ("children are renamed too", "counts") into a call.
3. Compare return fields with `sql_query` on the notes table.
**Payoff:** A karaoke sheet where every promise has a tick.
**Weirdness:** 3 🌀
**Strategies:** S7

## 6. The Schema Stamp Meets the Documented Examples
**The weird part:** Runs the documented examples while a seismograph (`select scm from col`) watches for a hidden full-sync demand.
**Steps:**
1. Record scm; sleep 1.1 s.
2. Run every example from the descriptions of the note type and deck tools.
3. Re-read scm after each; flag any move without `confirm_full_sync`.
**Payoff:** A guarantee that the examples never force a one-way sync.
**Weirdness:** 3 🌀
**Strategies:** S26, S3

## 7. SQL Smuggling Through the Read-Only Window
**The weird part:** Tries to sneak writes through the read-only `sql_query` with comments, semicolons, `WITH`, `EXPLAIN`, `ATTACH` and `PRAGMA`.
**Steps:**
1. Make a probe note.
2. Send 20 smuggling variants to `sql_query`.
3. Count notes and read `undo_status` after each.
**Payoff:** Proof the read-only promise holds under pressure.
**Weirdness:** 4 🌀
**Strategies:** S32

## 8. The Permit Clerk With Punctuation Troubles
**The weird part:** Every asking tool is given decks, note types and tags with `_ * \ "` so the Allow/Deny prompt's arithmetic is tested.
**Steps:**
1. Hook `ask_change` to record the prompt text.
2. Call each asking tool on awkward names; Deny once, Allow once.
3. Compare prompt counts with the real change.
**Payoff:** Prompts that tell the truth.
**Weirdness:** 4 🌀
**Strategies:** S35

## 9. Refused Telegrams Between Two Funerals
**The weird part:** Alternates a refused write and a write-then-undo, and reads every refusal for arguments the tool doesn't have.
**Steps:**
1. Probe write.
2. A refused call for each of 15 write tools.
3. `undo`; check the probe is what came undone.
4. Collect every refusal message and check argument names.
**Payoff:** An undo history that stays honest, and refusals that name real arguments.
**Weirdness:** 4 🌀
**Strategies:** S16, S29

## 10. The Understudy Who Reads Mid-Scene
**The weird part:** The second item of every batch is bad, and between the write and its undo a pile of read tools peeks.
**Steps:**
1. For each batch tool make item one valid and item two bad.
2. Confirm nothing applied.
3. Do a valid write, read with 10 read tools, `undo`.
**Payoff:** Batches that apply whole or not at all, reads that leave the undo step alone.
**Weirdness:** 5 🌀
**Strategies:** S33, S1
