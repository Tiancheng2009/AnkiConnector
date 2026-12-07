# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Flag Semaphore Stress Test
**The weird part:** You signal messages to your future self with card flags, sending every flag colour in the description and then the signals a semaphore doesn't have.
**Steps:**
1. `search_cards` for five cards in one deck.
2. `cards_flag` each one with every colour the description lists (0-7), reading `get_cards` after each.
3. Send the "impossible" signals: flag -1, 8 and 2**32.
4. Read every reply as if it were a telegram: does it name the flag and the allowed range?
**Payoff:** A deck whose flags spell out a week's mood, and a list of telegrams that make sense.
**Weirdness:** 🌀
**Strategies:** S27, S3

## 2. Two-Lane Cram Highway
**The weird part:** A filtered deck built like a two-lane road: a sensible first search and a pothole in the second lane.
**Steps:**
1. `add_tags` a probe tag to one note (the write you want to keep undoable).
2. `filtered_deck` "Highway" with `search` "deck:Chem" and `search2` "deck:(" (an unclosed bracket).
3. Read the refusal, then `undo`.
4. Check the probe tag is gone (the undo undid the probe, not nothing).
**Payoff:** You find out whether a typo in the second lane costs you your whole Edit > Undo.
**Weirdness:** 🌀🌀
**Strategies:** S16, C22

## 3. Kid Sits in Dad's Chair
**The weird part:** A three-generation deck family plays musical chairs: the child takes the parent's name, the parent moves under the child.
**Steps:**
1. `create_deck` "Par::Kid::Grand" and a prefix twin "Parallel", one card each.
2. `rename_deck` "Par::Kid" to "Par", then `undo`; `rename_deck` "Par" to "par::kid", then `undo`.
3. `filtered_deck` "Par::Kid::Cram" pulling "deck:Par", then `rename_deck` "Par::Kid" to "Zed".
4. `delete_decks` ["Zed"] and count which cards went home and which were deleted.
**Payoff:** A family tree diagram of where every card ended up.
**Weirdness:** 🌀🌀
**Strategies:** C16

## 4. Unit Separator Name Tags
**The weird part:** You smuggle Anki's own field separator (U+001F) into every name tag at the party.
**Steps:**
1. `update_note_type` renames template "Card 1" to "Card 1" + U+001F and the note type to "Basic" + U+001F.
2. `note_type_fields` renames Front to "Fr" + U+001F + "ont", then `add_notes` with that field.
3. `set_deck_preset` "P" + U+001F, `filtered_deck` "Cr" + U+001F + "am", `store_media` "a" + U+001F + "b.txt".
4. `find_replace` with U+001F in the replacement (plain and regex), then read the raw `flds` column and run Check Database.
**Payoff:** You learn which names Anki cleans and which keep an invisible character.
**Weirdness:** 🌀🌀🌀
**Strategies:** C30

## 5. Medic Versus Med Genealogy
**The weird part:** You trace a tag family tree while a stranger with a similar surname ("medic") keeps crashing the reunion.
**Steps:**
1. Tag notes "med::cardio::ecg", "med" and "medic".
2. `list_tags` with filters "med*" and "med::*", with counts.
3. `rename_tag` "med::cardio" to "medic::cardio".
4. `remove_tags` "medic" from notes matching "tag:medic*" and list who still carries what.
**Payoff:** A genealogy chart where nobody is adopted by accident.
**Weirdness:** 🌀🌀
**Strategies:** C16

## 6. Overdue First, Please
**The weird part:** You take the filtered deck description at its word and order your cram session by "relative overdueness", the last item on its menu.
**Steps:**
1. `cards_set_due` five cards to "1-3!" so they are reviews.
2. `add_tags` a probe tag.
3. `filtered_deck` "Overdue" with `order` 8, as the description lists it.
4. Check the deck exists, and that `undo` still has the probe if it doesn't.
**Payoff:** A cram deck sorted by how late you are, or a lesson in reading menus.
**Weirdness:** 🌀🌀
**Strategies:** C18

## 7. Odometer Error Reading Contest
**The weird part:** You roll every number knob past its odometer limit and score each error message for how much it actually tells you.
**Steps:**
1. Pick 22 integer arguments (flag, seconds, rating, limits, offsets, days, ids, positions).
2. Give each -1, 2**31, 2**32 and 2**70.
3. Collect every reply and flag the ones that only say "Value out of range" or name no argument.
4. Check `undo_status` after each refused write.
**Payoff:** A scoreboard of error messages, worst first.
**Weirdness:** 🌀🌀🌀
**Strategies:** S27

## 8. Typed Postcards to the Name Desk
**The weird part:** You post new names to Anki that aren't names at all: a number, null, a list, true, an object, 1.5.
**Steps:**
1. `note_type_fields` rename Front to each value; `update_note_type` template new_name, note type new_name and template front to each.
2. `create_note_type`, `create_deck`, `rename_deck`, `rename_tag`, `set_deck_preset`, `filtered_deck` with each as the name.
3. After each, read `undo_status` and the note type from a fresh cache.
**Payoff:** A sorting office report: refused, stored, or crashed.
**Weirdness:** 🌀🌀🌀
**Strategies:** S30, C26

## 9. The Fine Print on the Menu Board
**The weird part:** You treat every number list in a tool description as a restaurant menu and order each dish, including the last one.
**Steps:**
1. Collect the numbered lists in descriptions: `cards_flag` 0-7, `answer_card` 1-4, `filtered_deck` order 0-8.
2. Compare each list with Anki's own (flag names, `CardAnswer`, `filtered_deck_order_labels()`).
3. Order every item and the items one past each end.
**Payoff:** You find the dish the menu promises but the kitchen calls something else.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S30

## 10. Rename Into Your Invisible Twin
**The weird part:** Every name gets an invisible twin (the same name plus U+001F), and then you try to rename things onto each other's twins.
**Steps:**
1. `update_note_type` renames "Card 1" to "Card 1" + U+001F, then edits template "Card 1" (should it find the twin or add a copy?).
2. Rename the note type "Basic" to "Basic" + U+001F and `get_note_type` "Basic".
3. `note_type_fields` renames Back to "Front" + U+001F.
4. `rename_tag` with wildcard-looking old names ("*", "a*", "?lpha", "a(b", "a[b]") onto "zz".
**Payoff:** A list of twins Anki tells apart, and a list it doesn't.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** C30, S21
