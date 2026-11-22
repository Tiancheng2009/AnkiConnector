# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Undo Ledger for Every Drawer
**The weird part:** Before touching any drawer of the collection you leave a "probe" tag as a receipt, then check the receipt is the very next thing undo would take back.
**Steps:**
1. `add_tags` "probe" to one note.
2. Call one write tool (27 of them, from `create_note_type` to `clear_unused_tags`).
3. Read `undo_status`: it must name that tool; `undo` once and it must name `add_tags` again.
4. Redo and move to the next drawer.
**Payoff:** A ledger proving every tool is exactly one Edit > Undo step.
**Weirdness:** 🌀
**Strategies:** C15

## 2. Rebuild the Wrong Room
**The weird part:** You ask Anki to "rebuild" and "empty" an ordinary deck, as if every deck were a filtered study room.
**Steps:**
1. `add_tags` a probe tag so there is something to undo.
2. `filtered_deck_action` rebuild on the normal deck "Bio", then empty on "Default".
3. Repeat with a filtered deck named by its other-case twin.
4. `undo`: the probe tag must be what comes off.
**Payoff:** You learn which rooms can be rebuilt, without losing your undo history.
**Weirdness:** 🌀🌀
**Strategies:** S14, S18

## 3. Shuffle the Study Room Queue
**The weird part:** You reorder, forget and bury cards while they are on loan to a filtered deck, then send them home.
**Steps:**
1. Make 4 new cards in "Bio" and pull 2 into a filtered deck "Cram" (order added).
2. `cards_reposition` the borrowed cards to start 100.
3. `filtered_deck_action` empty and check their home due is 100/101.
4. Pull again; `cards_forget`, `answer_card`, `cards_bury`/unbury and `change_note_type` on borrowed cards.
**Payoff:** Cards come home with the order you gave them while away.
**Weirdness:** 🌀🌀
**Strategies:** C2

## 4. Two Postmarks, One Letter
**The weird part:** Every target is posted twice under two addresses in the same envelope.
**Steps:**
1. `delete_media` ["A.txt", "./A.txt", "A.txt/"].
2. `update_note_type` with entries for "card 1" and "CARD 1" in one call.
3. `set_deck_preset` with ["bio", "<bio id>", " bio"].
4. Compare counts and results with the same call made once.
**Payoff:** Each letter is delivered once, however it is addressed.
**Weirdness:** 🌀🌀
**Strategies:** S12

## 5. The Blank Card Blueprint
**The weird part:** You design card templates that show nothing of the note, a front with no fields, as a minimalist art project.
**Steps:**
1. `add_tags` a probe tag.
2. `create_note_type` with a front "plain" and no `{{field}}`, then one with no fields at all.
3. `update_note_type` "Basic" so Card 1's front has no field; `note_type_fields` removing every field.
4. A cloze type with two identical fronts.
5. `undo`: the probe tag must come off, not "Nothing to undo".
**Payoff:** Anki's refusal of the blank blueprint, with your undo history intact.
**Weirdness:** 🌀🌀🌀
**Strategies:** S16

## 6. Umlaut Field Roll Call
**The weird part:** You call fields by names typed on a keyboard that sends accents as separate keystrokes (NFD "Größe").
**Steps:**
1. Add a note type with a field "Größe" and a note.
2. `search_notes` with `fields: ["Größe"]` in NFD.
3. `find_replace`, `update_notes` and `add_notes` with the same NFD field name.
4. Compare: each must find the field or refuse clearly.
**Payoff:** Every tool answers to the field however its umlaut was typed.
**Weirdness:** 🌀🌀🌀
**Strategies:** S14

## 7. Kärtchen Twins
**The weird part:** You rename Basic's card to "Kärtchen" and then keep addressing it with its decomposed twin and with a trailing space.
**Steps:**
1. `update_note_type` Basic: rename "Card 1" to "Kärtchen".
2. Edit "Kärtchen" (NFD) and "Kärtchen " (trailing space) with confirm_full_sync.
3. `note_type_fields` add "Größe", then add and rename its NFD twin.
4. `get_note_type` for a note type named "Spañish" in NFD.
**Payoff:** One Kärtchen, one Größe, however they are spelled.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S9, S2

## 8. Nested Study Room
**The weird part:** You try to build a study room inside a study room, like a reading nook inside a library carrel.
**Steps:**
1. `filtered_deck` "Cram" from "deck:Bio".
2. `add_tags` a probe tag.
3. `filtered_deck` "Cram::Sub" from "deck:Chem", then "cram" (twin) from "deck:Bio".
4. `undo`: the probe tag must come off.
**Payoff:** A clear "filtered decks can't have child decks" instead of a lost undo history.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S9, S18

## 9. Oversized Odometer Options
**The weird part:** You set deck options from a car's odometer: negative, fractional and absurd numbers.
**Steps:**
1. `update_deck_options` with maxIvl -1, perDay 1.5 and -5, lapse mult -1, initialFactor 0, maxTaken 0.
2. `cards_reposition` start/step 10**12, `cards_flag` 10**12, `cards_set_due` "100000000" and "1.5".
3. `filtered_deck` with limit2 -3; `review_history`/`get_due_cards` with -1 and 10**9 limits.
4. After each, check `undo_status` and the stored options.
**Payoff:** Every silly number is refused or stored as given, never silently changed.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S19, S14

## 10. Präset Look-Alike Pageant
**The weird part:** Two decks enter an options-preset beauty contest wearing the same name, one spelled in NFD.
**Steps:**
1. `set_deck_preset` "Chem" to a new preset "Prä".
2. `set_deck_preset` "Bio" to "Prä" typed in NFD.
3. `get_deck_options` and list the presets.
4. Compare with how deck, tag and note type tools treat the same NFD twin.
**Payoff:** One "Prä" preset, not two that look the same.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S14
