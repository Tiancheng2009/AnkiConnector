# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Shouting Deck Census
**The weird part:** you "create" every deck a second time in ALL CAPS, lower case and with stray spaces, to see which twins Anki merges.
**Steps:**
1. `create_deck` "Spanish", then `create_deck` "spanish", "  Spanish  " and "A::::B".
2. Compare each returned `name` with `list_decks`.
3. `rename_deck` "spanish" -> "SPANISH" using a string deck id.
4. Read the census aloud: one deck, four spellings.
**Payoff:** you learn which spellings are the same deck to Anki.
**Weirdness:** 🌀🌀
**Strategies:** C7, S4

## 2. Fine-Print Inspector
**The weird part:** you treat a tool description like a contract and sue it, clause by clause.
**Steps:**
1. Read `change_note_type`'s description: "all must share one note type", "mapping fields by name".
2. Add one Basic note and one Cloze note.
3. Call `change_note_type` with both notes at once to "Basic (type in the answer)".
4. `get_notes` both and check which fields went where.
**Payoff:** you find out whether the fine print is enforced or just hoped for.
**Weirdness:** 🌀🌀
**Strategies:** C4

## 3. Description Karaoke
**The weird part:** you sing every example in the tool descriptions back to the tools, word for word.
**Steps:**
1. `create_deck` "Languages::Spanish", then `rename_deck` it to "Spanish".
2. `cards_set_due` with "10!" and "3-7"; `cards_edit` with {"factor": 2500, "ivl": 30}.
3. `update_deck_options` with the documented `new`/`rev` perDay example.
4. `search_notes`/`search_cards`/`list_tags`/`list_media` with their own example strings.
**Payoff:** a karaoke score: how many examples work as printed.
**Weirdness:** 🌀
**Strategies:** S3

## 4. Note Type Photocopier
**The weird part:** you press "create note type" twice with the same name, like a photocopier with a sticky button.
**Steps:**
1. `create_note_type` "Twin" with fields A, B and one template.
2. Call it again with exactly the same arguments.
3. Call it once more as "basic" (a case twin of Basic).
4. `list_note_types` and compare with each returned `name`.
**Payoff:** you know which copy each returned name really points at.
**Weirdness:** 🌀🌀🌀
**Strategies:** S6

## 5. Media Escape Room
**The weird part:** you try to smuggle files in and out of the media folder with path-shaped names.
**Steps:**
1. `store_media` "../evil.png" and "sub/x.png".
2. `delete_media` "../victim.txt", "../collection.anki2", "./a.png" and the same name twice.
3. `get_media` "../collection.anki2".
4. Compare each tool's report with what is really in the folder and the trash.
**Payoff:** proof that nothing escapes, and that the receipts are honest.
**Weirdness:** 🌀🌀🌀
**Strategies:** C4

## 6. Field Name Whisper
**The weird part:** you whisper every field name in lower case and see who still hears you.
**Steps:**
1. Add two Basic notes with the same Front.
2. `find_duplicates` with field "front" and "Front".
3. `find_replace` with field "front"; `search_notes` with fields ["front"].
4. Compare against the documented examples.
**Payoff:** you learn which tools care about field-name case.
**Weirdness:** 🌀🌀
**Strategies:** C7, S3

## 7. Reposition Zero Gravity
**The weird part:** you reposition new cards with a step of zero and a negative start, so they float in the same spot.
**Steps:**
1. Snapshot every new card (due, queue).
2. `cards_reposition` one card with start -1; two cards with start 5, step 0.
3. Snapshot again and diff the cards you did not name.
**Payoff:** you see whether bystander cards drift.
**Weirdness:** 🌀🌀🌀
**Strategies:** C5, S5

## 8. Tag Case Flip-Flop
**The weird part:** you flip a tag's case back and forth like a light switch.
**Steps:**
1. Tag notes "Bio" and "bio::sub".
2. `rename_tag` "Bio" -> "bio", then back.
3. `remove_tags` "BIO" from one note.
4. `list_tags` with counts.
**Payoff:** the tag list ends exactly where it started, or you learn why not.
**Weirdness:** 🌀🌀
**Strategies:** S6

## 9. Filtered Doppelgänger
**The weird part:** you build a filtered deck that has the same name as a normal deck, give or take capitals.
**Steps:**
1. Make a normal deck "Bio" with cards.
2. `filtered_deck` named "bio" searching deck:Bio.
3. `filtered_deck` "Cram", then again as "cram" with limit 1.
4. Snapshot cards before and after.
**Payoff:** you see whether a look-alike name updates, renames or collides.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** C7, C5

## 10. Preset Echo
**The weird part:** you shout a preset's name into a canyon twice, once in the wrong case, and count the echoes.
**Steps:**
1. `set_deck_preset` deck Bio to "default" (the built-in is "Default").
2. Call it again with the same arguments.
3. `get_deck_options` and list all presets.
4. `create_deck` "Café" and again with the decomposed (NFD) spelling of "Café".
**Payoff:** you count how many presets and decks your echoes created.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S6, C7
