# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Ångström Neighbourhood Watch
**The weird part:** You send a look-alike courier (NFD, other case, stray spaces) to every door and watch whether the neighbours' windows rattle.
**Steps:**
1. Make decks "Ångström" and "Angstrom", tags "ångström"/"angstrom", one note in each.
2. `cards_suspend`, `cards_flag 3`, `cards_move` with the deck spelled "ÅNGSTRÖM" (NFD) and "ångström ".
3. Snapshot every card's queue/due/flag/did/mod with `get_cards` before and after each call.
4. `remove_tags` / `rename_tag` with the NFD spelling of "ångström".
**Payoff:** Proof that a twin courier only ever knocks on its own door.
**Weirdness:** 🌀
**Strategies:** C5, S9

## 2. Dollar Signs in the Typesetter's Tray
**The weird part:** You hand the typesetter numbers, lists and regex group symbols where letters should go.
**Steps:**
1. `find_replace` plain mode with replacement `$1`, `${0}`, `\\1`, `$$`, then regex mode with `${1}x`.
2. `find_replace` with replacement 42, null, a list, true.
3. `grammar_fix_words` with a replacement `$0` and a number.
4. Read the stored fields and the undo top after each.
**Payoff:** You know which tray slots print symbols literally and which refuse.
**Weirdness:** 🌀🌀
**Strategies:** C37, S15

## 3. The Barcode Too Long for the Scanner
**The weird part:** You scan ids with more digits than the universe has atoms into the card and note desks.
**Steps:**
1. `get_cards`, `get_notes`, `review_history` card_ids with [10**30], [2**64], [-2**63-1].
2. `answer_card` card_id 10**30, `gui_edit_note` note_id 10**30.
3. `cards_suspend`/`delete_notes`/`update_notes` with ids 2**64.
4. `undo_status` after each: the probe tag edit is still on top.
**Payoff:** An overlong barcode is "not found", never a crash.
**Weirdness:** 🌀🌀
**Strategies:** S28

## 4. The Name Tag Misprint Inquiry
**The weird part:** You rename things onto a sibling's twin and then read the complaint letters word by word.
**Steps:**
1. `note_type_fields` rename "Front" -> "back " (Back's twin), reposition with -1 and 2**32.
2. `update_note_type` template rename "Card 1" -> "CARD 2" on a two-template type.
3. `rename_deck` "A" -> "b" while "B" exists, `rename_tag` "x" -> "Y" while "y" exists.
4. Read every refusal: it must name the argument, never a bare "Value out of range"/KeyError.
**Payoff:** Error letters a human can act on.
**Weirdness:** 🌀🌀
**Strategies:** S27, S21

## 5. The Search Grammar Spelling Bee
**The weird part:** Every query box in the collection gets a misspelled sentence of Anki's search grammar.
**Steps:**
1. `count`, `search_notes`, `search_cards`, `review_history` query with `deck:(`, `prop:ivl>x`, `"unclosed`, `rated:abc`.
2. `cards_suspend`, `add_tags`, `cards_flag`, `delete_notes` query with the same.
3. `study_stats` and `find_duplicates` query with them.
4. Check every refusal is plain and the probe undo step survives.
**Payoff:** No write starts on a sentence Anki can't read.
**Weirdness:** 🌀🌀
**Strategies:** S32

## 6. The Blank Envelope Through a Crackling Line
**The weird part:** You mail blank-named letters over a connection that drops in the middle of each one.
**Steps:**
1. Connect the add-on to a local relay; call `create_deck` "" and `rename_tag` " " -> "x" through it.
2. Drop the socket mid-call and reconnect 2 s later.
3. Re-send the same blank calls; `list_decks` and `list_tags` afterwards.
**Payoff:** Blank letters are refused once and stay refused, whatever the line does.
**Weirdness:** 🌀🌀🌀
**Strategies:** S25, S17

## 7. The Study Room Asked to Hold a Wedding
**The weird part:** You treat a filtered deck as a venue for every kind of ceremony: births, renames, moves and new presets.
**Steps:**
1. `filtered_deck` "Cram ✨" from `deck:Bio`.
2. `gui_add_cards` deck "Cram ✨", `get_due_cards` "Cram ✨", `study_stats` query `deck:"Cram ✨"`.
3. `rename_deck` "Bio" -> "Cram ✨::Bio", `create_deck` "cram ✨::kid".
4. `set_deck_preset` ["Cram ✨"] and `update_deck_options` "Cram ✨" by id.
**Payoff:** The venue refuses ceremonies it can't host, plainly.
**Weirdness:** 🌀🌀🌀
**Strategies:** S18

## 8. The Note Type Blueprint Sent Back to the Factory
**The weird part:** You read a note type's full blueprint and post it back to the factory with only the paper colour changed.
**Steps:**
1. `get_note_type` "Cloze" and "Basic (and reversed card)".
2. Pass its `templates` list unchanged to `update_note_type` (with and without `confirm_full_sync`).
3. Pass its `fields`/`templates`/`css` to `create_note_type` "Copy".
4. Re-read both with `get_note_type`; compare every value, and check `scm` didn't move.
**Payoff:** An unchanged echo changes nothing and asks for no full sync.
**Weirdness:** 🌀🌀🌀
**Strategies:** S13

## 9. The Empty Family Album
**The weird part:** You throw an empty photo album at every member of a three-generation family.
**Steps:**
1. Make decks `Par::Kid::Grand` and `Parallel`, tags `med::cardio::ecg` and `medic`.
2. `set_deck_preset` decks [], `delete_decks` [], `add_tags` tags [], `remove_tags` tags [] on `tag:med*`.
3. `note_type_fields` with add/remove/rename/reposition all empty; `update_note_type` templates [] and remove_templates [].
4. `undo_status` must still name the probe; list decks/tags: `Parallel`/`medic` untouched.
**Payoff:** Empty albums leave the family exactly as it was.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** C16, S24

## 10. The Time Traveller Who Undoes and Then Asks Directions
**The weird part:** You undo a change and then ask every read tool for directions, expecting them to remember the old world.
**Steps:**
1. `update_note_type` "Basic" new_name "Simple", then `undo`; call `get_note_type` "Basic", `list_note_types`.
2. `note_type_fields` add "Extra", `undo`; `search_notes` fields ["Extra"], `add_notes` with Extra.
3. `rename_deck` "Bio" -> "Biology", `undo`; `get_due_cards` "Bio", `list_decks`.
4. Snapshot every other card (queue, due, flag, did) before and after each undo.
**Payoff:** After undo, the tools see the old world, not a stale cached one.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** C5
