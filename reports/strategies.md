# Bug-finding strategies for the daily weird-workflow runs

A running list of the ways of checking the MCP tools that have found real bugs, or are being tried. Each daily run
reads this file, uses these strategies in its checks, and updates it (see "How to update this file" at the end).

What we learned so far: how weird a workflow is does not predict whether it finds a bug (the first four bugs came from
workflows scored 1, 3, 5 and 5 🌀). What matters is the check: one or two tools called on tidy data found nothing in
36 of 40 workflows.

## Proven strategies (each has found at least one real bug)

### S1. Read between write and undo
Make a write, call a read-only tool, then confirm the write can still be undone and nothing else changed (undo status,
note/card `mod` times, the collection's modified flag).
- How to apply: for every read-only tool a workflow uses, sandwich it between a write and `undo`.
- Found: `sql_query` silently erased Anki's undo history (a `pragma` around every query). Serious. Workflow
  "Cemetery Tour", 2026-11-08, fix `9ee77cb`.
- Near miss: "Undo Tightrope" (2026-11-05) chained writes then undid them, but had no read in between, so it passed.
  - 2026-11-09: Revlog Echo Chamber -> nothing (all 18 read tools leave undo and mod times alone).
  - 2026-11-12: Undo Through the Media Fog -> found `get_due_cards` for another deck left two "Select Deck" undo steps (undo switched decks instead of undoing the write), fix `cd1c5c2`; and `sql_query` WITH queries still cleared the undo history, fix `245a0d5`.
  - 2026-11-14: Flag, Peek, Unflag -> nothing (9 read tools between `cards_flag` and `undo`).
  - 2026-11-15: Undo Receipt Printer -> nothing (11 read tools between `add_tags` and `undo`).
  - 2026-11-18: Answer, Rewind, Answer -> found `get_due_cards` for another deck failed with "target undo op not found" after any `undo` (Anki's last_step grows on undo), fix `3310a24`; and see C12.
  - 2026-11-19: Peek Twice Between Writes -> nothing (16 reads with doubled ids keep undo and rows; `check_media` clears undo like Anki's own Check Media, and is declared a write).
  - 2026-11-20: Stats Between Breaths, Filtered Peek-a-Boo -> nothing (15 reads, field-name twins and a filtered deck keep undo and the current deck).
  - 2026-11-21: The Study Room That Never Opened -> found `filtered_deck` matching no cards wiped Anki's whole undo history (any op Anki itself refuses discards it), fix `a8bebec`. Peek at the Shelf With a Negative Ruler -> nothing on undo (see S5).
  - 2026-11-28: Odometer Between Writes -> nothing (30 reads and refused calls with 10**30 keep the probe write as the undo step).
  - 2026-11-29: Peek at the Note Types Between Writes -> nothing (16 reads, incl. filtered-deck reads, keep the probe write as the undo step and every card `mod`).
  - 2026-12-24: The Tour Guide Who Must Not Touch the Exhibits -> nothing fixed (21 read-only tools, incl. `create_backup` with a real folder, keep undo and all rows). `gui_show` with
    a deck leaves Anki's own "Select Deck" undo step, as a click on the deck does; `undo` names it in its reply (left).

### S2. Awkward but legal names
Use deck, tag, field, note type and media names containing `_ * \ " ::`, spaces, leading/trailing spaces and emoji,
especially anywhere a name is put into an Anki search.
- How to apply: give the test collection at least one awkward name for every kind of name the workflow touches.
- Found: `list_tags` with counts treated `_`/`*` as wildcards (wrong counts) and crashed on `\` or `"`. Moderate.
  Workflow "Tag Compost Heap", 2026-11-06, fix `60fdf70`.
  - 2026-11-09: Glob Lantern, Deck Rename Boomerang, Backslash Cabaret -> nothing.
  - 2026-11-10: Tag Emoji Quarantine, Deck Name Postcards, Field-Name Poetry Slam -> nothing (Anki splits tags on spaces itself).
  - 2026-11-12: Ghost Card Roll Call, Asterisk Study Hall -> nothing (decks named `Hall_*`, `Hall "quoted"`, `Hall\back` work in every deck tool).
  - 2026-11-15: Emoji Preset Pageant -> nothing (emoji/`_*`/`"`/`\` preset and deck names work).
  - 2026-11-17: Blank Name Séance, Media With Punctuation -> nothing (Anki cleans media names itself and `store_media` returns the stored name; `list_media` glob doesn't NFC-fold or match case like `get_media`: left, minor).
  - 2026-11-18: Emoji Media Cuckoo Clock -> nothing (emoji, `&`, `'`, `%20`, é names store/get/list fine).
  - 2026-11-19: Whitespace Cartographer -> with S17 found `rename_tag` blank (see S17). Asterisk Assembly Line -> nothing. Filtered Deck as Mailbox -> with S18 found 2 bugs (see S18).
  - 2026-11-21: Note Type by Badge Number -> with S9 found a note type id as " <id> " or <id>.0 was "not found" (deck ids accept both), fix `62eaf62`. Media Lint Roller -> nothing.
  - 2026-11-22: Kärtchen Twins -> with S9 found NFD/spaced template twins added "Kärtchen+", NFD field twin added "Größe+", NFD note type name "not found", fix `66ecda9`.
  - 2026-11-29: Tag Salad Spinner -> nothing (tags `a_b`, `a*b`, `a\b`, `a"b` rename/remove/count only themselves; `axb` untouched).

### S3. Documented examples, word for word
Run every example given in the descriptions of the tools a workflow uses, exactly as written.
- How to apply: grep the tool's description in `tools.py` for examples (`e.g.`, quoted values) and run each once.
- Found: `search_cards` `order` failed for every value, including its own examples ("order by" was sent twice).
  Moderate. Workflow "Leech Obituary Column", 2026-11-05, fix `8b24fd8`.
  - 2026-11-09: Glob Lantern, Prophecy Reader -> nothing.
  - 2026-11-11: Description Karaoke, Field Name Whisper -> nothing.
  - 2026-11-13: Example Recital Night, Glob Choir Practice -> nothing.
  - 2026-11-17: One Card, Three Spellings -> nothing (`search_cards` order examples work; other words fail with Anki's own SQL error).
  - 2026-11-18: Half-Built Duo Deck -> nothing (bad `search2` leaves no ghost deck).
  - 2026-11-19: Recite the Examples to a Twin -> nothing.
  - 2026-11-20: Reading the Manual to a Twin -> nothing (`cards_set_due` ' 5 ' fails with Anki's InvalidInput: left).
  - 2026-11-28: Read the Fine Print to the Media Drawer -> nothing.
  - 2026-11-29: Reading the Manual to the Due Queue -> nothing (every example in the read/stats/card tool descriptions works).
  - 2026-12-07: The Flag Semaphore Stress Test (with S27) -> nothing from the examples (flags 0-7 work); see S27.
  - 2026-12-24: The Manual Performed as a One-Act Play -> nothing (28 example calls).

### S4. Inputs in other apps' shapes
Send ids as strings, booleans as `"true"`/`"false"`, numbers as strings, empty lists, and leave optional fields out;
expect the same handling as sibling tools.
- How to apply: for each id or flag argument, repeat one call with the alternative shape and compare with a sibling tool.
- Found: `grammar_fix_words` refused a string note id with the wrong reason ("no card due tomorrow"). Minor.
  Workflow "Typo Hunt Night", 2026-11-07, fix `1b1d6d9`.
  - 2026-11-09: String-Typed Sorting Hat -> nothing (see false alarms).
  - 2026-11-10: Stringly Typed Telegram -> nothing (string ids/flag/rating all accepted).
  - 2026-11-11: Shouting Deck Census -> nothing (string deck ids accepted everywhere tried).
  - 2026-11-12: Telegraph Flag Ping-Pong -> nothing. Template Name Boomerang -> found `add_notes`/`update_notes` split `tags: "exam"` into tags e, x, a, m, fix `50c78ef`.
  - 2026-11-13: Pager-Code Review Session -> nothing. Chapter Numbers as Deck Names -> with S9, found deck "1" resolved to Default (see S9).
  - 2026-11-14: Empty Suitcase Preset Swap -> found `set_deck_preset` with `decks: []` and a new preset crashed (IndexError), fix `984d8ae`. Stringly Filtered Detour -> nothing.
  - 2026-11-15: Floating-Point Note Ledger -> with S12, found `update_notes` with one note's id as 123.0 and " 123" lost the first update, fix `4fdb4fd`.
  - 2026-11-17: Stringly Typed Study Stats -> found `study_stats` days "0" gave an empty window while 0 gave 1 day, and negative days gave nothing, fix `0d64a1e`. Cloze Telegram in Numbers -> found, see S15.
  - 2026-11-18: Stringly Typed Cinema -> nothing (string ids/limits/days accepted; "123.0" as a string isn't, left).
  - 2026-11-19: Stringly Reverse Gear -> found `cards_move`/`add_notes` with a stale numeric deck id created a deck named "1700000000000" and moved the cards there, fix `9ac5c07`.
  - 2026-11-20: Phone-Keypad Deck Names -> with S9, found `cards_move`/`add_notes` deck " <id>" (id with spaces) created a deck named "<id>" and full-width "１" picked Default, fix `9117ebb`.
  - 2026-11-23: Stringly Typed Pendulum -> nothing (string flags/ratings/ids/limits accepted everywhere; rating "3.0" fails with a raw ValueError: left, typed integer).
  - 2026-11-28: Empty Suitcase Parade -> see S24 (empty lists).
  - 2026-12-22: The Letter From a Mac -> found `list_decks`/`list_tags` filter and `list_media` pattern in NFD (a name copied from a Mac) matched nothing, and `list_tags` missed ß/SS twins, fix `1fd835c`.
  - 2026-12-22: The Zero Typed With a Quill -> found `review_history` limit "0" gave no entries while 0 gives the default 500, fix `83a0f9a` (`list_media` "0" too; `get_due_cards`/`filtered_deck` "0" are refused plainly: left).
  - 2026-12-22: The Spelling Bee Held in Hindi, Thai and Broken Accents -> see S44.
  - 2026-12-23: The Immigrant From Another Add-on -> found unknown keys ignored, see S46. The Search Party Sent Out With a Blank Map -> nothing.
  - 2026-12-28: The Letter Addressed to Someone Who Was Never Born (with C41) -> nothing new (a deck or preset id of an undone object, sent as text, makes one named after the number: listed).
  - 2026-12-30: The Taxi Driver Who Only Takes Addresses by Barcode (with S23) -> nothing.

### S5. Boundary values
`limit`/`offset` of 0, -1, huge numbers and past-the-end; `days: "0"`, negative days, empty strings, a single space
as a query; empty `fields`/`tags`/`card_ids` lists.
- Found / tried:
  - 2026-11-09: Revlog Echo Chamber, String-Typed Sorting Hat -> found `search_notes`/`search_cards` limit 0 returned 50, not all as documented, fix `4c456ec`.
  - 2026-11-10: Deck Name Postcards, Boundary Bakery -> found negative `offset` in search_notes/search_cards counted from the end, fix `b1b9e20`. (`get_due_cards` limit 0 gives 10: left, ambiguous.)
  - 2026-11-11: Reposition Zero Gravity -> nothing (`cards_reposition` start -1 is refused by Anki).

  - 2026-11-17: Bystander Boundary Walk -> nothing (set_due/reposition/get_due_cards at 0, -1, huge touch only what they name).
  - 2026-11-23: Zero-Day Boomerang -> nothing (`review_history` limit -1 is all; offset 10**12 returns none).
  - 2026-11-18: Sleeping Card Hotel, Exact Change Cashier -> found `answer_card` seconds -1 or 10**9 failed with Anki's bare "Value out of range", fix `5560830`.
  - 2026-11-21: The Last Row Always Leaves, Peek at the Shelf With a Negative Ruler -> found `sql_query`/`list_media` limit -1 dropped the last row/file, fixes `5cbccea`, `0397ea1`. The Infinite Cram Session -> found `filtered_deck` limit 10**10 gave a bare "Value out of range" (Anki's window allows 1-99999), fix `8d31536`.
  - 2026-11-27: Deepest Grandchild Limits -> nothing (perDay -1/10**6 refused clearly; filtered limit 1/99999 work, 100000 refused).
  - 2026-11-30: Receipt for the Zero Day, Edge-of-the-Map Deck With a Wobbly Slash -> nothing (set_due "0"/"0!", reposition start 0 step 0, perDay 0, filtered limit 0, 1- and 300-letter deck names all behave).
  - 2026-12-06: The Honest Till for Doubled Ids -> nothing on counts; the single-space query came out of C33 (found `delete_notes` query " " deleted all notes, fix `0aee7bc`).
  - 2026-12-09: The Page-Turner With a Blank Bookmark -> found `study_stats` query " " failed with a raw SearchError (its card counts searched "( )"), fix `95b8591`. The Stranger's Passport at the Zero Gate -> nothing.
  - 2026-12-29: The Elephant Census -> nothing (80,000 cards by ids and by search in 18 calls, the last page, undo: all work, none over 3 s).

### S6. Repeat and reverse
Call a write twice in a row (idempotence: the second call should change nothing or say so), and call its opposite
(bury/unbury, suspend/unsuspend, rename back, add/remove tags) to check you end exactly where you started.
- Found / tried:
  - 2026-11-09: Pendulum Suspender, Tag Ping-Pong, Deck Rename Boomerang -> found `cards_bury` bury=false unsuspended suspended cards and `cards_suspend` suspend=false unburied buried ones, fix `971e1c9`.
  - 2026-11-10: Rename Boomerang Mk II, Snapshot Detective -> nothing.
  - 2026-11-11: Note Type Photocopier -> found `create_note_type` with a taken name returned the requested name, not Anki's "Twin-67fd3", fix `9affb6d`. Tag Case Flip-Flop, Preset Echo -> nothing.
  - 2026-11-12: Template Name Boomerang -> found `update_note_type` repeating a template rename added a new template (a card for every note), fix `0996e1f`. Telegraph Flag Ping-Pong -> nothing.
  - 2026-11-14: Field Add Echo Chamber -> found `note_type_fields` adding a field twice (or "back" next to "Back", or renaming onto another field's name) saved "Extra2+"/"FRONT+", fix `9dc6a84`.
  - 2026-11-15: Tag Yo-Yo With Fine Print, Template Rename Relay -> nothing.
  - 2026-11-17: Do It Twice Housekeeping -> nothing (rebuild/empty/clear_unused_tags/delete twice are safe).
  - 2026-11-18: Answer, Rewind, Answer -> nothing (answer, undo, answer again keeps revlog and card in step).
  - 2026-11-19: The Boomerang Shelf, Stringly Reverse Gear -> nothing (`cards_reposition` step 0 is read as 1: left, minor).
  - 2026-11-23: Zero-Day Boomerang, Stringly Typed Pendulum -> nothing (set_due "0"/forget twice change nothing more; rename by "<id>" and " <id> " returns home).
  - 2026-11-24: Umlaut Tag Boomerang, Field Musical Chairs Return Trip -> nothing (NFD tag added/removed as one NFC tag; field reposition and a Front/Back swap done twice return home).
  - 2026-11-27: Rename There and Back With a Twin -> nothing.
  - 2026-12-02: The Hiccup Handshake (with S25) -> nothing (the same refresh token twice works within the grace window, as designed).
  - 2026-12-26: The Commuter Who Is Counted at Both Stations (with C43) -> nothing (11 there-and-back pairs, each done twice, end at home; only the tag list keeps an unused tag, and a rebuild reshuffles: Anki's own).
  - 2026-12-28: The Season Ticket for Seventeen Return Trips -> see S21.
  - 2026-12-31: The Echo That Must Come Back Without an Accent (with S13) -> nothing (13 echoes, each sent back twice).

### S7. Description versus behaviour (was C4)
Read a tool's description and check each promise in it on purpose: return fields named, defaults stated
("default 50"), "created if missing", "children are renamed too", "one undo step", "refused unless ...".
- Found / tried:
  - 2026-11-09: Filtered Deck Haunting -> nothing.
  - 2026-11-10: Promise Audit, Rename Boomerang Mk II, Field-Name Poetry Slam -> found `delete_media` reported `trashed` for files that did not exist, fix `4e2d7c8`.
  - 2026-11-11: Fine-Print Inspector -> found `change_note_type` with notes of two note types mapped the Cloze note's fields by position into Basic's (description: "all must share one note type"), fix `da6e70e`. Serious.
  - 2026-11-11: Media Escape Room -> found `delete_media` counted a name given twice as 2 and "../x" as trashed (nothing moved), fix `fdab920`.
  - 2026-11-12: Amnesia With a Diary, Fine Print Batch Party -> nothing (`cards_forget` keeps reps/lapses/flag by default as described).
  - 2026-11-13: The Double-Booked Note -> found `update_notes` with two updates for one note saved the second over the first ("only listed fields change"), fix `e23c7aa`. Defaults Detective -> nothing.
  - 2026-11-14: Shuffle Without Neighbours -> nothing (`cards_reposition` touches only what it says).
  - 2026-11-15: Undo Receipt Printer, Tag Yo-Yo With Fine Print -> nothing.
  - 2026-11-24: The Field Name From a Scanned Worksheet -> found `add_notes`/`update_notes` refused a field key in NFD ("'Größe' not in note type (has ['Größe'])") while sibling tools accept it, fix `14df102`.
  - 2026-11-25: Description Auditor -> nothing.
  - 2026-11-26: Honest Receipt From the Tag Shelf -> nothing.
  - 2026-11-30: Reading the Manual to the Grammar Desk -> nothing (clear_unused_tags, list_tags counts, find_duplicates, count, study_stats do what they say).
  - 2026-12-02: The Fine-Print Deck Census -> nothing (`list_decks` total_cards counts children). The Quiet Sync Detector -> found `update_note_type` sort_field forced a full sync without confirm_full_sync (the description lists it as a normal edit), fix `7012737`; see S26.
  - 2026-12-10: The Moving Company's Inventory Slip (with C31) -> found `change_note_type`'s Allow/Deny prompt listed the wrong fields as "emptied": field_map {"front": "Front", "back": "Back"} said Front and Back would be emptied (nothing was), and {"Back": null} or "" didn't mention Back (which was emptied). The prompt now maps fields exactly as the tool does, fix `63309c4`.
  - 2026-12-21: The Contract Lawyer at the Review Log -> found `review_history` ("ease/difficulty factor") showed an FSRS review's difficulty (revlog factor 100-1100, which Anki's card info shows as "D:42%") as `ease` 0.516; now `difficulty` 0-1, fix `8970e39`.
  - 2026-12-22: The Eviction Notice for the Study Room -> found the `delete_decks` prompt for a filtered deck said its borrowed cards would be deleted (they go home), fix `8a38f14`; and `list_media` ("List files") listed subfolders, fix `b800c75`.
  - 2026-12-24: The Family Reunion With a Stranger Named Almost Like Us (with C16) -> nothing.
  - 2026-12-25: The Night Shift That Studies at a Quarter to Two (with C51) -> nothing.

### S8. Count versus reality (was C6)
Compare each count a write tool returns (`trashed`, `notes_changed`, `moved`, `deleted_notes`) with what actually changed, using inputs that match nothing, duplicates and nonexistent names.
- How to apply: call the tool with one real and one bogus target; the count must equal the real ones.
- Found / tried:
  - 2026-11-10: Promise Audit -> found `delete_media` counted a missing file as trashed, fix `4e2d7c8`.
  - 2026-11-11: (applied inside Media Escape Room) -> same family: duplicate and `../` names counted, fix `fdab920`.
  - 2026-11-12: Ghost Card Roll Call, One Rotten Apple Harvest -> found every card/note bulk tool counted unknown ids (`cards_move` "moved: 4" for 3 cards, `delete_notes` "deleted_notes: 2" for 1), fix `7b22c5a`.
  - 2026-11-13: Graveyard Shift Census -> found `delete_decks` ["Bio", "bio"] reported 2 deleted decks for one, fix `da4a6ee`.
  - 2026-11-14: Tag Ledger Audit -> nothing.
  - 2026-11-15: Preset Nickname Census -> nothing (see false alarms).
  - 2026-11-17: The Honest Receipt Printer -> nothing new; Filtered Deck Detour Roulette -> `cards_reposition` said "repositioned: 1" for a review card Anki did not move (count now Anki's, fix `07bc702`).
  - 2026-11-18: Exact Change Cashier -> nothing (counts for no-match queries are 0; `cards_move` to a new deck with no cards still creates the deck: left).
  - 2026-11-21: Media Lint Roller -> nothing (see false alarms).
  - 2026-11-24: Zero-Width Study Room -> nothing (`cards_flag` on a no-match query counts 0).
  - 2026-11-26: Honest Receipt From the Tag Shelf -> nothing (`rename_tag` onto itself says notes_changed 4: Anki's own count; left).
  - 2026-11-27: Roll Call of Twins, Honest Receipt From the Review Desk -> nothing.
  - 2026-12-02: The Honest Till After Closing Time (with S11) -> nothing (counts are cards targeted; queue/flag survive a close and reopen).
  - 2026-12-25: The Census Taker Who Counts the Moved-Out (with S31) -> nothing (36 note type pairs, `delete_decks` with a filtered child; see false alarms for a reused card id).

### S9. Look-alike names (new 2026-11-11)
Pass a name that Anki treats as the same as an existing one but Python doesn't: other case ("spanish" for "Spanish"),
decomposed Unicode (NFD "café"), stray spaces, `A::::B`, and path-shaped names (`../x`, `./x`, `sub/x`). Then check
the name each tool reports back and whether it found the same object Anki would.
- How to apply: for every name a workflow passes, add one look-alike twin and compare the result with `list_*`.
- Found:
  - 2026-11-11: Shouting Deck Census -> found `create_deck` echoed the requested name ("spanish", "A::::B") instead of the real deck's, fix `7a43a5b`.
  - 2026-11-11: Filtered Doppelgänger -> found `filtered_deck` "bio" with a normal deck "Bio" failed with a bare "not filtered", fix `d1de479`.
  - 2026-11-11: Preset Echo (NFD twin applied to media names too) -> found `get_media`/`delete_media` could not find a file by the NFD name `store_media` was given, fix `5dc8b50`. Field Name Whisper -> nothing.
  - 2026-11-12: Note Type Nicknames -> found `update_note_type` took template "card 1" as a new template ("card 1+") instead of "Card 1", fix `12ef7d1`; and `sort_field: "back"` failed with a bare ValueError, fix `35c26bc`.
  - 2026-11-13: Chapter Numbers as Deck Names -> found a deck named "1" resolved to Default (id 1): `rename_deck` "1" renamed Default, fix `75154f4`. Lowercase Migration Map -> found `change_note_type` field_map {"front": "Front"} (or a typo) emptied every field and reported success, fix `2f587a3`. Name Echo Chamber -> nothing.
  - 2026-11-14: Accent Hunt Tag Sweep -> found `rename_tag`/`remove_tags` (and `update_notes` remove_tags) did nothing for a tag typed in NFD ("café" as e + accent) while reporting success, fix `9d76c06`. Field Twin Census -> nothing new (`find_replace`/`find_duplicates` match "front" like Anki).
  - 2026-11-19: The Accent That Joined a Study Group, Recite the Examples to a Twin -> nothing (`filtered_deck` "cram " updates "Cram" and renames it "cram": left).
  - 2026-11-20: Phone-Keypad Deck Names -> found "１" (full-width digit) read as deck id 1 (same fix as S4, `9117ebb`). Reading the Manual to a Twin -> nothing.
  - 2026-11-21: Note Type by Badge Number -> found spaced/float note type ids not found (see S2, `62eaf62`).
  - 2026-11-22: Kärtchen Twins -> found NFD twins in note type tools (see S2, `66ecda9`). Nested Study Room -> nothing new on twins (`filtered_deck` "cram" renames "Cram": left).
  - 2026-11-24: Größe Duplicate Patrol -> found `find_duplicates` with the field named in NFD failed with Anki's bare KeyError, fix `30df73e`. Umlaut Tag Boomerang -> nothing.
  - 2026-11-27: Roll Call of Twins -> nothing.
  - 2026-11-29: Note Type Name Twins at the Delete Desk -> nothing ("GRÖSSE karte" finds/deletes "Größe Karte" like Anki; a trailing space is a clear "not found").
  - 2026-12-02: The Pen Pal With Bad Handwriting (with C26) -> nothing (twins plus a None/list/dict deck are refused whole).
  - 2026-12-04: Café Card Look-Alike Contest -> found `find_duplicates` field "GRÖSSE"/"grösse" for "Größe" crashed with a bare KeyError (Anki's search folds ß, its `find_dupes` uses lower()), fix `4eafb38`.
  - 2026-12-14: The Twin Deck at the Zero Gate (with S5) -> nothing (NFD/case/space twins of Café, ΟΔΟΣ, Straße::Kid give the same due/options results at limits 0, -1, 1, 10**10).
  - 2026-12-23: The Interpreter at the Card-Type Border -> found `change_note_type` refused a `field_map` typed in NFD ("has no field named Größe (has Größe)"), fix `311ec6c`.
  - 2027-01-01: The Tailor Who Measures Everyone Five Times (with S29) -> nothing (a field twin in another case or with spaces is refused by name, with the fields there are; `search_notes` `fields` with an unknown name returns empty fields: left).

### S10. One bad apple in a batch (was C7, new 2026-11-12)
Give a batch or multi-part call one invalid item after valid ones (an unknown id, a missing template/field after a
rename, a duplicated id), then check: the error is clear, *nothing* was applied, and nothing half-applied shows up
later (make an unrelated write afterwards and re-read from a fresh cache, e.g. `col.models._clear_cache()`).
- How to apply: for each list or multi-part argument, put one bad item last and one bad item in the middle.
- Found:
  - 2026-11-12: Fine Print Batch Party -> found `update_note_type`/`note_type_fields` edited Anki's cached note type before refusing, so the next CSS edit saved the refused field/note type rename, fix `dd674a7`. Serious.
  - 2026-11-12: One Rotten Apple Harvest -> unknown ids made unsuspend/unbury/`cards_edit`/`change_note_type` report a corrupt database and a repeated id crashed (same fix as S8, `7b22c5a`).
  - 2026-11-14: Field Add Echo Chamber -> nothing (refused `note_type_fields`/`update_notes`/`cards_edit`/`filtered_deck` batches leave nothing behind).
  - 2026-11-15: Rotten Field in the Basket -> nothing.
  - 2026-11-18: Half-Built Duo Deck -> nothing.
  - 2026-11-19: Asterisk Assembly Line -> nothing (refused notes leave no decks; other batches refuse whole).
  - 2026-11-21: Musical Chairs for Fields -> with C17 found `note_type_fields` reposition -1/9 applied silently (Python insert semantics), fix `01bf6a0`. The Study Room That Never Opened -> see S1.
  - 2026-11-27: One Rotten Label in the Tag Bag -> with C15 found a refused `store_media`/`delete_media` left its empty undo step, see S22.
  - 2026-11-28: Half-Stamped Passport -> nothing (`add_notes` reports each note's own result by design; refused notes create no decks).
  - 2026-11-29: Half-Eaten Grammar Sandwich -> found `grammar_fix_words` with a fix whose field/note_id was a list or an entry that was not an object crashed the whole batch with a raw TypeError/AttributeError (the other fixes neither applied nor reported); now refused per fix, fix `75ef29a`.
  - 2026-12-25: The Relay Race With One Rubber Baton (with S15) -> nothing half-applied (19 tools x 8 bad second items; raw errors only as listed under S15).
  - 2026-12-27: The Choir With One Tone-Deaf Singer -> nothing half-applied (10 calls with one impossible item).

### S11. Reload and compare (was C8, new 2026-11-12)
After a call (successful or refused), drop Anki's Python-side caches or re-read from the backend and compare what is
stored with what the tool returned or was asked to store. Catches cached objects saved later, and values Anki
silently replaces.
- How to apply: after each note type/deck option call, `col.models._clear_cache()` and re-read with `get_note_type`/`get_deck_options`; compare every requested value.
- Found / tried:
  - 2026-11-12: Fine Print Batch Party -> helped confirm S10's bug (`dd674a7`); nothing on its own.
  - 2026-11-13: Options Séance With a Mirror -> found `update_deck_options` {"new": {"perDay": "30"}} stored 0 and {"delays": "1 10"} stored [] while reporting "updated", fix `aabe4b9`.
  - 2026-11-14: Preset Photocopy Return -> with S13, found `update_deck_options` {"id": <other preset>} overwrote that other preset and said "Nothing was changed", fix `ffe5bb2`.
  - 2026-11-15: Template Rename Relay -> nothing (rename there and back keeps one template after a cache drop).
  - 2026-11-18: Regex Mirror Hall, Answer, Rewind, Answer -> nothing new (card and revlog match after reload).
  - 2026-11-24: Rename, Forget, Reread -> nothing (template rename survives a cache drop).
  - 2026-11-25: Cram Deck Replay -> nothing (card details identical after closing and reopening the collection).
  - 2026-11-26: Mirror After Reboot, Twin Decks Reloaded, Reboot After the Edge of the Map -> nothing.
  - 2026-12-02: The Honest Till After Closing Time -> nothing.
  - 2026-12-22: The Night Watchman's Second Lantern, The Spelling Bee Held in Hindi, Thai and Broken Accents -> nothing on its own (all state identical after a reopen).
  - 2026-12-31: The House Sitter Who Flips Every Light Switch (with S58) -> see S58. (Reads are the same after a reopen.)

### S12. Same target, two spellings (new 2026-11-13)
Name one target twice in a single call under different spellings: a note id as a number and as a string, a deck by
name, by its other-case name and by id, the same note in two batch entries. Check the result keeps every change and
counts the target once.
- How to apply: for every batch/list argument, repeat one item in another spelling; compare the result and counts with the same call done once.
- Found:
  - 2026-11-13: The Double-Booked Note -> `update_notes` [{note X, fields}, {"X", add_tags}] lost the field edit and said "updated: 2", fix `e23c7aa`.
  - 2026-11-13: Graveyard Shift Census -> `delete_decks` ["Bio", "bio"] counted 2, fix `da4a6ee`.
  - 2026-11-14: Three Names, One Deck Preset -> `set_deck_preset` ["Default", "default", "1"] reported "decks: 3", fix `3238d37`.
  - 2026-11-15: Floating-Point Note Ledger -> `update_notes` [{123.0, fields}, {" 123", add_tags}] lost the field edit, fix `4fdb4fd`.
  - 2026-11-15: The Template Called Twice -> `update_note_type` [{"Card 1" -> "Ask"}, {"card 1", front}] added a template without confirm_full_sync, fix `acdfab4`.
  - 2026-11-15: Two Arrows, One Field -> `change_note_type` field_map {"Front": "Back", "front": "Front"} (or two fields into one) silently dropped a mapping, fix `ebc836f`. Rotten Field in the Basket -> nothing.
  - 2026-11-17: One Card, Three Spellings -> nothing (card id as number/string/spaces counted once in every card tool).
  - 2026-11-18: Regex Mirror Hall, Tags That Are Numbers -> nothing (note named as 5, "5", 5.0 counted once).
  - 2026-11-19: The Note With Three Business Cards, Peek Twice Between Writes -> nothing (`remove_templates ["Card 2", "card 2"]` and `note_type_fields remove ["Back", "Back"]` are refused whole with "No template/field named ...": left, minor).
  - 2026-11-20: Deck by Three Names Choir -> nothing (name, id, string id and twin counted once in every deck tool).
  - 2026-11-21: Two Spellings at the Tag Desk, One Card, Three Name Tags at the Review Desk -> nothing.
  - 2026-11-22: Two Postmarks, One Letter -> nothing (media/template/deck twins counted once).
  - 2026-11-23: Blueprint With Twin Rooms -> found `create_note_type` fields ["A", "a"] (or NFD/spaced twins) saved "A+", templates "C", "c " saved "C+", fix `a270277`. Options in Two Voices -> found `update_deck_options` {"New": ...}/{"new": {"perday": 30}} stored unused look-alike keys and said "updated", fix `3e34fb2`. Same Card, Four Passports -> nothing.
  - 2026-11-24: Preset by Its Badge Number -> found `set_deck_preset` with a preset id from `get_deck_options` (1 or " 1 ") created a new preset named "1", fix `a8ecb4f`.
  - 2026-11-26: Same Note, Four Spellings -> nothing (`find_replace`/`review_history` count a twin once; `get_cards` lists a card twice if given twice: read tool, left).
  - 2026-11-28: Same Card, Two Passports at Review Time -> nothing (`review_history` counts a card once for [id, id], [id, "id"] and query).
  - 2026-12-14: The Same Tag, Two Spellings, Across a Reboot (with S25) -> nothing (NFC and NFD tag in one `update_notes` call is one tag, same after closing and reopening the collection).
  - 2026-12-23: (extra check on the prompts) -> found `delete_decks` ["Bio", "bio"] asked about "2 decks" (Bio, Bio) while the tool deletes one, fix `1cb2a57`.
  - 2026-12-24: The Coat With Two Name Labels -> nothing (tag, note, field and deck twins count once or are refused).

### S13. Write back what you read (new 2026-11-14)
Take a read tool's output and pass it, whole or with one value changed, to the matching write tool
(`get_deck_options` -> `update_deck_options`, `get_note_type` -> `create_note_type`/`update_note_type`,
`get_notes` -> `update_notes`/`add_notes`). It should be accepted and change only the value you changed; also try the
echo with one bookkeeping key (id, mod, usn) pointing somewhere else.
- How to apply: for each read/write pair a workflow uses, round-trip once unchanged, once stale, once with a foreign id; re-read everything after.
- Found:
  - 2026-11-14: Preset Photocopy Return -> `update_deck_options` with a preset echo was refused ("can't store mod=..."), and with another preset's `id` overwrote that preset (name and settings) while saying "Nothing was changed". Serious. Fix `ffe5bb2`. Note type and note echoes worked.

  - 2026-11-18: Echo Chamber With Numbers -> nothing (note and card echoes accepted).
  - 2026-11-20: Note Type Photocopy Return -> found `update_note_type` refused `get_note_type`'s own `sort_field` (an index: "No field named 1") and ignored 0 while reporting success, fix `7d25b48`. Echo From the Filtered Room -> nothing.
  - 2026-11-30: Photocopy the Options Back Into the Drawer, Read the Card, Write the Card -> nothing (non-FSRS preset keys and `get_cards` due/ivl/reps/lapses write back unchanged as one undo step).
  - 2026-12-14: The Photocopier With a Unit Separator (with C30) -> nothing (note type with U+001F/tab in field, template and note type names echoes through `get_note_type` -> `create_note_type`/`update_note_type`; Check Database clean).
  - 2026-12-25: The Settings Sheet Returned With a Different Pen (with C27) -> see S50.
  - 2026-12-31: The Echo That Must Come Back Without an Accent (with S6) -> nothing.

### S14. Sibling tools, same name rule (was C10, new 2026-11-14)
Give the same look-alike name (other case, stray space) to every tool that takes that kind of name (fields:
`find_replace`, `find_duplicates`, `note_type_fields`, `update_note_type` sort_field, `change_note_type`) and compare:
each must either find the same object or refuse clearly; none may silently act on nothing or on a new object.
- Found / tried:
  - 2026-11-14: Field Twin Census -> nothing (`note_type_fields`/`sort_field` refuse "back" clearly; `find_replace`/`find_duplicates` match it like Anki).
  - 2026-11-15: Field Alias Roll Call -> found `search_notes` `fields: ["front"]` returned empty fields silently, fix `738f9c5`. Preset Nickname Census, Emoji Preset Pageant -> nothing.

  - 2026-11-17: Deck Name Sibling Rivalry -> nothing (every deck tool finds "rivalry::kid" like Anki).
  - 2026-11-18: Field Case Choir -> nothing (`FRONT` refused by `update_notes`, accepted by others; ` Front` with a space finds nothing: left).
  - 2026-11-20: Stats Between Breaths, Deck by Three Names Choir -> nothing.
  - 2026-11-21: Two Spellings at the Tag Desk -> nothing (rename/remove tag twins act on the one tag).
  - 2026-11-22: Umlaut Field Roll Call -> found `search_notes` fields in NFD returned no fields silently (`find_replace` finds them), fix `1ff7ec2`. Präset Look-Alike Pageant -> found `set_deck_preset` "Prä" in NFD made a second, identical-looking preset, fix `59b39bb`. Rebuild the Wrong Room -> with S18, see S16. Oversized Odometer Options -> nothing.
  - 2026-11-25: Twin Tool Duel -> nothing (suspend/bury/flag touch only the queue/flag).
  - 2026-11-26: Sibling Tools Index Hunt -> nothing.
  - 2026-11-27: Straße and STRASSE at the Deck Desk -> with C24 found `list_decks` filter missed ß/SS and final-sigma twins Anki treats as one deck, see S23. (Field "STRASSE" for "Straße" is refused clearly by `add_notes`/`note_type_fields` rename: left.)
  - 2026-11-28: Wrong Key, Right Door, Refused Telegram, Honest Undo -> found the empty-list handling differs between sibling tools, see S24.
  - 2026-11-29: Template Name Choir -> nothing (template twins by case, spaces and NFD update/remove the one template; a rename onto a sibling's NFD twin is refused).
  - 2026-12-14: The Tag Shelf and the Search Box Quarrel -> nothing (`a_b`, `a%b`, `A::B`, `a::b::c`: rename/remove/list/filter touch only their own tags; `tag:a_b` in a search matches `axb` as Anki's `_` wildcard).
  - 2026-12-23: The Two Doorbells of the Review Room -> found `gui_answer` 0/5/-1 graded the card Easy (`answer_card` refuses them), fix `b3185e8`; `gui_add_cards` with an
    unknown or filtered deck, or an unknown note type, opened the window on another one and said nothing (`add_notes` refuses), fix `051994a`; `cards_bury` reported
    suspended cards, which Anki leaves suspended, as buried, fix `7fbf0f4`. The Roll Call Where Absence Is Contagious -> nothing.
  - 2026-12-26: The Tape Measure Passed Around the Family -> found a field name in NFD changed nothing in `find_replace` (0, no reason; the 2026-11-22 note says it is found, it isn't) and was "not found" as
    `update_note_type` sort_field, fix `06d6129`; the 8 sibling tools accept it. (Case and space twins: refused or matched as before.)
  - 2026-12-27: The Two Tag Clerks Who Were Given the Same Slip -> found `update_notes` remove_tags ["heart failure"] (or " exam ") removed nothing and said "updated", while `remove_tags`
    and add_tags split it into two tags as Anki does, fix `a60f586`. (`remove_tags ["med"]` also takes `med::cardio`, `update_notes` doesn't: left.)
  - 2026-12-30: The Conductor Who Waves at an Empty Stage (with S37) -> see S37.

### S15. Wrong-typed values inside free-form objects (new 2026-11-17)
In the untyped note/update specs (`fields`, `tags`, `deck`) send a number, `None`, a list or a bool where text is expected, and check the tool either stores sensible text or refuses clearly (never a raw TypeError, never a half-written batch).
- How to apply: for every `{name: value}` argument, try 42, 1.5, True, None, ["a"] and compare add and update.
- Found: 2026-11-17: Cloze Telegram in Numbers -> `add_notes` fields {"Back": 4} failed with "bad argument type for built-in operation" and `update_notes` raised a raw TypeError; numbers are now stored as text, others refused clearly, fix `bb3a02e`.
  - 2026-11-18: Tags That Are Numbers -> found `add_notes`/`update_notes` tags [None] or [True] made tags named "None"/"True", now refused clearly, fix `71d5496`. Echo Chamber With Numbers -> nothing.
  - 2026-11-19: Typed Ballot Recount -> found `add_notes` deck True went to Default and ["Bio"]/5.5 created decks "['Bio']"/"5.5" (fix `9ac5c07`); `update_deck_options` {"name": 5} gave a raw JsonError (fixed with S16's `2b0dcf2`). (`update_note_type` front None -> raw JsonError, `create_note_type` fields [5] -> bare AssertionError: left.)
  - 2026-11-23: Typed Bowl of Tag Soup -> found `update_note_type`/`create_note_type` css 5 or ["a"] erased the note type's CSS (Anki stores ""), fix `db37e59`. (Malformed specs — `update_notes` without note_id, `fields` as a list, a template without "back" — still give raw KeyError/AttributeError: left, minor.)
  - 2026-11-30: Typed Postcards to Every Free-Form Box -> found `note_type_fields` reposition {"Back": 0.9} moved the field to 0 (true to 1, null a raw TypeError), fix `42af059`; and `add_notes`/`update_notes` wrote a field given as true as the text "True", fix `d04ff95`.
  - 2026-11-25: Typed Chaos Casino -> found `update_notes`/`add_notes` with `fields` as a string/list gave a raw "'str' object has no attribute 'items'"; clear error now, fix `b67498e`. (S9 part: nothing.)
  - 2026-12-06: Wrong-Typed Postcards to the Search Boxes -> found `find_replace` with `search` null or "" put the replacement between every character of every field of the target notes (reported success), now refused, fix `a69a688`. (Other typed-string arguments given numbers/lists still raise raw TypeErrors: client error, left.)
  - 2026-12-12: Dollar Signs in the Typesetter's Tray -> found `find_replace` replacement null deleted every match (reported success), now refused with the other non-text replacements, fix `a779109`.
  - 2026-12-25: The Relay Race With One Rubber Baton -> found `cards_edit` set {"a": 1} (also userFlag, isEmpty, Flags: old aliases for which `hasattr` is true) said "edited" and changed nothing, fix `bfa23c6`. The Form Letter Addressed to Nobody (with S29) -> nothing.
  - 2026-12-29: The Actor Who Is Billed Under a Number (with S39) -> nothing (names given as 5, true, a list or null are refused, undo kept; `note_type_fields` add [5] is the bare AssertionError listed before).
  - 2026-12-31: The Family That Named Its Children After Search Words (with S51) -> nothing new.

### S16. Refused calls and undo (was C12, new 2026-11-18)
Make a real write, then a write that is refused (bad id) or changes nothing, then `undo`: the undo must undo the real write, not an empty entry the refused call left behind.
- How to apply: write A, refused/no-match write B, `undo`, check A is gone; also check `undo_status().undo` after B.
- Found: 2026-11-18: Answer, Rewind, Answer -> every refused write left an empty "AI assistant: X" undo step, so `undo` said "undone" and changed nothing, fix `2249c91`. (`find_replace` matching nothing still makes a step: Anki's own; left.)
- Earlier: 2026-11-17: Do It Twice Housekeeping -> `rename_deck` to the same name adds an undo step (Anki's own).
  - 2026-11-19: Typed Ballot Recount -> found `update_deck_options` (refused or not) and `set_deck_preset` with a new preset cleared Anki's whole undo history (legacy `update_config`), so undo said "Nothing to undo". Serious. Fix `2b0dcf2` (save with `update_deck_configs`).
  - 2026-11-21: Undo Insurance Audit -> found every refusal raised by Anki itself wipes the undo history: `create_deck`/`rename_deck`/`cards_move`/`add_notes` into a filtered deck's child, fix `7d9a1df`; `rename_tag` to "a b" or "", fix `26c19a5` (now refused first). (`find_replace` with a bad regex does the same: left, Rust regex syntax can't be pre-checked in Python.)
  - 2026-11-22: The Blank Card Blueprint -> found note types Anki refuses (front with no field, identical fronts, no fields) wiped the undo history in `create_note_type`/`update_note_type`/`note_type_fields`; now tried in a scratch collection first, fix `9f5a4eb`. Rebuild the Wrong Room -> `filtered_deck_action` on a normal deck wiped it too, fix `ce40eb7`.
  - 2026-11-23: Refusal Ledger -> nothing new (queue 99, flag 99, set_due "-5", repositions out of range keep undo; twin names in `create_note_type` now refused first, see S12).
  - 2026-11-25: Refusal Paper Trail -> found `find_replace` with an invalid regex erased the undo history (and showed raw `<pre>` HTML); the tool now tries the pattern via Anki's own `regexp` SQL function first, fix `eb2d48f`.
  - 2026-11-28: Refused Telegram, Honest Undo -> nothing new (bad rating, seconds, due text, flag keep undo); see S24 for empty lists.
  - 2026-11-30: Blank Signature at the Refusal Desk -> nothing (blank, spaces, zero-width and "::" names in 11 tools: every refusal keeps the probe undo step).
  - 2026-12-07: Two-Lane Cram Highway (with C22) -> found `filtered_deck` with a good `search` and a bad `search2` ("deck:(") wiped the undo history: the pre-check's `any()` stopped at the first search that matched, fix `998137d`. See S33.
  - 2026-12-24: The Rejected Postcards Between Two Snapshots -> nothing (40 calls; every refusal keeps the probe undo step).
  - 2026-12-28: The Librarian Who Checks Out Only Sleeping Books (with S41's card states) -> found `filtered_deck` with a search that finds only buried cards wiped the undo history: the pre-check left out suspended cards but
    not buried ones, which Anki leaves out too, fix `6cc07d6`. Run a pre-check once per card state.
  - 2027-01-01: The Embassy That Must Turn Away Eighty Visitors -> found `rename_tag` old "heart failure" renamed the tags `heart` and `failure` on every note (Anki splits old on spaces), fix `e39fb2e`. Every refusal keeps undo.
    In such a sweep also read the calls that were *accepted*: what did they really change?

### S17. Blank names (was C11, new 2026-11-19)
Pass "" and " " wherever a name is taken (deck, preset, tag, note type, field, filtered deck, media file) and
check each tool refuses clearly or reports the name Anki really stored.
- How to apply: one blank and one whitespace-only name per name argument; re-list afterwards, and compare note/card `mod`/`usn` before and after.
- Found: 2026-11-19: Whitespace Cartographer -> `rename_tag` with old " " or "" rewrote every note (mod/usn, so all sync) and reported them all as changed, renaming nothing; fix `cf6e109`.
- Earlier tries: 2026-11-15 (extra check) and 2026-11-17 Blank Name Séance -> nothing (see the old C11 notes below in false alarms).
  - 2026-11-21: The Infinite Cram Session -> nothing (a blank `filtered_deck` search means the whole collection, as in Anki).
  - 2026-11-26: Zero-Width Tag Archaeology -> nothing (`add_tags` "" counts notes targeted; `rename_tag` blank refused).
  - 2026-11-28: Nameless Drawer Census -> found `store_media` "", "/" or "*" (names Anki cleans to nothing) raised a raw I/O error and `get_media` "", ".", "..", "a/" a raw IsADirectoryError, fix `9d0cdb6`.
  - 2026-11-29: Blank Drawer Spring Cleaning -> nothing (blank/tab/nbsp/zero-width names in 24 name arguments are refused or reported as Anki stored them; Anki accepts whitespace-only note type and template names, and `create_deck` "" -> "blank": left).
  - 2026-11-30: Blank Signature at the Refusal Desk -> nothing new (see false alarms for `find_duplicates` field "").
  - 2026-12-02: The Silent Roll Call -> nothing (14 blank-name calls refused or reported as Anki stored them; undo kept).

### S18. Filtered deck as destination (new 2026-11-19, found on its first try)
Use a filtered deck wherever a tool takes a deck to put something in or to configure: `add_notes` deck, `cards_move`,
`create_deck`/`rename_deck` a child under it, `get_deck_options`/`update_deck_options`/`set_deck_preset`.
Anki forbids most of these; the tool must refuse clearly, never put things somewhere else or fail with a raw error.
- How to apply: make one filtered deck (with an awkward name) and pass it, by name, twin and id, to every deck argument.
- Found: 2026-11-19: Filtered Deck as Mailbox -> `add_notes` into it reported success but the note went to Default, fix `b42669e`; `get_deck_options` returned the filtered deck as the "preset" and `update_deck_options`/`set_deck_preset` failed with Anki's raw JsonError (or a wrong FSRS reason), fix `ae18276`. (`cards_move`/`create_deck`/`rename_deck` already get Anki's clear FilteredDeckError.)
  - 2026-11-20: Filtered Peek-a-Boo, Filtered Deck Family Tree, Echo From the Filtered Room -> nothing (children under a filtered deck get Anki's clear error; deleting it sends cards home; `cards_edit` did is raw by design).
  - 2026-11-22: Nested Study Room -> found `filtered_deck` "Cram::Sub" under a filtered deck wiped the undo history, fix `b393319`. Rebuild the Wrong Room -> found `filtered_deck_action` on a normal deck did too, fix `ce40eb7`.
  - 2026-11-23: Study Room Furniture Delivery -> nothing (renames onto a taken name get Anki's "+" and the tool reports it; moves into it are refused with undo kept).
  - 2026-11-29: Study Room in the Study Room, in a Batch (with S10) -> nothing (`set_deck_preset` with a filtered deck first, middle or last is refused whole, presets and undo kept; `delete_decks` [Chem, Cram] sends the cards home).
  - 2026-12-25: The Library Desk That Lends Out the Reading Room (with C20) -> nothing (by name, case twin and id: refused everywhere).
  - 2026-12-31: The Hotel Room That Was Never Built (with C41) -> nothing.
  - 2027-01-01: The Lodger Who Tries to Buy the Boarding House -> nothing (17 ways in refused or right; the database check is clean).

### S19. Time and size knobs (was C13, new 2026-11-20)
Give every numeric knob that is not an id or a limit (`seconds`, `days`, `start`, `step`, `ease`, `ivl`) a negative, a huge (10**9) and a fractional value, and check for a clear refusal rather than an Anki "Value out of range" or a silent clamp.
- Found:
  - 2026-11-18: Sleeping Card Hotel -> found `answer_card` seconds -1/10**9 gave Anki's bare range error, now "seconds must be between 0 and 3600".
  - 2026-11-20: Midnight Odometer -> found `filtered_deck` order 99/-1 stored as is, order 9 a raw SQL error, limit -5 a bare range error, fix `b8ff02f`.
  - 2026-11-22: Oversized Odometer Options -> nothing (negative/fractional/huge deck options are refused as "can't store"; huge reposition/flag values still give Anki's "Value out of range" without losing undo).
  - 2026-11-23: The Card From the Year 300,000 -> found after `cards_set_due` "100000000" (Anki accepts it) `get_cards`/`search_cards` failed with OverflowError for that card, fix `e044941`.
  - 2026-11-20: Countdown Bakery -> found `update_deck_options` learning steps [-1, 0] stored and reported "updated" (Anki's dialog refuses steps <= 0), fix `3f6a228`. (`cards_reposition` start -1/10**12 and `get_due_cards` limit -1 still give Anki's bare "Value out of range": left, minor.)
  - 2026-11-25: Stopwatch Archaeology -> nothing (negative/huge limits refused or ignored; `get_due_cards` limit -1 fails with Anki's "Value out of range": clear enough).
  - 2026-11-26: Giant Calendar Window, Reboot After the Edge of the Map, Rotten Item Roulette -> found `study_stats` days 10**12 / `review_history` limit 2**63 crashed with a raw SQLite integer error; now clamped (see C23). (`get_due_cards`/`cards_flag`/`cards_reposition` at 10**30 give Anki's bare "Value out of range": left.)
  - 2026-12-09: The Zero-Second Speed Reader -> found `answer_card` seconds 0 logged 10 s (`or 10` read 0 as missing; "0" logged 0 s), fix `4fb3f22`. (3600 is logged as 60 s: Anki caps at the preset's maximum answer time; left.)
  - 2026-12-14: The Stopwatch That Asks Permission (with C39) -> nothing (13 denied calls with fractional/negative/huge knobs leave undo, mod times, note types, presets and scm as they were).
  - 2026-12-27: The Two Tag Clerks Who Were Given the Same Slip -> nothing (six tools with limit null, 0, "0", -1, 1, 2.0).
  - 2026-12-29: The Queue Outside the World's Largest Theatre -> found `cards_reposition` start/step past 2147483647 (or shift_existing beside a card far out) gave negative positions, so the last cards came first, fix
    `c8caa09`. Read the number back near 2**31, not only 2**32. (22 deck options at the edges: stored as given or refused.)

### S20. Python index semantics leaking out (was C17, new 2026-11-21, found on its first try)
Find every integer argument that ends up as a Python slice bound or list position (`rows[:limit]`, `names[:limit]`,
`list.insert(idx)`) and give it -1, -2 and one past the end. Python reads -1 as "all but the last" or "before the
last", and a past-the-end insert as "at the end", silently.
- How to apply: grep the handler for `[:`, `[`, `.insert(`, `.pop(` on a value from the arguments; call with -1, -2, len+5 and compare with `total`/the order asked.
- Found: 2026-11-21: The Last Row Always Leaves, Musical Chairs for Fields -> `sql_query`/`list_media` limit -1 hid the last item (`5cbccea`, `0397ea1`); `note_type_fields` reposition -1/9 silently (`01bf6a0`).
  - 2026-11-24: Field Musical Chairs Return Trip -> nothing (`search_notes` limit -1 offset -2 returns all).
  - 2026-11-25: Negative Index Tag Tree -> nothing (negative limit/offset treated as 0).
  - 2026-11-26: Sibling Tools Index Hunt -> nothing (limit -1 on list tools fine).
  - 2026-12-25: The Backwards Ruler at the Permission Desk (with C39) -> nothing (negative and past-the-end limits/offsets on 4 paged tools).
  - 2026-12-26: The Wedding Seating Plan for Fields -> found `note_type_fields` reposition of two or more fields moved them one after another, so a later move pushed an earlier one off its
    position ({"A": 1, "B": 2} left A at 0; 39 of 144 maps wrong, reported as success), fix `43602b8`. Check the whole order against *every* index asked, not only one field. (The Complaints
    Desk on Floor Zero -> found `update_note_type` sort_field 0 changed the sort field without the Allow/Deny prompt: `if a.get(...)` read 0 as nothing, fix `ea030ed`.)
  - 2026-12-30: The Librarian Who Takes Every Book Back by the Label on Its Spine -> nothing on limits; the names led to S61.
  - 2026-12-31: The Elevator With Buttons for Floor Minus Thirteen (with S27) -> nothing on limits; see S27.
  - 2027-01-01: The Museum of Unmade Decisions, Entered Backwards (with C52) -> nothing (limits and offsets -1 to -5).

### S21. Rename into a look-alike, your own or a sibling's (was C19, new 2026-11-24)
Rename each named object to a twin of its own name and to a twin (other case, NFD, spaces) of a *sibling's* name
(template "Card 1" -> "card 2", two renames onto "X" and "x "): each must rename cleanly or refuse, never add
a "+" copy or rename the other object.
- How to apply: per name kind, rename A onto B's twin, and two objects onto one name in one call; list and compare.
- Found: 2026-11-24: Musical Labels for Card Types -> `update_note_type` template "Card 1" -> "card 2" made Anki
  rename the other template "Card 2+", fix `6ea2780`. Mirror Rename Hour -> nothing (note type onto "basic" gets
  Anki's suffix and the tool reports it).
  - 2026-11-27: Rename There and Back With a Twin -> nothing.
  - 2026-12-02: The Empty Toolbox Tune-Up (with S24) -> nothing on renames (template, field and swap renames onto twins refused; note type "basic " beside "Basic" is allowed by Anki: left).
  - 2026-12-24: The Witness Protection Office for Settings (with C21) -> found `update_deck_options` {"name": ...} could give a preset another preset's exact name (Anki's
    own screen adds a suffix), leaving two `set_deck_preset` can't tell apart, fix `63380e1`. (Case twins stay allowed, as listed.)
  - 2026-12-28: The Season Ticket for Seventeen Return Trips (with S6) -> nothing (17 round trips, templates and sort field included, end at home; a preset made on the way stays in the list, unused).

### S22. Every write is its own undo step (was C15, new 2026-11-27)
See C15 below for how to apply it.
- Found: 2026-11-27: Undo Ledger at the Photo Lab, One Rotten Label in the Tag Bag -> a refused `store_media`
  (no source, missing file, bad base64) or `delete_media` kept its empty undo step, so `undo` "undid" it and
  left the real change, fix `89580fc`.
  - 2026-11-28: Receipt for Every Shelf -> nothing (reposition, forget, bury, rename_tag, set_due, edit, filtered_deck, delete_notes and more are one undo step each).
  - 2026-11-30: Receipt for the Zero Day, Undo Ledger at the Note Type Workshop -> nothing (zero-sized card writes and every note type change are one undo step each).
  - 2026-12-22: The Ticket Stub Museum -> nothing (17 writes, one step each, every undo restores the exact snapshot); see C52 for redo.

### S23. Case folding that differs from lower() (was C24, new 2026-11-27, found on its first try)
Use names whose case forms differ in length or shape: "Straße"/"STRASSE", "ΟΔΟΣ"/"οδοσ" (final sigma), the Kelvin
sign "K", Turkish "İ". Wherever a tool compares names in Python (`.lower()`, `.casefold()`, exact), its verdict
must match Anki's (Anki equates "Straße" and "STRASSE" decks, but not "İstanbul" and "istanbul").
- How to apply: create each name, then its twin, note what Anki returns; give the twin to every tool that takes or filters that kind of name.
- Found: 2026-11-27: Straße and STRASSE at the Deck Desk -> `list_decks` filter "STRASSE"/"οδοσ" found nothing, fix `76cf303`. Tags: `add_tags` "STRASSE" joins "Straße" but `remove_tags` "strasse" removes nothing (Anki's own matcher; left).
  - 2026-12-25: The Shouting Match Between Straße and STRASSE -> nothing new (`remove_tags` "STRASSE"/"i̇x" and media/preset case twins differ: Anki's own, listed).
  - 2026-12-28: The Fishmonger's Ligature, The Dotless i Goes to Card School -> nothing (13 pairs, incl. ﬁ, ŉ, ſ, ǅ, ı: fields, card types, decks and filters agree with Anki; `rename_tag` ß/ﬁ twins don't: Anki's own, listed).
  - 2026-12-30: The Taxi Driver Who Only Takes Addresses by Barcode (with S4) -> nothing.

### S24. Empty lists everywhere (new 2026-11-28, found on its first try)
Give every list argument `[]` (and an update with no changes) right after a probe write. Siblings must agree: refuse
plainly ("Pass at least one ...") or do nothing, and never leave an empty "AI assistant: X" undo step on top.
- How to apply: loop over all list-taking tools with `[]`; check the result and `undo_status().undo` equals the probe.
- Found: 2026-11-28: Empty Suitcase Parade, Wrong Key Right Door -> `update_notes` [], `delete_decks` [] and `delete_media` [] reported success and left an empty undo step; the sibling tools refuse an empty list; fix `cc06555`. (Tools given a *query* that matches nothing still leave one: Anki's own; left.)
  - 2026-12-02: The Empty Toolbox Tune-Up -> found `cards_edit` set {} rewrote the cards (mod/usn, so they sync) and said "edited", and `update_deck_options` changes {} re-saved the preset; both left an empty undo step, fix `e8c1a00`. (Empty object arguments count too.)
  - 2026-12-09: The Permit Office That Asks About Nothing (with S35) -> found `delete_decks` [] asked the person to "delete 0 decks" before refusing, fix `8ac89ee`.

### S25. Blip the connection (was C28, new 2026-11-30, found on its first try)
Remote access: while one step is under way (a paused second Anki, an in-flight call, a sign-in), drop the connection of
the Anki in use and let it come back 2 s later, as a relay restart does after every deploy. Nothing may change for good:
the same Anki must hold the address afterwards and the next call must work.
- How to apply: in tests/test_remote.py style, `ws.sock.close()` on the live connection and wrap `connect` with a 2 s sleep; check the state after the gap.
- Found: 2026-11-30: Deploy relay run 46354021859 failed "while the second one is open, the first stays paused" -> a paused Anki that asked during the gap took the address from the one in use, fix `c86b878` (asks again 20 s later before taking over).
  - 2026-12-02: The Hiccup Handshake (with S6) -> nothing (a refresh whose answer was lost can be retried; both new tokens work; retries only add tokens that expire).

### S26. Schema-stamp seismograph (new 2026-12-02, found on its first try)
Read `select scm from col` before and after every write made *without* `confirm_full_sync`. If it moved, Anki will
demand a one-way full sync at the next AnkiWeb sync: the tool should have asked first.
- How to apply: one script, `time.sleep(1.1)` between calls (scm is in ms but compare after a pause), loop over every write and every option of `update_note_type`/deck tools.
- Found: 2026-12-02: The Quiet Sync Detector -> `update_note_type` `sort_field` changed the schema stamp without asking, fix `7012737`. (Names, CSS, template HTML/renames, presets, deck options, deck/tag renames, cards_edit, check_media leave scm alone.)
  - 2026-12-22: The Seismograph and the Unsigned Form (with C31) -> nothing on scm (null and omitted options move it alike).

### S27. Grep the error text (was C29, moved 2026-12-02)
See C29 below. Found: 2026-12-01: Negative Position Parade -> `cards_reposition`/`get_due_cards` bare "Value out of range", fix `df15a8a`.

  - 2026-12-07: The Flag Semaphore Stress Test, Odometer Error Reading Contest -> found `cards_flag` -1/2**32/10**30 gave Anki's bare "Value out of range" (8: "invalid flag"), fix `8fd398c`. (22 knobs x [-1, 2**31, 2**32, 2**70]: every other refusal names its argument; `cards_set_due` "2147483648" is accepted by Anki: left, like "100000000".)
  - 2026-12-31: The Elevator With Buttons for Floor Minus Thirteen (with S20) -> found `answer_card` card_id 0 said the database was inconsistent and wiped the undo history (`get_cards` [0] failed the same way): `col.get_card(0)` makes a blank card, fix `cd97804`.

### S28. Raw-int ceiling (was C23, moved 2026-12-04)
See C23 below. Found: 2026-12-04: The Thirty-One-Digit Shelf Label -> a deck or note type id beyond 64 bits (10**30,
2**64, as a number or digit-only text) gave Anki's bare "Value out of range" in 9 deck/note type tools, fix `bf913a8`
(now looked up as a name only). Apply it to *id and name* arguments too, not only limits.
  - 2026-12-14: The Zip Code Longer Than the Planet, The Media Drawer Past Its Ceiling -> found `review_history` limit -2**64 (below -64 bits) gave a raw "Integer exceeds 64-bit range" TypeError (only the upper end was clamped), fix below. (`cards_edit` raw values and `set_deck_preset` with a missing numeric preset id: left, as before.)
  - 2026-12-27: The Appointment in the Year Eight Million -> found `cards_set_due` "3000000000" wrapped round Anki's 32-bit due day, so the card was due at once, fix `fd0ecab`. Don't stop at "it was
    accepted": read the number back.
  - 2026-12-29: The Matryoshka That Never Ends (with C44) -> nothing on numbers (a 5,000-digit limit is a parse error, 4,000 digits work, 2**63 as an `sql_query` placeholder is read as a float).

### S29. Refusals name only the tool's own arguments (was C32, new 2026-12-04, found on its first try)
Call each tool with `{}`, then each argument empty (`[]`, `""`, `{}`), and read every refusal: an argument name in the
message that the tool's schema doesn't have (shared helpers saying "or a query") sends the assistant on a retry that
can't work.
- How to apply: collect every property name across all tools; flag a message that names one missing from this tool's schema (ignore plain English words like "deck").
- Found: 2026-12-04: Empty Wallet, Borrowed Badge -> `change_note_type` note_ids [] said "Pass note_ids or a non-empty query" (it has no query), fix `4fb3da0`. All other tools' empty-argument refusals name real arguments.
  - 2026-12-14: The Sigma Complaint Desk, The Telegram With the Wrong Letterhead -> nothing (every tool with `{}` and each argument empty/blank/0/"x": no message names an argument outside the tool's schema).
  - 2026-12-25: The Form Letter Addressed to Nobody (with S15) -> nothing.
  - 2026-12-26: The Complaints Desk on Floor Zero (with S20) -> nothing on wording; see S20.
  - 2026-12-30: The Customs Officer Who Must Quote the Form -> nothing (about 1,600 calls).
  - 2027-01-01: The Tailor Who Measures Everyone Five Times (with S9) -> nothing.

### S30. Enum and range promises in the schema (new 2026-12-05, found on its first try)
Break every rule a tool's JSON schema declares (`enum`, `minimum`, `maximum`, `required`): the server doesn't validate the
schema, so the handler must. Try other case, spaces, "", null, a number and a made-up word, then check what the tool did.
- How to apply: walk `tools.specs()` for `enum`/`minimum`/`maximum`, call with a violation, and check the state afterwards (not only the reply).
- Found: 2026-12-05: The Fine-Print Enforcer (with C31) -> `filtered_deck_action` treated every action that wasn't exactly "rebuild" ("Rebuild", "delete", "", null) as "empty" and emptied the deck while reporting success; `gui_show` with an unknown screen raised a raw AttributeError after selecting the deck. Both refuse clearly now (" Rebuild " is read as rebuild), fix in this run's commit. (Only two properties declare an enum; none declare minimum/maximum.)
  - 2026-12-07: Typed Postcards to the Name Desk (with C26) -> nothing new (number/null/list/bool/object names: refused, or raw TypeErrors for typed string arguments as before; `rename_deck` new_name null renames to "blank": client error, left). The Fine Print on the Menu Board -> see S34.
  - 2026-12-22: The Attribute Costume Party -> found `cards_edit` set {"user_flag": 3} (or `question`, `note`: methods of Anki's Card) reported "edited" and changed nothing, and {"id": X} wrote the card's data over card X, fix `93729ab`.
  - 2026-12-29: The Night School With Only Two Bells (with S41) -> nothing (11 spellings of the action).
  - 2027-01-01: The Ticket Machine With the Buttons Fallen Off -> nothing (every tool with no arguments and with all null: only `undo` changes anything; raw KeyError/TypeError for missing required ones, as listed).

### S31. Make Anki say no (was C18, moved 2026-12-07)
See C18 below. Found: 2026-12-07: Overdue First, Please -> `filtered_deck` order 8 (described as "relative overdueness") is Anki's
FSRS-only "ascending retrievability": without FSRS a raw SQL error that wiped the undo history, fix `bb0d4dd` (8 is sent as Anki's 10).
  - 2026-12-11: The Hollow Ballot Anki Throws Back (with S24) -> found `update_note_type` removing a note type's only template failed with
    Anki's bare `Exception: must have 1 template` (undo kept); now a plain refusal, fix `4c36938`. The Clockmaker's Rejected Settings (with S19) -> nothing
    (20 out-of-range deck options refused before saving, undo kept; `secondsToShowQuestion` -2 and `newMix` 7 are stored: Anki's own, left).
  - 2026-12-25: The Census Taker Who Counts the Moved-Out -> nothing (`cards_set_due` "+3", "1.5", "!", "3 - 7" are Anki's InvalidInput, undo kept; "7-3" is read as 3-7).
  - 2026-12-27: The Museum of Rejected Paperwork -> see S32; the other refused or odd calls (about 45) keep undo.

### S32. Engine-parsed strings (was C22, moved 2026-12-07)
See C22 below (found `find_replace` invalid regex on 2026-11-25). 2026-12-07: Two-Lane Cram Highway -> the bad `search2` (see S16, `998137d`).
  - 2026-12-12: The Search Grammar Spelling Bee -> found `find_replace` with a query matching no notes (`-`, `deck:nope`) rewrote
    every note in the collection (Anki's `find_and_replace` reads no note ids as "all notes"), fix `700a741`; see S37. (16 bad searches in
    20 query tools: Anki's own plain SearchError, undo kept.)
  - 2026-12-22: The Margin Notes in the Database (with S42) -> found `sql_query` WITH ... ending in `-- comment` failed with a raw "incomplete input" (the comment swallowed the wrapper's bracket), fix `fc08134`.
  - 2026-12-27: The Bracket That Was Only Closed by a Stranger -> found `filtered_deck` search "deck:A) or (deck:B" passed the add-on's own check (which puts it in brackets) and was then refused by
    Anki, wiping Undo, fix `61e76c4`. Try unbalanced text wherever a tool wraps the caller's text in brackets or quotes.
  - 2026-12-30: The Locksmith With Thirty-Seven Broken Keys (C22) -> nothing (bad searches, 15 template fronts and 15 day specs keep undo).

### S33. Second slot skips the guard (was C34, new 2026-12-07, found on its first try)
A pre-check written with `any()`, `or`, `next()` or an early `return` checks items only until one passes, so a bad value in a
*second* slot (`search2`, the second update, the last template) can reach Anki unchecked. Put the bad value only in the later slot.
- How to apply: for each tool with a primary and secondary argument or a list, make the first item valid and the second bad; check the reply and `undo_status().undo`.
- Found: 2026-12-07: Two-Lane Cram Highway -> `filtered_deck` search2, fix `998137d`. Same sweep: `update_notes`, `change_note_type` field_map, `update_note_type` templates, `delete_decks`, `note_type_fields`, `filtered_deck` order2 refuse a bad second item whole and keep undo.
  - 2026-12-22: The Night Watchman's Second Lantern -> nothing (9 batches with a bad second item refused whole).
  - 2026-12-25: The Understudy With the Forged Script -> nothing (11 tools refuse the whole call, undo kept; `delete_media` lists the missing names).
  - 2026-12-26: The Second Patient's Mislabelled Chart (with S46) -> nothing on the second slot; see S46.
  - 2026-12-27: The Appointment in the Year Eight Million (with S28) -> nothing on `limit2`/`order2`; `search2` had S32's bracket bug too.

### S34. Description numbering versus the engine's own list (was C35, new 2026-12-07, found on its first try)
Where a description numbers choices (filtered deck orders, flags, ratings, queue/type names), compare the list with Anki's own
(`col.sched.filtered_deck_order_labels()`, flag names, `CardAnswer`, the `*_pb2` enums) and call the tool with every number.
- How to apply: print Anki's labels next to the description's list; any number whose meaning differs is a find.
- Found: 2026-12-07: The Fine Print on the Menu Board, Overdue First, Please -> `filtered_deck` order 8 (see S31, `bb0d4dd`). Flags 0-7 and ratings 1-4 match Anki.
  - 2026-12-24: The Guidebook Read Aloud to a Broken Loudspeaker (with C44) -> nothing (orders, flags, ratings, review log kinds match Anki's enums).

### S35. The confirmation prompt's own arithmetic (was C36, new 2026-12-08, found on its first try)
Code that runs only on the way to the person's Allow/Deny (`describe_change`) is skipped by every harness that stubs `ask_change`
with `lambda *a: True`, yet it runs before the tool and can crash it. Give the asking tools awkward names (`"`, `\`, `_`, `*`
next to look-alikes) and compare the prompt's title and counts with what the tool then really does.
- How to apply: hook `ask_change` to record (title, details); for each ASK_FIRST tool, Deny once and read the prompt, Allow once and count what changed.
- Found: 2026-12-08: The Demolition Permit With Quotation Marks -> `delete_decks` of a deck named `Hall "quoted"` or `Hall\back`
  crashed with a raw SearchError (the deck couldn't be deleted at all), and for `A_B`/`Lab*` the prompt counted AxB's/Labrador's
  cards too; `update_note_type` remove_templates "C_1" of "T_1" also counted TX1's CX1 cards. Fix `7afaedf`.
  - 2026-12-09: The Permit Office That Asks About Nothing (with S24) -> found `update_note_type` adding/removing templates or a new sort
    field without confirm_full_sync showed the Allow/Deny prompt and was then refused (the other full-sync tools check first), fix
    `f64472b`; and `delete_decks` [] (see S24). (A `remove_templates` name that doesn't exist is still asked about, then refused: left.)
  - 2026-12-10: (via S7, The Moving Company's Inventory Slip) -> `change_note_type`'s prompt named the wrong emptied fields; see S7.

### S36. Half an emoji (was C40, new 2026-12-11, found on its first try)
Text cut in the middle of an emoji reaches the server as an unpaired UTF-16 surrogate (`"\ud83d"` is valid JSON and Python
accepts it), but Anki's Rust backend and any UTF-8 reply can't encode it. Put one lone surrogate in every text slot (names, queries,
field values, tags, file names, dict keys, the tool and method name) and check each call gets a reply with a plain refusal.
- How to apply: `"x\ud800y"` per argument; call through `server.handle` and `json.dumps(out, ensure_ascii=False).encode()` the reply.
- Found: 2026-12-11: The Half-Emoji Telegram -> 20+ tools failed with a raw UnicodeEncodeError, and `get_media`/`delete_media`/an
  unknown tool or method name echoed it so the reply itself couldn't be encoded (the app got no answer at all). `tools.call` now
  refuses such arguments naming the spot; the server and relay escape any echo. Fix `e908be8`.
  - 2026-12-29: The Torn Postage Stamp in Every Drawer -> nothing (every argument of every tool, as text, list item, key and three levels down).
  - 2026-12-30: The Census Held in a Hailstorm of Broken Emoji (with C5) -> nothing (no bystander changed).

### S37. Nothing selected means everything (was C42, new 2026-12-12, found on its first try)
Some Anki calls read an empty id list as "the whole collection" (`col.find_and_replace(note_ids=[])`). A tool that turns a query
into ids and passes them on unchecked then acts on every note when the query matches nothing.
- How to apply: give every query-taking write tool a query that parses but matches nothing (`deck:no_such`, `-`); snapshot all notes'
  fields/mod and all cards before and after; anything changed is a find.
- Found: 2026-12-12: (sweep with The Search Grammar Spelling Bee) -> `find_replace`, fix `700a741`. The 15 other query write tools
  change nothing (card tools, tags and `delete_notes` get an empty list Anki reads as "none").
  - 2026-12-24: The Orchestra That Plays When Nobody Is Conducting -> nothing (a blank `search2` " " means the whole collection, like `search` " "; ids win over a query: left).
  - 2026-12-30: The Conductor Who Waves at an Empty Stage -> found `cards_reposition` with `shift_existing` and no new card among those given (a search matching nothing, or only review cards) said "repositioned: 0" but
    moved or re-saved every other new card, and each review card beside new ones added a gap, fix `5542a6f`. Sweep the empty selection with every optional switch *on*.

### S38. Characters the engine drops (was C47, new 2026-12-17, found on its first try)
Python's `str.strip()`/`isspace()` and Anki's parser disagree on what counts as "nothing": Anki drops NUL (`"\x00"`), so a guard that
checks `query.strip()` lets a NUL-only query through and Anki reads it as an empty search, i.e. every card or note.
- How to apply: sweep `chr(0..0x3100)` as one-character searches/names, keep those Anki treats like "" while `ch.strip()` is non-empty
  (here only NUL; `*` and `_` are real wildcards), then feed each to every blank guard and snapshot notes/cards before and after.
- Found: 2026-12-17: The Error That Couldn't Be Mailed (NUL from C46's list) -> `delete_notes` query "\x00" deleted every note, and
  `cards_*`, `add_tags`, `find_replace` acted on the whole collection; `_note_ids`/`_card_ids` now treat NUL as blank, fix `487584e`.
  (`rename_tag`/`add_tags` to "\x00" store Anki's "blank" tag, `set_deck_preset` "\x00" a NUL-named preset: Anki's own cleanup, left.)
  - 2026-12-18: The Invisible Ink Eraser -> nothing (NUL as `find_replace` search, `rename_tag` old, `remove_tags` tag, deck/preset name changes
    nothing or reaches Anki's "blank"; NUL/U+001F/DEL/tab/CR beside a filtered parent, e.g. "Cram\x00::Sub", are refused before Anki, undo kept).
  - 2026-12-26: The Notebook Copied From a Typewriter -> found `add_notes` didn't see a duplicate when the first field had Windows line ends (or any control character Anki drops), so the same note was
    added every time, and a first field of only such characters made a blank note, fix `0ba4848`. (NUL queries in `study_stats`/`filtered_deck`/`count` are the whole collection, like " ".)
  - 2026-12-27: The Name Tag Printer That Swallows Punctuation -> found `note_type_fields` adding "Back:", "{Back}" or "#Back" made a second field "Back+", and renaming Front to one of them renamed the real
    Back to "Back+" (also `create_note_type`, and `"Card 1"` in quotes for card types), fix `323bd85`. Anki drops `: { } "` and leading `# / ^` from field names, only `"` from card type names.
  - 2027-01-01: The Sign Painter Whose Brush Skips Letters -> found a tag with a no-break space (or any space Anki doesn't split on) had 0 notes in `list_tags`, `rename_tag` changed nothing and `remove_tags` said done and removed nothing, fix `09146bc`.
    (Names with `"`, `:`, `{`, `}` are stored without them and then "not found" as asked: a clear refusal that lists the real names, left.)

### S39. Rename, then call it by its new name (was C48, new 2026-12-18, found on its first try)
A call with several parts is applied in order, but a pre-check (full-sync demand, Allow/Deny prompt, "does it exist") may look each part up in
the state *before* the call. Inside one call, rename an object and refer to it by the new name (or the old one) in a later part.
- How to apply: `update_note_type` templates [{"Card 1" -> "A"}, {"A", front}] (and then the old name again), `note_type_fields` rename + reposition
  of the new name, add + rename/remove of the same field, add + remove of one template; read the reply, the prompt and `scm`.
- Found: 2026-12-18: Rename, Then Call It By Its New Name -> `update_note_type` rename "Card 1" -> "A" then edit "A" adds no template, yet was
  refused ("adding or removing card templates forces a one-way full sync") and the prompt said "add the card type A"; naming the old name again
  (which does add one) was asked about as an edit and then refused. Both now read the entries in order, fix `2707673`. (`note_type_fields`
  reads rename/reposition against the fields before the call: "No field named X" for the new name, a clear refusal; left.)
  - 2026-12-26: The Witness Who Changes Names in the Dock -> found the `update_note_type` prompt said "deleting 0 cards" when a card type was renamed and removed in one call (all its cards went), or counted
    another card type's cards, fix `f92e3f5`; and see S52.
  - 2026-12-29: The Actor Who Is Billed Under a Number -> nothing new (rename, then edit/remove/move by the new name works; a rename chain A -> B in entries of its own is refused plainly).

### S40. A collection born in another language (was C49, new 2026-12-19, found on its first try)
Anki names its stock objects in the interface language when it creates a collection (German: deck "Standard", note types "Einfach",
"Lückentext"), and people rename the Default deck. A tool that falls back to an English name ("Default", "Basic") then misses the real one.
- How to apply: make the harness collection after `anki.lang.set_lang("de")` (or rename deck 1 to "Inbox"), call every tool with its optional
  arguments left out, and list decks, note types and presets afterwards: a new object named in English is a find.
- Found: 2026-12-19: The Collection Born in Another Language (extra check) -> `add_notes` with no deck created a new deck "Default" beside
  "Standard"/"Inbox" and put the note there; now uses deck id 1, fix `adfb874`. (`add_notes` with no note type refuses plainly with "Note type not
  found: Basic" in a German collection: clear, left.)
  - 2026-12-30: The Exchange Student From Berlin -> found `update_note_type` didn't know Anki's own German card type "Karte 1" (stored with a no-break space): an edit was refused as adding a card type, or added a second one,
    fix `653d495`. Look at the stock names with `ascii()`. (Of all languages only German has such a name; Arabic: nothing.)
  - 2026-12-31: The Six Embassies on One Afternoon -> nothing (ja, fr, ar, zh-CN, tr, ru).

### S41. Cards in unusual states (was C2, moved 2026-12-20)
See C2 below for how to apply it. Found: 2026-12-20: The Timetable of the Borrowed Cards (with S34) -> `get_cards`/`search_cards`
gave a review or day-learning card borrowed by a filtered deck `due_in_days` -99997 and a `due_date` in 1753 (`due` holds its place in
the filtered deck; the home day is in `odue`, which Anki's Browser shows), fix below.
  - 2026-12-29: The Night School With Only Two Bells -> nothing (7 states borrowed with and without rescheduling go home unchanged; grading each is one undo step).

### S42. Derived values versus Anki's own card info (was C50, new 2026-12-20, found on its first try)
Every value a read tool works out itself (a due date, days until due, ease, interval, labels) must match what Anki's card info
(`col.card_stats_data(cid)`) says for the same card, in every state: new, learning, day-learning, review, suspended, buried, in a filtered
deck with and without rescheduling.
- How to apply: one card per state, `get_cards` each, print the tool's value next to `card_stats_data`'s (`due_date` is a timestamp).
- Found: 2026-12-20: (extra check after The Timetable of the Borrowed Cards) -> a learning card in a filtered deck had `due_date`
  1969-12-30 (same root cause as S41's find, fixed in the same commit). (Suspended and buried review cards get no `due_date`, though Anki's
  card info has one: the tool reports due dates only for cards that will come up; left.)
  - 2026-12-22: The Margin Notes in the Database -> nothing (SQL, `get_cards` and card info agree in 4 states).
  - 2026-12-28: The Report Card Marked by Two Teachers -> found `study_stats` retention left out reviews done early in a filtered deck (1.0 where Anki's statistics said 0.75), fix `9cfb4b9`. Compare totals too:
    `col._backend.graphs(search=, days=1)` holds the numbers of Anki's statistics screen. (Cards and review log match card info with and without FSRS.)

### S43. Null means left out (new 2026-12-22, found on its first try)
Assistants often send every optional argument, with null for the ones they don't use. Null must act like leaving it out (or be refused), never
like "empty this": look for `"key" in spec` tests and values passed straight to Anki.
- How to apply: for each optional argument, and each optional key inside `updates`/`notes`/`templates`, call once without it and once with null;
  compare the reply, notes, cards and `scm`.
- Found: 2026-12-22: (sweep in The Seismograph and the Unsigned Form) -> `update_notes` with `tags: null` erased all the note's tags, fix `c4de4c6`.
  (The other non-GUI tools' optional arguments treat null as left out; `update_note_type` template `front`/`back` null is refused by Anki: left.)
  - 2026-12-26: The Restaurant Order Where "Nothing" Is a Dish -> found `update_note_type` template `front`/`back` null failed with a raw JsonError (left on 2026-12-22), fix `61068c8`. (Required arguments
    given as null still raise raw TypeErrors, or make a deck "blank" / preset "None": client error, left.)

### S44. Letters `\w` doesn't know (new 2026-12-22, found on its first try)
Python's `\w` leaves out combining vowel signs (Hindi, Arabic, Hebrew), zero-width joiners and soft hyphens, so a "whole word" match built on
`\w` or `\b` ends in the middle of such words. NFD accents fail "letters only" checks for the same reason.
- How to apply: grep for `\w`, `\b`, `isalpha`; feed a word that is the front part of another once its vowel sign is dropped (कम / कमी, می / می‌خواهم).
- Found: 2026-12-22: The Spelling Bee Held in Hindi, Thai and Broken Accents -> `grammar_fix_words` "कम" -> "कन" also changed कमी into कनी, and
  refused a word or field name typed in NFD ("single word", "no such field"), fix `a51da8b`. (Words that hold vowel signs are still refused: left.)
  - 2026-12-26: The Spelling Bee for Proper Nouns -> found `grammar_fix_words` refused lisbon -> Lisbon because the notes that write "Lisbon" counted as uses of "lisbon" (Anki's `w:` ignores case),
    fix `6c08d02`. (Ligatures, emoji, entities, soft hyphens and vowel signs next to the word: nothing.)

### S45. What the prompt leaves out (was C53, new 2026-12-23, found on its first try)
S35 checks that what the Allow/Deny prompt says is right; this checks that everything the change destroys is said at all. Diff all cards, notes and
decks before and after an allowed change: anything gone that neither the prompt nor the reply mentions is a find.
- How to apply: for each ASK_FIRST tool, use a target where a side effect is possible (fewer templates, borrowed cards, cloze to normal), Allow, diff.
- Found: 2026-12-23: The Interpreter at the Card-Type Border -> `change_note_type` to a note type with fewer card types deletes cards, which neither the
  prompt nor the reply mentioned (and cards map by template name first, not by position as described), fix `9951a79`.
  - 2026-12-27: The Surgeon Who Must Read the Consent Form Aloud -> nothing new (all vanished cards are announced). Left: a note whose only card is of a removed card type stays without cards (Anki's own).
  - 2026-12-29: The Notary Who Reads What Was Not Written -> nothing (16 allowed changes; every vanished card and field is announced, and `undo` brings back every row).
  - 2026-12-31: The Magician Who Announces What Will Vanish, Twice (with S54) -> nothing (all that vanished was announced).

### S46. Keys nobody reads (was C54, new 2026-12-23, found on its first try)
C31 compares declared arguments with the handler; objects inside `notes`/`updates`/`templates` have no declared keys, so a misspelled one (`Tags`, `feilds`)
or one from another app (AnkiConnect's `deckName`, `modelName`, `qfmt`) is dropped while the tool reports success.
- How to apply: per free-form object, add one unknown key and use one wrong-case key alone; success with nothing changed is a find. Keep S13's echoes working.
- Found: 2026-12-23: The Immigrant From Another Add-on -> `add_notes`, `update_notes`, `update_note_type`/`create_note_type` templates, fix `f00fce1`.
  (`grammar_fix_words` already refuses per fix: "no such field". `update_deck_options` unknown keys: listed false alarm.)
  - 2026-12-24: The Form Filled In for Somebody Else (with C20) -> found `update_notes` with another `note_type` (a known key, ignored as part of the get_notes echo) said
    "updated" and changed nothing, fix `eb3a555`. So also try *known* echo keys with a changed value.
  - 2026-12-26: The Second Patient's Mislabelled Chart -> found `grammar_fix_words` ignored "Medical"/"is_medical" and read medical "true"/1 as false, so the stricter medical checks were off without a
    word, fix `dc89e35`. A flag that turns a safeguard *on* must read anything but a clear no as yes (one that turns it off, `user_confirmed`, stays exactly true).

### S47. The engine's newer syntax (was C55, new 2026-12-23, found on its first try)
Patterns the add-on keeps for Anki's own syntax go stale when Anki extends it. For each regex on Anki markup, feed every form the current Anki accepts.
- How to apply: grep for `c\d+`, `sound:`, `latex`; try `{{c1,2::x}}`, nested clozes, hints; check with the cards Anki really makes.
- Found: 2026-12-23: The Census That Asks Everyone Their Own Name -> `grammar_check_cards` dropped the text of a `{{c1,2::...}}` cloze and `grammar_fix_words`
  couldn't find it, fix `69bf43f`. (`anking_finder.py`, `sapbert_client.py` and `sapbert_server/app.py` have the same old `c\d+::` pattern: not MCP tools,
  AnKing work belongs on `matchAnKingDeck`; left.)
  - 2026-12-24: The Proofreader at the Anatomy Museum -> found `grammar_check_cards` listed image occlusion shapes and `[anki:tts]` tags as text and `grammar_fix_words`
    could edit them ("rect" -> "react"), fix `9292391`; see S49.

### S48. The reply envelope (was C46, moved 2026-12-23)
See C46 below for how to apply it; also send replies longer than `server.MAX_TEXT` and decode what arrives. Found: 2026-12-23: `get_media`, fix `80030f2`.
  - 2026-12-27: The Coat Check for Odd-Shaped Parcels -> nothing (six file kinds, one reply over the limit).

### S49. The terminator inside the quotes (was C56, new 2026-12-24, found on its first try)
A pattern that skips a span "up to the next `>`" (or `}}`, `]`, quote) ends too early when that character sits inside a quoted value or a comment, and the rest
of the markup is then treated as text.
- How to apply: for each regex that skips markup, feed `<img alt="a > b" src="b.png">`, `<!-- a > b -->`, `<style>a>b{}</style>`; read what is shown and what can be edited.
- Found: 2026-12-24: (extra check in The Proofreader at the Anatomy Museum) -> `grammar_fix_words` changed `src="teh.png"` after an `alt` with a `>` (a broken picture),
  and text in comments, styles and scripts, fix `9292391`.
  - 2026-12-30: (extra check on the grammar tools) -> found the web address pattern ran on past a tag or `&nbsp;` to the next space, so "https://a.org<br>Teh cat" hid "Teh" from `grammar_check_cards` and `grammar_fix_words`
    couldn't find it, fix `73a7716`. Also ask what *ends* a span that has no closing mark.

### S50. Booleans pass Python's number checks, and == (was C27, moved 2026-12-25)
See C27 below for how to apply it. Also: Python's `0 == False` and `2500.0 == 2500` make a "did Anki store it?" check with `==` pass, and one value
Anki can't read can reset everything beside it. So set the neighbours to unusual values first and diff the whole object, not only the key you sent.
- Found: 2026-12-25: The Settings Sheet Returned With a Different Pen, The Oracle Who Only Says Yes or No -> `update_deck_options` {"new": {"bury": 0}} (or
  `initialFactor` 2500.0, `lapse.mult` false) put the section's steps, order and limits back to Anki's defaults, and `perDay` false stored 0 new cards a day,
  all reported "updated". Serious. Fix `7bca67c`.
  - 2026-12-30: The Bouncer Who Checks for Invisible Hats (with C21) -> nothing.
  - 2026-12-31: The Lie Detector Wired to Every Drawer -> found `update_notes` tags false (or 0) erased the note's tags and said "updated", fix `595d187`; card_id false is S27's card 0. (240 calls.)

### S51. Names that are the engine's own words (was C58, new 2026-12-25, found on its first try)
S2 escapes a name's punctuation; this uses names with nothing to escape that Anki's search still reads as something else: a tag `none`, `re:[`, `nc:x`; a field
`Tag`, `Added`, `Is`, `Flag`, `nid`, `has-cd`; a deck `current` or `filtered`.
- How to apply: grep the tools for a name put into a search (`tag:{t}`, `SearchNode(field_name=)`, `deck:`, `note:`); use each search keyword as the name and
  compare with a plain read of the notes.
- Found: 2026-12-25: (extra check after the 10 workflows) -> `list_tags` counts gave a tag `none` the number of untagged notes, `re:^z` 0, and one tag `re:[` failed the whole
  list, fix `f60f1ca`; `find_duplicates` found nothing in a field `Tag` and failed on `Added`, `Is`, `Flag` and more, fix `50dfb7c`.
  - 2026-12-31: The Family That Named Its Children After Search Words (with S15) -> nothing (17 keyword names as deck, note type, field, card type and tag; Anki refuses a field `re:x` in a template).
  - 2027-01-01: The Spy School Where Every Code Name Is a Question -> nothing (26 names as deck, note type, card type and tag).

### S52. Same entries, another order (was C59, new 2026-12-26, found on its first try)
A call that takes several entries applies them one after another, so an earlier entry can change what a later one means. Send the same entries in every order: the result must be the same (or refused
every time), and must match what each entry asked for.
- How to apply: `itertools.permutations` over each object/array argument that renames, moves or edits (`templates`, `rename`, `reposition`, `remove`, `updates`); include a swap (A -> B, B -> A), a chain
  (A -> B, B -> C) and "A takes the name of the removed B"; `undo` between runs and compare the whole object.
- Found: 2026-12-26: (sweep after The Wedding Seating Plan, The Witness Who Changes Names in the Dock) -> `update_note_type` swapping two card types' names did nothing in one order (success reported), a chain
  renamed only one, a second entry's new front went to the wrong card type, and renaming One to Two while removing Two deleted One's cards, fix `1462e14`. (`note_type_fields` refuses a swap plainly and a chain in one
  order; `update_notes` applies tags entries in the order given: left.)
  - 2026-12-28: The Family Photo Taken in Every Possible Order (with C16) -> nothing (deck, tag and update lists in all 6 orders; a new preset is cloned from the first deck, as described).

### S53. Another computer's path rules (was C60, new 2026-12-27, found on its first try)
The tests run on Linux, many people run Anki on Windows: drive letters, `\`, network shares and capitals that don't matter behave differently, and some `os.path` functions raise there.
- How to apply: grep for `os.path`, `os.sep`, `"/"`; run the function with `tools.os` swapped for one whose `path` is `ntpath` (see "store_media path on Windows" in `tests/test_edge.py`) and give it `D:\x`,
  `\\nas\x`, `C:x`, `..\x` and another spelling of the capitals.
- Found: 2026-12-27: (extra check after the 10 workflows) -> `store_media` with a path on another drive than Anki's data (D:, a USB stick, a network share) always failed with "Paths don't have the same
  drive", fix `e7b9009`. (`get_media`, `delete_media`, `list_media` with Windows rules: nothing.)

### S54. Warm the engine first (was C61, new 2026-12-28, found on its first try)
Anki keeps things it has worked out (the study queue, the note type cache), and a write can behave differently once they exist. A test collection starts cold, the user's Anki is usually warm.
- How to apply: run every write twice from the same state, once cold and once after `get_due_cards` (limit 100); the reply, notes, cards and undo step must be the same. For `answer_card` use a card that isn't the first in the queue.
- Found: 2026-12-28: (extra check in The Queue-Jumper With a Time Machine) -> `answer_card` on any card but the next one failed with "not at top of queue" once the queue was built, and wiped the undo history. Serious. Fix `a705edd`.
  (The 2026-12-13 false alarm called this message Anki's own; it is, but the tool promises to grade any card.) The other 24 writing tools are the same warm and cold.
  - 2026-12-31: The Magician Who Announces What Will Vanish, Twice (with S45) -> nothing (8 allowed calls, same cold and warm).

### S55. The world moves while the question is open (was C62, new 2026-12-29, found on its first try)
A tool that asks the person first looks at the collection twice: once for the question, once for the change. Anki keeps running other calls (another app, or a second call of the same chat) while the question is on screen, so the
"yes" may be for something else.
- How to apply: replace `ask_change` with a function that runs one more write through `tools.call` before it returns True (tag a note into the query, move a card into the deck, add a note to the note type, rename the target); compare what
  the question said with what went.
- Found: 2026-12-29: (extra check in The Séance Where the Ghost Says No) -> `delete_notes`, `delete_decks` and `delete_note_type` deleted more than the question said (4 notes for a yes to 3). Serious. Fix `d6ab467`.
  - 2027-01-01: The Shell Game at the Consent Desk -> found a yes still counted when the words stayed the same but the cards didn't: one card moved out of the deck and another in, or two card types' names swapped, fix `013fcb8`. Swap two field names under `change_note_type` too.

### S56. Given up is not cancelled (was C63, new 2026-12-29, found on its first try)
When a caller stops waiting (a timeout), check whether the work still happens afterwards, and whether the error says so. An app that is told "it failed" sends the call again.
- How to apply: grep for `timeout=`, `.wait(`, `TimeoutError`; hold the worker (a `run_on_main` that only queues), let the caller give up, then let the worker go and look at the collection.
- Found: 2026-12-29: (extra check in The Matryoshka That Never Ends) -> `server.on_main` told the app "Anki did not respond in time" and ran the call later anyway, so a retry did it twice, fix `1f4d22f`.

### S57. The transport's own envelope (was C44, moved 2026-12-29)
See C44 below for how to apply it. Go below `server.handle` too: raw bytes on a socket (wrong Content-Length, a byte order mark, UTF-16, brackets nested 100,000 deep, headers that aren't ASCII); every request must get a reply.
- Found: 2026-12-29: The Matryoshka That Never Ends -> JSON nested too deep (RecursionError, not a ValueError) and a token with a non-ASCII character dropped the connection without a reply, fix `093cab9`. (Content-Length -1 waits until
  the app hangs up: the app's own mistake, left.)

### S58. The user's own preferences (was C64, new 2026-12-30, found on its first try)
Anki's preferences change what its engine answers ("Ignore accents in search", NFC clean-up, the reposition and reset defaults); the test collection has them all at their defaults.
- How to apply: flip each `Config.Bool` in turn and replay one fixed list of calls (`undo` back between runs); every reply that differs needs a reason. Then use names and words that only differ in what the preference ignores.
- Found: 2026-12-30: (extra check after the 10 workflows) -> with "Ignore accents in search" on, `grammar_fix_words` took notes with "Sjögren" as proof that the medical spelling "Sjogren" is right and applied it, and refused other fixes as
  "spelled this way in" notes that spell it with an accent, fix `61cfc16`. (26 of the 27 change none of the 19 replies; NFC clean-up off keeps text as sent, as it should.)
  - 2026-12-31: The House Sitter Who Flips Every Light Switch (with S11) -> found `get_due_cards` for a deck other than the current one failed with "UndoEmpty" once Anki's undo history had been cleared (after a sync, Check Media, Check Database), fix `9f69f94`. The preferences
    themselves changed nothing. The Student Whose Day Starts at Eleven at Night -> nothing (rollover, learn-ahead, time zones, review order: stats, queue and due dates agree with Anki).

### S59. The box the question is shown in (was C65, new 2026-12-30, found on its first try)
S35 and S45 check the words of the Allow/Deny question; this checks what the person sees. Qt reads text as HTML when its first line holds something like a tag, so a name from the collection can change the whole box.
- How to apply: put `<b>x</b>`, `&lt;`, `<img src=x>` in each name the prompt quotes; `Qt.mightBeRichText(text)`, and read the format of the box's label (`qt_msgbox_label`) in `tests/test_dialog.py`.
- Found: 2026-12-30: (extra check after the 10 workflows) -> a note type named "Cards <b>new</b>" turned the question about deleting it into HTML (tags gone, lines run together); the sign-in question showed an unknown app's own name the same
  way, fix `91870bb`.

### S60. Switch profiles (was C66, new 2026-12-30, found on its first try)
Module-level state outlives a collection: after File > Switch Profile, whatever was remembered about the first one is wrong for the second.
- How to apply: list the module globals (`_last_backup`, `_py_ns`, ...); do something in collection A, set `mw.col` and `mw.pm` to a second collection, and check that every promise ("a backup is taken first") holds for B too.
- Found: 2026-12-30: (extra check after the 10 workflows) -> no automatic backup before the first deletion in the second profile when the first was backed up less than 10 minutes ago, fix `d747e06`.

### S61. Hand every listed name back (was C45, moved 2026-12-30)
See C45 below. Pass each listed name to the tools that *use* it (`get_media`, `delete_media`), not only to the list's own filter, and put files into the media folder by hand rather than with `store_media`, which cleans their names.
- Found: 2026-12-30: The Librarian Who Takes Every Book Back by the Label on Its Spine -> `get_media`/`delete_media` said "no such file" for a file copied in under a decomposed name (as macOS writes "größe.png") that `list_media` had just listed,
  fix `493fd25`.
  - 2026-12-31: The Receptionist Who Reads Every Name Badge Aloud (with C39) -> nothing (83 names listed; each prompt quotes the name as listed).

### S62. More saves than Anki remembers (was C67, new 2026-12-31, found on its first try)
Anki keeps 30 undo steps. A tool that saves in a loop makes one step per item until they are merged at the end, so with 30 items its own entry is already gone and nothing is merged. S22 and C15 only ever used a few items.
- How to apply: grep for a save inside a `for` (`col.add_note`, `decks.save`, `decks.id`); call with 29, 30, 31 and 40 items after a probe write; one `undo` must take all of them back and leave the probe on top.
- Found: 2026-12-31: (extra check before the 10 workflows) -> `add_notes` with 30 or more notes: undo took back one note and every earlier step was lost; `set_deck_preset` with 40 decks the same. Serious. Fix `33cf4ab`.

### S63. What Anki's own window refuses (was C68, new 2026-12-31, found on its first try)
Some rules live only in Anki's windows (`aqt`), not in the engine the tools call. What the window won't do, or sets up for the user, the tool has to do itself.
- How to apply: grep `aqt/fields.py`, `clayout.py`, `models.py`, `deckconf.py` for `show_warning`, `showInfo`, `askUser`; do the refused thing with the tool, and compare a new object with one made in the window.
- Found: 2026-12-31: (extra check before the 10 workflows) -> `note_type_fields` deleted fields marked `preventDeletion` (Cloze's Text, Image Occlusion's shapes and picture), fix `9031f3d`; `create_note_type` with cloze and no css had no `.cloze` styling, so the
  answer wasn't highlighted, fix `66b4c5f`. (Deleting the last note type: Anki puts Basic back.)

### S64. The download that isn't the file (was C69, new 2026-12-31, found on its first try)
A server can answer 200 with something else: nothing, a sign-in page, half the file.
- How to apply: a local HTTP server (let `127.0.0.1` through by patching `ipaddress.ip_address`) that sends an empty body, 204, a redirect without a Location, a web page, a cut-off body with Content-Length and one with chunks; look at the media folder.
- Found: 2026-12-31: (extra check before the 10 workflows) -> `store_media` stored an empty reply, an empty local file or a web page as "x.png" and reported success, fix `04ed422`. (Cut-off downloads, 404 and gzip: right.)
  - 2027-01-01: The Art Gallery Where the Labels Were Written by Liars -> found `store_media` stored a JSON or XML error, an XHTML or UTF-16 page, a piece of a page or blank lines as "x.png", fix `aee3178`; see also S65. (Plain text such as "Access denied" is still stored: left.)

### S65. The label and what's in the box (was C70, new 2027-01-01, found on its first try)
A name, extension or declared type can be wrong about the contents, and Anki doesn't mind, but whoever gets the reply may. Compare what a tool *says* something is with what it is.
- How to apply: store each common kind of file under each other kind's extension, without one, and a file that is none of them; compare the reply's type with the first bytes.
- Found: 2027-01-01: (extra check before the 10 workflows) -> `get_media` sent a JPEG or WebP called .png as `image/png` (browsers save such files all the time; AI apps can refuse a picture whose type is wrong), fix `1104ac9`.

### S66. The setting behind the setting (was C71, new 2027-01-01, found on its first try)
A setting is saved and reported as done, but another one nearer to the card wins. C57 checks that the neighbours survive; this checks that the change has an effect.
- How to apply: for each setting a tool writes, list what overrides it in Anki (this deck only, today only, parent deck, home deck of a borrowed card), set that first, then look at the *effect* (`get_due_cards` counts), not at the setting.
- Found: 2027-01-01: (extra check before the 10 workflows) -> `update_deck_options` perDay 25 said "updated" while the deck's own limit of 3 went on, and `get_deck_options` didn't show that limit, fix `e64b072`. (A parent deck's lower limit only counts
  when studying the parent, or with Anki's "Limits start from top": not reported, left.)

## Candidate strategies (being tried; not yet proven)

Move a candidate to "Proven" when it finds a real bug. Record each day it was tried, even when it found nothing.

### C2. Cards in unusual states -> moved to Proven as S41 on 2026-12-20 (earlier tries kept here)
Pass suspended, buried, learning, filtered-deck and new cards (and notes whose cards are in a filtered deck) to tools
that assume an ordinary review card: `cards_move`, `cards_set_due`, `answer_card`, `cards_forget`, `change_note_type`.
- Tried:
  - 2026-11-09: Learning-Step Séance, Filtered Deck Haunting -> nothing (answering a suspended card unsuspends it: Anki's own behaviour).
  - 2026-11-10: Filtered Deck Sleepover, Boundary Bakery, Learning Limbo -> nothing (all tools pull cards out of the filtered deck sensibly).
  - 2026-11-13: Graveyard Shift Census -> nothing (`cards_set_due` on a suspended card unsuspends it: Anki's own behaviour).
  - 2026-11-17: Filtered Deck Detour Roulette -> found the reposition count (see S8); tools otherwise return cards home sensibly.
  - 2026-11-18: Sleeping Card Hotel -> nothing beyond the seconds bug (see S5).
  - 2026-11-19: Filtered Deck as Mailbox -> led to S18's finds; The Accent That Joined a Study Group -> nothing.
  - 2026-11-22: Shuffle the Study Room Queue -> nothing (reposition of borrowed new cards sets their home due; forget/bury/answer/change_note_type behave).
  - 2026-11-23: Learning Cards on Parole -> nothing (reposition of review/learning cards counts 0; set_due "3!" on learning, forget on relearning behave).
  - 2026-11-25: Cram Deck Replay, Twin Tool Duel, Learning Cards on Leave -> nothing.

### C5. Sibling-state side effects
After every write tool, compare a snapshot of *other* card attributes (queue, due, flag, odid) for the cards you did not mean to change, and for the changed cards, every attribute except the one the tool names.
- How to apply: snapshot `get_cards` before and after; diff.
- Tried:
  - 2026-11-09: Pendulum Suspender -> found the unbury/unsuspend cross-effect (same bug as C3 above, `971e1c9`).
  - 2026-11-10: Tag Emoji Quarantine, Snapshot Detective -> nothing.
  - 2026-11-11: Reposition Zero Gravity, Filtered Doppelgänger -> nothing.
  - 2026-11-12: Reshuffle Without Ripples, Amnesia With a Diary -> nothing (reposition/set_due/forget touch only the named cards).
  - 2026-11-14: Accent Hunt Tag Sweep, Shuffle Without Neighbours, Flag, Peek, Unflag -> nothing.
  - 2026-11-17: Bystander Boundary Walk -> nothing.
  - 2026-11-25: Neighbour Watch, Description Auditor -> nothing (15 write tools changed only what they named).
  - 2026-11-27: Neighbour Watch for a Note Type Swap -> nothing.
  - 2026-11-29: Neighbour Watch for a Tag Rewrite -> nothing (rename_tag/add_tags/remove_tags/find_replace/update_notes/rename_deck/cards_move changed only what they name).
  - 2026-12-12: The Ångström Neighbourhood Watch, The Time Traveller Who Undoes and Then Asks Directions -> nothing.
  - 2026-12-29: The Tenant With Seven Private Arrangements (with C57) -> nothing.
  - 2026-12-30: The Census Held in a Hailstorm of Broken Emoji (with S36) -> nothing.
  - 2027-01-01: The Ward Round That Only Wakes One Triplet -> nothing (22 writes; only `answer_card` touches a sibling, by Anki's own burying).

### C11. Blank names -> moved to Proven as S17 on 2026-11-19 (earlier tries kept here)
- Tried:
  - 2026-11-17: Blank Name Séance -> nothing (blank deck -> "blank", blank rename_tag refused by Anki, blank note type refused; `rename_deck` "" renames the Default deck to "blank": Anki's own).
  - 2026-11-15: (extra check after the 10 workflows) -> nothing clear: Anki itself turns a blank deck into "blank" and accepts blank preset/note type names (left, ambiguous); `store_media` "" fails with Anki's BackendIOError.

### C13. Time and size knobs -> moved to Proven as S19 on 2026-11-20.

### C15. Every write is its own undo step (new 2026-11-19)
For each write tool: make an earlier probe write, call the tool, then check `undo_status().undo` is
"AI assistant: <tool>" and that one `undo` leaves the probe write as the next step. Catches tools whose Anki call
is not undoable and silently clears the undo history.
- How to apply: loop over every write tool in one script with a probe `add_tags` before each.
- Tried: 2026-11-19: (sweep after Typed Ballot Recount) -> confirmed S16's `update_deck_options` find and showed `set_deck_preset` with a new preset did the same (same fix `2b0dcf2`); all other writes are single undo steps (`check_media`, `store_media`, `delete_media` are declared non-undoable).
  - 2026-11-22: Undo Ledger for Every Drawer -> nothing (27 write tools, including the new scratch-collection checks, are one undo step each).
  - 2026-11-24: Preset by Its Badge Number -> nothing (`set_deck_preset` by id is one undo step).
  - 2026-11-27: Undo Ledger at the Photo Lab, One Rotten Label in the Tag Bag -> found refused media writes kept their empty undo step, fix `89580fc`. Moved to Proven as S22.

### C16. Parents and children (new 2026-11-20)
Give `::` hierarchies (deck `Par::Kid::Grand`, tag `med::cardio::ecg`, plus a prefix look-alike `Parallel`/`medic`) to every tool that
renames, removes, counts or configures by name, and check the children are treated as described and the look-alike is never touched.
- How to apply: one three-level deck and tag tree and one prefix twin; after each call list decks/tags and compare counts with what changed.
- Tried: 2026-11-20: (extra check after the 10 workflows) -> nothing (rename_deck/rename_tag move children, `Parallel`/`medic` untouched; `remove_tags ["med"]` also removes `med::cardio` and `delete_decks` counts named decks, not subdecks: see false alarms).
  - 2026-11-24: Grandchild Preset Inheritance -> nothing (preset on "Par" leaves children and "Parallel"; rename_tag/delete_decks as described).
  - 2026-11-25: Wrong Badge Parade, Negative Index Tag Tree -> nothing.
  - 2026-11-27: Grandparent by Badge Number, Prefix Twin Tag Pruning, Deepest Grandchild Limits -> nothing.
  - 2026-12-02: The Family That Moved Into the Kids' Room -> nothing (`rename_deck` "Par" -> "Par::Kid::Par" makes Anki create fresh parents and moves the tree under them; reported name is right; undo kept).
  - 2026-12-07: Kid Sits in Dad's Chair, Medic Versus Med Genealogy -> nothing (renames onto parent/child get Anki's "+"; a filtered child renamed with its parent and deleted sends only outside cards home; `rename_tag`/`remove_tags` never touch "medic" for "med").
  - 2026-12-24: The Family Reunion With a Stranger Named Almost Like Us (with S7) -> nothing (rename/delete/preset/options touch the family only).
  - 2026-12-28: The Family Photo Taken in Every Possible Order -> nothing (see S52).

### C18. Make Anki say no (new 2026-11-21)
For each write tool, find an input the tool passes through but Anki's backend refuses (a child of a filtered deck,
a tag with a space, a bad regex, an empty filtered search), make a probe write first, and check `undo_status().undo`
afterwards. Anki discards the whole undo history whenever one of its own operations fails mid-transaction, so every
such refusal must be caught by the tool before Anki is called.
- How to apply: one script, probe `add_tags` then the refused call, for every write tool; any `undo` of '' is a find.
- Tried: 2026-11-21: (sweep after Undo Insurance Audit) -> widened S16's find to `cards_move`/`add_notes` creating a deck under a filtered deck (same fix `7d9a1df`); `cards_move` into a filtered deck, `cards_flag 9`, `cards_set_due "abc"` and `cards_reposition -1` keep undo (Anki checks those before its transaction).
  - 2026-11-24: Musical Labels for Card Types, Zero-Width Study Room -> nothing (refused template rename and filtered-parent look-alikes keep undo).
  - 2026-11-28: Return to Sender With a Space -> nothing (`update_notes` with a space tag is cleaned by Anki; unknown field or missing note keep undo).
  - 2026-12-07: Overdue First, Please -> found `filtered_deck` order 8 wiped undo (fix `bb0d4dd`). Moved to Proven as S31.

### C19. Rename into your own look-alike (new 2026-11-22)
Rename each kind of named object to a twin of its own name (deck "Bio"->"bio", tag "Exam"->"exam", note type
"Basic"->"basic", template "Card 1"->"card 1", field "Front"->"front" and "Back"->"Back ", preset, filtered deck
"Cram"->"CRAM", media "A.txt" then "a.txt"): each must rename cleanly or refuse, never add a "+" copy or a second object.
- How to apply: one rename per name kind, then list that kind and count the objects.
- Tried: 2026-11-22: (extra check after the 10 workflows) -> nothing (all rename in place; "Back " is stored as "Back").
- Moved to Proven as S21 on 2026-11-24.

### C20. Wrong kind of id (new 2026-11-23)
Pass an id of one kind where another is expected: a note type id as a deck, a deck id as a note type, a preset id
as a deck, a card id as a deck in `cards_move`/`add_notes`. Each must be "not found", never act on another object
or create one named after the number.
- How to apply: collect one id of each kind (deck, note type, preset, note, card) and give each to every id argument.
- Tried: 2026-11-23: (extra check after the 10 workflows) -> nothing (all refused as "not found"; a card id that
  equals its note's id finds the note in `get_notes`: Anki gives both the same timestamp).
  - 2026-11-25: Wrong Badge Parade -> nothing; a card/note-type id as a *string* deck name in `cards_move`/`add_notes` creates a deck named after the number (documented "created if missing"; a deck may be named "2024"; left, ambiguous).
  - 2026-11-27: Grandparent by Badge Number -> nothing (see false alarms: ids made in one millisecond collide).
  - 2026-11-28: Wrong Key, Right Door -> nothing (note id given as card id works only because they share a millisecond id; see false alarms).
  - 2026-12-02: The Badge Swap at the Front Desk -> nothing new; `set_deck_preset` with a deck/note type/note id as `preset` creates a preset named after the number (a missing id is read as a name, like a string deck id; left, ambiguous).
  - 2026-12-24: The Form Filled In for Somebody Else (with S46) -> nothing on ids (all "not found").
  - 2026-12-25: The Library Desk That Lends Out the Reading Room (with S18) -> nothing (the deck named after a number comes from the check's own `rename_deck` "<id>::K").

### C21. Pre-check versus Anki's normalizer (new 2026-11-24)
Wherever a tool checks a name in Python before Anki sees it (`_require_no_filtered_parent` splitting on `::`,
casefold twins, digit-only ids), feed a name Anki normalizes differently: NFD, spaces around `::`, `A::::B`,
a no-break space, a zero-width space. The pre-check must reach the same verdict as Anki.
- How to apply: one probe write, then the call with each spelling; check the result and `undo_status().undo`.
- Tried: 2026-11-24: Zero-Width Study Room -> nothing (NFD, spaced, `::::` and no-break-space children of a filtered
  deck are refused before Anki; a zero-width space is a truly different deck name).
  - 2026-11-26: Zero-Width Tag Archaeology -> nothing (blank/nbsp/`x::`/`::x` tags and decks are cleaned by Anki and reported; undo kept).
  - 2026-11-29: Slash Spacing Study Room -> nothing ("Par :: Kid", "Par::  Kid", NFC/nbsp twins reach the same deck in create/rename/get_due_cards/cards_move/delete_decks; `Cram::::Sub` under a normal parent "Cram" is allowed; `list_decks` glob doesn't normalise spaces: left).
  - 2026-11-30: Edge-of-the-Map Deck With a Wobbly Slash -> nothing ("A ::B", "A::  B", " A::B ", "a::b" and a 300-letter child spelled with spaces reach the same deck in move/due/rename/options/delete).
  - 2026-12-24: The Witness Protection Office for Settings (with S21) -> nothing on decks (`rename_deck` reports Anki's cleaned name).
  - 2026-12-30: The Bouncer Who Checks for Invisible Hats (with S50) -> nothing (12 invisible spaces around a filtered parent; Anki and the check agree).

### C22. Engine-parsed strings (new 2026-11-25, found on its first try)
Wherever a tool passes a free-text string to an Anki parser (regex, search syntax, template, `{{c1::}}`), give it one the parser refuses. Refusal must come
before the write (check undo afterwards) and with a plain message. Validate by asking the same engine outside the operation (`col.db.scalar("select '' regexp ?", "(?i)"+pat)`), not with Python's `re` (different syntax).
- Tried: 2026-11-25: Refusal Paper Trail -> found `find_replace` invalid regex (fix `eb2d48f`); `search_*`/`filtered_deck` bad searches already keep undo.
  - 2026-11-26: Template Typo Tasting -> nothing (broken templates and bad searches in count/find_duplicates/study_stats/review_history/cards_flag are refused plainly and keep undo).
  - 2026-12-07: Two-Lane Cram Highway -> found the unchecked `search2` (fix `998137d`). Moved to Proven as S32.
  - 2026-11-30: Cloze Syntax Taste Test -> nothing (unclosed `{{#Front}}`, `{{Nope}}`, bad searches in filtered_deck/find_duplicates/cards_suspend refused and keep undo; template errors name a scratch copy "Basic-04d59", not "Basic": cosmetic, left).

### C23. Raw-int ceiling (new 2026-11-26, found on its first try)
Give every integer argument a value beyond 64 bits (10**30, 2**63): it ends up in SQLite or Anki's protobuf, which raise a raw TypeError/DBError/"Value out of range". Check for a clear refusal or a sensible clamp.
- How to apply: loop over all tools with `{param: 10**30}` (limits, days, offsets) and list every error that is not a ToolError.
- Tried: 2026-11-26: Giant Calendar Window -> found `study_stats` days and `review_history` limit crashed raw; fixed by clamping. `get_due_cards`/`cards_flag`/`cards_reposition` still give Anki's "Value out of range" (left).
  - 2026-11-28: Odometer Between Writes -> nothing new (same leftovers: Anki's "Value out of range").
  - 2026-12-04: The Thirty-One-Digit Shelf Label -> found ids beyond 64 bits in deck/note type arguments, fix `bf913a8`. Moved to Proven as S28. (`cards_edit` set due 10**30 still gives Anki's error: raw tool, "written as given"; left.)

### C24. Case folding that differs from lower() (new 2026-11-27) -> moved to Proven as S23 on its first try.
- Tried: 2026-11-27: Straße and STRASSE at the Deck Desk -> found `list_decks` filter, fix `76cf303`.

### C25. Names that sanitize to nothing (new 2026-11-28)
Names with only characters Anki strips ("", "/", "*", NUL, ".", "..", "a/") given to `store_media`/`get_media`/`delete_media`:
the tool must refuse or report the stored name, never a raw OS error. Same idea for names in other tools that Anki cleans.
- How to apply: one such name per file-name argument; list afterwards.
- Tried: 2026-11-28: Nameless Drawer Census -> found raw I/O errors, fix `9d0cdb6` (same fix as S17's new line).
  - 2026-12-18: The Guest Register With Nameless Guests -> nothing (`:`, `"`, `{}`, `::`, `#`, `^`, `/`, U+001F, NUL as field, template and note
    type names: refused plainly or stored as Anki cleans them; NUL/U+001F field names are kept, Anki's own; undo kept).
  - 2026-12-30: The Hotel for Guests Windows Won't Name -> nothing (16 names, incl. CON, COM1, `..`, 300 letters: the returned name lists, reads and deletes).

### C26. Malformed items inside object arrays (new 2026-11-29, found on its first try)
In every array-of-objects argument (`fixes`, `templates`, `updates`, `notes`) put one entry of the wrong shape (a string, `None`) and one whose
inner value has the wrong type (a list as `field`, `note_id` or `name`). The batch must refuse that entry or the whole call plainly, never crash raw and lose the report for the others.
- How to apply: one good entry, one malformed entry, one good entry; compare applied/refused with what happened.
- Tried: 2026-11-29: Half-Eaten Grammar Sandwich -> found `grammar_fix_words` raw crash (fix `75ef29a`). Same sweep: `update_notes`/`update_note_type`/`create_note_type`/`filtered_deck`/`update_deck_options` still give raw TypeError/AttributeError for a malformed entry (nothing is changed; left, see S15).
  - 2026-11-30: Rotten Item in the Field Order -> nothing new (`add_notes` reports a `None` note per item; `note_type_fields` add [None] a bare AssertionError, `review_history` [id, None] a raw TypeError: nothing changed; left).
  - 2026-12-02: The Pen Pal With Bad Handwriting, The Separator Smuggler -> nothing new (30 malformed inputs: raw errors as listed before, nothing half-applied; `add_notes` tags {"a": 1} stores tag "a": left, minor).

### C27. Booleans pass Python's number checks (new 2026-11-30) -> moved to Proven as S50 on 2026-12-25
`isinstance(True, int)` is true and `True == 1`, so a bool slips through any "is it a number" check inside a free-form object
(option dicts, field values, `reposition`, `field_map`) and is stored as 1/0 or as the text "True".
- How to apply: put true/false in every numeric or text slot of the untyped objects; compare what is stored.
- Tried: 2026-11-30: (sweep after Typed Postcards) -> nothing beyond S15's finds (deck options refuse true for numbers and 1 for booleans; `field_map`/`sort_field`/deck refuse it; `update_notes` tags true is a raw TypeError: left).
  - 2026-12-22: The Yes/No Vending Machine -> nothing new (true reads as 1 for limits/flags/days, refused in deck options and `cards_edit`; `set_deck_preset` true makes a preset "True": typed string, client error, left).

### C28. Blip the connection (new 2026-11-30) -> moved to Proven as S25 on its first try.

### C29. Grep the error text (new 2026-12-01, found on its first try)
Throw every integer knob (`start`, `step`, `limit`, `offset`, ...) a negative value and 2**32 and read the message that comes back: a refusal that
says only "Value out of range", "has no attribute", "KeyError" or "not subscriptable" is a missing plain check.
- How to apply: loop over knob x [-1, 2**31, 2**32] x tool; flag any error text that doesn't name the argument.
- Tried: 2026-12-01: Negative Position Parade -> found `cards_reposition` (start/step) and `get_due_cards` (limit) giving a bare "Value out of range" (fix in this run's commit).
- Moved to Proven as S27 on 2026-12-02.

### C30. Anki's own separators inside values (new 2026-12-02)
Anki joins fields with U+001F and tags with spaces in one text column. Put U+001F (and other control characters) into
field values, tags, deck names and `find_replace` replacements, then read the raw `flds`/`tags` columns: a note must
keep its field count, and Check Database must find nothing.
- How to apply: write with each tool, `col.db.scalar("select flds from notes where id=?")`, count `\x1f`; run `col.fix_integrity()`.
- Tried: 2026-12-02: The Separator Smuggler -> nothing (Anki strips U+001F from fields, tags and deck names itself).
  - 2026-12-04: Control Characters in the Postbag (with S15) -> nothing (U+001F/NUL in fields, tags, deck names and `find_replace` replacements are stripped; every note keeps 2 fields; Check Database clean. Anki keeps U+001F in note type/field names: left).
  - 2026-12-18: The Unit Separator Complaint Desk (with S29) -> nothing ("a\x1fb", "\x1f", " \x1f " in every string/list/object argument of 45
    tools: every note keeps its field count, Check Database clean; only the known raw `search_cards` order SQL error and `cards_set_due` InvalidInput).
  - 2026-12-07: Unit Separator Name Tags, Rename Into Your Invisible Twin (with S21) -> nothing new (U+001F kept in template, note type, field and preset names, stripped from filtered deck/media names and fields; editing "Card 1" finds the "Card 1"+U+001F twin, a field rename onto "Front"+U+001F is refused; wildcard-looking `rename_tag` olds are literal).
  - 2026-12-27: The Museum of Rejected Paperwork (with S31) -> nothing (U+001F in tags, fields, preset names).
  - 2026-12-30: The Time Machine With Sand in Its Gears (with C52) -> nothing (stripped from fields and tags, Check Database clean).

### C31. Schema versus handler (new 2026-12-04)
Compare each tool's declared `properties` with the argument keys its handler actually reads (`a["x"]`, `a.get("x")`,
helpers like `_card_ids`/`_page`): a declared argument nobody reads is a promise silently ignored; a read key that isn't
declared is a feature no client can find.
- How to apply: `inspect.getsource(t.fn)` for every tool, regex the `a[...]`/`a.get(...)` keys, diff with the schema.
- Tried: 2026-12-04: (sweep for Empty Wallet, Borrowed Badge) -> nothing (all 60+ tools read exactly what they declare).
  - 2026-12-05: The Fine-Print Enforcer -> led to S30 (enum values not enforced by handlers).
  - 2026-12-22: The Seismograph and the Unsigned Form -> led to S43.
  - 2026-12-27: The Town Where Every Street Is Named After Punctuation (with C45) -> nothing (every declared argument is read, and the reverse).
  - 2026-12-29: The Restaurant Inspector Who Orders Every Dish on the Menu -> nothing (only `confirm_full_sync`, read by the shared helper).

### C32. Refusals name only the tool's own arguments (new 2026-12-04) -> moved to Proven as S29 on its first try.

### C33. Empty needle (new 2026-12-06, found on its first try)
Give every text argument that means "what to look for" (`search`, `query`, `pattern`, `filter`, `old`) an empty, whitespace-only and null value, on the
destructive tools first. Anki reads "" and " " as "everything" or "between every character", so a guard that only tests `if a.get("query")` lets " " through.
- How to apply: loop over `delete_notes`, `cards_*`, `add_tags`, `find_replace`, `rename_tag` with "", " ", "\t\n ", None; count the notes afterwards.
- Tried: 2026-12-06: (sweep after Wrong-Typed Postcards) -> found `delete_notes` query " " deleted every note (and `cards_*`, `add_tags`, `find_replace` would have touched all): `_note_ids`/`_card_ids` only refused ""; now refuse blank text, fix `0aee7bc`. Also `find_replace` search ""/null, fix `a69a688`. Read tools (`list_media`, `list_decks`, `list_tags`) treat "" as all, as documented.

### C34. Second slot skips the guard (new 2026-12-07) -> moved to Proven as S33 on its first try.

### C35. Description numbering versus the engine's own list (new 2026-12-07) -> moved to Proven as S34 on its first try.

### C36. The confirmation prompt's own arithmetic (new 2026-12-08) -> moved to Proven as S35 on its first try.

### C37. Engine metacharacters in the output slot (new 2026-12-08)
Strings that are written, not searched (a `find_replace` replacement in plain mode, a grammar replacement, a new tag/deck name)
can still be read by an engine: `$0`, `$1`, `${0}`, `$&`, `\1`, `$$` in a Rust/Python regex replacement are group references.
- How to apply: plain-mode `find_replace` with each token as the replacement; read the stored field (it must hold the token literally).
- Tried: 2026-12-08: (side check for The Demolition Permit) -> nothing (Anki escapes plain-mode replacements; grammar replacements are letters only).
  - 2026-12-12: Dollar Signs in the Typesetter's Tray -> nothing on group tokens (stored literally); with S15 found the null replacement, see S15.
  - 2026-12-28: The Ransom Note Made of Regex Clippings -> nothing (16 tokens x 7 places stored literally; `\` and `^` are dropped from media names, and the reply gives the stored name).

### C38. Page walk (new 2026-12-09)
Read a paged tool one page at a time (`limit` 5, `offset` 0, 5, 10, ...) in every sort order it offers, join the pages and compare with
one unpaged call: every item exactly once, `total` the same on every page. Catches unstable orders (ties) and off-by-one offsets.
- How to apply: loop over `search_notes`, `search_cards` (default, `c.due`, `n.sfld desc`), `sql_query`, `review_history`, `list_media`.
- Tried: 2026-12-09: The Page-Turner With a Blank Bookmark -> nothing (12 notes with tied sort fields: each page walk returns all 12 once, total constant).
- Tried: 2026-12-14: The Page Walker Under Escort (with C39) -> nothing new (denied writes between reads leave no trace).

### C39. Deny leaves no trace (new 2026-12-10)
Code on the way to the Allow/Deny prompt (`describe_change`, deck/note type lookups) runs before the tool's undo step opens, so
anything it writes (a deck created by a lookup, a cached note type edit) would stay behind after a Deny and outside undo.
- How to apply: probe write, `time.sleep(1.1)`, snapshot col `mod`/`scm`, undo top, deck and note type names, notes' and cards' mod sums; Deny every ASK_FIRST tool (with a not-yet-existing deck too) and compare.
- Tried: 2026-12-10: (extra check after The Moving Company's Inventory Slip) -> nothing (7 denied calls, incl. `delete_decks` with a missing child deck, leave every value as it was).
  - 2026-12-25: The Backwards Ruler at the Permission Desk (with S20) -> nothing (9 denied calls leave everything as it was).
  - 2026-12-27: The Suggestion Box Where Every Slip Comes Back "No" -> nothing (6 denied calls leave everything as it was).
  - 2026-12-29: The Séance Where the Ghost Says No -> nothing after a No (16 denied calls, every table and the undo step the same); asking what may change *before* the answer led to S55.
  - 2026-12-31: The Receptionist Who Reads Every Name Badge Aloud (with S61) -> nothing (83 denied calls leave everything as it was).

### C40. Half an emoji (new 2026-12-11) -> moved to Proven as S36 on its first try.

### C41. Undo, then ask for directions (new 2026-12-12)
After `undo` of a rename, field add, template rename, preset, note type delete or filtered deck, every read and follow-up write must
see the old world (old names found, new ones "not found"), never a stale Python-side cache.
- How to apply: write, `undo`, then call the read tools and one write that depends on the undone change; snapshot cards before/after.
- Tried: 2026-12-12: The Time Traveller Who Undoes and Then Asks Directions -> nothing (8 undone changes: reads and follow-up writes see the old names, fields, presets; cards unchanged).
  - 2026-12-28: The Letter Addressed to Someone Who Was Never Born, The Queue-Jumper With a Time Machine -> nothing on undone objects; looking at the queue before the write led to S54.
  - 2026-12-31: The Hotel Room That Was Never Built (with S18) -> nothing (undone filtered decks, renames and deletions are gone, by name and by id).

### C42. Nothing selected means everything (new 2026-12-12) -> moved to Proven as S37 on its first try.

### C43. Cross-tool census (new 2026-12-13)
Ask the same fact through every tool that can answer it (`count`, `search_cards`/`search_notes` totals, `list_decks` totals, `list_tags` counts,
`study_stats` card counts, `sql_query`, Anki's own `is:` searches) on a collection with awkward data (suspended, buried, learning, a filtered deck
holding borrowed cards, a `Hall_*` deck, tags `x`, `x::y`, `x_y`, multi-card note types). Differences must be explained by a documented definition.
- How to apply: one script, build the awkward collection, print every tool's number side by side.
- Tried: 2026-12-13: Census (extra check after the 10 workflows) -> nothing (all totals agree; `list_decks` total_cards counts cards currently in that deck, so a deck whose cards a filtered deck borrowed shows fewer than `deck:` search: Anki's own; `study_stats` card_counts count suspended/buried cards under their type too: left).
  - 2026-12-26: The Commuter Who Is Counted at Both Stations -> nothing (7 tools' totals agree after every leg).
  - 2026-12-28: The Village Where Everyone Counts the Sheep -> nothing on counts (tree, due counts and `count` agree); its retention column is S42's find.

### C44. Wrap the call in the transport's own envelope (new 2026-12-14) -> moved to Proven as S57 on 2026-12-29
Send each tool call through `server.handle` as a raw JSON-RPC message with the wrong shape: `name` a list/number/null, `arguments` a string/list, `params` a list/string, `id` 0/false/list, a batch array, `protocolVersion` a list. Each must give an error reply (or a clear tool error), never an exception out of `handle` or a traceback with file paths.
- How to apply: `server.on_main = lambda fn, timeout=None: fn()`, then `server.handle({...})` for each shape.
- Tried: 2026-12-14: (extra check) -> nothing that breaks the server: `arguments` "x"/[1] and `name` ["count"] give a tool error holding a raw TypeError and traceback (client error, like `arguments` true: left); `params` "x" gives -32603; batches get -32600 (MCP has no batching).
  - 2026-12-24: The Guidebook Read Aloud to a Broken Loudspeaker (with S34) -> nothing (11 shapes, each gets a reply).
  - 2026-12-29: The Matryoshka That Never Ends (with S28) -> found requests that got no reply at all, fix `093cab9`. Moved to Proven: see S57.

### 2026-12-14 log of the picks
- S28 The Zip Code Longer Than the Planet / The Media Drawer Past Its Ceiling: found `review_history` limit -2**64 raw TypeError, fixed (see S28). 38 id-taking tool calls x 5 huge ids: "not found", undo kept.
- S29 (+S23, S4): nothing. S19+C39: nothing. S13+C30: nothing. S9+S5: nothing. S14: nothing. S25+S12: nothing. C38+C39: nothing.
- C44 invented and tried: nothing.

### 2026-12-13 log of the picks
- C26+C39 The Bouncer's Torn Clipboard: nothing (45 torn batches in 9 asking tools, Deny and Allow: nothing changes; `delete_notes`/`update_note_type` with a None/list entry still raise raw TypeError/AttributeError: left, as S15).
- S26+C18 The Schema Stamp Meets the Slammed Door: nothing (18 refused note type/field/template calls keep scm, undo and names).
- S27+C16 Grep the Error Texts of a Family Tree: nothing new (12 wrong-typed values x 4 family decks x 30 calls: only the known raw TypeErrors for typed strings and Anki's own SQL error for `order` "x").
- S7 The Promise on the Back of the List Tools: nothing (default limits 50/10/500/1000, 0 = all, review ratings and rating-0 manual entries match the descriptions).
- S4 Telegrams in a Foreign Alphabet of Numbers: nothing (ids/limits/offsets as 5.0, " 5 ", "5" agree across 25 calls; "5.0" as text is a raw ValueError: left, as before).
- C2 The Haunted Ward Round: nothing (learning, relearning, suspended, buried, borrowed cards through find_replace/change_note_type/remove template/delete_notes/delete_note_type: states kept, Check Database clean).
- S1+S21 Rename Into the Twin, Peek, Rewind: nothing (16 reads after each rename keep undo and rows; undo returns every rename home).
- S5 The Mile-Long Field and the Zero-Inch Ruler: nothing (2 MB field, 3000 tags, 100k-letter deck/tag names, 40000 ids work or are refused plainly; a 100k-letter search gives Anki's "pattern too complex": left).
- S33 The Understudy Who Gets the Second Line: nothing (second-slot limit2/order2/templates/fields/deck options refused whole with undo kept; `update_deck_options` name "  " is stored: blank preset names, left as before).
- S22+S23 Undo Turnstile at the Straße: nothing (every write with ß/sigma/İ/Kelvin/Å twins is one undo step).
- `update_notes` accepts an empty first field (Anki's editor does too; `add_notes` refuses it): left. See C43.

### 2026-12-12 log of the picks
- C5+S9 The Ångström Neighbourhood Watch: nothing (NFD/case/space twins of "Ångström" in suspend/flag/move/rename/remove_tags touch only its own cards; "Angstrom" untouched).
- C37+S15 Dollar Signs in the Typesetter's Tray: found `find_replace` replacement null deleted every match and reported success (numbers/lists/bools gave a raw TypeError); now refused plainly, fix `a779109`. (`$1`, `${0}`, `\1`, `$$`, `$&` are stored literally in plain mode.)
- S28 The Barcode Too Long for the Scanner: nothing (10**30, 2**64, -2**63-1 ids in 20 card/note tools: "not found", undo kept).
- S27+S21 The Name Tag Misprint Inquiry: nothing (every refusal names its argument; renames onto twins refused or get Anki's "+").
- S32 The Search Grammar Spelling Bee: see S32/S37. S25+S17 The Blank Envelope Through a Crackling Line: nothing (resent blank-name calls refused or reported as before).
- S18 The Study Room Asked to Hold a Wedding: nothing. S13 The Note Type Blueprint Sent Back to the Factory: nothing (Cloze, reversed and Image Occlusion echoes change nothing, scm kept; copies identical).
- C16+S24 The Empty Family Album: nothing new (29 empty-list calls refuse or do nothing; `add_tags` tags [] does nothing while `remove_tags` refuses: harmless, left). C5 The Time Traveller: see C41.

### 2026-12-11 log of the picks
- S31+S24 The Hollow Ballot Anki Throws Back: see S31 (empty learning steps are legal; `new.ints` [] and empty field/template lists refused plainly).
- S32 The Template Typo Tailor: nothing (11 broken template fronts refused by Anki's parser with undo kept; `{{c1::Front}}` on Basic is accepted, Anki's own).
- S28 The Googol Bookmark: nothing new (`cards_set_due` days "10**30" is Anki's InvalidInput: left, as before; everything else refused or clamped).
- C15 One Click, One Rewind on the Template Bench: nothing (7 note type writes are one undo step each). S2+S22 Punctuation Parade Through the
  Undo Turnstile: nothing (14 writes with `_ * " \` and emoji names, one undo step each).
- S21+C2 The Borrowed Cards' Home Gets a Twin: nothing (Cram -> "bio" is stored as "bio+" and reported; borrowed cards forget/set due and go home).
- C20 The Coat Check Mix-Up: nothing new (see false alarms). S1 The Librarian Who Reads Mid-Sentence: nothing (17 reads keep undo, rows, current deck).
- S28+S13 The Half-Emoji Telegram: preset echoes with 2**63/2**40/1e308 refused plainly, `get_note_type` -> `create_note_type` copies; see S36.

### 2026-12-10 log of the picks
- S3+C26 The Recital at the Crooked Post Office: nothing new (examples work; a malformed `updates`/`templates` entry still gives a raw TypeError/AttributeError, nothing changed: left, as S15). C16+S25 The Family Tree Read Over a Crackling Line: nothing (a resent rename/delete is "not found", a resent preset changes nothing, `Parallel` untouched).
- S32 Typos Fed to the Engines: nothing (16 parser refusals keep undo). S29 The Clerk Who Names the Wrong Form: nothing. S25+C2 Answer the Card That Was Moved Mid-Call: nothing (a resent `answer_card` logs another review: no idempotency key, by design; forget/move send a borrowed card home).
- C33+S18 Blank Search Into the Study Room: nothing (blank queries refused; a blank `filtered_deck` search is the whole collection, as documented). S13 The Cloze Blueprint Photocopy: nothing (the copy is a cloze type with 2 cards per two-cloze note). S9 The Café With a Capital Sign: nothing (see false alarms). S14+S4 One Note Type, Four Badges: nothing.

### 2026-12-09 log of the picks
- S33 The Understudy Who Never Gets a Line: nothing (bad second update/key/deck/id/section is refused whole, undo kept). S20 The Negative
  Ruler Archive: nothing. S10+S20 The Rotten Apple at the End of the Shelf: nothing.
- C26+S30 The Menu Board in the Wrong Alphabet: nothing new (`field_map`/`changes`/`rename`/`reposition` given a list or string still give a
  raw AttributeError, nothing changed: left, as S15). S30+S26 The Seismograph at the Enum Kiosk: nothing (scm never moved).
- S4 The Telegram Typed in Quotation Marks: showed seconds "0" vs 0 (see S19); everything else accepted.

### 2026-12-08 log of the picks
- S10+S14 The Field Desk's Rotten Apple Relay: nothing (bad item first/middle/last in `note_type_fields` refused whole, undo kept; "front" refused by note type tools, matched by search tools: as before).
- S17+S22 Blank Tickets at the Undo Counter: nothing (15 blank-name writes: one undo step each, or refused with the probe kept; `delete_media` [" "] keeps its step like every media write: by design).
- S9 The Kelvin Sign Census: nothing (Kelvin/Ångström signs are NFC-folded by Anki; "fish"/"FISH" reach the "ﬁsh" deck exactly as `col.decks.id_for_name` does).
- S21+S5 Rename to a One-Letter Twin: nothing (renames onto twins get Anki's "+" and are reported; 5000-letter deck names work).
- S19 Fractional Clock Hands: found `filtered_deck` search "" (the whole collection, as " " and Anki's window) refused with a false "No cards matched", fix `93b39c8`. (`answer_card` rating 2.5 grades Hard: typed integer, like `cards_flag` 2.5; left.)
- S24 Empty Envelopes to the Last Desks: found `remove_tags` tags [] rewrote every target note (mod/usn, so all sync) and removed nothing, fix `e1164b6`; `update_deck_options` {"new": {}} re-saved the preset and said "updated", fix `e4ada1d`. (`note_type_fields` with every list empty re-saves the note type, like no-change `update_note_type`: left.)
- S25+C27 Truthy Handshake in the Gap: nothing (ids true/false/0 echoed; `arguments` true is a raw TypeError: client error). S25 The Demolition Permit: see S35.
- S14 Tag Twins at the Census Bureau: nothing. S12 Same Word, Two Passports in the Grammar Basket: nothing (the second identical fix is refused "word not found"; every count is distinct targets).

### 2026-12-06 log of the other picks
- S11+S21 The Mirror Pond Rename Relay: nothing (renames onto sibling twins get Anki's "+" suffix and the tool reports it; presets "P2"/"p2 " stored as given: Anki's own; after `rename_tag` Final->exam a note keeps "exam" while the registry says "Exam": Anki's own). C5 The Bystander Ledger for Schemas: nothing (21 writes touch only named rows; field add/reposition rewrite notes by design). `update_notes` add_tags of an already-present tag bumps the note's mod (Anki strips the duplicate on save: left, cosmetic).
- S4 Numbers in Quotation Marks Night: nothing (strings and floats accepted or clear errors; `cards_flag` flag true -> 1, 2.5 -> 2: left, minor). S21 Sibling Name Swap Meet: nothing.
- S30+S23 Straße Enforcer: nothing (enum values refused clearly; " Empty "/"REBUILD" read after trimming/case). C27+C26 Truthy Impostors in the Batch: nothing new (bool ids refused as "not found"; raw AssertionError for `fields: [true]` as before). S5+S8 The Honest Till for Doubled Ids: nothing (counts equal distinct cards). S30+S26 Seismograph at the Enum Gate: nothing (scm never moved). S22 One Undo Step Per Drawer: nothing (28 writes are one undo step each).

### 2026-12-04 log of the other picks
- S22+C5 The Ledger That Watches the Neighbours: nothing (18 writes, one undo step each, only the named rows change). S1+S19 Stopwatch Between the Pen and the Eraser and S1+S2 Peeking Through Backslashed Keyholes: nothing (18 reads with fractional/huge knobs and `Hall_* "q"\b` names keep undo and rows).
- C16+S23 Straße Family Reunion: nothing new (STRASSE reaches the Straße tree in due/options/preset/rename/list_decks; `rename_tag`/`list_tags` "STRASSE" don't fold ß: Anki's own, left). S24+C20 Empty Wallet, Borrowed Badge: see S29. S16 Refusals at the Repair Shop: nothing (10 refusals keep undo).
- S25+S22 The Write That Fell Into the Gap: nothing (the relay resends only GET/HEAD; a POST in flight gets a quick 503, `tests/test_remote.py` covers it).

### 2026-12-01 log of the other picks
- S21 Twin Swap Meet: nothing (Anki's own "+" suffix, see false alarms). C2 Haunted Card Séance and Cram the Leech: nothing (answering a suspended/buried card revives it: Anki's own). C5+S9 Cloze Siblings' Quarrel: nothing.
- S1 Write-Then-Peek Origami: nothing. S3 Manual Reader's Dare: nothing. S12 One Deck, Three Spellings: nothing. S15+S1 Note Type Wrong-Footed and S10+C26 Rotten Batch: nothing new (raw TypeError/KeyError for a malformed `templates`/`updates` entry, nothing changed; left, as on 2026-11-29).

### 2026-12-05 log of the other picks
- S6+S9 The Café Passport Office: nothing (NFD twin note type is stored as "Café+" and reported; change_note_type there and back and deleting the twin keep notes). S6 The Second Funeral: nothing (deleting notes/decks twice is refused plainly; `delete_note_type` in use is one undo step that restores all notes).
- C20+S14 Wrong Passport at the Review Desk: nothing (a note id given to 11 card tools and a card id to 7 note tools are all "not found" and keep undo; `answer_card`/`get_notes` just lack the words "Nothing was changed").
- S11+S13 Photocopier With Cloze and Media: nothing (`get_notes` -> `add_notes` doubles cloze/HTML/tag notes exactly after a reopen; `get_cards` echo into `cards_edit` fails because `get_cards` shows "new"/"review" words, `cards_edit` is raw: left).
- C16 Tag Tree in the Wrong Soil: nothing (renaming a tag onto its parent/child/self-child moves the whole branch like Anki; "med::" gets "blank").
- S13+S10 The Batch That Read Its Own Diary: nothing (a bad field key in the middle refuses the whole `update_notes`; `add_notes` reports each note). S26+C27 Sync Seismograph With Truthy Impostors: nothing (`confirm_full_sync` must be exactly true; 9 look-alikes x 9 calls refused, scm never moved).
- S1+S25 Backup Between the Blips: nothing (`create_backup`, reads and a refused call keep the undo step and note mod; `check_media` clears undo: declared). S3 The Manual for the Back Rooms: nothing (the remaining examples work).

## Ruling out false alarms (check before calling anything a bug)

- Call `anki.lang.set_lang("en")` in the harness: real Anki always sets a language (`find_duplicates` "crashed" without it).
- Use realistic card states: a leech needs a review card that lapses, not a new card.
- When testing `undo`, make sure the last undo step is the one under test, not a setup call.
- An error that comes from Anki itself with a clear message (e.g. a filtered deck with no matching cards) is not a bug.

- Passing a string where the schema says boolean/integer (`suspend: "false"`) is a client error, not a tool bug (the schema is typed).
- Glob filters (`list_decks`, `list_tags`, `list_media`) treat `[...]` as a character class: that is standard glob behaviour.
- `find_replace` counts a case-insensitive `f`->`F` replace on already-`F` text as changed: Anki's own count.
- Anki's tags cannot contain spaces (it splits them); `rename_tag` to a name with a space is refused by Anki.
- `cards_set_due` with a numeric `days` fails: schema says string (client error).
- Anki strips `"` and `:` from field/note type names itself; filtered deck order 8 (relative overdueness) fails inside Anki's own API.
- `set_deck_preset` "default" makes a new preset beside "Default": Anki allows preset names that differ only in case (left, ambiguous).
- `remove_tags`/`rename_tag` ignore tag case and `find_duplicates` doesn't treat "cell" and "cell " as equal: Anki's own rules.
- `cards_flag` -1 or 8 and `filtered_deck_action` on a normal deck fail with Anki's own clear errors; `confirm_full_sync: "true"` (a string) is refused: typed boolean.
- `add_tags`/`remove_tags` with `tags: "exam"` (schema: array of strings) is a client error; only the untyped note specs of `add_notes`/`update_notes` accept a string.
- Harness: run the suites with `python3.13` if plain `python` is an older version without `anki`; `collection_info` needs `aqt.appVersion`, which the stand-in `aqt` lacks.
- `cards_set_due` on a suspended card makes it a due review (Anki's `set_due_date` does this itself); `list_decks` 'Spanish*' doesn't match 'Languages::Spanish': the glob is matched against the full name.
- `find_replace` with a field name no note type has changes 0 notes without an error (Anki's own; left, ambiguous). `filtered_deck` limit 0 -> 100 and `review_history` limit 0 -> 500 (defaults; ambiguous like `get_due_cards`). `cards_edit` with a wrongly typed value fails with Anki's TypeError ("written as given").
- `set_deck_preset` "Default " (trailing space) makes a new preset, like the case twin above (Anki allows it; left). `add_tags`/`remove_tags` return the number of notes targeted, not changed (description just says "notes"; left).

- `review_history` with `card_ids` given as one string splits it into characters (schema says array: client error, like `tags: "exam"`). `cards_forget` on new cards counts them (no Anki count to use; left). First `create_backup` in the test harness fails only because the harness has no backups folder.

- Anki adds a cloze note with no `{{c1::}}` as one blank card (as its Add window does after a warning); suspending a buried card replaces the bury, so unsuspend gives a new card, not a buried one (Anki's own). `tests/test_sidebar_attacks.py` "Explain still works afterwards" can fail once when the machine is busy; re-run it alone.
- `find_replace` regex replacement `$1t` is read by Anki (Rust) as a group named `1t` (empty): write `${1}t`. `get_cards` with the string "123.0" is "not found" (typed integers; left).
- `remove_tags ["med"]` also removes `med::cardio` (Anki's tag matcher includes children, as in the Browser); `delete_decks ["Par", "Par::Kid"]` reports 2 though Par's grandchild went too (counts named decks; left). `cards_move` to `"CHEM::"` makes `Chem::blank` (Anki's own name cleanup).

- `store_media`/`write_data` drop `*` from names ("a b_*.txt" is stored as "a b_.txt"), so `delete_media` of the asked name is "not found": use the returned name. `delete_decks ["Default"]` reports 1 deleted while Anki keeps the (emptied) Default deck: Anki's own; left.
- `filtered_deck_action` rebuild of a filtered deck whose search now matches nothing succeeds with 0 cards (Anki's own; only creating one with no cards is refused). `add_notes` with a note type whose template shows only an empty field adds the note (Anki adds a blank card).
- Local harness: plain `python` here may be 3.11 (the suites need 3.12+ f-strings, CI uses 3.13): install deps for `python3.13` and run the suites with it.
- Local harness: `test_remote.py` leaves `wrangler dev` processes running; after several full runs they fill memory and the sidebar suites get killed. `pkill -f "wrangler-dist/cli.js dev"` between runs.
- 2026-11-24: `test_sidebar_attacks.py` "Explain still works afterwards" failed in about half the local runs, even alone on an idle machine and with tools.py at HEAD; passes on re-run (timing flake, not a tools bug).

- `rename_deck` onto a taken deck name stores "Name+" (Anki's own; the tool reports the real name); `rename_deck` "Chem" to "Chem::Bio::Chem" re-creates the missing parents (Anki's own). `answer_card` on a buried card unburies it (as with suspended). After `cards_edit` set `did` to a filtered deck (raw, "written as given"), `cards_set_due` fails with "home deck is filtered" and loses undo: misuse of the raw tool, not a bug.

- Harness: decks, notes and cards created in the same millisecond share an id, so a note id passed as a deck can "find" a deck (and the preset id 1 is the Default deck's id 1); `time.sleep(0.01)` between creations before testing wrong-kind ids. Unknown arguments are ignored (`study_stats` has `query`, not `deck`; `set_deck_preset` takes `decks`).
- Arrays of strings given a `None` or a number (`add_tags ["a", 5]`, `delete_media [None]`) fail with a raw TypeError: client error (typed schema), like `tags: "exam"`.

- Writes with a query that matches nothing (`cards_suspend`, `cards_flag`, `cards_move`, `delete_notes` on `deck:nonexistent`) and no-change `update_note_type`/`remove_tags`/`clear_unused_tags` leave an empty undo step: Anki's own; left (`add_notes` [] and `add_tags` with no match do not).
- `update_note_type` with a template `new_name: ""` is a silent no-op; `note_type_fields`/`create_note_type` refuse blank field names but Anki accepts whitespace-only template and note type names (left, Anki's own).
- A filtered deck named "Cram :: Sub" makes a normal parent "Cram"; `cards_move` into `Cram::::Sub` then creates `Cram::blank::Sub` under it: legal, the parent isn't filtered. An `add_tags` that changes nothing leaves an empty undo step (Anki's own).
- 2026-11-30: `find_duplicates` field "" fails with Anki's SearchError about a colon (misleading, nothing changed; "  " or an unknown field returns []: left). `cards_set_due` "-1" is Anki's InvalidInput. A field given as NaN is stored as "nan" (not valid JSON, so no real client sends it).
- 2026-11-30: A Deploy relay failure right after "NOTE relay restarted ... (3 of 3 allowed)" lines is not only the environment: reproduce it locally by dropping the add-on's connection with a slow reconnect (S25) before blaming Cloudflare.

- 2026-12-01: `filtered_deck_action` takes `deck`, not `name`; `get_cards` returns a plain list; `update_note_type` `templates: [{"name": 5}]` asks for the full-sync confirmation before checking the name (left). Daily tests "failed" because GitHub refused to start the job (billing), not code.

- 2026-12-02: `cards_forget` on a suspended card makes it a plain new card (Anki's own `schedule_cards_as_new`). A raw `col.db.execute` in a test clears Anki's undo history: make a fresh probe write after it. Daily tests run 46834272607 "failed" only in `test (beta-dev)`; main's own job passed. Local `test_site_check` skips when Playwright isn't installed for python3.13.

- 2026-12-04: `find_replace` takes `search`/`replacement`, `store_media` `data_base64`, `note_type_fields` `name`: a raw KeyError for a wrong key is a missing required argument (client error). `add_notes` refuses a second identical note in the same call as a duplicate (by design). A deck created by an earlier step with a digit-only name is then found by that name, also when given as a number.

- 2026-12-05: a note id equals its card id when both were made in one millisecond (bump `cards.id` by SQL before wrong-kind id tests). A missing required argument gives a raw KeyError (client error). `store_media` path inside the harness's temp folder is refused as Anki's own folder: harness artifact. `collection_info` needs `aqt.appVersion`, `gui_*` need a real window.

- 2026-12-06: `update_notes` add_tags with a tag the note already has bumps the note's mod (Anki's `add_tag` appends and strips the duplicate on save); `rename_tag` onto a case twin leaves the other note's own spelling. Anki's own; left. `create_backup` in the harness fails with BackendIOError (no backup folder).

- 2026-12-07: when testing filtered decks by hand, `get_or_create_filtered_deck(0)` comes with a default search term ("deck:Default is:due"): clear `search_terms` before adding yours, or every order "matches no cards". `find_replace` whose replacement only adds U+001F counts notes as changed though Anki strips it (Anki's count; left).

- 2026-12-08: Anki's deck lookup equates "fish" and "ﬁsh" but its `deck:fish` search doesn't (Anki's own). `rename_tag` T -> u
  while another note has "U" leaves that note with both "u" and "U" (Anki's own `tags.rename`). A test that adds notes in the
  middle of `tests/test_confirm.py` breaks its later `count() == before - 1` checks: append new checks at the end.

- 2026-12-09: a `tests/test_confirm.py` check that leaves an Allow in `answers` (because the call is now refused before asking) makes
  the next prompt say yes: clear `answers` after such a check.

- 2026-12-10: `store_media` "Café.txt" is stored as "café.txt" (Anki lower-cases media names), so `delete_media`/`get_media` of the
  capitalised name are "not found": use the returned name, as for `*`.

- 2026-12-13: harness: `libegl1` is needed to import `aqt` for the dialog/AnKing/sidebar suites; when `apt-get` can't fetch it they fail on import, not on code. `answer_card` called in a loop on the same card needs a fresh queue top ("not at top of queue" is Anki's own).

- 2026-12-11: `cards_move` deck given as a digit-only string of an id that doesn't exist (e.g. a note type id) creates a deck named after
  the number (a string is read as a name, as C20's preset note says; left, ambiguous). An echoed `get_deck_options` preset is refused while it
  still holds the FSRS keys (read-only by design: drop them first).

- 2026-12-18: `update_deck_options` stores a wholly unknown key ({"Front": "x"}) and reports it "updated": only case/space twins of real keys are
  refused, and add-ons keep their own keys in presets (left). `store_media` data_base64 drops U+001F/no-break spaces like line breaks (Python's
  `split()`): not base64 data, nothing corrupted (left).

- 2026-12-19: `create_deck` "<number>::Kid" makes a normal parent deck named "<number>", so a later deck argument given as that number
  as text finds that deck by name (names win over ids), not the filtered deck with that id. `filtered_deck_action` doesn't ask first, so
  a Deny test can't stop it.

- 2026-12-21: `study_stats` new_learned counts a new card only when its first answer wasn't Again (a card failed once, then learned today, is
  left out; ambiguous, left). Between midnight and the 4 am rollover a card due "today" gets tomorrow's calendar `due_date`: Anki's card info
  and Browser do the same (now + days), not a bug. `get_cards` [] and `get_notes` [] return [] (reads, harmless).

### C45. Hand every listed name back as its own filter (new 2026-12-15) -> moved to Proven as S61 on 2026-12-30
Take each name a list tool returns (decks, tags, media files) and pass it unchanged as that tool's own `filter`/`pattern`. A tool that lists a name must find it again by that name.
- How to apply: create a deck "Plan [A]", tag "Plan[A]", file "pic[1].txt"; loop `list_*` output into `list_*` filter and compare.
- Tried: 2026-12-15: (extra check) -> nothing new: brackets read as a character class, the known standard-glob false alarm; every other awkward name finds itself.
  - 2026-12-27: The Town Where Every Street Is Named After Punctuation -> nothing (11 punctuation names find themselves).

### 2026-12-15 log of the picks
- S5+S18 The Cram Session at the Zero Line: nothing (limit/offset 0, -1, 10**9 on a filtered deck; moves, adds, presets refused clearly). S23+C31 The Kelvin Sign Parcel Check: nothing (Kelvin/ß twins agree with Anki; declared-but-unread keys are all read through helpers). C25 The Mailroom With Only Dots / The Ghost Names Registry: nothing (media names get Anki's `_` cleanup, returned name is reported; blank deck/tag names become "blank"). S15+S24 The Hollow Delivery Truck: nothing. C5 Bystander Audit / Reposition Roll Call: nothing (14 writes, no unnamed card attribute changed). S25+C31 (covered by test_remote baseline): nothing. S27 error-text sweep and S30+S26 menu-board sweep: nothing new (only missing-required-argument KeyErrors, a known client error).
- C45 invented and tried: nothing.

### C46. Everything the engine can emit survives the reply envelope (new 2026-12-16)
Make a read tool return values JSON can't hold naturally (blobs, 1e999/NaN, 64-bit ints, lone surrogates from `char()`, NUL) and push the
whole reply through `server.handle` and `json.dumps(..., allow_nan=False).encode()`: the app must get a valid reply, never an encoding crash.
- How to apply: `sql_query` with `x'00ff'`, `1e999`, `5/0`, `randomblob(4)`, `char(0xD83D)`, `'a\x00b'`; dump the reply strictly.
- Tried: 2026-12-16: SQL Smuggling Through the Read-Only Window (extra check) -> nothing (blobs are byte lists, inf/NaN/div-by-zero become null, lone surrogates become U+FFFD; `'a\x00b'` is a plain DBError text).
  - 2026-12-18: The Mojibake Photo Album -> nothing that drops a reply: a media file named with bytes that aren't UTF-8 (`bad\xff.txt`) is listed
    by `list_media` as `bad\udcff.txt` and the transports escape it; but `get_media`/`delete_media` then refuse that name as "a broken character",
    so the file can't be read or trashed by name (Linux only, rare; left).
  - 2026-12-23: The Parcel Too Long for the Letterbox -> found `get_media` of a file over about 590 KB came back as base64 cut at the server's 800,000
    characters (a broken file, reported as success), fix `80030f2`. Moved to Proven: see S48.

### 2026-12-16 log of the picks
- S4 The Lighthouse Keeper's Rating Log: nothing (rating "3", 3.0, " 3 ", "03" all grade Good; `answer_card` rating true grades Again, "good"/null/list raw errors: typed integer, left like flag true).
- S34 The Menu With Seven Flavours of Flag: nothing (order list in the description still matches Anki's labels 0-8; flags 0-7 as before). S15 Wrong-Typed Fields on the Night Shift: nothing new.
- S17+S37 The Blank-Query Eraser Race: nothing (14 query-taking writes x 7 blank/whitespace/nbsp/zero-width/None queries: no note or card changed).
- S7 Promise Karaoke at the Tag Shelf: nothing. S26+S3 The Schema Stamp Meets the Documented Examples: nothing (12 writes, scm never moved).
- S32 SQL Smuggling Through the Read-Only Window: nothing (22 smuggling variants, stacked/ATTACH/PRAGMA/EXPLAIN refused, notes and undo untouched). A `;` inside a string literal (`like '%;%'`) is refused as "takes one SELECT statement": deliberate and tested in tests/test_edge.py ("conservative"), left.
- S35 The Permit Clerk With Punctuation Troubles: nothing (11 asking calls on `Hall_*`, `Hall "q"`, `Hall\b`, `A_B`, `Lab*`, `T_1`/`T"q`: prompt counts match, Deny leaves decks/notes/scm/undo as they were).
- S16+S29 Refused Telegrams Between Two Funerals: nothing (26 refused writes keep the probe undo step; no refusal names a foreign argument). S33+S1 The Understudy Who Reads Mid-Scene: covered by the sweeps above, nothing.
- C46 invented and tried: nothing.

### C47. Characters the engine drops (new 2026-12-17) -> moved to Proven as S38 on its first try.

### 2026-12-17 log of the picks
- S33+S5 The Second Cram Lane at the Zero Line: found `filtered_deck` order2 8 gave a raw "ambiguous column name: data" and wiped the undo
  history; the cause is wider: order 8 (Anki's relative overdueness) with any search that reads notes (text, `tag:`, field, `note:`) in
  either slot. Now refused before Anki with a plain message, fix `f2a1ce9`. (limit2 0 -> 100 default, 1.5 -> 1: left, as limit.)
- S27+C46 The Error That Couldn't Be Mailed: found the NUL query, see S38. (inf/NaN arguments give raw OverflowError/ValueError: not
  valid JSON, no real client sends them; left.)
- S12 The Reposition Queue With Twin Tickets: nothing (a card given as 5, "5", " 5 " is repositioned once, same as given once).
- C44 The Envelope Inside the Envelope: nothing new (" count " is an unknown tool; ids 2**70/1.5/""/[1]/{} echoed; `method` null with an
  id gets no reply, like a response: left). S21+C44 Rename the Deck by Registered Post: nothing (renames onto twins get Anki's "+").
- C2+C31 The Leech Whose Schema Was Read Aloud: nothing (forget on learning/relearning/suspended/borrowed cards; both flags read).
- S15+S13 The Note Echo With a Typo in the Stamp: nothing new. C37 The Regex Clerk's Dollar Bill: nothing (regex mode follows Rust:
  `$name`/`$3` are empty groups; written names keep `$1`/`\1` literally). S12+S34 The Rating Ballot in Two Alphabets: nothing.
- S27+S20 The Slice That Ate the Last Template: nothing (every slice on an argument clamps negatives).
- C47 invented and tried: found the NUL query (moved to S38).

### C48. Rename, then call it by its new name (new 2026-12-18) -> moved to Proven as S39 on its first try.

### 2026-12-18 log of the picks
- S38 The Invisible Ink Eraser, C25 The Guest Register With Nameless Guests, C46 The Mojibake Photo Album, C30+S29 The Unit Separator
  Complaint Desk: see their own lines (nothing fixed).
- S30+S13 The Menu Card Returned With Edits: nothing (still only two enums; note type, note and card echoes write back unchanged; the preset echo
  is refused for its FSRS keys, as before).
- S16+S17 The Blank Signature on the Undo Slip: nothing (6 blanks x 28 name slots: refused calls keep the probe undo step; accepted ones are
  Anki's own names, e.g. blank preset and note type names).
- S3 Reciting the Manual to a Fresh Collection: nothing. S5 The Ruler With Rubber Ends: nothing (`limit ""` gives a raw ValueError in
  `sql_query`/`search_cards`/`grammar_check_cards` but means "default" elsewhere: typed integer, client error; left).
- S14+S11 The Card-Type Name Choir After a Nap: nothing (template and note type names keep Anki's spacing; reply matches the reloaded note type).
- S22+S11 Thirty Turnstiles, One Ticket Each: nothing (every write is one undo step; undo plus a cache drop restores decks, note types, presets,
  tags, notes and cards).
- C48 invented and tried: found the `update_note_type` full-sync demand (moved to S39).

### C49. A collection born in another language (new 2026-12-19) -> moved to Proven as S40 on its first try.

### 2026-12-19 log of the picks
- S5+S3 The Tape Measure Read Aloud From the Manual: nothing (limits 0/-1/1/10**9/"0" and huge offsets on 6 paged tools agree with `count`).
- S21+S9 The Rename Into the Neighbour's Accent: nothing (deck onto an NFD twin gets Anki's "+" and is reported; template onto a twin refused).
- S18 The Study Room Used as a Mailbox, Again: nothing (emoji filtered deck by name/twin/id refused everywhere, cards stay; `create_deck`
  "<id>::Kid" makes a parent deck named after the number, which later calls then find by name: harness artifact, see false alarms).
- S1+C37 The Dollar Bill Between the Pen and the Eraser: nothing (`$1 ${0} \1 $$ $&` stored literally; 18 reads keep undo and note mods).
- S11 The Preset's Haircut and the Long Nap: nothing. S3+S1 Reciting the Manual Between Brushstrokes: nothing.
- C39 The Permit Slip Torn Up at the Door: nothing (8 denied calls leave everything as it was).
- S6 The Rubber Stamp Pressed Twice, Then Peeled: nothing. S26+S30 The Seismograph at the Menu Board: nothing (still only two enums; scm flat).
- S26+S22 The Turnstile Under the Seismograph: nothing (26 writes, one undo step each, scm flat).
- C49 invented and tried: found `add_notes`' "Default" fallback (moved to S40).
- Daily tests 50504511192 failed only on `test_deck_actions` "README shows each button's symbol" (README lacked 🆕); already fixed on main by `cd0cc6b`.

### C50. Derived values versus Anki's own card info (new 2026-12-20) -> moved to Proven as S42 on its first try.

### 2026-12-20 log of the picks
- S34+C2 The Timetable of the Borrowed Cards: found the 1753 due date of borrowed cards (C2 moved to S41). Queue and type labels match Anki's enums.
- C31 The Contract Reader at the Tool Counter: nothing (only `confirm_full_sync`, read by the shared full-sync helper).
- S26+C20 The Seismograph Under the Wrong Badge, C20 The Lost-Property Office: nothing new (scm never moved; card ids in note slots and note ids
  in card slots are "not found"; digit-only text ids make decks/presets named after the number, as before).
- S18 The Study Room as a Return Address: nothing (reads by name, twin, id all reach the filtered deck; `filtered_deck` with a case twin of an
  existing filtered deck updates it and takes the new spelling, like a rename; left).
- S36+C20 The Half-Emoji Badge Number: nothing (24 id slots refused plainly, replies encode). S22+S27 The Undo Ledger of the Deck Workshop: nothing.
- S37+S22 The Empty Search Party With Receipts: nothing (15 query writes change nothing; the empty undo steps are Anki's own, as listed).
- S14 The Preset Name Choir: nothing new (case/space twins make new presets: listed false alarm; NFD finds the preset). C19 The Mirror Rename at
  the Cram Desk: nothing (filtered deck, note type, field and template rename to their case twins in place).
- C50 invented and tried: found the 1969 learning-card date (moved to S42).
- AnKing weekly fit failed on 2026-12-20 with "Name or service not known" reaching the relay (the RELAY_URL secret's host didn't resolve): not this
  run's workflows and not code; left for a person.

### C51. The hour before rollover (new 2026-12-21)
Anki's day starts at the rollover hour (default 4 am), so between midnight and then the calendar date and Anki's "today" differ. Run every tool
that works out a day (`get_cards` due_date/due_in_days, `study_stats` days, `cards_set_due` "0", `get_due_cards`, `review_history` time) with the
local clock in that hour and compare with Anki's card info, `col.studied_today()` and `is:due`.
- How to apply: run the harness with `TZ` set so local time is 00:00-03:59 (e.g. Asia/Shanghai at 18:xx UTC); move a revlog id to just after
  `col.sched.day_cutoff - 86400`; compare each tool's day with Anki's.
- Tried: 2026-12-21: (extra check) -> nothing (due dates follow Anki's card info, today's stats count reviews since the last cutoff as Anki does).
  - 2026-12-25: The Night Shift That Studies at a Quarter to Two (with S7) -> nothing (01:45 local; due date, stats and history agree with Anki).

### C52. Redo survives a look (new 2026-12-22)
After `undo`, Edit > Redo should still offer the undone change once a read-only tool has run (S1 only checks undo).
- How to apply: write, `undo`, one read tool, then compare `col.undo_status().redo`.
- Tried: 2026-12-22: The Ticket Stub Museum -> `get_due_cards` for a deck other than the current one turns "Redo add_tags" into "Redo Select Deck":
  it must select the deck and undo that, and any new Anki operation drops the redo list. Anki offers no way to read another deck's queue or keep
  redo, so left; don't count it as fixed.
- Tried: 2026-12-26: The Time Machine That Must Not Be Leaned On -> 11 read tools keep Redo, but a *refused* or no-op write (`cards_move` with an unknown id, `cards_flag` 9, `add_notes` with a
  duplicate) replaces it with a Redo of its own empty step: `tools.call` opens the undo step before the tool can refuse, any new step drops Anki's redo list, and undoing the empty one lands on
  it. Tools that ask first and are refused before that keep it. No way to restore redo from Python; left, don't count it as fixed.
- Tried: 2026-12-30: The Time Machine With Sand in Its Gears (with C30) -> nothing (15 reads with U+001F in their arguments keep Redo).
- Tried: 2027-01-01: The Museum of Unmade Decisions, Entered Backwards (with S20) -> nothing new (17 of 18 reads keep Redo; `get_due_cards` for another deck doesn't, as above).

### 2026-12-21 log of the picks
- S7 The Contract Lawyer at the Review Log: found the FSRS difficulty shown as ease (see S7, `8970e39`).
- S4+S42 The Fortune Teller Who Reads Card Numbers Aloud: nothing (8 card states x 4 id shapes match `card_stats_data`; search_cards == get_cards).
- S20 The Archivist Who Counts Backwards, S18+S20 The Cram Room's Backward Queue: nothing (limit/offset -1/-2/past-end in 7 paged tools return
  all or refuse plainly; `get_due_cards` on a filtered deck refuses -1).
- S8 The Undertaker's Honest Receipt: nothing (counts match notes whose mod moved; dupes counted once).
- S31 The Template Workshop Anki Sends Back: nothing (56 Anki-refused or rewritten calls keep undo; `cards_set_due` "1-"/"!"/"" raw InvalidInput, as before).
- S24+S42 The Empty Envelope at the Card Info Desk, S13+S1 The Photocopy Pinned Between Pen and Eraser: nothing (echoes accepted, 13 reads keep
  undo and every mod; the preset echo is refused for its FSRS keys, as before).
- S3+C33 Reading the Manual Into an Empty Room: nothing (`rename_tag` old NUL/zero-width/BOM changes 0 notes; `find_replace` field "\x00"/" "
  changes nothing; blank reads are the whole collection, as documented).
- S39+S36 The Renamed Ghost With Half a Smile: nothing new (`note_type_fields` applies rename, remove, add, reposition in that order; half-emoji
  names refused).
- C51 invented and tried: nothing.
- Daily tests for 2026-12-21 hadn't run yet at 18:41 UTC (WAIT); the other workflows' latest runs on main passed.

### 2026-12-22 log of the picks
- Each pick is logged under its own strategy. False alarms: `col.db.all` rows and `col.decks.all()` come back in no fixed order (sort before comparing
  snapshots).
- Harness: suites run side by side break each other (they share `dist/`, one Anki instance per user, fixed `/tmp` names, leftover `wrangler dev`).
  Give each its own copy and `unshare -m -p -f --mount-proc --kill-child` with a private `/tmp`; the git suites (`test_merge_*`,
  `test_changed_vs_main`) need the real `/tmp` for commit signing. `test_real_anki_decks` "the add-on loaded without errors" fails under load, also on
  unchanged code: it reads Chromium's "could not initialize Vulkan" as an error; run it alone. `uv pip install` took 3 s where `pip` stalled.
- Desktop tests (macOS) runs 51122894699 and 51126229833 "failed" only because GitHub had no macOS runner free ("job was not acquired"): not code.

### 2026-12-23 log of the picks
- S26+C41 The Amnesiac Archivist's Second Visit: nothing (8 undone changes; scm moves only for `note_type_fields` and `delete_note_type`).
- S17 The Nameplate Shop That Sells Nothing: nothing new (blank preset, template and zero-width names are Anki's own, as listed). S31 (with S9): nothing.
- C52+S38 The Redo Button Under a Glass Bell: nothing (9 reads keep Redo; NUL-only queries are blank everywhere). C33+S4: nothing (12 blank or empty
  queries x 13 writes change no note or card). S37 (with S14): nothing. S13: nothing (note echoes still accepted). S15: nothing.
- C43+C45 The Census: totals agree; only `C [1]`/`p[1]` don't find themselves (glob brackets, listed). See S47.
- C53, C54, C55 invented and tried: each found a bug (S45, S46, S47).
- Harness: `test_real_anki_decks` "loaded without errors" (Vulkan) failed in most runs with a private `/tmp`, and passed on every commit when run alone in the
  real one. `test_real_anki` "and sends the card" failed once in two runs of one commit beside other suites (timing, sidebar).
- Desktop tests (macOS) 51392950552 "failed" again only because GitHub had no macOS runner free for the beta-dev job; main's own job passed.

### C56. The terminator inside the quotes (new 2026-12-24) -> moved to Proven as S49 on its first try.

### C57. The form's other boxes (new 2026-12-24)
Some Anki calls save a whole form (`UpdateDeckConfigs`, filtered deck, note type change): a field the tool doesn't fill in goes back to its default.
- How to apply: list the request message's fields (`X.DESCRIPTOR.fields`), set each related setting to something unusual (ignore-review-limit, parent limits, custom
  scheduling, a deck's own and today-only limits), call the tool, and diff all of `config` and the deck afterwards.
- Tried: 2026-12-24: (extra check in The Family Reunion) -> nothing (`update_deck_options` and `set_deck_preset` keep every collection-wide and per-deck setting).

### 2026-12-24 log of the picks
- Each pick is logged under its own strategy. False alarms: a raw `<` in a field ("1 < 2") is read as the start of a tag up to the next `>` (Anki's editor stores
  `&lt;`); a misspelling used in 3 or more other notes of `tests/test_grammar.py` ("teh") is refused as intentional: use a fresh word in a new check.
- Left: `cards_edit` with a `did`, `nid` or `ord` that doesn't exist is stored ("written as given"); `filtered_deck` "" is named "blank" and the reply gives only the id.
- Harness: `test_install_screenshots`, `test_real_anki_decks` and `test_real_anki` start real Anki and fail with "Already running; reusing existing instance" side by
  side: run those three one after another, the other suites 3 at a time beside them (all 54 in about 4 minutes, no private `/tmp` needed).
  - 2026-12-29: The Tenant With Seven Private Arrangements (with C5) -> nothing (own limits, today-only limits, description and add-on keys survive 9 deck tools; a filtered deck keeps its preview delays).

### C58. Names that are the engine's own words (new 2026-12-25) -> moved to Proven as S51 on its first try.

### 2026-12-25 log of the picks
- Each pick is logged under its own strategy. False alarm: after `change_note_type` from cloze, Anki can give a new blank card the id of a card it just deleted (ids are
  "now" or the highest + 1), so counting vanished ids shows one fewer than `cards_deleted`; compare `ivl` too. The count is right.
- Left: the `update_note_type` prompt says `sort by "1"` when the sort field is given as its index.
- Desktop tests (macOS) runs 51819456774 and 51821355577 "failed" only because GitHub had no macOS runner free for the main job: not code.
- Harness: give each worker its own copy of the tree (they share `dist/`) and its own `ANKI_SINGLE_INSTANCE_KEY`, and the real-Anki suites can run beside the others.
  Three full runs at once made `test_real_anki_decks` (Vulkan), `test_remote` (relay start) and `test_preflight` (`/tmp/preflight-disk-check.bin`) fail; each passed alone.

### C59. Same entries, another order (new 2026-12-26) -> moved to Proven as S52 on its first try.

### 2026-12-26 log of the picks
- Each pick is logged under its own strategy.
- Desktop tests (macOS) runs 51972532078 and 51974397138 "failed" only because GitHub had no macOS runner free: not code.
- Harness: two full runs at once (each suite in its own copy) still made `test_real_anki_decks` (Vulkan) and `test_sapbert_relay` (relay start) fail now and then; each passed when run again alone.

### C60. Another computer's path rules (new 2026-12-27) -> moved to Proven as S53 on its first try.

### 2026-12-27 log of the picks
- Each pick is logged under its own strategy.
- False alarms: `Back+` is a different name from `Back` (Anki keeps the +); `cards_edit` flags 9 is stored ("written as given"); a control character such as NUL stays in a field name (Anki's own; left).
- Harness: the checkout is shallow, so `git clone --shared` copies objects instead: write `.git/objects/info/alternates` yourself to test an uncommitted `git write-tree`. The sidebar and real-Anki suites mostly wait, so
  they can run in lanes of their own beside the quick ones.

### C61. Warm the engine first (new 2026-12-28) -> moved to Proven as S54 on its first try.

### 2026-12-28 log of the picks
- Each pick is logged under its own strategy.
- False alarms: renaming a field to "FrontSide" leaves the front blank ({{FrontSide}} is Anki's own word; Anki allows the name; left). In regex mode `$1x` is a group called `1x` (Rust; write `${1}x`).
- Harness: `while undo: undo` also takes back the check's own setup; put `col.add_custom_undo_entry("BASE")` after the setup and stop there.
- Harness: each full run leaves about 10 `wrangler dev` servers behind; after seven runs memory was full (load 160) and suites failed at random. Stop your own (find them by an environment variable your runner sets) after every run.

### C62. The world moves while the question is open (new 2026-12-29) -> moved to Proven as S55 on its first try.

### C63. Given up is not cancelled (new 2026-12-29) -> moved to Proven as S56 on its first try.

### 2026-12-29 log of the picks
- Each pick is logged under its own strategy.
- A check that fails once in a while is worth reading: "answer_card without seconds still records the default 10" failed because the tool logged the time Anki took to save as time spent answering, fix `5b60843`.
- False alarms: `shift_existing` moves the other cards up by one step per *card*, not per note (Anki's own). `delete_decks` asks about cards; a note whose other cards are in another deck stays.
- Desktop tests (macOS) runs 52578373043 and 52581090151 "failed" only because GitHub had no macOS runner free: not code.
- Harness: `libegl1` needs `apt-get update` first.

### C64, C65, C66 (new 2026-12-30) -> moved to Proven as S58, S59 and S60 on their first try.

### 2026-12-30 log of the picks
- Each pick is logged under its own strategy.
- Left: `search_cards` order " " gives Anki's raw SQL error ("incomplete input"). `add_tags` with a search matching nothing still adds the tag to the tag list (Anki's own).
- Desktop tests (macOS) run 52802989147 "failed" on its first try and passed on its second.
- Harness: one full run uses about a third of this machine (the sidebar and real-Anki suites mostly wait): `test_real_anki` in a lane of its own, `test_real_anki_decks` and `test_install_screenshots` in another, three lanes for the rest.

### C67, C68, C69 (new 2026-12-31) -> moved to Proven as S62, S63 and S64 on their first try.

### 2026-12-31 log of the picks
- Each pick is logged under its own strategy.
- Left: `update_notes` with only a `note_id` says "updated" and leaves an undo step (nothing is lost). `store_media` url with a bad port, a broken IPv6 address or an unknown host gives Python's raw error (nothing stored).
- Desktop tests (macOS) runs 53010889589 and 53013023895 "failed" only because GitHub had no macOS runner free for main: not code.

### C70, C71 (new 2027-01-01) -> moved to Proven as S65 and S66 on their first try.

### 2027-01-01 log of the picks
- Each pick is logged under its own strategy.
- False alarm: a harness that rewinds with `undo` without the "BASE" marker also undoes its own notes, and every later call is then just "not found" (see 2026-12-28).
- Harness: with `test_sidebar` in a lane of its own and `test_sidebar_attacks` with `test_head_gestures` in another, a full run takes under 4 minutes. `test_remote` (relay start) and `test_real_anki_decks` (graphics warning) failed beside other work and passed alone.

## How to update this file (each daily run)

1. For every strategy you used today, add a line under its "Tried:" or "Found:" list:
   `- YYYY-MM-DD: <workflow name> -> found <short description, fix SHA> | nothing`.
2. If a candidate found a real bug, move it to "Proven" with an S number and its "Found" line.
3. Add at least one new candidate (next C number) that you thought of today and actually tried, with what it checks,
   how to apply it, and its first "Tried" line. Do not add a candidate you didn't try.
4. Add any new false alarm and how you ruled it out.
5. Keep entries short; don't rewrite earlier entries except to move a candidate to "Proven".
