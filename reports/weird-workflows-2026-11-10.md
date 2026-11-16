# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Tag Emoji Quarantine
**The weird part:** Tags are named with emoji and `::` so a quarantine ward is a tag tree.
**Steps:**
1. Tag a few notes `🧪::ward_1*` and `🧪::ward 2`
2. add_tags by query on a ward tag
3. rename_tag the ward with its children
4. check no other card/note changed
**Payoff:** A readable tag-based triage ward
**Weirdness:** 🌀🌀🌀
**Strategies:** S2, C5

## 2. Deck Name Postcards
**The weird part:** Every deck is named like a postal address with spaces, `*`, `_` and leading blanks.
**Steps:**
1. create_deck `  Dear_Sir*  ` and `Mail::Re: you`
2. cards_move cards into each
3. list_decks with filter and stats
4. get_due_cards limit 0 and -1, list_media limit 0
**Payoff:** A deck list that reads like a mail route
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S2, S5

## 3. Stringly Typed Telegram
**The weird part:** Every id and number is sent as a telegram-style string.
**Steps:**
1. get_notes with string ids
2. update_notes with string note_id
3. cards_flag with string card ids and flag
4. answer_card with string card_id and rating
**Payoff:** One telegram dispatches a whole study session
**Weirdness:** 🌀🌀
**Strategies:** S4

## 4. Filtered Deck Sleepover
**The weird part:** Cards spend the night in a filtered deck while you edit them.
**Steps:**
1. Build a filtered deck from a tag
2. suspend, flag and set_due the guests
3. change_note_type and forget them
4. delete the host deck, see where cards return
**Payoff:** Edits made while cards are away still land correctly
**Weirdness:** 🌀🌀🌀
**Strategies:** C2

## 5. Boundary Bakery
**The weird part:** Bake with absurd quantities: 0, -1 and a trillion of everything.
**Steps:**
1. cards_reposition start 0, -1, huge, step 0 on suspended cards
2. study_stats days 0 and -1
3. review_history limit 0
4. search_cards offset past the end
**Payoff:** A day of recipes that never overflow
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S5, C2

## 6. Learning Limbo
**The weird part:** Park cards in learning and relearning and poke them with every scheduling tool.
**Steps:**
1. cards_edit a card into queue 1
2. answer_card it
3. cards_set_due and cards_forget it
4. bury it and set_due
**Payoff:** Cards that are never quite new nor review stay coherent
**Weirdness:** 🌀🌀
**Strategies:** C2

## 7. Promise Audit
**The weird part:** Treat each tool description as a contract and audit it line by line.
**Steps:**
1. add_notes into a missing deck
2. delete_decks with subdecks
3. create_deck on an existing deck
4. rename_tag children, update_notes tags replace
**Payoff:** A signed audit of what the tools promise
**Weirdness:** 🌀🌀🌀
**Strategies:** C4

## 8. Rename Boomerang Mk II
**The weird part:** Do each write twice and then undo it by its opposite.
**Steps:**
1. find_replace twice
2. cards_flag twice
3. filtered_deck_action rebuild, empty, rebuild
4. rename_deck there and back, reposition and back
**Payoff:** Everything ends where it began
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S6, C4

## 9. Snapshot Detective
**The weird part:** Snapshot every card before and after each write to catch side effects.
**Steps:**
1. Snapshot get_cards
2. cards_flag, set_due, reposition, find_replace, add_tags one by one
3. diff all untouched cards
4. diff untouched attributes of touched cards
**Payoff:** A ledger of tools' unintended side effects
**Weirdness:** 🌀🌀
**Strategies:** C5, S6

## 10. Field-Name Poetry Slam
**The weird part:** Fields are named like verses, with spaces and punctuation, then renamed mid-poem.
**Steps:**
1. create_note_type with awkward field names
2. note_type_fields rename, update_note_type templates
3. find_replace and find_duplicates by that field
4. verify each tool's promise on the renamed field
**Payoff:** A note type whose fields read as a poem
**Weirdness:** 🌀🌀🌀
**Strategies:** C4, S2

