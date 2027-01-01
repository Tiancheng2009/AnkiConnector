# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Contract Reader at the Tool Counter
**The weird part:** you read each tool's menu card aloud to its own cook and note every dish the cook never makes.
**Steps:**
1. Walk `tools.specs()` and list every declared property per tool.
2. Read each handler's source (`inspect.getsource`) and list the `a[...]`/`a.get(...)` keys and helper calls it reads.
3. Diff the two lists per tool.
4. Call every tool with only its declared-but-unread property set to an odd value and check the reply changed nothing.
**Payoff:** a list of promises the tools keep, initialled by the cook.
**Weirdness:** 1 🌀
**Strategies:** C31

## 2. The Seismograph Under the Wrong Badge
**The weird part:** every write is handed an id from the wrong drawer while a needle listens for the schema stamp.
**Steps:**
1. Collect one id each of a deck, note type, preset, note and card.
2. Give each id to every deck / note type / preset argument of the write tools (`cards_move`, `add_notes`, `set_deck_preset`, `change_note_type`, `update_note_type`, `rename_deck`).
3. After each call, read `select scm from col` and the list of decks, note types and presets.
4. Flag any call that moved `scm` without asking, or made an object named after the number.
**Payoff:** you learn which badges open which doors, and that none of them shook the building.
**Weirdness:** 2 🌀
**Strategies:** S26, C20

## 3. The Study Room as a Return Address
**The weird part:** a filtered deck is written on the envelope as the *sender* and the *recipient* of reads, not only writes.
**Steps:**
1. `filtered_deck` "Cram ✉" borrowing two Chem cards.
2. Ask `get_due_cards`, `study_stats` and `list_decks` about it by name, twin and id.
3. Try `create_deck` and `filtered_deck` with its exact name and its case twin.
4. Check every reply is about the filtered deck itself, or a plain refusal.
**Payoff:** you find out whether the study room can be addressed like a home.
**Weirdness:** 2 🌀
**Strategies:** S18

## 4. The Half-Emoji Badge Number
**The weird part:** ids are typed as text with half an emoji stuck to them, as a phone keyboard might.
**Steps:**
1. Take a real deck, note type, note and card id.
2. Send each as `"<id>\ud83d"` and `"\ud83d<id>"` to every id slot (note_ids, card_ids, deck, name, preset).
3. Push every reply through `server.handle` and encode it strictly.
4. Check each call got a plain refusal and nothing was created.
**Payoff:** a badge reader that never chokes on a broken emoji.
**Weirdness:** 3 🌀
**Strategies:** S36, C20

## 5. The Undo Ledger of the Deck Workshop
**The weird part:** every deck-shaping write is booked as its own line in the undo ledger, and every refusal is read aloud for its wording.
**Steps:**
1. Make a probe write.
2. Run `create_deck`, `rename_deck`, `set_deck_preset`, `update_deck_options`, `filtered_deck`, `filtered_deck_action`, `delete_decks`, each once valid and once refused.
3. After each, read `undo_status()` and undo once.
4. Grep every refusal for raw exception names and argument names it doesn't have.
**Payoff:** a ledger where each line is one stroke of the eraser.
**Weirdness:** 3 🌀
**Strategies:** S22, S27

## 6. The Lost-Property Office for Notes and Cards
**The weird part:** you ask for notes by card numbers and for cards by note numbers, as a forgetful clerk would.
**Steps:**
1. Make notes whose card ids differ from their note ids (bump `cards.id`).
2. Give note ids to `get_cards`, `cards_suspend`, `review_history`, `cards_flag`; give card ids to `get_notes`, `update_notes`, `delete_notes`, `change_note_type`.
3. Check each says "not found" and touches nothing.
**Payoff:** you never lose a card by handing over its note's ticket.
**Weirdness:** 3 🌀
**Strategies:** C20

## 7. The Timetable of the Borrowed Cards
**The weird part:** you read the timetable of cards that are on loan to a cram deck and compare it with Anki's own labels.
**Steps:**
1. Make review, day-learning, suspended and buried cards in "Chem", due in 5 days.
2. Borrow them with `filtered_deck` "Cram".
3. Call `get_cards` and `search_cards` and read `queue`, `type`, `due_in_days` and `due_date`.
4. Compare with Anki's queue/type enums and with the date Anki's Browser shows (the home due date).
**Payoff:** a cram timetable that still tells you when each card is really due at home.
**Weirdness:** 4 🌀
**Strategies:** S34, C2

## 8. The Empty Search Party With Receipts
**The weird part:** search parties sent after nobody still have to hand in exactly one receipt each.
**Steps:**
1. Make a probe write.
2. Call every query-taking write tool with a query that parses but matches nothing (`deck:nobody`).
3. Snapshot every note's fields and every card's queue/due/flag before and after.
4. Undo once after each and check the probe is what's left.
**Payoff:** nothing changed, and the ledger says so.
**Weirdness:** 4 🌀
**Strategies:** S37, S22

## 9. The Preset Name Choir
**The weird part:** the same preset name, sung in three spellings, is handed to every tool that takes a preset.
**Steps:**
1. `set_deck_preset` "Exam Ø" on deck Chem.
2. Pass "exam ø", " Exam Ø " and the NFD form to `get_deck_options`, `update_deck_options` and `set_deck_preset`.
3. Count the presets afterwards and check each tool either found "Exam Ø" or refused.
**Payoff:** one preset, three spellings, one answer.
**Weirdness:** 4 🌀
**Strategies:** S14

## 10. The Mirror Rename at the Cram Desk
**The weird part:** a filtered deck, a preset and a note type are each renamed to their own reflection in a different case.
**Steps:**
1. Make filtered deck "Cram", note type "Basic copy", field "Front", template "Card 1".
2. Rename them to "CRAM", "basic COPY", "front" and "card 1" with `rename_deck`, `update_note_type`, `note_type_fields`.
3. List each kind and count: no "+" copies, no second object.
4. Read the filtered deck back with `get_due_cards` and `filtered_deck_action` rebuild.
**Payoff:** you shout at your reflection and only one of you answers.
**Weirdness:** 5 🌀
**Strategies:** C19
