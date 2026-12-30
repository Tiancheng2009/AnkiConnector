# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Coat With Two Name Labels
**The weird part:** every object is called twice in the same breath, under two spellings, and must answer once.
**Steps:**
1. `add_tags` and `update_notes` (`add_tags` plus `remove_tags`) with one tag in two cases and in NFC and NFD.
2. `note_type_fields` rename, remove and reposition one field under two spellings; `find_replace` with one note id as a number, text and a float.
3. `set_deck_preset` and `delete_decks` with a deck by name, case twin and id; count what changed.
**Payoff:** one coat, one owner, one receipt.
**Weirdness:** 1 🌀
**Strategies:** S12

## 2. The Guidebook Read Aloud to a Broken Loudspeaker
**The weird part:** you recite every numbered list the tools print, through deliberately mangled envelopes.
**Steps:**
1. Compare the numbered lists (filtered deck orders, flags, ratings, review log kinds, queues) with Anki's own enums.
2. Call `filtered_deck`, `cards_flag` and `answer_card` with every number through `server.handle`.
3. Send the same calls with odd `params`, `id` and `arguments` shapes; each needs a reply.
**Payoff:** a guidebook that matches the town.
**Weirdness:** 2 🌀
**Strategies:** S34, C44

## 3. The Orchestra That Plays When Nobody Is Conducting
**The weird part:** you hand out optional choices that choose nothing, and listen for anyone who starts playing.
**Steps:**
1. Give `find_replace` a blank `field`, `search_notes` `fields: []`, `filtered_deck` a blank `search2`, `study_stats` a query with no cards.
2. Give the write tools an empty id list next to a query, and ids next to a query that excludes them.
3. Snapshot notes and cards around each call.
**Payoff:** silence where silence was ordered.
**Weirdness:** 2 🌀
**Strategies:** S37

## 4. The Family Reunion With a Stranger Named Almost Like Us
**The weird part:** a three-generation deck and tag family invites its near-namesake, then reads the invitation's fine print.
**Steps:**
1. Build `Par::Kid::Grand` beside `Parallel`, tags `med::cardio::ecg` beside `medic`.
2. Check the promises of `rename_deck`, `rename_tag`, `delete_decks`, `update_deck_options`, `set_deck_preset` and `cards_forget` one by one.
3. Compare collection-wide settings, the relatives and the stranger before and after.
**Payoff:** only relatives get cake.
**Weirdness:** 2 🌀
**Strategies:** S7, C16

## 5. The Tour Guide Who Must Not Touch the Exhibits
**The weird part:** between a change and its undo you walk through the whole museum, window tools and backup room included.
**Steps:**
1. `add_tags` on a note.
2. Call every tool that says it is read-only: the reads, `create_backup` with a real backup folder, and `gui_show`, `gui_browse`, `gui_edit_note`.
3. `undo` must still take back the tag, and nothing else may have moved.
**Payoff:** a museum with no fingerprints.
**Weirdness:** 3 🌀
**Strategies:** S1

## 6. The Rejected Postcards Between Two Snapshots
**The weird part:** you collect refusals on purpose and paste them between two real changes.
**Steps:**
1. `add_tags`, then one refused call per write tool, among them `answer_card` on a missing card and `cards_edit` with values Anki rejects.
2. After each refusal, read the undo step.
3. `undo` once; the tag must be gone.
**Payoff:** a scrapbook of polite no's.
**Weirdness:** 3 🌀
**Strategies:** S16

## 7. The Proofreader at the Anatomy Museum
**The weird part:** a spell checker is let loose on notes whose text is the coordinates of black boxes on a picture.
**Steps:**
1. `add_notes` with an image occlusion note, a `{{c1,2::...}}` cloze, `[anki:...]` tags, comments and nested clozes, due tomorrow.
2. `grammar_check_cards`: only human text may be listed.
3. `grammar_fix_words` "rect" to "react": the boxes must stay boxes.
**Payoff:** correct spelling, unmoved femurs.
**Weirdness:** 4 🌀
**Strategies:** S47

## 8. The Witness Protection Office for Settings
**The weird part:** decks, presets and note types get new identities that already belong to a neighbour.
**Steps:**
1. Rename a preset with `update_deck_options` {"name": ...} onto a sibling preset's name, its case twin and its NFD twin.
2. Do the same with `rename_deck`, `update_note_type` `new_name` and `filtered_deck`, with spaces around `::`.
3. Ask for each one by its new name and see who answers.
**Payoff:** nobody shares a passport.
**Weirdness:** 4 🌀
**Strategies:** S21, C21

## 9. The Form Filled In for Somebody Else
**The weird part:** you hand in correct forms with one box describing a different person, and see if the clerk notices.
**Steps:**
1. `update_notes` with a note's own echo, but another `note_type`; `add_notes` with a card id as deck and a deck id as note type.
2. Use a template, note and preset id where a deck, card or note id belongs.
3. Success with nothing changed is a failure.
**Payoff:** a clerk who reads the whole form.
**Weirdness:** 4 🌀
**Strategies:** S46, C20

## 10. The Manual Performed as a One-Act Play
**The weird part:** the tool descriptions are the script: every example line is spoken exactly once, in order, to one collection.
**Steps:**
1. Pull every quoted example out of `tools.specs()`.
2. Perform each with the tool it belongs to, on decks and tags named as in the examples.
3. Boo any line that errors or does something else than the script says.
**Payoff:** a standing ovation from the documentation.
**Weirdness:** 5 🌀
**Strategies:** S3
