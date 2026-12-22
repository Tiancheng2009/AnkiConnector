# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Zero Typed With a Quill
**The weird part:** every number is dictated to a scribe who writes it as a word-processor string, zero included.
**Steps:**
1. Answer one card with `answer_card`, then read it with `review_history` limit 0, "0", " 0 ", 0.0.
2. Repeat with `list_media`, `search_notes`, `search_cards`, `sql_query`, `study_stats`, `get_due_cards`, `filtered_deck`.
3. Compare each spelling's answer with the plain number's.
**Payoff:** a scribe who can be trusted with nothing.
**Weirdness:** 1 🌀
**Strategies:** S4

## 2. The Ticket Stub Museum
**The weird part:** you collect undo steps as museum pieces and walk the exhibition backwards, then forwards again.
**Steps:**
1. Run 14 writes (`add_tags`, `rename_tag`, `cards_flag`, `cards_move`, `rename_deck`, `filtered_deck`, ...), a stub each.
2. `undo` one at a time; the tag, flag, deck and note snapshot must match the exhibit before that write.
3. Glance at another deck with `get_due_cards` in the middle and check the redo label with `collection_info`.
**Payoff:** a museum with exactly one stub per event.
**Weirdness:** 2 🌀
**Strategies:** S22

## 3. The Yes/No Vending Machine
**The weird part:** the machine takes only "yes" and "no" where it asks for coins.
**Steps:**
1. Give `true`/`false` as `limit`, `offset`, `seconds`, `days`, `start`, `step`, `flag`, `rating`, `order`.
2. Put `true` in deck option numbers, `cards_edit` values, `field_map`, `reposition`, note fields and tags.
3. Read back what was stored.
**Payoff:** a list of slots that swallow a yes.
**Weirdness:** 2 🌀
**Strategies:** C27

## 4. The Letter From a Mac
**The weird part:** you look for your own decks using their names copied from a Mac's file list, where é is two characters.
**Steps:**
1. Make deck "Café", tag "café::menu", tag "Straße", file "été.txt".
2. Copy each name in decomposed form (NFD) into `list_decks` filter, `list_tags` filter, `list_media` pattern, with and without `*`.
3. Compare with `rename_deck`, `remove_tags`, `get_media`, which take that spelling.
**Payoff:** the café finds itself on the map.
**Weirdness:** 2 🌀
**Strategies:** S4

## 5. The Eviction Notice for the Study Room
**The weird part:** you serve a demolition notice on a room whose furniture is all borrowed.
**Steps:**
1. `filtered_deck` "Cram" borrows every card of "Bio".
2. `delete_decks` ["Cram"], then ["Bio"], then both; read the Allow/Deny prompt each time and Deny.
3. Allow the first and count the cards left; compare with the prompt's words and `cards_deleted`.
4. `list_media` in a media folder with a subfolder in it: "List files", says the sign.
**Payoff:** the notice says what the bulldozer does.
**Weirdness:** 3 🌀
**Strategies:** S7 (drawn as C4, its old number)

## 6. The Seismograph and the Unsigned Form
**The weird part:** forms go out with every optional box marked "null" while a needle watches the schema stamp.
**Steps:**
1. For every tool, list the optional arguments in its schema and the keys its handler reads.
2. Call it once with them left out and once with each set to null, on twin collections.
3. Compare results and `select scm from col` before and after.
**Payoff:** an empty box that really means nothing.
**Weirdness:** 3 🌀
**Strategies:** S26, C31

## 7. The Margin Notes in the Database
**The weird part:** you annotate your SQL like a novel and fact-check it against Anki's own card info.
**Steps:**
1. `sql_query` with a trailing `-- note`, a `/* note */`, and `WITH` queries carrying both.
2. Cards in four states: read `ivl`, `reps`, `due` by SQL, by `get_cards` and by `col.card_stats_data`.
3. Compare, and check `undo` still offers the write made before.
**Payoff:** a query that survives its own footnotes.
**Weirdness:** 3 🌀
**Strategies:** S32, S42

## 8. The Attribute Costume Party
**The weird part:** you hand `cards_edit` words that are on the guest list for the wrong reason.
**Steps:**
1. The schema says {attribute: value}. Try `user_flag`, `question`, `answer`, `note`, `id`, `col` next to `flags`, `ivl`, `due`.
2. After each, read the card's row and every other card's row.
3. Break the other promises too: `action` and `screen` words, missing required keys.
**Payoff:** nobody dances under a borrowed name.
**Weirdness:** 4 🌀
**Strategies:** S30

## 9. The Night Watchman's Second Lantern
**The weird part:** only the second item in every batch is rotten, and the watchman checks after everybody has gone home.
**Steps:**
1. `update_notes`, `update_note_type`, `note_type_fields`, `set_deck_preset`, `delete_decks`, `cards_edit` with a good first and a bad second item.
2. Send `update_notes` two good items whose second has `tags: null`.
3. Close and reopen the collection; compare every note, card, deck and note type with the snapshot.
**Payoff:** the first lantern can't hide what the second one shows.
**Weirdness:** 4 🌀
**Strategies:** S11, S33

## 10. The Spelling Bee Held in Hindi, Thai and Broken Accents
**The weird part:** a proofreader who only knows A to Z corrects words whose vowels hang under and over the letters.
**Steps:**
1. Turn on the grammar check; notes due tomorrow hold "कमी है", "naïev pérson" and a field named "Größe".
2. `grammar_fix_words`: "कम" -> "कन" (which is only the front part of "कमी"), accented words and the field name typed as NFD, the note id as text.
3. Reload the notes after closing and reopening the collection; only whole words may have changed.
**Payoff:** no vowel left orphaned.
**Weirdness:** 5 🌀
**Strategies:** S4, S11
