# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Typed Bowl of Tag Soup
**The weird part:** Every note spec is filled with values of the wrong shape (lists for fields, dicts for tags, numbers for CSS), as if pasted from a spreadsheet export.
**Steps:**
1. `update_notes` one good update plus one with `fields: ["Front", "x"]`, no `note_id`, `tags: {"a": 1}`, `add_tags: 5`.
2. `add_notes` with `deck: {"name": "Bio"}`, `tags: 7`, `Front: NaN`.
3. `cards_edit` with `flags: "2"`, `factor: None`, `ivl: 2.5`.
4. `update_note_type` / `create_note_type` with `css: 5`, then re-read the CSS.
**Payoff:** A map of which shapes are stored, refused, or quietly turned into something else.
**Weirdness:** 🌀
**Strategies:** S15

## 2. Zero-Day Boomerang
**The weird part:** You throw the same card at "today" and back to "new" twice in a row, with zero and negative rulers.
**Steps:**
1. `cards_set_due` "0" twice, comparing the card each time.
2. `cards_forget` twice.
3. `cards_reposition` start 0 step 0, then step -1.
4. `review_history` limit -1 and 1; `get_due_cards` limit 0; `search_cards` offset 10**12.
**Payoff:** Proof that doing it twice changes nothing more.
**Weirdness:** 🌀🌀
**Strategies:** S6, S5

## 3. Study Room Furniture Delivery
**The weird part:** You try to deliver decks into, onto and out of a filtered deck named `Cram "x"` as if it were a storage room.
**Steps:**
1. `filtered_deck` `Cram "x"` from Bio.
2. `rename_deck` Chem onto `Cram "x"`, the filtered deck onto "Bio", then onto its own case twin.
3. `create_deck` `CRAM "x"`; `cards_move` to it by string id; `get_due_cards` on it.
4. Check `undo_status` after each.
**Payoff:** Every delivery is either made, renamed honestly, or refused without losing undo.
**Weirdness:** 🌀🌀
**Strategies:** S18

## 4. Learning Cards on Parole
**The weird part:** Cards mid-learning, relearning and buried are treated as if they were fresh new cards.
**Steps:**
1. Answer cards into review, learning and relearning.
2. `cards_reposition` the review and learning cards; `cards_set_due` "3!" on a learning card.
3. `cards_forget` a relearning card; bury a learning card then `cards_suspend` false; `answer_card` the buried card.
**Payoff:** Each state change matches what Anki's own browser would do.
**Weirdness:** 🌀🌀
**Strategies:** C2

## 5. Refusal Ledger
**The weird part:** You collect "no"s from Anki like stamps, checking that each refusal leaves the undo ledger intact.
**Steps:**
1. `add_tags` a probe tag.
2. Ask for something Anki may refuse: `cards_edit` queue 99, `cards_flag` 99, `cards_set_due` "-5", `create_note_type` with twin fields or templates, `rename_deck` "".
3. Read `undo_status`: the probe must still be on top after every refusal.
**Payoff:** A ledger of refusals that cost nothing.
**Weirdness:** 🌀🌀🌀
**Strategies:** S16

## 6. Stringly Typed Pendulum
**The weird part:** Every number travels as text, swinging a deck name there and back by its id written with spaces.
**Steps:**
1. `cards_flag` "3" then "0" on a string card id.
2. `answer_card` rating "3" seconds "12"; then "3.0".
3. `rename_deck` by "<id>" to Bio2 and by " <id> " back to Bio.
4. `get_due_cards`, `study_stats`, `review_history`, `filtered_deck`, `sql_query`, `list_media` with string limits.
**Payoff:** The pendulum ends exactly where it started.
**Weirdness:** 🌀🌀🌀
**Strategies:** S4, S6

## 7. Same Card, Four Passports
**The weird part:** One card is named four times in one call: as a number, a string, a padded string and a float.
**Steps:**
1. Each card tool (`cards_set_due`, `cards_forget`, `cards_reposition`, `cards_flag`, `cards_suspend`, `cards_bury`, `cards_move`, `cards_edit`) with `[c, "c", " c ", c.0]`.
2. `change_note_type`, `delete_notes`, `delete_decks` with the same trick for notes and decks.
3. Check every count says 1.
**Payoff:** One traveller, one stamp.
**Weirdness:** 🌀🌀🌀
**Strategies:** S12

## 8. Blueprint With Twin Rooms
**The weird part:** You design a note type whose blueprint lists the same room twice under slightly different spellings.
**Steps:**
1. `create_note_type` with fields ["A", "a"], ["Größe", NFD "Größe"], ["A", " A "].
2. `create_note_type` with templates "C" and "C" / "c ".
3. `get_note_type` and look for "+" names.
**Payoff:** You find out whether the architect merges, refuses, or builds an "A+" annex.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S12

## 9. Options in Two Voices
**The weird part:** You tell the deck options the same thing twice, once properly and once in the wrong case.
**Steps:**
1. `set_deck_preset` ["Bio", "bio", "Chem"] to "P1".
2. `update_deck_options` {"new": {"perDay": 7}, "New": {"perDay": 9}}.
3. `update_deck_options` {"new": {"perday": 30}} and {"perDay": 30}.
4. Re-read the preset: which value is the real one, and what else was stored?
**Payoff:** The deck hears one voice only.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S12

## 10. The Card From the Year 300,000
**The weird part:** You send one card so far into the future that the calendar runs out, then try to read it.
**Steps:**
1. `cards_set_due` "100000000" on a review card (Anki accepts it).
2. `get_cards` and `search_cards` on its deck.
3. Push the other knobs too: `cards_edit` factor/ivl/due huge, `answer_card` seconds 0.4 and 3600.5, `study_stats` days 10**10, `cards_reposition` step 2**31.
**Payoff:** A card you can still look at, even if no calendar can name its day.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S19
