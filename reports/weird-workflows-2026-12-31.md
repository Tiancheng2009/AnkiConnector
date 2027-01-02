# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Receptionist Who Reads Every Name Badge Aloud and Is Always Told No
**The weird part:** decks called `<b>t</b>`, `re:x` and `Hall "q"` are each threatened with deletion, only to hear their name read back correctly.
**Steps:**
1. Make ten decks, tags, note types and card types with badge-unfriendly names.
2. Take every name from `list_decks` and `list_note_types`.
3. Ask `delete_decks`, `delete_note_type`, `note_type_fields` and `update_note_type` to change it, and answer Deny.
4. Check that the question quoted the badge and that nothing moved.
**Payoff:** a receptionist who can pronounce everybody.
**Weirdness:** 1 🌀
**Strategies:** S61, C39

## 2. The Elevator With Buttons for Floor Minus Thirteen
**The weird part:** every number box of every tool is pressed at floors -13, 0 and nine quintillion, and only the wording of the complaint matters.
**Steps:**
1. Give each whole-number argument 15 floors that may not exist.
2. For lists, check that floor -1 doesn't hide the last item.
3. Keep every complaint that doesn't name the button.
4. `undo` whatever was accepted.
**Payoff:** an elevator that says "there is no floor 0" instead of "the building is inconsistent".
**Weirdness:** 2 🌀
**Strategies:** S27, S20

## 3. The House Sitter Who Flips Every Light Switch, Then Restarts the House
**The weird part:** Anki's 27 on/off preferences are flipped one by one, and Anki is closed and opened after each.
**Steps:**
1. Read a small collection with nine reading tools.
2. Flip one preference and read again.
3. Close and reopen the collection and read a third time.
4. Flip it back and go to the next switch.
**Payoff:** a house where no light switch opens the garage.
**Weirdness:** 2 🌀
**Strategies:** S58, S11

## 4. The Hotel Room That Was Never Built
**The weird part:** guests are sent to a study room after its construction, its new name and its demolition have each been undone.
**Steps:**
1. `filtered_deck` "Cram", then `undo`; try to rebuild it by name and by its old id.
2. Build a normal deck of the same name in its place, then undo that too.
3. Build "Cram" again, `rename_deck` it, `undo`, and move cards to both names.
4. `delete_decks` it, `undo`, and use it as an address for notes, cards and presets.
**Payoff:** a hotel that knows which of its rooms exist.
**Weirdness:** 3 🌀
**Strategies:** C41, S18

## 5. The Student Whose Day Starts at Eleven at Night
**The weird part:** the start of the day, the learn-ahead window and the time zone are all set to absurd values, and today's homework must still add up.
**Steps:**
1. `answer_card` three cards.
2. Set the next day's start to 0, 1, 12 and 23 o'clock, learn-ahead to 0 and to a whole day, and the time zone to both edges of the map.
3. Compare `study_stats`, `get_due_cards` and `get_cards` with Anki's own statistics, queue and card info each time.
**Payoff:** homework that is the same homework at any hour.
**Weirdness:** 3 🌀
**Strategies:** S58

## 6. The Echo That Must Come Back Without an Accent
**The weird part:** everything the collection says is shouted back at it twice, and it has to stay completely unmoved.
**Steps:**
1. `get_notes`, `get_deck_options`, `get_note_type`, `get_cards` and `get_media`.
2. Send each answer to its matching writing tool, twice.
3. Compare every table of the collection after each echo.
**Payoff:** a canyon with perfect manners.
**Weirdness:** 3 🌀
**Strategies:** S6, S13

## 7. The Lie Detector Wired to Every Drawer
**The weird part:** 240 forms are filled in with nothing but "true" and "false", including the boxes for names, tags and dates.
**Steps:**
1. Write one good call for each writing tool.
2. Replace each value in it, however deep, with true and then with false.
3. After each call, look at what changed in the whole collection, not only at the reply.
4. `undo`, and check that everything is home.
**Payoff:** drawers that don't empty themselves when someone says "false".
**Weirdness:** 4 🌀
**Strategies:** S50

## 8. The Six Embassies on One Afternoon
**The weird part:** the same errands are run in collections born in Japanese, French, Arabic, Chinese, Turkish and Russian.
**Steps:**
1. Make a collection with Anki in that language.
2. Add notes with the stock note types under their local names, convert one, edit both card types, study, `check_media`.
3. List decks and note types: nothing may have appeared in English.
4. Provoke two refusals and read them.
**Payoff:** six stamps in one passport.
**Weirdness:** 4 🌀
**Strategies:** S40

## 9. The Family That Named Its Children After Search Words
**The weird part:** the children are called `current`, `none`, `is`, `or`, `*` and `-x`, each name being used for a deck, a note type, a field, a card type and a tag at once.
**Steps:**
1. Make one of everything for each of 20 names.
2. `find_replace`, `find_duplicates`, `get_due_cards`, `list_tags` and `filtered_deck` with that name.
3. Compare the counts in the deletion questions with the family register.
4. Give `add_notes` numbers, lists and objects where a name belongs.
**Payoff:** calling "Or!" at dinner brings exactly one child.
**Weirdness:** 4 🌀
**Strategies:** S15, S51

## 10. The Magician Who Announces What Will Vanish, Twice
**The weird part:** each vanishing act is performed once with a cold audience and once after the audience has already seen the cards.
**Steps:**
1. Fill a deck, a subdeck and a filtered deck that borrows from the first.
2. Allow eight deleting or converting calls, one at a time, writing down what was announced and what vanished.
3. `undo`, look at the queue with `get_due_cards`, and perform the same act again.
4. Compare both performances.
**Payoff:** a show with no surprises.
**Weirdness:** 5 🌀
**Strategies:** S54, S45
