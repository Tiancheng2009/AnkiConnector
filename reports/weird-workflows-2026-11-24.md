# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Preset by Its Badge Number
**The weird part:** you pick a deck's options preset by the id number printed next to it, like calling a colleague by their employee number.
**Steps:**
1. `get_deck_options` for "Default" and copy the `id` of a preset from `all_presets`.
2. `set_deck_preset` for decks ["Default", "default"] with `preset` set to that id (as a number, then as text).
3. `list` the presets again via `get_deck_options` and count them.
4. `undo` once and check the previous step is still next.
**Payoff:** decks switch presets without anyone having to type a preset name.
**Weirdness:** 1 🌀
**Strategies:** S12, C15

## 2. Rename, Forget, Reread
**The weird part:** you rename a card template, then deliberately make Anki forget everything it cached before checking what it remembers.
**Steps:**
1. `update_note_type` on "Basic (and reversed card)": template "Card 1" -> "Ask".
2. Drop Anki's note type cache (`col.models._clear_cache()` in the harness).
3. `get_note_type` and compare template names, fronts and backs with what was asked.
**Payoff:** proof the rename was stored, not just echoed back.
**Weirdness:** 2 🌀
**Strategies:** S11

## 3. Umlaut Tag Boomerang
**The weird part:** a tag goes out in decomposed Unicode and has to come home in composed Unicode.
**Steps:**
1. `add_tags` "café" typed as e + combining accent (NFD) to one note.
2. `list_tags` and check the stored tag is the composed (NFC) "café", once.
3. `remove_tags` "café" in NFC and check the note has no tags left.
**Payoff:** a French tag that never splits into two look-alike tags.
**Weirdness:** 2 🌀
**Strategies:** S6, S9

## 4. Größe Duplicate Patrol
**The weird part:** you hunt duplicates in a German field whose name you pasted out of a PDF (which decomposes the ö and ß-adjacent accents).
**Steps:**
1. `create_note_type` "Wörter" with fields "Größe", "Back".
2. `add_notes` two "Wörter" notes with the same "Größe" text (`allow_duplicates`: true).
3. `find_duplicates` with field "Größe" typed in NFD, then in NFC.
4. Compare both answers.
**Payoff:** the PDF-pasted field name finds the twin notes like the typed one.
**Weirdness:** 3 🌀
**Strategies:** S9

## 5. The Field Name From a Scanned Worksheet
**The weird part:** notes are added and edited using field names copied from an OCR'd worksheet, where every accent arrives decomposed.
**Steps:**
1. `get_note_type` "Wörter" to read the field names the description promises you can use.
2. `add_notes` a note with fields {"Größe" (NFD): "x2"}.
3. `update_notes` an existing note with fields {"Größe" (NFD): "x3"}.
4. `search_notes` with `fields` ["Größe" (NFD)] (already works) and compare.
**Payoff:** worksheet answers land in the right field, whatever Unicode form the scanner used.
**Weirdness:** 3 🌀
**Strategies:** S7

## 6. Musical Labels for Card Types
**The weird part:** you relabel a card template with the name its sibling already wears, just in lower case, like two kids swapping name tags.
**Steps:**
1. `add_notes` one "Basic (and reversed card)" note.
2. Make a probe write (`add_tags`), then `update_note_type`: template "Card 1" -> new_name "card 2".
3. `list_note_types` and read both template names.
4. Check `undo` still points at a real step.
**Payoff:** either a clear "that name is taken" or a clean rename, never a surprise "Card 2+".
**Weirdness:** 4 🌀
**Strategies:** C19, C18

## 7. Mirror Rename Hour
**The weird part:** everything gets renamed to its own reflection in lower case, then back.
**Steps:**
1. `rename_deck` "Bio" -> "bio", `rename_tag` "Exam" -> "exam".
2. `update_note_type` new_name "basic" on a note type while "Basic" exists.
3. `list_decks`, `list_tags`, `list_note_types`: count objects.
**Payoff:** one of each thing, in its new case, and the real stored name reported.
**Weirdness:** 4 🌀
**Strategies:** C19

## 8. Field Musical Chairs Return Trip
**The weird part:** two fields swap seats and swap back, then you read the room with a negative ruler.
**Steps:**
1. `note_type_fields` reposition {"Back": 0}, then {"Back": 1}.
2. `change_note_type` Basic -> Basic with field_map {"Front": "Back", "Back": "Front"}, twice.
3. `search_notes` with limit -1 and offset -2.
**Payoff:** fields and contents end exactly where they started; no row silently dropped.
**Weirdness:** 4 🌀
**Strategies:** S6, S20

## 9. Grandchild Preset Inheritance
**The weird part:** you give a grandparent deck its own preset and a medical tag family a new surname, and watch who inherits.
**Steps:**
1. `create_deck` "Par::Kid::Grand" and a look-alike "Parallel"; tags `med::cardio::ecg` and `medic`.
2. `set_deck_preset` ["Par"] -> "Kids"; `list_decks` with stats and filter "par*".
3. `rename_tag` "med" -> "Med"; `delete_decks` ["Par::Kid"].
4. List decks and tags: look-alikes untouched, children treated as described.
**Payoff:** a family tree that moves together without dragging the neighbours along.
**Weirdness:** 5 🌀
**Strategies:** C16

## 10. Zero-Width Study Room
**The weird part:** you try to build rooms inside a filtered deck using names that only *look* different (NFD, stray spaces, a no-break space, a zero-width space).
**Steps:**
1. `filtered_deck` "Crämm" over the Default deck.
2. Probe write, then `create_deck`, `cards_move`, `rename_deck` and `filtered_deck` with "Crämm::Sub" spelled six ways.
3. After each, check `undo` still points at the probe (Anki didn't refuse mid-transaction).
4. `cards_flag` a query that matches nothing and compare the counts with what changed.
**Payoff:** every look-alike is caught before Anki says no; only a truly different name makes a deck.
**Weirdness:** 5 🌀
**Strategies:** C18, S8
