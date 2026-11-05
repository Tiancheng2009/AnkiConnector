# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Twin Reunion Day
**The weird part:** You throw a family reunion for your accidental duplicate notes instead of quietly deleting them.
**Steps:**
1. Call `find_duplicates` with `field: "Front"` to find every set of identical twins.
2. For each group, call `add_tags` with a tag like `twins::<n>` on all its note ids.
3. Call `cards_flag` with `query: "tag:twins::*"` and `flag: 7` (purple, the reunion colour).
4. Call `gui_browse` with `query: "tag:twins::*"` and pick which twin keeps the family name.
**Payoff:** A clean collection, plus the oddly touching sight of every pair side by side.
**Weirdness:** 🌀

## 2. The New-Card Lottery
**The weird part:** Tonight's new cards are chosen by a lottery draw, not by the order you added them.
**Steps:**
1. Call `search_cards` with `query: "is:new deck:<deck>"` and `limit: 0` to list the tickets.
2. Call `cards_reposition` on those ids with `randomize: true` and `shift_existing: true`.
3. Call `get_due_cards` for the deck: the first three new cards are tonight's winners.
4. Call `cards_flag` with `flag: 3` (green) on the winners so you can find them in the reviewer.
**Payoff:** Study order with a little suspense, and old forgotten new cards finally get a turn.
**Weirdness:** 🌀🌀

## 3. Time-Capsule Card
**The weird part:** You use the scheduler as a postal service to send a letter to yourself a year from now.
**Steps:**
1. Call `add_notes` with one Basic note in deck `Time Capsule`: front "Open me", back a letter to future you.
2. Call `cards_set_due` on its card with `days: "365!"` so it's due in a year with a 365-day interval.
3. Call `get_cards` to confirm `due_in_days` is 365 and note the `due_date`.
4. Call `add_tags` with `capsule::sealed`; when it comes up next year, swap it for `capsule::opened`.
**Payoff:** One very surprising review on a random-feeling day next November.
**Weirdness:** 🌀🌀

## 4. Deck Thermostat
**The weird part:** Today's outdoor temperature sets how many new cards you learn.
**Steps:**
1. Look up today's temperature in °C (a window, a phone, a neighbour).
2. Call `get_deck_options` for your deck and write down `new.perDay`.
3. Call `update_deck_options` with `changes: {"new": {"perDay": <temperature, at least 0>}}`.
4. Call `list_decks` with `include_stats: true` to see the new count, study, then put the old value back.
**Payoff:** Light study on freezing days, big ambitious days in summer, and a reason to look outside.
**Weirdness:** 🌀🌀

## 5. The Golden Hour Census
**The weird part:** You ask the database, not your gut, what time of day your memory works best.
**Steps:**
1. Call `sql_query` with `select strftime('%H', id/1000, 'unixepoch', 'localtime') h, count(), avg(ease > 1) from revlog where type < 4 group by h`.
2. Pick the hour with the highest pass rate and at least 20 reviews.
3. Call `filtered_deck` named `Golden Hour` with `search: "is:due"`, `order: 4` (most lapses) and `limit: 30`.
4. Do that deck only at your golden hour for a week, then compare with `study_stats` (`days: 7`).
**Payoff:** Your hardest cards meet you at your sharpest hour.
**Weirdness:** 🌀🌀🌀

## 6. Leech Obituary Column
**The weird part:** Instead of suspending leeches in silence, you write each one a short obituary.
**Steps:**
1. Call `search_cards` with `query: "tag:leech"` (or `prop:lapses>=8`) and `order: "c.lapses desc"`.
2. Call `review_history` on the top five to read their last days: how often, how badly, how long.
3. Call `add_notes` into deck `Obituaries`, one note per leech: "Here lies <front>, lapsed <n> times".
4. Call `cards_suspend` on the leeches and `add_tags` with `rip` on their notes.
**Payoff:** A morbidly funny record of what defeated you, and a cleaner review queue.
**Weirdness:** 🌀🌀🌀

## 7. Stats Haiku
**The weird part:** A week of review numbers turns into the syllable counts of a poem.
**Steps:**
1. Call `study_stats` with `days: 7`.
2. Take `ratings.again`, `ratings.good` and `ratings.easy`, and squash each into 1–9 (mod 9, 0 → 9).
3. Write three lines with those syllable counts about what you studied.
4. Call `add_notes` into deck `Haiku`, front the poem, back the raw stats, tags `haiku` and the week number.
**Payoff:** A weekly poetry journal that is secretly a progress log.
**Weirdness:** 🌀🌀🌀🌀

## 8. Media Collage Note Type
**The weird part:** You build a note type whose only job is to show every image in your collection as a mood board.
**Steps:**
1. Call `list_media` with `pattern: "*.png"` (and `*.jpg`) to see what images you have.
2. Call `create_note_type` named `Collage` with one field `Images` and CSS `display: grid` for a tiled layout.
3. Call `add_notes` with one `Collage` note whose `Images` field holds an `<img src="...">` for each file.
4. Call `get_cards` with `render: true` to check the board, then `gui_edit_note` to admire it.
**Payoff:** A card that is a picture of everything you have ever learned with images.
**Weirdness:** 🌀🌀🌀🌀

## 9. Vowel Fast
**The weird part:** For one day a copy of your deck gives up the letter "e", and you must still recall every card.
**Steps:**
1. Call `search_notes` for a small deck and `add_notes` copies into deck `Vowel Fast` with tag `fast` (`allow_duplicates: true`).
2. Call `find_replace` with `query: "tag:fast"`, `search: "e"`, `replacement: "·"`, `match_case: false`.
3. Call `filtered_deck` named `Fasting` with `search: "tag:fast"` and study it.
4. Call `delete_notes` with `query: "tag:fast"` at midnight to break the fast.
**Payoff:** You find out which cards you know by shape and which you only know by reading.
**Weirdness:** 🌀🌀🌀🌀🌀

## 10. Undo Tightrope
**The weird part:** You make a chain of edits on purpose just to walk them back one step at a time, and check nothing slipped.
**Steps:**
1. Call `get_cards` on three cards and save the result as the "before" photo.
2. Call `add_tags`, then `cards_flag` (flag 5), then `cards_move` to a deck named `Tightrope`.
3. Call `undo` three times, reading each `undone` name to see the steps come off in reverse order.
4. Call `get_cards` again and compare with the before photo: flags, deck and tags must match exactly.
**Payoff:** Proof that every tool call really is one undo step, and the calm of knowing you can walk back.
**Weirdness:** 🌀🌀🌀🌀🌀
