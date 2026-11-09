# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Traffic-Light Flags
**The weird part:** Every card wears the colour of the last answer you gave it, like a traffic light.
**Steps:**
1. Call `search_cards` with `query: "rated:7"` and `limit: 0` for the cards you answered this week.
2. Call `review_history` on them and keep each card's most recent `rating`.
3. Call `cards_flag` with `flag: 1` (red) on the Again cards, `2` (orange) on Hard, and `3` (green) on Good/Easy.
4. Call `gui_browse` with `query: "flag:1"` to stop at the red lights first.
**Payoff:** A colour map of your week that shows where to slow down.
**Weirdness:** 🌀

## 2. Card Speed Dating
**The weird part:** Each card gets exactly ten seconds to make an impression, timed by the review log.
**Steps:**
1. Call `get_due_cards` with `limit: 5` and `render: true` for five dates.
2. For each card, look at the question for ten seconds, then call `answer_card` with your `rating` and `seconds: 10`.
3. Call `review_history` on the five cards to check each date is logged as 10 seconds.
4. Call `study_stats` to see the total time spent, about 50 seconds.
**Payoff:** A fast, honest round of reviews with the time recorded exactly.
**Weirdness:** 🌀🌀

## 3. Deck Matryoshka
**The weird part:** You hide one card inside six nested decks, like Russian dolls.
**Steps:**
1. Call `create_deck` with `name: "Doll::Doll::Doll::Doll::Doll::Doll"`.
2. Call `cards_move` to move one card into the innermost doll.
3. Call `list_decks` with `include_stats: true` and check every outer doll counts the one card in its `total_cards`.
4. Call `rename_deck` on the outermost doll to `Opened` and watch all six move together.
**Payoff:** A feel for how Anki deck trees roll up counts.
**Weirdness:** 🌀🌀

## 4. Tag-Deck Mirror
**The weird part:** Your tags become a mirror image of your deck tree, so a note remembers where it lived.
**Steps:**
1. Call `list_decks` to get every deck name.
2. For each deck, call `add_tags` with `query: "deck:\"<name>\" -deck:\"<name>::*\""` and tag `home::<name>` (with `::` kept).
3. Call `list_tags` with `filter: "home::*"` to see the mirrored tree.
4. Call `rename_tag` on a parent (`home::Old`) to `home::New` and check the children follow.
**Payoff:** You can reorganise decks freely and still find each note's original home.
**Weirdness:** 🌀🌀🌀

## 5. Reverse Chronology Day
**The weird part:** For one day your newest cards go first, as if time ran backwards.
**Steps:**
1. Call `search_cards` with `query: "is:new deck:<deck>"`, `order: "c.id desc"` and `limit: 0`.
2. Call `cards_reposition` with those card ids in that order, `start: 0`, `step: 1`.
3. Call `get_due_cards` and check that the most recently added card comes first.
4. Tomorrow, call `cards_reposition` again with `order: "c.id"` to turn time the right way round.
**Payoff:** You learn this week's material while it is still fresh.
**Weirdness:** 🌀🌀🌀

## 6. Emoji Ease Thermometer
**The weird part:** Each deck's name gets a temperature emoji based on how hard its cards are.
**Steps:**
1. Call `sql_query` with `select did, avg(factor) from cards where type = 2 group by did`.
2. For each deck, choose 🔥 (avg ease under 2.0), 🌤️ (2.0–2.5) or ❄️ (over 2.5).
3. Call `rename_deck` to add the emoji before the name, e.g. `🔥 Anatomy`.
4. Call `list_decks` and enjoy the weather map, then rename back when the season changes.
**Payoff:** The deck list itself tells you where the struggle is.
**Weirdness:** 🌀🌀🌀

## 7. Cloze Confetti
**The weird part:** One sentence explodes into many cards, one for each word you hide.
**Steps:**
1. Call `create_note_type` named `Confetti` with `cloze: true`, a field `Text` and one template using `{{cloze:Text}}`.
2. Call `add_notes` with a sentence where every key word is its own cloze: `{{c1::Mitochondria}} make {{c2::ATP}} by {{c3::respiration}}`.
3. Call `search_cards` with `query: "note:Confetti"` to count the confetti (one card per cloze number).
4. Call `get_cards` with `render: true` to see each card hide a different word.
**Payoff:** Full coverage of a sentence without typing it three times.
**Weirdness:** 🌀🌀🌀🌀

## 8. Ghost Reviews
**The weird part:** You review cards as a ghost, leaving no footprints on their schedule.
**Steps:**
1. Call `filtered_deck` named `Ghost` with `search: "deck:<deck>"` and `reschedule: false`.
2. Answer a few of its cards with `answer_card`.
3. Call `filtered_deck_action` with `action: "empty"` to send them home.
4. Call `get_cards` and check their due dates and intervals are exactly as before.
**Payoff:** Practice before an exam without changing your long-term schedule.
**Weirdness:** 🌀🌀🌀🌀

## 9. Cemetery Tour
**The weird part:** You delete a note on purpose, visit its gravestone in the database, then bring it back to life.
**Steps:**
1. Call `add_notes` with a note "Lazarus" and remember its id.
2. Call `delete_notes` on it.
3. Call `sql_query` with `select oid, type from graves` to see its gravestone.
4. Call `undo` and `get_notes` on the id: Lazarus lives again.
**Payoff:** You understand how deletion, sync tombstones and undo fit together.
**Weirdness:** 🌀🌀🌀🌀🌀

## 10. Answer-First Browser
**The weird part:** You make the browser sort by answers instead of questions, so you see your deck back to front.
**Steps:**
1. Call `get_note_type` on `Basic` and note its `sort_field`.
2. Call `update_note_type` with `sort_field: "Back"`.
3. Call `search_cards` with `order: "n.sfld"` to list cards alphabetically by their answers.
4. Call `update_note_type` with `sort_field: "Front"` to put things back.
**Payoff:** Duplicate answers and odd answer patterns jump out at you.
**Weirdness:** 🌀🌀🌀🌀🌀
