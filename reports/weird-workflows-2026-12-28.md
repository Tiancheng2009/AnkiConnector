# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Librarian Who Checks Out Only Sleeping Books
**The weird part:** you build a cram deck made entirely of cards you have already put to bed.
**Steps:**
1. Add a tag with `add_tags`, so there is something to undo.
2. `cards_bury` a few cards, and `cards_suspend` a few others.
3. `filtered_deck` with a search that finds only the sleeping ones, one state at a time.
4. After every refusal, `undo`: it must take back the tag.
**Payoff:** a cram deck that knows when to let cards sleep.
**Weirdness:** 1 🌀
**Strategies:** S16

## 2. The Fishmonger's Ligature
**The weird part:** the whole deck tree is labelled with letters that are secretly two letters.
**Steps:**
1. `create_deck` and `create_note_type` with names holding `ﬁ`, `ŉ`, `ſ` and `ǅ`.
2. Ask for each again as `fish`, `ʼna`, `sa` and `ǆ` with `list_decks`, `list_tags` and `search_notes`.
3. `note_type_fields`: try to add the plain spelling next to the fancy one.
**Payoff:** you learn which letters Anki believes in.
**Weirdness:** 2 🌀
**Strategies:** S23

## 3. The Dotless i Goes to Card School
**The weird part:** four kinds of the letter i sit in one classroom, and the teacher has to tell who is whom.
**Steps:**
1. Make fields and card types named with `İ`, `ı`, `I` and `i̇`.
2. `update_note_type`: edit each card type by its neighbour's spelling.
3. `find_replace` and `find_duplicates` in each field by its twin's name.
**Payoff:** a seating chart where nobody is merged by accident.
**Weirdness:** 2 🌀
**Strategies:** S23

## 4. The Season Ticket for Seventeen Return Trips
**The weird part:** everything in the collection goes on holiday under a slightly different name and must come home the same.
**Steps:**
1. Photograph all decks, note types, presets, notes and cards with `sql_query`.
2. Rename or move each thing to its own twin (`rename_deck`, `rename_tag`, `note_type_fields`, `update_note_type`), some of them twice.
3. Bring each one back and compare the photographs.
**Payoff:** proof that travel changes nothing.
**Weirdness:** 3 🌀
**Strategies:** S21, S6

## 5. The Letter Addressed to Someone Who Was Never Born
**The weird part:** you undo a note, a deck and a note type, then keep writing to their old addresses, in quotation marks.
**Steps:**
1. Create each one, write down its id, then `undo`.
2. Send the id as text (`"123"`, `" 123 "`) to `get_notes`, `cards_move`, `get_note_type`, `filtered_deck_action` and `answer_card`.
3. Create the same things again and check that nothing remembers the first life.
**Payoff:** a post office that returns ghost mail politely.
**Weirdness:** 3 🌀
**Strategies:** C41, S4

## 6. The Report Card Marked by Two Teachers
**The weird part:** the same day's studying is graded by the add-on and by Anki's own statistics, and they have to agree.
**Steps:**
1. Study new, learning, overdue and not-yet-due cards with `answer_card`, some inside a `filtered_deck` with and without rescheduling.
2. Read `get_cards`, `review_history` and `study_stats`.
3. Lay every number next to Anki's card info and statistics screen, with and without FSRS.
**Payoff:** one honest retention figure.
**Weirdness:** 3 🌀
**Strategies:** S42

## 7. The Family Photo Taken in Every Possible Order
**The weird part:** grandparent, parent and child are removed, tagged and configured in all six orders, and the picture must come out the same.
**Steps:**
1. Make `Par::Kid::G` and its lookalike `Parallel`, with tags `med`, `med::cardio` and `medic`.
2. `delete_decks`, `remove_tags` and `update_notes` with the family in every order, with `undo` between.
3. `set_deck_preset` on parent and lookalike, both ways round.
**Payoff:** the lookalike is never in the photo.
**Weirdness:** 4 🌀
**Strategies:** C16, S52

## 8. The Ransom Note Made of Regex Clippings
**The weird part:** every name in the collection is replaced with a piece of punctuation some program finds irresistible.
**Steps:**
1. `find_replace` a word with `$0`, `${0}`, `\1`, `%s`, `{{Front}}` and friends.
2. Use the same tokens for a tag, a deck, a note type, a filtered deck and a media file.
3. Read each one back: it must be the clipping itself, not what it stands for.
**Payoff:** a collection fluent in nonsense.
**Weirdness:** 4 🌀
**Strategies:** C37

## 9. The Village Where Everyone Counts the Sheep
**The weird part:** six tools count the same flock, and one of them is counting while asleep.
**Steps:**
1. Scatter cards over a deck tree, a filtered deck and every card state.
2. Count them with `count`, `list_decks`, `get_due_cards`, `study_stats` and `list_tags`.
3. Any two villagers who disagree must name the sheep.
**Payoff:** one number for the whole village.
**Weirdness:** 4 🌀
**Strategies:** C43

## 10. The Queue-Jumper With a Time Machine
**The weird part:** you ask who is next in line, serve somebody from the back, and then make it never have happened.
**Steps:**
1. `get_due_cards` to see the queue.
2. `answer_card` for the third card in it, not the first.
3. `undo`, then ask for the queue again and answer someone else.
4. Do the same around every other write: look at the queue, write, `undo`, look again.
**Payoff:** a waiting room where cutting in line is reversible.
**Weirdness:** 5 🌀
**Strategies:** C41
