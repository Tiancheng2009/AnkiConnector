# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Queue Outside the World's Largest Theatre
**The weird part:** new cards are given seat numbers in the billions, just to see who really sits at the back.
**Steps:**
1. `cards_reposition` a few new cards with `start` near 2,147,483,647, then past it, and with a giant `step`.
2. Do it again with `shift_existing`, so a card already far out has to move up.
3. `cards_set_due` and `answer_card` with the longest and shortest times they take.
4. `get_due_cards`: the back row must still come last.
**Payoff:** a seating plan that holds however big the theatre gets.
**Weirdness:** 1 🌀
**Strategies:** S19

## 2. The Actor Who Is Billed Under a Number
**The weird part:** a card type changes its stage name twice in one show, once to a number, and must answer to whichever name is current.
**Steps:**
1. `update_note_type`: rename "Card 1" to `5`, `true`, `["A"]` or `" A "`, then edit it by its new name in the same call.
2. `note_type_fields`: rename a field to a number, then remove or move it by its old and new names.
3. `get_note_type` after each, and `undo` whatever went through.
**Payoff:** a cast list where nobody is billed twice.
**Weirdness:** 2 🌀
**Strategies:** S39, S15

## 3. The Restaurant Inspector Who Orders Every Dish on the Menu
**The weird part:** the menu itself is the thing being eaten: every argument a tool lists must be tasted by somebody in the kitchen.
**Steps:**
1. Read every tool's declared arguments from `tools/list`.
2. Compare them with what its handler reads.
3. Order each odd one out and see whether anybody notices.
**Payoff:** no dish on the menu that the kitchen never cooks.
**Weirdness:** 2 🌀
**Strategies:** C31

## 4. The Torn Postage Stamp in Every Drawer
**The weird part:** half of an emoji is hidden in the deepest corner of every form.
**Steps:**
1. Put an unpaired surrogate in every argument of every tool: as text, in a list, as a key, and three levels down.
2. Send each through the server and encode the reply.
3. `count` the collection: nothing may have changed.
**Payoff:** a post office that hands back every torn stamp politely.
**Weirdness:** 3 🌀
**Strategies:** S36

## 5. The Elephant Census
**The weird part:** 80,000 identical-looking cards are counted, flagged, moved and shuffled as if they were three.
**Steps:**
1. Fill a throwaway collection with 80,000 notes.
2. `cards_flag`, `add_tags`, `cards_move`, `find_replace` and `cards_reposition` on all of them, by ids and by search.
3. `review_history`, `study_stats` and `find_duplicates` on the lot, and `search_notes` with an `offset` on the last note.
4. `delete_decks`, `undo`, `count`.
**Payoff:** you learn that the elephants fit through the door.
**Weirdness:** 3 🌀
**Strategies:** S5

## 6. The Night School With Only Two Bells
**The weird part:** a cram deck full of cards in seven different moods may only be told "rebuild" or "empty", in any handwriting.
**Steps:**
1. `filtered_deck` over a new, learning, day-learning, review, relearning, suspended and buried card, with and without `reschedule`.
2. `filtered_deck_action` with "Rebuild ", " EMPTY", "both", null, 1 and `["empty"]`.
3. `answer_card` a borrowed card of each kind, then `undo`.
4. Empty the deck: every card must be home exactly as it left.
**Payoff:** a night school that sends everybody home in the same mood.
**Weirdness:** 3 🌀
**Strategies:** S30, S41

## 7. The Séance Where the Ghost Says No
**The weird part:** sixteen terrible things are proposed to a person who refuses every one, and the room is dusted for fingerprints.
**Steps:**
1. Photograph every table with `sql_query`.
2. `delete_notes`, `delete_decks`, `change_note_type`, `update_note_type`, `note_type_fields`: Deny each one.
3. Compare the photographs and the undo step.
4. Then let the room change while the ghost is still thinking.
**Payoff:** proof that "no" leaves no trace, and a hard look at what "yes" covers.
**Weirdness:** 4 🌀
**Strategies:** C39

## 8. The Tenant With Seven Private Arrangements
**The weird part:** one deck has its own limits, a today-only limit, a description and an add-on's secret note, and the whole building is renovated around it.
**Steps:**
1. Give a deck and a filtered deck unusual settings of their own.
2. `rename_deck` the parent and back, `set_deck_preset` twice, `update_deck_options`, `cards_move`, `create_deck` a twin.
3. Compare the deck, and its neighbours, after each.
**Payoff:** a renovation nobody's lease notices.
**Weirdness:** 4 🌀
**Strategies:** C57, C5

## 9. The Notary Who Reads What Was Not Written
**The weird part:** the consent form is judged only by what it forgets to mention.
**Steps:**
1. Allow each asking tool once on cards a filtered deck has borrowed and on notes with several card types.
2. List every row that is gone or changed.
3. Look for each one in the question and the reply, then `undo`.
**Payoff:** a consent form with no small print missing.
**Weirdness:** 4 🌀
**Strategies:** S45

## 10. The Matryoshka That Never Ends
**The weird part:** a letter is folded into a hundred thousand envelopes and posted with a number longer than the street.
**Steps:**
1. Send the server JSON nested 900, 5,000 and 100,000 deep, and a `limit` of 5,000 digits.
2. Send wrong lengths, a byte order mark, UTF-16, a token with an accent and a batch with a stranger in it.
3. Leave Anki busy until the caller gives up, then let it catch up.
4. Every letter must get an answer, and no answer may be a lie.
**Payoff:** a post office with no black hole behind the counter.
**Weirdness:** 5 🌀
**Strategies:** C44, S28
