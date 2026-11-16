# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Ghost Card Roll Call
**The weird part:** You take attendance of your cards by moving, flagging and suspending a list that deliberately includes a card that never existed.
**Steps:**
1. `search_cards` for `deck:Roll` and copy the card ids.
2. Append the id of a card you deleted last week (a "ghost").
3. Call `cards_move` to "Roll::Present", `cards_flag` 3 and `cards_suspend` with that list.
4. Compare each returned count (`moved`, `cards`) with `count "deck:Roll::Present"`.
**Payoff:** You learn whether the tools can tell the living from the dead.
**Weirdness:** 1 🌀
**Strategies:** S2, S8

## 2. One Rotten Apple Harvest
**The weird part:** Every bulk tool gets a basket of good ids with exactly one rotten one hidden in the middle.
**Steps:**
1. Add three notes with `add_notes`, one with a misspelt field name.
2. Call `get_notes`, `delete_notes` and `update_notes` with a list where the middle item is bogus.
3. Read the returned counts and errors.
4. Check with `search_notes` which notes really changed or vanished, then `undo` once.
**Payoff:** A map of which tools fail all-or-nothing and which ones half-apply.
**Weirdness:** 2 🌀
**Strategies:** S8, C7

## 3. Note Type Nicknames
**The weird part:** You call your note types and fields by pet names Anki would recognise but Python might not.
**Steps:**
1. `add_notes` with `note_type: "basic"` and with `"Basic "` (trailing space).
2. `update_notes` writing to field `"front"` instead of `"Front"`.
3. `get_note_type` with `"BASIC"` and `find_duplicates` with field `"FRONT"`.
4. Compare what each tool found with `list_note_types`.
**Payoff:** You find out how forgiving your assistant is about capital letters.
**Weirdness:** 2 🌀
**Strategies:** S9

## 4. Asterisk Study Hall
**The weird part:** You study only decks whose names look like search syntax.
**Steps:**
1. `create_deck` "Hall_*" and `Hall "quoted"` and move cards there with `cards_move`.
2. `get_due_cards` for each deck by name.
3. `study_stats` with `query: 'deck:"Hall_*"'`.
4. `list_decks` with `include_stats` and compare counts.
**Payoff:** A study hall where the wildcard is the deck itself.
**Weirdness:** 2 🌀
**Strategies:** S2

## 5. Reshuffle Without Ripples
**The weird part:** You reorder three new cards and then audit the whole collection for footprints.
**Steps:**
1. Snapshot every card with `get_cards`.
2. `cards_reposition` three cards to start 100 (no shift), then `cards_set_due` one review card to "3".
3. Snapshot again and diff every attribute of every card.
**Payoff:** Proof that a small shuffle leaves no ripples.
**Weirdness:** 3 🌀
**Strategies:** C5

## 6. Amnesia With a Diary
**The weird part:** You make cards forget their schedule but expect them to keep their diary (reps, lapses, flags).
**Steps:**
1. Answer a card a few times with `answer_card`, flag it 5.
2. `cards_forget` with defaults (restore position, keep counts).
3. Check reps/lapses/flag and new position against the description, and `review_history` for the reset entry.
4. Repeat with `reset_counts: true`.
**Payoff:** Selective amnesia, on the record.
**Weirdness:** 3 🌀
**Strategies:** S7, C5

## 7. Telegraph Flag Ping-Pong
**The weird part:** Flags are set by "telegram": every id, number and deck arrives as a string, twice.
**Steps:**
1. `cards_flag` with `card_ids: ["<id>"]` and `flag: "4"`, twice.
2. `cards_flag` back to `"0"`.
3. `filtered_deck_action` "rebuild" twice on a filtered deck passed by string id.
4. `get_cards` to confirm you are back where you started.
**Payoff:** Telegraph-proof flags.
**Weirdness:** 3 🌀
**Strategies:** S6, S4

## 8. Template Name Boomerang
**The weird part:** You rename a card template and a note type away and back, using ids written as strings.
**Steps:**
1. `update_note_type` with `name: "<id as string>"`, renaming template "Card 1" to "Front Side".
2. Rename it back; rename the note type away and back.
3. Call `update_note_type` the same way twice (idempotence).
4. `get_note_type` and compare to the start.
**Payoff:** A note type that went on a trip and came home unchanged.
**Weirdness:** 4 🌀
**Strategies:** S6, S4

## 9. Fine Print Batch Party
**The weird part:** You read each batch tool's description aloud and then invite one broken guest to the party.
**Steps:**
1. `add_notes` with a list containing a non-object, a note with no fields and a good one ("Returns the new note id (or why it was skipped) for each").
2. `delete_decks` with one real and one missing deck.
3. `set_deck_preset` with one real and one missing deck.
4. Check each promise in the descriptions against what happened.
**Payoff:** You know which party guests can wreck the whole party.
**Weirdness:** 4 🌀
**Strategies:** S7, C7

## 10. Undo Through the Media Fog
**The weird part:** You make a change, then wander through every media and study read tool before trying to undo it.
**Steps:**
1. `add_tags` to one note.
2. Call `get_due_cards` (for another deck), `list_media`, `get_media`, `study_stats`, `review_history`.
3. `collection_info` to read `can_undo`, then `undo`.
4. Confirm the tag is gone and the current deck is what it was.
**Payoff:** Undo survives the fog.
**Weirdness:** 5 🌀
**Strategies:** S1
