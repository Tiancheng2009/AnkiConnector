# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Tag Weather Report
**The weird part:** Your collection's tags are treated as a weather forecast for your mood.
**Steps:**
1. `list_tags` to get every tag.
2. `count` with `tag:<name>` for each tag to measure its "pressure".
3. `rename_tag` the biggest tag to `weather::stormy` and the smallest to `weather::calm`.
4. `study_stats` with `query: "tag:weather::stormy"` to see whether stormy cards really cost more time.
**Payoff:** A silly, readable map of where your effort goes.
**Weirdness:** 🌀

## 2. Deck Séance
**The weird part:** You summon a dead deck by its review history ghost.
**Steps:**
1. `list_decks` and pick a deck you abandoned.
2. `search_cards` with `deck:<name> rated:365:1` for cards you last failed.
3. `review_history` on those cards to read their last words.
4. `filtered_deck` named `Séance` pulling those cards back, then `filtered_deck_action` with `rebuild`.
**Payoff:** A small resurrection deck of the cards you once struggled with.
**Weirdness:** 🌀🌀

## 3. Reverse Procrastination Scheduler
**The weird part:** Reschedule your easiest cards far away to make hard ones feel urgent.
**Steps:**
1. `search_cards` with `prop:ease>2.8 is:review`.
2. `cards_set_due` with `days: "30-60!"` on them.
3. `cards_reposition` with `randomize: true` on new cards.
4. `get_due_cards` to see the shrunken queue.
**Payoff:** A queue that only contains the hard stuff.
**Weirdness:** 🌀🌀

## 4. Rainbow Flag Triage
**The weird part:** Flags are used as a rainbow progress bar over a week.
**Steps:**
1. `search_cards` with `is:due`.
2. `cards_flag` red for the oldest third, orange, then green for the newest.
3. `count` with `flag:1`, `flag:2`, `flag:3` each day.
4. `cards_flag` with `flag: 0` on a query to clear the rainbow on Sunday.
**Payoff:** A colourful visible backlog gauge.
**Weirdness:** 🌀🌀

## 5. Typo Archaeology
**The weird part:** Hunt your own typos and fix them in bulk by regex.
**Steps:**
1. `find_duplicates` on the `Front` field to spot near-identical notes.
2. `find_replace` with `regex: true` such as `\bteh\b` to `the`.
3. `get_notes` on a few to confirm.
4. `undo` once to prove the whole batch is reversible.
**Payoff:** A cleaner collection, and a verified undo.
**Weirdness:** 🌀🌀🌀

## 6. The Self-Writing Diary Deck
**The weird part:** Each night the MCP writes a flashcard about how the day's reviews went.
**Steps:**
1. `study_stats` with `days: 1`.
2. `add_notes` into deck `Diary` with the stats as the back and the date as the front.
3. `add_tags` with `diary`.
4. `search_notes` with `deck:Diary` a week later and quiz yourself.
**Payoff:** Spaced repetition of your own study habits.
**Weirdness:** 🌀🌀🌀

## 7. Note-Type Costume Party
**The weird part:** Dress notes in a different note type just to see what survives.
**Steps:**
1. `create_note_type` named `Costume` with fields `Front`, `Back`.
2. `change_note_type` on a few Basic notes to `Costume`.
3. `get_note_type` to inspect templates.
4. `change_note_type` back and `delete_note_type` the costume.
**Payoff:** A safe rehearsal of a schema change before doing it for real.
**Weirdness:** 🌀🌀🌀🌀

## 8. Media Message in a Bottle
**The weird part:** Hide a secret sound/image inside a card, then recover it from the media folder.
**Steps:**
1. `store_media` with `data_base64` for a tiny PNG.
2. `add_notes` with `<img src="name">` in the back.
3. `check_media` to see it counted as used.
4. `get_media` to read it back, then `delete_media`.
**Payoff:** Proof that media round-trips without loss.
**Weirdness:** 🌀🌀🌀🌀

## 9. Forget-Me-Not Fire Drill
**The weird part:** You deliberately forget a card, then relearn it to measure how fast it returns.
**Steps:**
1. `cards_forget` on a single card.
2. `answer_card` Good a few times via `get_due_cards`.
3. `review_history` for the card.
4. `cards_set_due` with `days: "0"` and compare.
**Payoff:** A personal relearning-speed number.
**Weirdness:** 🌀🌀🌀🌀

## 10. SQL Oracle With Training Wheels
**The weird part:** Ask the database questions in SQL, then answer them with the safe tools.
**Steps:**
1. `sql_query` for `select ivl, count() from cards group by ivl`.
2. `create_backup` before anything.
3. `get_deck_options` and `update_deck_options` to nudge a preset based on the answer.
4. `undo` to restore the options.
**Payoff:** A data-driven tweak with a safety net.
**Weirdness:** 🌀🌀🌀🌀🌀
