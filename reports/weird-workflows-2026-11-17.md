# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Stringly Typed Study Stats
**The weird part:** A client that writes every number as text asks for stats and review history.
**Steps:**
1. `add_notes` one Basic note, `answer_card` it with rating "3".
2. `study_stats` with days "7".
3. `review_history` with card_ids as strings and limit "5".
4. Compare each result with the same call made with real numbers.
**Payoff:** A dashboard that survives a sloppy client.
**Weirdness:** 1 🌀
**Strategies:** S4

## 2. Filtered Deck Detour Roulette
**The weird part:** Every scheduling tool is aimed at cards that are away on a detour in a filtered deck or sitting in learning.
**Steps:**
1. Make review cards, then `filtered_deck` "Detour" pulling them in; put one card in learning with `answer_card` "1".
2. `cards_set_due`, `cards_forget`, `cards_reposition` and `cards_move` on cards in the detour.
3. `change_note_type` for a note whose card is in the detour.
4. `get_cards` each time: odid, queue and due must make sense.
**Payoff:** Cards that come home from every detour.
**Weirdness:** 2 🌀
**Strategies:** C2

## 3. One Card, Three Spellings, Plus the Fine Print
**The weird part:** One card id is typed as a number, a string and with spaces, in tools whose descriptions give examples.
**Steps:**
1. `cards_flag` card_ids [id, "id", " id"] with flag 3; read the card.
2. `cards_set_due` with the same triple and the example value from its description.
3. `search_cards` with each `order` example from the description.
4. Compare counts and results with one clean call.
**Payoff:** A tool that counts a card once however it is typed.
**Weirdness:** 3 🌀
**Strategies:** S12, S3

## 4. Blank Name Séance
**The weird part:** Every tool that takes a name is given "", " " and a ghost emoji.
**Steps:**
1. `create_deck`, `create_note_type`, `rename_tag`, `add_tags`, `store_media` with "" and " ".
2. Repeat with "👻 " and "a  b".
3. Re-list decks, note types, tags and media.
**Payoff:** A list of names that refuse clearly or are reported truthfully.
**Weirdness:** 3 🌀
**Strategies:** C11, S2

## 5. Deck Name Sibling Rivalry
**The weird part:** One deck, called by the wrong case in every tool that takes a deck.
**Steps:**
1. `create_deck` "Rivalry::Kid".
2. Call `add_notes`, `cards_move`, `get_due_cards`, `filtered_deck`, `rename_deck`, `delete_decks` with "rivalry::kid".
3. List decks: each tool must have found the same deck or refused.
**Payoff:** Consistent deck lookups.
**Weirdness:** 3 🌀
**Strategies:** S14

## 6. Do It Twice Housekeeping
**The weird part:** Housekeeping tools are run twice in a row and then reversed.
**Steps:**
1. `clear_unused_tags` twice; `create_backup` twice.
2. `filtered_deck_action` rebuild twice, empty twice.
3. `delete_note_type` of an unused type twice; `rename_deck` to the same name.
4. Compare the second results and the collection.
**Payoff:** Idempotent chores.
**Weirdness:** 4 🌀
**Strategies:** S6

## 7. Media With Punctuation
**The weird part:** Pictures named like sentences: spaces, `%`, `#`, `&`, emoji.
**Steps:**
1. `store_media` "a b#c%d&e 🙂.png".
2. `add_notes` with `<img src=...>` to it, `check_media`.
3. `list_media` with glob, `get_media`, `delete_media`.
**Payoff:** An odd file name that still works end to end.
**Weirdness:** 4 🌀
**Strategies:** S2

## 8. Cloze Telegram in Numbers
**The weird part:** A cloze note is added by a client that sends numbers where it should send text.
**Steps:**
1. `add_notes` with note_type "Cloze", fields {"Text": 12345, "Back Extra": 1.5}, deck as a number, tags a string.
2. `update_notes` with the note id as a string and a field set to a number.
3. `cards_edit` with string values.
**Payoff:** Number-shaped fields stored as text.
**Weirdness:** 5 🌀
**Strategies:** S4

## 9. The Honest Receipt Printer
**The weird part:** Every count on a receipt is checked against the shelf.
**Steps:**
1. `clear_unused_tags`, `rename_tag`, `find_replace`, `cards_forget`, `check_media` each on partly matching targets.
2. Compare each count to a fresh `sql_query`.
**Payoff:** Totals you can trust.
**Weirdness:** 5 🌀
**Strategies:** S8

## 10. Bystander Boundary Walk
**The weird part:** Scheduling edits at zero, minus and huge, watching the bystanders.
**Steps:**
1. Snapshot `get_cards` for 6 cards.
2. `cards_set_due` days "0", "-1", "99999"; `cards_reposition` start 0, step 0; `get_due_cards` limit 0 / offset huge.
3. Diff all attributes of all cards.
**Payoff:** Edits that touch only what they say.
**Weirdness:** 5 🌀
**Strategies:** C5, S5
