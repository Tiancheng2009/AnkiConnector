# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Invisible Ink Eraser
**The weird part:** You try to erase, rename and file things using only characters Anki throws away (NUL, U+001F).
**Steps:**
1. Tag two notes `x` and `med::cardio` with `add_tags`, then make a probe `add_tags` write.
2. Call `find_replace` with `search` "\x00" (plain and regex), `rename_tag` old "\x00", `remove_tags` ["\x00"].
3. Call `cards_move`, `get_due_cards`, `delete_decks`, `set_deck_preset`, `filtered_deck` with "\x00" as the deck/preset name.
4. Snapshot every note's fields/tags/mod and every card before and after each call.
**Payoff:** Proof that a blank-looking needle never acts on the whole collection.
**Weirdness:** 🌀🌀
**Strategies:** S38

## 2. The Guest Register With Nameless Guests
**The weird part:** Every new field, template and note type gets a name made only of characters Anki strips.
**Steps:**
1. For each of `:`, `"`, `::`, `{}`, `{{}}`, `#`, `^`, `/`, U+001F, NUL, call `note_type_fields` add/rename.
2. Call `create_note_type` with that name as a field, a template and the note type itself.
3. Call `update_note_type` renaming "Card 1" to it and adding a template with it.
4. After each, clear the note type cache and read the stored names; check undo kept the probe write when refused.
**Payoff:** A register of what Anki keeps, cleans or refuses, and no raw errors.
**Weirdness:** 🌀🌀
**Strategies:** C25

## 3. The Menu Card Returned With Edits
**The weird part:** You hand every read tool's output straight back to its write twin, like returning a menu with notes in the margin.
**Steps:**
1. Walk `tools.specs()` for every `enum`, `minimum`, `maximum` and pattern promise.
2. `get_note_type` -> `update_note_type` (templates, css, sort_field) and -> `create_note_type` as a copy.
3. `get_deck_options` -> `update_deck_options`; `get_notes` -> `update_notes` and `add_notes`; `get_cards` -> `cards_edit`.
**Payoff:** Echoes that work without hand-editing.
**Weirdness:** 🌀
**Strategies:** S30, S13

## 4. The Blank Signature on the Undo Slip
**The weird part:** You sign every name slot with nothing (empty, ideographic space, zero-width space, NUL, tab) and check the undo slip each time.
**Steps:**
1. Make a probe write and undo it, so the undo stack has a known top.
2. Give each blank to 28 name slots: field rename/add/reposition/remove, template new_name, sort_field, preset, filtered deck, media file, tag, field keys in `add_notes`/`update_notes`.
3. After each call, read the reply and `undo_status().undo`.
**Payoff:** Every refusal leaves the undo stack as it was.
**Weirdness:** 🌀🌀🌀
**Strategies:** S16, S17

## 5. Reciting the Manual to a Fresh Collection
**The weird part:** You build a tiny collection whose decks and tags are named exactly like the tool descriptions' examples.
**Steps:**
1. Create decks Bio, French, Languages::Spanish, tags `exam`, `bio::cyto`, and `a.mp3` in media.
2. Run every quoted example word for word: `deck:Bio tag:exam front:*cell*`, `c.ivl desc`, `'3-7'`, `'10!'`, `{"factor": 2500, "ivl": 30}`, `bio::*`, `*.mp3`, `${1}`.
3. Compare each result with what the description promises.
**Payoff:** The manual is still true.
**Weirdness:** 🌀
**Strategies:** S3

## 6. The Card-Type Name Choir After a Nap
**The weird part:** Card types and note types get renamed to spaced, accented and punctuated twins, then you nap (drop Anki's cache) and ask again.
**Steps:**
1. `update_note_type` rename "Card 2" to " Rev  ", then to an accented name with a colon.
2. Rename the note type to "  Two  Way  " and try its twins in `update_note_type`/`note_type_fields`.
3. After each, `col.models._clear_cache()` and compare stored names with the reply.
**Payoff:** The reply always names what Anki stored.
**Weirdness:** 🌀🌀
**Strategies:** S14, S11

## 7. Thirty Turnstiles, One Ticket Each
**The weird part:** Every write tool has to pass a turnstile that lets exactly one undo ticket through.
**Steps:**
1. Before each of 30 write tools (including `grammar_fix_words` and `filtered_deck_action`), make a probe `add_tags`.
2. Call the tool, check the undo top is "AI assistant: <tool>".
3. Undo once, drop the caches, and compare decks, note types, presets, tags, notes and cards with the snapshot.
**Payoff:** One call, one undo step, nothing left behind.
**Weirdness:** 🌀🌀
**Strategies:** S22, S11

## 8. The Mojibake Photo Album
**The weird part:** A photo copied in from an old zip has a file name that isn't valid UTF-8, and you ask the media tools about it.
**Steps:**
1. Write `bad\xff.txt` (raw bytes) and an NFD-named file into the media folder.
2. Call `list_media`, `get_media`, `delete_media`, `check_media` through `server.handle`.
3. Encode each reply strictly and as the transport does (backslashreplace).
**Payoff:** You learn whether a listed name can be handed back.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** C46

## 9. The Ruler With Rubber Ends
**The weird part:** Every limit, offset, day count and position gets 0, -1, -2, 1.5, " 2 ", true, null, "", 10**30 and 2**63.
**Steps:**
1. Add five notes due tomorrow and three media files.
2. Sweep `grammar_check_cards`, `list_media`, `sql_query`, `search_notes`, `search_cards`, `get_due_cards`, `study_stats`, `review_history`, `filtered_deck` (limit, limit2), `cards_reposition`, `answer_card` seconds.
3. Compare counts with the totals and read every refusal.
**Payoff:** No raw errors, no silent off-by-ones.
**Weirdness:** 🌀
**Strategies:** S5

## 10. The Unit Separator Complaint Desk
**The weird part:** You file a complaint with every argument written around Anki's own field separator.
**Steps:**
1. For every string, string list and object argument of 45 tools, send "a\x1fb", "\x1f" and " \x1f " (or a key/value holding it).
2. Read every refusal for argument names the tool doesn't have.
3. After each, count U+001F in every note's `flds` against its note type and run Check Database at the end.
**Payoff:** No note loses or gains a field, and every complaint names the right form.
**Weirdness:** 🌀🌀🌀
**Strategies:** C30, S29

## Extra: Rename, Then Call It By Its New Name (new candidate C48)
**The weird part:** Inside one call, an entry renames an object and a later entry (or another argument) refers to it by the new or old name.
**Steps:**
1. `update_note_type` templates [{"Card 1" -> "A"}, {"A", front}] without `confirm_full_sync`.
2. `note_type_fields` rename {"Back": "X"} with reposition {"X": 0}; add ["New"] with rename/reposition of "New"; remove and re-add "Back".
3. `update_note_type` add "B" and remove "B" in one call; `update_notes` tags + add_tags + remove_tags on one note.
4. Read the reply, the Allow/Deny prompt, the stored note type and the schema stamp.
**Payoff:** Found `update_note_type` demanding a one-way full sync for a rename-then-edit that adds nothing.
**Weirdness:** 🌀🌀
**Strategies:** C48
