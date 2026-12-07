# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Ledger That Watches the Neighbours
**The weird part:** every edit is made with a witness tag on a stranger's note, and the stranger must not notice.
**Steps:**
1. `add_notes` four cards into `Par::Kid`; tag the last one `probe` with `add_tags`.
2. Run each write tool (`find_replace`, `cards_move`, `cards_set_due`, `answer_card`, `change_note_type`, ...) on the first note only.
3. Snapshot every card and note row before and after; check the undo label is "AI assistant: <tool>".
4. `undo` once and check the rows are back and the `probe` step is on top again.
**Payoff:** proof that each write touches only what it names and costs exactly one undo.
**Weirdness:** 🌀
**Strategies:** S22, C5

## 2. Stopwatch Between the Pen and the Eraser
**The weird part:** you read your stats with a broken stopwatch (1.5 days, -3 days, a billion days) while holding an eraser.
**Steps:**
1. `add_tags` a probe tag to every note.
2. Call `study_stats` days 1.5, -3 and 10**9, `get_due_cards` limit 2.5, `search_cards` limit 1.5, `list_media` limit 0.5.
3. Check undo still points at the probe tag and no row changed.
4. `undo` the probe.
**Payoff:** odd time windows never cost you your undo.
**Weirdness:** 🌀🌀
**Strategies:** S1, S19

## 3. Control Characters in the Postbag
**The weird part:** you post notes whose text contains Anki's own field and record separators.
**Steps:**
1. `add_notes` with fields "a\x1fb", "\x1f", "a\x00b", 3.0, inf and a dict, tags "t\x1fx".
2. `create_deck` "De\x00ck", `rename_deck` to "C\x1ftl", `find_replace` "a" -> "\x1f\x1f".
3. `create_note_type` with "\x1f" in its name, field and template.
4. Count `\x1f` in every raw `flds` and run Check Database.
**Payoff:** a collection that still has two fields per Basic note.
**Weirdness:** 🌀🌀
**Strategies:** C30, S15

## 4. The Thirty-One-Digit Shelf Label
**The weird part:** you label a deck with a number too long for any computer to count to.
**Steps:**
1. Give every id or name argument 10**30, 2**63, -2**63-1 and 2**64 (as numbers and as text).
2. `cards_move` a card to the deck "1000000000000000000000000000000".
3. `get_due_cards`, `get_deck_options`, `rename_deck` that deck by its long name.
4. `get_note_type` / `delete_note_type` with the long number.
**Payoff:** a deck whose name is a number, and tools that say "not found" instead of crashing.
**Weirdness:** 🌀🌀🌀
**Strategies:** C23

## 5. Café Card Look-Alike Contest
**The weird part:** every name is spelled the way a different keyboard would type it.
**Steps:**
1. `create_note_type` "Größe Karte" with fields Größe/Rück; `add_notes` into "Café::Thé".
2. `find_duplicates` field "GRÖSSE" and NFD "größe "; `search_notes` fields ["größe"].
3. `update_note_type` "GRÖSSE KARTE", `change_note_type` to NFD "basic", `filtered_deck_action` "thé cram ".
4. `store_media` "Café.TXT", then `get_media`/`delete_media` by NFD and upper-case twins.
**Payoff:** a map of which spellings each tool accepts.
**Weirdness:** 🌀🌀🌀
**Strategies:** S9

## 6. Straße Family Reunion
**The weird part:** a deck family whose surname changes length when shouted.
**Steps:**
1. `create_deck` "Straße::Kind::Enkel", "Straßenbahn" and "ΟΔΟΣ::Παιδί"; tag a note "Straße::kind".
2. `get_due_cards` "STRASSE::KIND", `set_deck_preset` "STRASSE", `list_decks`/`list_tags` "STRASSE*".
3. `rename_deck` "STRASSE" -> "Weg", `delete_decks` "οδοσ::ΠΑΙΔΊ".
4. `filtered_deck` "STRASSE-cram", then again as "strasse-CRAM".
**Payoff:** the whole family moves house together; "Straßenbahn" stays put.
**Weirdness:** 🌀🌀🌀
**Strategies:** C16, S23

## 7. Empty Wallet, Borrowed Badge
**The weird part:** you pay with an empty wallet and show someone else's badge at every door.
**Steps:**
1. Collect one deck, note type, note, card and preset id.
2. Give each id to `get_note_type`, `get_deck_options`, `answer_card`, `get_notes`, `filtered_deck_action`.
3. Give `[]`/`{}` to `cards_reposition`, `review_history`, `change_note_type`, `set_deck_preset`, `update_note_type`.
4. Read each refusal: does it name an argument that tool actually has?
**Payoff:** honest "not found" answers and refusals you can act on.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S24, C20

## 8. Peeking Through Backslashed Keyholes
**The weird part:** you inspect a deck named `Hall_* "q"\b::Kid` through every keyhole between a write and its undo.
**Steps:**
1. `add_notes` into `Hall_* "q"\b::Kid` with tags `a_b`, `a*b`, `a\b`.
2. `add_tags` a probe.
3. `get_due_cards` (also by its other-case twin), `list_tags`, `list_decks`, `search_cards`, `count`, `get_deck_options`.
4. Check the probe is still the undo step, then `undo`.
**Payoff:** awkward names never leak into an undo or a search.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S1, S2

## 9. The Write That Fell Into the Gap
**The weird part:** you start an edit just as the relay restarts, and want it to happen exactly once.
**Steps:**
1. Over remote access, send a `tools/call` for `add_tags`.
2. Drop the add-on's connection while the call is in flight; it reconnects 2 s later.
3. Check whether the relay resends the POST (it must not) or answers "try again".
4. Count the undo steps and tags afterwards.
**Payoff:** no write happens twice behind your back.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S25, S22

## 10. Refusals at the Repair Shop
**The weird part:** you ask the repair shop for impossible repairs right after a real one and check the receipt.
**Steps:**
1. `add_tags` a probe.
2. Ask for refused writes: unknown note, unknown field, flag 42, rating 9, a tag with a space, due "x", bad regex, unknown note type.
3. Check `undo_status().undo` is still the probe and no row changed.
4. `undo` the probe.
**Payoff:** a refusal never eats the last real change.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S16
