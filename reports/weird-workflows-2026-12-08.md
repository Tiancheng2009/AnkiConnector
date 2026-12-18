# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Field Desk's Rotten Apple Relay
**The weird part:** A relay race of field edits where the last runner doesn't exist, and every other desk is asked about the same lower-case field name.
**Steps:**
1. `note_type_fields` on Basic with `add: ["Extra"]`, `rename: {"front": "Question"}`, `remove: ["Nope"]` in one call.
2. Repeat with the bad item moved to `rename` and `reposition`, and with twins `["Extra", "extra "]`.
3. Give "front"/"back" to `find_replace`, `find_duplicates`, `search_notes` fields and `update_note_type` sort_field.
4. Re-read the note type from a fresh cache and check `undo` still points at the probe write.
**Payoff:** A map of which desks accept "front" and which say "No field named front", and proof nothing was half-done.
**Weirdness:** 🌀
**Strategies:** S10, S14

## 2. Blank Tickets at the Undo Counter
**The weird part:** You hand every name-taking write a blank or single-space ticket and then press Edit > Undo once per ticket.
**Steps:**
1. `add_tags` a probe tag (the step undo should come back to).
2. Call `update_note_type` new_name " ", `filtered_deck` name "", `set_deck_preset` "", `create_note_type` " ", `cards_move`/`add_notes` deck " ", `store_media` " ", `delete_media` [" "].
3. After each, read `undo_status().undo`, `undo` once, and check the probe is next again.
**Payoff:** Every blank ticket costs exactly one undo, never two and never the whole history.
**Weirdness:** 🌀🌀
**Strategies:** S17, S22

## 3. The Kelvin Sign Census
**The weird part:** You name decks and tags with the Kelvin sign (K, U+212A), the Ångström sign and the "ﬁ" ligature, then ask every tool for them by the plain letters.
**Steps:**
1. `add_notes` into decks "Kelvin", "Ångström", "ﬁsh" with tags "Kelvin", "ﬁsh".
2. Ask `list_decks` filter, `get_due_cards`, `get_deck_options`, `create_deck`, `count` and `list_tags` for "Kelvin" (with U+212A), "fish", "FISH".
3. `remove_tags`, `rename_tag`, `rename_deck`, `delete_decks` and `set_deck_preset` with the Kelvin-sign spellings.
4. Compare each verdict with `col.decks.id_for_name`.
**Payoff:** A physics-themed deck list that answers to both spellings exactly where Anki does.
**Weirdness:** 🌀🌀
**Strategies:** S9

## 4. Rename to a One-Letter Twin
**The weird part:** Decks, tags and presets are renamed to their own one-letter lower-case twins, to a sibling's twin, and to names 5000 letters long.
**Steps:**
1. `rename_deck` "B" -> "b", then "b" -> "c " (twin of sibling "C"), "C" -> "C::", a 200-letter deck -> 201 and 5000 letters.
2. `rename_tag` "T" -> "t", then "t" -> "u" while another note has "U".
3. `update_deck_options` name "P" -> "p" -> "default"; `filtered_deck` "Cram" then "CRAM".
**Payoff:** A shelf where every label is one letter, and no "+" copy you didn't ask for.
**Weirdness:** 🌀🌀
**Strategies:** S21, S5

## 5. Fractional Clock Hands
**The weird part:** Every time and size knob gets a half: 2.5 seconds, 1.5 days, start 1.5 step 0.5, limit 2.5.
**Steps:**
1. `answer_card` with seconds 2.5, 0.4, 3600.5 and rating 2.5.
2. `study_stats` days 1.5, 0.5, -0.5; `cards_reposition` start 1.5 step 0.4; `cards_set_due` "1.5".
3. `filtered_deck` limit 2.5 / 0.5 / order 1.5 with search "" and "deck:Default".
4. `review_history`, `get_due_cards`, `search_cards`, `list_media`, `sql_query` limits of 1.5.
**Payoff:** A clock face where every half hour is either honoured, rounded plainly or refused.
**Weirdness:** 🌀🌀🌀
**Strategies:** S19

## 6. Empty Envelopes to the Last Desks
**The weird part:** You post empty envelopes (`[]`, `{}`, `{"new": {}}`) to the desks that never got one, and weigh each note afterwards.
**Steps:**
1. Zero the notes', note types' and presets' mod/usn so any rewrite shows.
2. Send `grammar_fix_words` [], `create_note_type` fields [], `update_note_type` templates [], `note_type_fields` with every list empty, `remove_tags` tags [], `update_notes` fields {}, `update_deck_options` {"new": {}}, `filtered_deck` search2 "".
3. Compare mod/usn and the schema stamp before and after each, and the undo top.
**Payoff:** You learn which desks shrug at an empty envelope and which re-stamp every note so it syncs.
**Weirdness:** 🌀🌀🌀
**Strategies:** S24

## 7. Truthy Handshake in the Gap
**The weird part:** An MCP client that speaks in booleans: request id `true`, arguments `true`, params `true`, method `true`.
**Steps:**
1. Send `server.handle` ping with id true/false/0.
2. Send `tools/call` with `arguments` true, [], null and `name` true; `params` true and [].
3. Send `initialize` with protocolVersion true and a batch array.
4. Read every reply as a client would after a relay blip: is the id echoed, is the error plain?
**Payoff:** A protocol transcript where nothing crashes the server, even when the client's types are all wrong.
**Weirdness:** 🌀🌀🌀
**Strategies:** S25, C27

## 8. Tag Twins at the Census Bureau
**The weird part:** The census asks about "exam", "EXAM", " Exam", "Exam " and "exam::" and every office must give the same count.
**Steps:**
1. `add_notes` with tags "Exam", "exam::part1", "Examen".
2. Ask `list_tags` (filter, with_counts), `count` "tag:..." and `search_notes` for each twin.
3. Compare the counts across the three offices.
**Payoff:** One honest headcount per tag, whatever the spelling.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S14

## 9. The Demolition Permit With Quotation Marks
**The weird part:** You apply for a permit to demolish decks named `Hall "quoted"`, `Hall\back`, `A_B` (next to `AxB`) and `Lab*` (next to `Labrador`), and read the permit's card count before signing.
**Steps:**
1. `add_notes` one card into each of those decks and their look-alike neighbours.
2. `delete_decks` each one with the Allow/Deny prompt hooked up, and read the prompt's title.
3. Create note types "T_1" and "TX1" with templates "C_1"/"CX1" and ask `update_note_type` to remove "C_1": read the prompt's card count.
4. Allow one deletion and check what actually went.
**Payoff:** A permit that names the right number of cards, and a deck with quotes in its name you can actually demolish.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S25 (the prompt is the one step that only runs between the AI and the person; C36 found the bug)

## 10. Same Word, Two Passports in the Grammar Basket
**The weird part:** The same typo fix is handed in twice for one note, once with the note id as a number and once as text, alongside card ids in three spellings.
**Steps:**
1. Make a note "teh cat sat" due tomorrow; `grammar_fix_words` with two identical fixes, note_id 5 and "5".
2. `cards_reposition`, `cards_set_due`, `find_replace`, `change_note_type`, `delete_notes` with the same id as number, string and float.
3. Compare counts with the same calls made once.
**Payoff:** One fix applied once and reported once, and every count equal to the real number of targets.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S12
