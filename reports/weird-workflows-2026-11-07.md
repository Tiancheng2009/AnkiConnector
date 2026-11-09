# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Regex Name Swap
**The weird part:** You use a regex to turn every "Lastname, Firstname" around, as if your deck switched to an informal first-name basis.
**Steps:**
1. Call `search_notes` with `query: "deck:People"` and `fields: ["Front"]` to see how names are written.
2. Call `find_replace` with `query: "deck:People"`, `field: "Front"`, `regex: true`, `search: "^(\\w+), (\\w+)$"` and `replacement: "${2} ${1}"`.
3. Call `search_notes` again to check that "Curie, Marie" became "Marie Curie".
4. Call `undo` if the deck should go back to its formal manners.
**Payoff:** A deck that reads the way you actually say names out loud.
**Weirdness:** 🌀

## 2. Front-Only Quiz Sheet
**The weird part:** You turn your digital deck back into a paper worksheet, the old-fashioned way.
**Steps:**
1. Call `search_notes` with `query: "deck:<deck> is:due"`, `fields: ["Front"]` and `limit: 20`.
2. Call `get_cards` with `render: true` on their card ids to get the question HTML exactly as Anki shows it.
3. Paste the questions into a document, number them 1–20, and print it.
4. Answer on paper with a pen, then call `get_cards` again (or open the backs) to mark yourself.
**Payoff:** Screen-free study, and the satisfying feel of a red pen.
**Weirdness:** 🌀🌀

## 3. Scatter the Seeds
**The weird part:** You scatter a huge backlog into the future like seeds, instead of facing it all today.
**Steps:**
1. Call `count` with `query: "is:due prop:due<-7"` to see how overgrown the backlog is.
2. Call `cards_set_due` with that query and `days: "1-30"`, so each card lands on a random day in the next month.
3. Call `search_cards` with `order: "c.due"` and `limit: 0` to look at the scattered due dates.
4. Call `study_stats` each Sunday to watch the backlog sprout and shrink.
**Payoff:** A manageable daily load instead of a wall of overdue cards.
**Weirdness:** 🌀🌀

## 4. Backup Before Bravery
**The weird part:** You treat a backup as a parachute and then jump off a small cliff on purpose.
**Steps:**
1. Call `create_backup` and note the `backup_folder`.
2. Do something bold: `rename_deck` your biggest deck to `Brave::<name>` and `cards_move` a whole tag into it.
3. Call `collection_info` and `list_decks` to admire the new landscape.
4. Call `undo` twice to land safely, or keep the changes if you like the view.
**Payoff:** You learn how far you can push your collection without fear.
**Weirdness:** 🌀🌀

## 5. New-Card Parade Lineup
**The weird part:** You organise your new cards like a parade, with numbered positions and gaps between groups.
**Steps:**
1. Call `search_cards` with `query: "is:new tag:band"` and `order: "n.sfld"` for the marching band.
2. Call `cards_reposition` with `start: 1000` and `step: 10` so they march in alphabetical order with gaps.
3. Call `cards_reposition` on `tag:floats` with `start: 1005` and `step: 10` to slot the floats into the gaps.
4. Call `get_due_cards` to watch band and floats alternate.
**Payoff:** Interleaved new cards from two topics, for better learning.
**Weirdness:** 🌀🌀🌀

## 6. Leech Lifeguard
**The weird part:** You hire a lifeguard who blows the whistle on struggling cards early, but never takes them out of the water.
**Steps:**
1. Call `get_deck_options` and read `lapse.leechFails` and `lapse.leechAction`.
2. Call `update_deck_options` with `changes: {"lapse": {"leechFails": 4, "leechAction": 1}}` (1 = tag only, don't suspend).
3. After a week, call `search_cards` with `query: "tag:leech"` to see who needed rescuing.
4. Rewrite those cards with `update_notes`, then `remove_tags` with `leech` once they swim again.
**Payoff:** Problem cards get noticed early and fixed, not hidden.
**Weirdness:** 🌀🌀🌀

## 7. Two-Lane Filtered Deck
**The weird part:** One filtered deck holds two lanes of traffic: your worst cards and a random sample of everything else.
**Steps:**
1. Call `filtered_deck` named `Two Lanes` with `search: "prop:lapses>=3"`, `limit: 20`, `order: 4` (most lapses).
2. In the same call, add `search2: "is:review"`, `limit2: 20` and `order2: 1` (random).
3. Call `search_cards` with `query: "deck:\"Two Lanes\""` to see both lanes.
4. Study it, then call `filtered_deck_action` with `action: "empty"` to send every card home.
**Payoff:** Hard cards mixed with easy ones, so a tough session never feels hopeless.
**Weirdness:** 🌀🌀🌀🌀

## 8. Card Costume Change
**The weird part:** For a holiday, your note type changes into a costume, and changes back the day after.
**Steps:**
1. Call `get_note_type` on `Basic` and save its `css` and templates.
2. Call `update_note_type` with a festive `css` (orange background, a 🎃 before the question) and rename the template to `Costume`.
3. Call `get_cards` with `render: true` to see the costume, and study in it all day.
4. Call `update_note_type` again with the saved `css` and the old template name.
**Payoff:** A small seasonal surprise in your reviews, and an easy way back.
**Weirdness:** 🌀🌀🌀🌀

## 9. SVG Doodle Cards
**The weird part:** You draw the answer as a hand-written SVG doodle instead of typing it.
**Steps:**
1. Write a tiny SVG by hand (a circle for "sun", a few lines for "rain").
2. Call `store_media` with `filename: "doodle-sun.svg"` and the SVG as `data_base64`.
3. Call `add_notes` with Back `<img src="doodle-sun.svg">` and Front "What's the weather?".
4. Call `get_media` on the file to check it was stored, and `get_cards` with `render: true` to see it on the card.
**Payoff:** Visual cards made only from text, no drawing app needed.
**Weirdness:** 🌀🌀🌀🌀🌀

## 10. Typo Hunt Night
**The weird part:** The night before reviews, an assistant proof-reads tomorrow's cards like a newspaper editor.
**Steps:**
1. Turn on `grammar_check` in the add-on config (it is off by default).
2. Call `grammar_check_cards` to get the text of every note with a card due tomorrow.
3. Call `grammar_fix_words` with single-word fixes (e.g. `teh` → `the`), marking any medical term `medical: true`.
4. Read the `applied` and `refused` lists, and confirm any refused medical fix yourself if you agree.
**Payoff:** Tomorrow's cards are typo-free before you see them.
**Weirdness:** 🌀🌀🌀🌀🌀
