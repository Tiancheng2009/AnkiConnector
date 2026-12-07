# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Mirror Pond Rename Relay
**The weird part:** Decks, tags, note types and presets are renamed onto look-alike twins of their siblings, and the caches are dropped after each step.
**Steps:**
1. `rename_deck` one deck onto "bio" while "Bio" exists, then onto an NFD "Café".
2. `rename_tag` onto a case twin; `update_note_type` new_name "alpha" while "Alpha" exists.
3. `update_deck_options` rename a preset to "P2" and "p2 ".
4. Clear caches and re-list everything.
**Payoff:** A pond where every name is accounted for after a reload.
**Weirdness:** 🌀
**Strategies:** S11, S21

## 2. The Bystander Ledger for Schemas
**The weird part:** Every note type, preset and media write is followed by a full row-by-row diff of every card and note.
**Steps:**
1. Snapshot cards, notes and revlog.
2. Run 20 writes that name no card (options, CSS, templates, fields, backup, media).
3. Diff after each.
**Payoff:** Proof that only the rows a write names are touched.
**Weirdness:** 🌀
**Strategies:** C5

## 3. Numbers in Quotation Marks Night
**The weird part:** Every number and flag is typed as text or a float, as a clumsy client would send it.
**Steps:**
1. `search_notes`, `list_media`, `sql_query` with limit "2" and 1.5.
2. `answer_card`, `cards_flag`, `cards_reposition` with "3", "2", 3.0, 2.5, true.
3. Compare with the plain call.
**Payoff:** A table of which spellings are accepted.
**Weirdness:** 🌀🌀
**Strategies:** S4

## 4. Sibling Name Swap Meet
**The weird part:** Two objects are renamed onto one name in the same call, in different spellings.
**Steps:**
1. `rename_deck` two decks to "X" and "x ".
2. `update_note_type` rename a note type onto its sibling's twin.
3. List everything and look for "+" copies.
**Payoff:** A swap meet with no duplicates.
**Weirdness:** 🌀🌀
**Strategies:** S21

## 5. Wrong-Typed Postcards to the Search Boxes
**The weird part:** Every free-text argument gets a number, null, list or object.
**Steps:**
1. `find_replace`, `filtered_deck`, `store_media`, `rename_tag`, `create_deck`, `count`, `cards_edit` with 42, 1.5, true, null, ["a"], {}.
2. Read each reply and then the notes.
**Payoff:** Which tools refuse plainly, and which quietly do something.
**Weirdness:** 🌀🌀
**Strategies:** S15

## 6. Straße Enforcer
**The weird part:** A filtered deck named for a Straße deck is driven with enum values in odd case and the ß twin.
**Steps:**
1. `filtered_deck` "Cram" from `deck:Straße`.
2. `filtered_deck_action` "CRAM" with "REBUILD", " Empty ", "ß".
3. `gui_show` "Overview" for "STRASSE".
**Payoff:** Enum promises kept in every case.
**Weirdness:** 🌀🌀🌀
**Strategies:** S30, S23

## 7. Truthy Impostors in the Batch
**The weird part:** true/false and malformed entries ride inside object arrays.
**Steps:**
1. `create_note_type` templates with true and list values.
2. `add_notes` notes [true, null, "x", good].
3. `cards_move` card_ids [true].
**Payoff:** Each bad entry is refused or reported; nothing else moves.
**Weirdness:** 🌀🌀🌀
**Strategies:** C27, C26

## 8. The Honest Till for Doubled Ids
**The weird part:** Every id is listed twice, once as text, plus one that doesn't exist.
**Steps:**
1. `add_tags`, `cards_flag`, `cards_suspend`, `delete_notes` with doubled ids.
2. Compare counts with rows changed; `search_notes` with limit 0 and a huge offset.
**Payoff:** Receipts that match reality.
**Weirdness:** 🌀🌀🌀
**Strategies:** S5, S8

## 9. Seismograph at the Enum Gate
**The weird part:** Refused calls are watched on the schema-stamp seismograph.
**Steps:**
1. Read `scm`.
2. Call refused enum, sort_field and confirm_full_sync variants.
3. Read `scm` again.
**Payoff:** Refusals never force a full sync.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S30, S26

## 10. One Undo Step Per Drawer, 30 Drawers
**The weird part:** A probe write precedes each of 30 write calls, then the undo label is read.
**Steps:**
1. `add_tags` probe, then one write tool.
2. Read `col.undo_status().undo` and check it is the tool's own label.
**Payoff:** `undo` always undoes exactly the last call.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S22
