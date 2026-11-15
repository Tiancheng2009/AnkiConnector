# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Undo Receipt Printer
**The weird part:** You treat Edit > Undo like a till receipt and check that reading the stats never prints an extra line on it.
**Steps:**
1. `add_tags` the tag `receipt` to one note.
2. Call `list_tags` (with counts), `study_stats`, `review_history`, `list_media` and `get_deck_options`, one after another.
3. Call `collection_info` and read `can_undo`: it must still name the `add_tags` step ("Each earlier tool call is one step").
4. `undo` once and confirm `receipt` is gone and nothing else changed.
**Payoff:** Proof that browsing your stats can never steal your undo.
**Weirdness:** 1 🌀
**Strategies:** S1, S7

## 2. Preset Nickname Census
**The weird part:** You call the same options preset by nicknames (other case, trailing space, its id) and count how many presets you end up with.
**Steps:**
1. `get_deck_options` "Default" and note `all_presets`.
2. `set_deck_preset` decks ["Default"] with preset "Default " (trailing space), then with the preset's id as text.
3. `list_decks` and `get_deck_options` again; count presets and compare the `decks` count each call returned with what moved.
4. `add_tags` a tag to two notes, one already carrying it, and compare the returned `notes` with what changed.
**Payoff:** A census of every preset doppelgänger you accidentally create.
**Weirdness:** 2 🌀
**Strategies:** C10, S8

## 3. Tag Yo-Yo With Fine Print
**The weird part:** You throw a tag down and pull it back up repeatedly, reading the tool descriptions aloud each time.
**Steps:**
1. `add_tags` "yo::yo" to three notes, twice.
2. `rename_tag` "yo" -> "oy" (description: children are renamed too), then "oy" -> "yo".
3. `remove_tags` "yo::yo" twice.
4. `list_tags` with counts: the tree must be back exactly as it started.
**Payoff:** A tag that has travelled and come home unchanged.
**Weirdness:** 2 🌀
**Strategies:** S6, S7

## 4. Floating-Point Note Ledger
**The weird part:** You keep note ids in a spreadsheet that exports them as floats and padded strings, and feed them straight back.
**Steps:**
1. `search_notes` for two notes and copy their ids into a sheet.
2. Export the sheet: ids come out as `1731600000000.0` and `" 1731600000000"`.
3. `update_notes` with one entry per spelling for the same note: one sets `Back`, one adds a tag.
4. `get_notes` and check both changes stuck and `updated` is 1.
**Payoff:** Your spreadsheet becomes a safe bulk editor.
**Weirdness:** 3 🌀
**Strategies:** S12, S4

## 5. Field Alias Roll Call
**The weird part:** You call a field by its lowercase nickname in every tool that takes a field name and see who answers.
**Steps:**
1. `search_notes` with `fields: ["front"]`.
2. `find_duplicates` field "front"; `find_replace` field "front".
3. `note_type_fields` remove ["front"] (without confirm) and `update_note_type` sort_field "front".
4. Compare: each must answer for "Front" or refuse clearly; none may quietly return nothing.
**Payoff:** You learn which tools forgive capitalisation.
**Weirdness:** 3 🌀
**Strategies:** C10

## 6. Emoji Preset Pageant
**The weird part:** Options presets compete in a beauty pageant with names like `🎓 Exam_*`, `Back\slash` and `"Quoted"`.
**Steps:**
1. Create decks `Pageant::🎓`, `Pageant::Back\slash`.
2. `set_deck_preset` each into a preset with an awkward name; repeat with the same name in other case.
3. `get_deck_options` for each deck and `update_deck_options` `{"new": {"perDay": 7}}`.
4. `filtered_deck` "Pageant ✨ *" pulling `deck:Pageant::*`.
**Payoff:** The winning preset is the one whose name survives every tool.
**Weirdness:** 3 🌀
**Strategies:** S2, C10

## 7. Template Rename Relay
**The weird part:** A card template is passed back and forth like a baton, and after each lap you reread it from a cold cache.
**Steps:**
1. `update_note_type` Basic: template "Card 1" new_name "Lap".
2. Drop Anki's note type cache and `get_note_type` Basic.
3. `update_note_type` "Lap" -> "Card 1", then repeat the first call.
4. Compare template count, names and card counts after each lap.
**Payoff:** A template that can run a marathon without cloning itself.
**Weirdness:** 3 🌀
**Strategies:** S6, S11

## 8. Two Arrows, One Field
**The weird part:** A migration map with the same source field written twice in different case, pointing at two places.
**Steps:**
1. Make a Basic note with Front "F" and Back "B".
2. `change_note_type` to "Basic (and reversed card)" with field_map `{"Front": "Back", "front": "Front"}` (confirm_full_sync true).
3. Read the note: no content may vanish without an error.
4. Repeat with `{"Front": "Front", "Back": "Front"}` (two arrows into one field).
**Payoff:** A migration map that can't silently shred a field.
**Weirdness:** 4 🌀
**Strategies:** S12

## 9. The Template Called Twice
**The weird part:** In one `update_note_type` call you rename a template and then keep editing it under its old name.
**Steps:**
1. `update_note_type` Basic with templates `[{"name": "Card 1", "new_name": "Ask"}, {"name": "card 1", "front": "{{Front}}?"}]`, no confirm_full_sync.
2. `list_note_types`: count Basic's templates and its cards.
3. If a template was added, check whether the full-sync confirmation was asked for.
**Payoff:** You find out whether "rename then edit" sneaks a schema change past the full-sync guard.
**Weirdness:** 4 🌀
**Strategies:** S12

## 10. Rotten Field in the Basket
**The weird part:** You fill one batch with good edits and slip one rotten item in, spelled like a good one.
**Steps:**
1. `note_type_fields` with rename `{"Back": "Answer"}`, add `["Extra"]` and reposition `{"Back": 0}` (now gone).
2. `add_tags` with note ids `[good, "good", 999]`.
3. `update_notes` with a good update followed by one for `Answer` on a note without it.
4. Make an unrelated CSS edit and reread from a fresh cache: nothing from the refused batches may appear.
**Payoff:** Confidence that a refused batch leaves no crumbs.
**Weirdness:** 5 🌀
**Strategies:** S12, S10
