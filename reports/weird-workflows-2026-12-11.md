# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Hollow Ballot Anki Throws Back
**The weird part:** You vote on your study settings by handing in empty ballots and seeing which ones Anki itself tears up.
**Steps:**
1. `update_deck_options` on "Bio" with `{"new": {"delays": []}}` and then `{"lapse": {"delays": []}}`.
2. `update_deck_options` with `{"new": {"ints": []}}` (an empty list Anki can't store).
3. `update_note_type` "Basic" with `remove_templates: ["Card 1"]` (its only template) and `confirm_full_sync: true`.
4. `create_note_type` with `fields: []`, then with `templates: []`.
5. After each, check `undo` still reaches your earlier tag edit.
**Payoff:** A list of which emptinesses are legal (no learning steps) and which Anki refuses.
**Weirdness:** 🌀
**Strategies:** S31, S24

## 2. The Template Typo Tailor
**The weird part:** You hem a card template with deliberately broken stitches to see which ones the sewing machine refuses.
**Steps:**
1. `update_note_type` "Basic" Card 1 with front `{{#Front}}x` (unclosed section), `{{/Front}}`, `{{Front`, `{{Nope}}`.
2. `create_note_type` with the same fronts on a fresh one-field type.
3. Try `{{c1::Front}}`, `{{FrontSide}}`, `{{text:}}` and `{{ }}` on the front side.
4. `undo_status` after each: the probe tag edit must still be on top.
**Payoff:** A map of what Anki's template parser accepts.
**Weirdness:** 🌀🌀
**Strategies:** S32

## 3. The Googol Bookmark
**The weird part:** Every page number, limit, offset and stopwatch in the toolbox gets set to 10^30 at once.
**Steps:**
1. `answer_card` with `seconds: 10**30`, `cards_set_due` days "10**30", `cards_reposition` start 10**30.
2. `search_notes`/`search_cards`/`list_media`/`sql_query` with limit or offset 10**30.
3. `study_stats` days 10**30, `review_history` offset 10**30, `get_due_cards` limit 10**30.
4. Ids of 10**30 in `get_notes`, `get_cards`, `update_notes`, `cards_move` deck, `get_note_type`.
**Payoff:** Proof the odometer doesn't roll over into a crash.
**Weirdness:** 🌀🌀
**Strategies:** S28

## 4. One Click, One Rewind on the Template Bench
**The weird part:** A carpenter who undoes each cut the moment it's made, to check every cut is a single cut.
**Steps:**
1. Add a probe tag, then `create_note_type` "Bench"; check the top undo step names it and one `undo` returns to the probe.
2. Repeat for `update_note_type` (CSS, an added template), `note_type_fields` (add, rename).
3. Repeat for `change_note_type` of one note into Bench and `delete_note_type` Bench.
**Payoff:** Confidence that Edit > Undo never takes two steps or none.
**Weirdness:** 🌀🌀
**Strategies:** C15

## 5. The Borrowed Cards' Home Gets a Twin
**The weird part:** While a filtered deck is borrowing your cards, you rename it to look like their home, and their home to look like it.
**Steps:**
1. Suspend one card in "Bio", then `filtered_deck` "Cram" from `deck:Bio`.
2. `rename_deck` "Cram" -> "bio" and "Bio" -> "CRAM".
3. `filtered_deck_action` rebuild the renamed filtered deck; `cards_forget` and `cards_set_due` a borrowed card.
4. `delete_decks` the look-alike name and list where every card lives.
**Payoff:** You learn whether borrowed cards still find their way home through a name swap.
**Weirdness:** 🌀🌀🌀
**Strategies:** S21, C2

## 6. The Coat Check Mix-Up
**The weird part:** You hand every cloakroom the wrong ticket: a preset id at the note type desk, a note type id at the deck desk.
**Steps:**
1. `set_deck_preset` "Chem" to a new preset and note its id, plus the ids of "Basic", a filtered deck and a card.
2. Give the preset id to `get_note_type`, `get_deck_options`, `filtered_deck_action`, `delete_decks`, `change_note_type`.
3. Give the note type id to `rename_deck`, `get_due_cards`, `add_notes` deck; the filtered deck id to `cards_move`.
4. List decks and note types: nothing new should appear.
**Payoff:** Wrong tickets get "not found", never somebody else's coat.
**Weirdness:** 🌀🌀🌀
**Strategies:** C20

## 7. The Clockmaker's Rejected Settings
**The weird part:** You try to build a clock whose hands Anki refuses to mount: zero-day maximum intervals, negative multipliers.
**Steps:**
1. `update_deck_options` `rev.maxIvl` 0, -5 and 10**9; `rev.ease4` 0.5; `rev.ivlFct` 0.
2. `lapse.minInt` 0, `lapse.leechFails` 0, `lapse.mult` -1, `new.ints` [0,0,0], `new.order` 9.
3. Top-level `maxTaken` 0/-1, `secondsToShowQuestion` -2, `timer` 5, `autoplay` "x".
4. After each, re-read the preset and check `undo` still reaches the probe.
**Payoff:** A list of settings Anki silently keeps versus ones it refuses.
**Weirdness:** 🌀🌀🌀
**Strategies:** S31, S19

## 8. Punctuation Parade Through the Undo Turnstile
**The weird part:** A parade of decks, tags, presets and media named with `_ * " \` and owls marches through a turnstile that counts one click per marcher.
**Steps:**
1. Make deck `Hall_* "q"\b` and tag `a_b*`.
2. `rename_deck` it to a child with an owl emoji, `rename_tag`, `add_tags`, `remove_tags`, `cards_move`, `set_deck_preset`.
3. `filtered_deck`, `find_replace`, `store_media`, `create_note_type` with the same punctuation.
4. After each: the top undo step names the tool and one `undo` returns to the probe.
**Payoff:** Punctuation never breaks Edit > Undo.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S2, S22

## 9. The Librarian Who Reads Mid-Sentence
**The weird part:** Between writing a word and erasing it, the librarian reads 17 different catalogues.
**Steps:**
1. Add a probe tag to a note.
2. Call one read tool: `list_note_types`, `get_note_type`, `find_duplicates`, `get_deck_options` of a child, `get_due_cards` of a filtered deck, `study_stats`, `search_cards` order `c.due desc`, `list_tags` counts, ...
3. Check the probe is still the undo step, rows and current deck unchanged; `undo`.
4. Repeat for the next read tool.
**Payoff:** Reading never eats your undo history.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S1

## 10. The Half-Emoji Telegram
**The weird part:** A telegraph clerk who cuts every message at a fixed length sends half an owl emoji into Anki, and a 2^63 page number after it.
**Steps:**
1. Copy a deck preset with `get_deck_options` and send it back to `update_deck_options` with `new.perDay` 2**63, `maxTaken` 2**40, `lapse.mult` 2**70.
2. Copy "Basic" with `get_note_type` into `create_note_type`, and a note with `get_notes` into `add_notes`.
3. Cut a text in the middle of an emoji (a lone `\ud83d`) and send it as a file name to `get_media`, a query to `search_notes`, a field to `add_notes`, a tag, a deck name, a tool name.
4. Check that every call gets a reply, and that nothing was stored.
**Payoff:** Truncated text gets a plain "send it whole" instead of silence.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S28, S13 (and the new C40)
