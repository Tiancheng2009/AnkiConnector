# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Wedding Seating Plan for Fields
**The weird part:** a note type's fields are guests, and everyone hands in their chair number at the same moment.
**Steps:**
1. `create_note_type` with four fields A, B, C, D and one note whose fields say who they are.
2. `note_type_fields` with a `reposition` naming two, three or all four guests at once.
3. `get_note_type`: compare every guest's chair with the number on their card, and `get_notes` for swapped name tags.
4. Send two guests to one chair and read the usher's answer.
**Payoff:** a table where everybody sits where the card says.
**Weirdness:** 1 🌀
**Strategies:** S20

## 2. The Restaurant Order Where "Nothing" Is a Dish
**The weird part:** you fill in every box of every order form, writing "null" for whatever you don't want.
**Steps:**
1. Call each tool with all its optional arguments set to null, and once with them left out.
2. Do the same inside the free-form boxes: `updates`, `notes`, `templates`.
3. Compare the two kitchens' plates.
**Payoff:** a waiter who doesn't serve you an empty plate for "no soup".
**Weirdness:** 2 🌀
**Strategies:** S43

## 3. The Notebook Copied From a Typewriter
**The weird part:** you copy the same page in again and again, each time with carriage returns and bell characters only the typewriter hears.
**Steps:**
1. `add_notes` a two-line front with Unix line ends, then the same with Windows line ends, twice.
2. Add fronts made only of NUL, form feed or DEL.
3. `find_duplicates` on Front, and list which characters Anki threw away.
**Payoff:** one page per page.
**Weirdness:** 2 🌀
**Strategies:** S38

## 4. The Second Patient's Mislabelled Chart
**The weird part:** the first chart is perfect; on the second, the word "MEDICAL" is stamped in the wrong ink.
**Steps:**
1. Give `grammar_fix_words`, `add_notes`, `create_note_type` and `update_notes` a good first entry and a second with a misspelled or oddly typed key.
2. Mark a medical fix as `"Medical": true`, `medical: "true"` and `medical: 1`.
3. See whether the extra medical care is still given.
**Payoff:** nobody's ileum turns into an ilium.
**Weirdness:** 3 🌀
**Strategies:** S33, S46

## 5. The Spelling Bee for Proper Nouns
**The weird part:** the judges have heard the word a hundred times, but only ever shouted, so they can't say how it is written.
**Steps:**
1. Four notes say Lisbon; a card due tomorrow says lisbon. Ask `grammar_fix_words` for the capital.
2. Repeat with soft hyphens, ligatures, vowel signs, emoji and entities touching the word.
3. Check that a spelling used on purpose elsewhere is still left alone.
**Payoff:** one capital letter, honestly earned.
**Weirdness:** 3 🌀
**Strategies:** S44

## 6. The Tape Measure Passed Around the Family
**The weird part:** one field, "Größe", is read out by ten relatives with four accents.
**Steps:**
1. Make a note type with a field Größe.
2. Give its name exactly, taken apart (NFD), in lower case and with spaces to all ten tools that take a field name.
3. Tabulate who finds it, who says no, and who shrugs and does nothing.
**Payoff:** a family that agrees which field you meant.
**Weirdness:** 3 🌀
**Strategies:** S14

## 7. The Complaints Desk on Floor Zero
**The weird part:** you ask the lift for floors -1, 0 and a million, and mark every reply like a proofreader.
**Steps:**
1. Give each numeric argument -1, -2 and 10**6, each other argument [], "" and {}.
2. Underline any argument name in a refusal that the tool doesn't have.
3. Use position 0 where a position is meant (`update_note_type` sort_field 0) and see who thinks nothing was said.
**Payoff:** a lift that knows the ground floor is a floor.
**Weirdness:** 4 🌀
**Strategies:** S29, S20

## 8. The Commuter Who Is Counted at Both Stations
**The weird part:** eleven changes go to work twice, come home twice, and a census taker stands on each platform.
**Steps:**
1. Build an awkward collection: suspended, buried, learning and borrowed cards, `Hall_*`, tags x, x::y, x_y.
2. For suspend, bury, flag, tag, renames, moves, find_replace, template names and rebuild: do it twice, undo it with its opposite twice.
3. After each leg compare `count`, `list_decks`, `get_due_cards`, `list_tags`, `list_note_types`, `study_stats` and SQL.
**Payoff:** nobody lost on the way.
**Weirdness:** 4 🌀
**Strategies:** S6, C43

## 9. The Witness Who Changes Names in the Dock
**The weird part:** a card type gets a new name and is sentenced under it in the same sentence.
**Steps:**
1. `update_note_type`: rename "One" to "New" and remove "New" in one call; read how many cards the Allow/Deny prompt says will go.
2. Let "One" take the name of "Two" while "Two" is removed or renamed.
3. Count the cards that really went.
**Payoff:** the right defendant leaves the room.
**Weirdness:** 5 🌀
**Strategies:** S39

## 10. The Time Machine That Must Not Be Leaned On
**The weird part:** you undo a change only to stand next to the Redo lever while other people are told no.
**Steps:**
1. `add_tags`, then `undo`, so Edit > Redo offers it back.
2. Call one read tool or one write that gets refused.
3. Look at the lever: is it still set for the same year?
**Payoff:** you learn who leans on time machines.
**Weirdness:** 5 🌀
**Strategies:** C52
