# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Census Taker Who Counts the Moved-Out
**The weird part:** you move notes through every pair of note types only to compare the removal van's inventory with the empty rooms.
**Steps:**
1. `create_note_type` with one, two, three and four templates; `add_notes` with one, two and five clozes.
2. `change_note_type` every type into every other, and compare `cards_deleted` with the cards that are really gone.
3. `cards_set_due` with dates Anki refuses ("7-3", "+3", "!", "3 - 7") and `delete_decks` on a deck whose filtered child borrows cards.
**Payoff:** a van whose list matches its load.
**Weirdness:** 1 🌀
**Strategies:** S8, S31

## 2. The Settings Sheet Returned With a Different Pen
**The weird part:** you copy settings out and hand them back with one tick box filled in as a digit.
**Steps:**
1. Set unusual steps, limits and ease with `update_deck_options`, then read them with `get_deck_options`.
2. Send one value back with the same meaning in another type: `bury` 0 for false, 2500.0 for 2500, `perDay` false.
3. Read every other setting again; send `get_note_type` and `get_notes` echoes too.
**Payoff:** one tick changed, not the whole sheet.
**Weirdness:** 2 🌀
**Strategies:** S13, C27

## 3. The Oracle Who Only Says Yes or No
**The weird part:** every question that wants a name or a number is answered with true or false.
**Steps:**
1. Give `add_notes` true and false as deck, note type, tags and field text.
2. Do the same in `note_type_fields`, `update_note_type`, `change_note_type` and `cards_edit`.
3. List decks, note types and presets: nothing may be called "True".
**Payoff:** an oracle nobody can misquote.
**Weirdness:** 2 🌀
**Strategies:** C27

## 4. The Library Desk That Lends Out the Reading Room
**The weird part:** you ask for the borrowed-books room itself as a place to keep books, using its name, its badge and its badge on paper.
**Steps:**
1. `filtered_deck` "Cram".
2. Pass it by name, case twin, id and id-as-text to `cards_move`, `add_notes`, `set_deck_preset`, `rename_deck`, `gui_add_cards` and `get_deck_options`.
3. Compare with a normal deck that is named after the number.
**Payoff:** no book is shelved in a room that empties itself.
**Weirdness:** 2 🌀
**Strategies:** S18, C20

## 5. The Relay Race With One Rubber Baton
**The weird part:** the second runner of every team carries null, 5, 1.5, true, a word, a list or an object instead of a baton.
**Steps:**
1. `add_tags` as a marker, then a batch call whose first item is fine and whose second is rubber.
2. Repeat for 19 write tools and 8 rubber batons.
3. A refusal must leave the marker as the undo step; a success must have changed something.
**Payoff:** a race nobody half wins.
**Weirdness:** 3 🌀
**Strategies:** S10, S15

## 6. The Night Shift That Studies at a Quarter to Two
**The weird part:** the clock says Saturday, Anki says Friday, and you grade a card in between.
**Steps:**
1. Set the time zone so it is 01:45, then `cards_set_due` "0" and `answer_card`.
2. Compare `get_cards`, `study_stats` 1 and 2 days, `review_history` and `count` "rated:1" with Anki's card info and today's summary.
**Payoff:** one card, one day, one story.
**Weirdness:** 3 🌀
**Strategies:** C51, S7

## 7. The Backwards Ruler at the Permission Desk
**The weird part:** you ask to move things to position minus one, and the person at the desk always says no.
**Steps:**
1. Read `search_notes`, `search_cards`, `list_media` and `sql_query` with limits and offsets of -1, -2 and past the end.
2. Ask for `note_type_fields` `reposition` -1 and `update_note_type` `sort_field` -1, 1 and "1", and Deny each.
3. Compare the collection and the undo step before and after.
**Payoff:** a desk that keeps no carbon copies.
**Weirdness:** 3 🌀
**Strategies:** S20, C39

## 8. The Shouting Match Between Straße and STRASSE
**The weird part:** decks, fields, templates and tags with letters that change length when shouted are only ever addressed by shouting.
**Steps:**
1. Name a tag, field, template, note type, filtered deck, preset and file with ß, a final sigma, İ and the Kelvin sign.
2. Call each by its shouted or whispered form in every tool that takes that name.
3. Compare who answers with who Anki says should.
**Payoff:** nobody loses their identity to volume.
**Weirdness:** 4 🌀
**Strategies:** S23

## 9. The Understudy With the Forged Script
**The weird part:** the first actor is flawless, so nobody checks that the second one is reading from another play.
**Steps:**
1. Give 12 write tools a good first part and a bad second part: a second deck, option, template, field rename, id or search.
2. Snapshot notes, cards, decks, presets and note types around each call.
3. The whole play must be cancelled, not half performed.
**Payoff:** an audience that notices nothing because nothing happened.
**Weirdness:** 4 🌀
**Strategies:** S33

## 10. The Form Letter Addressed to Nobody
**The weird part:** you post every tool an almost empty form and mark the replies like a schoolteacher.
**Steps:**
1. Call each non-window tool with `{}`, then each argument as [], "", {}, 0, "x" and [null].
2. Underline every argument name in the reply that the tool doesn't have.
3. Read any success as a second kind of mistake.
**Payoff:** complaints that name the right box on the form.
**Weirdness:** 5 🌀
**Strategies:** S29, S15
