# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Whitespace Cartographer
**The weird part:** you map an imaginary country using only names that are blank, padded or full of symbols.
**Steps:**
1. `create_deck` with names `" "`, `""`, `"  Map  "`, `"🗺️ _*"` and `Map "x"\y`; read back the names Anki reports.
2. `add_notes` one note into `"  Map  "` tagged `🗺️_*`.
3. `filtered_deck` named `" "` and `""`; `set_deck_preset` with preset `" "`.
4. `rename_tag` from `" "` to `x`, then `list_tags` with counts to see which "regions" changed.
**Payoff:** a map of what Anki does with the empty spaces between names.
**Weirdness:** 2 🌀
**Strategies:** C11, S2

## 2. The Boomerang Shelf
**The weird part:** every card goes on a trip and has to come home exactly as it left.
**Steps:**
1. `cards_reposition` the same cards to start 100 twice; then with step 0.
2. `cards_move` all cards to "Elsewhere" and back.
3. `cards_set_due` "5" twice, then `cards_forget`.
4. `cards_bury`, `cards_suspend`, unsuspend, unbury; `rename_deck` Shelf to Top::Shelf and back.
5. `note_type_fields` rename Back to Verso and back, then reposition Back to 0 twice.
**Payoff:** proof that the shelf can be tidied and un-tidied without leaving marks.
**Weirdness:** 2 🌀
**Strategies:** S6

## 3. Asterisk Assembly Line
**The weird part:** a factory line where every station has a punctuation-filled name and one station is broken.
**Steps:**
1. `add_notes` eight notes into decks `Line "1"\a`, `Line_*2` ... with a bad field, an unknown note type, an empty first field, a duplicate and a `None` tag mixed in.
2. Check which decks exist afterwards (no ghost stations for refused notes).
3. `update_notes` with a good edit followed by a bad field; `cards_flag` with an unknown id in the middle.
4. `delete_decks` and `set_deck_preset` with one missing deck last.
**Payoff:** a line that stops cleanly when one station jams.
**Weirdness:** 3 🌀
**Strategies:** S2, S10

## 4. Filtered Deck as Mailbox
**The weird part:** you treat a filtered deck called `Inbox "*"` as a mailbox and try to post things into it.
**Steps:**
1. `filtered_deck` `Inbox "*"` pulling cards from Bio (some suspended, buried, learning).
2. `add_notes` a new note with `deck: 'Inbox "*"'` and see where it lands.
3. `cards_move` into it, `create_deck`/`rename_deck` a child under it.
4. `get_deck_options`, `update_deck_options` and `set_deck_preset` on the mailbox.
**Payoff:** you learn which parcels a filtered deck refuses, and whether it says so.
**Weirdness:** 3 🌀
**Strategies:** S2, C2 (and new C14)

## 5. The Note With Three Business Cards
**The weird part:** every target is introduced twice, once formally and once by nickname.
**Steps:**
1. `remove_tags` with note ids `[5, "5"]` and tags `["Exam", "exam"]`.
2. `update_note_type` remove_templates `["Card 2", "card 2"]`; `note_type_fields` remove `["Back", "back"]`.
3. `delete_media` `["a.png", "A.png", "./a.png"]`; `cards_move` one card as `5` and `" 5 "`.
4. `filtered_deck` with search and search2 the same deck in two cases; `delete_notes` one note twice.
**Payoff:** each target is counted once, however many cards it hands out.
**Weirdness:** 3 🌀
**Strategies:** S12

## 6. Typed Ballot Recount
**The weird part:** you cast a real vote, then a spoiled ballot, then ask for a recount (undo).
**Steps:**
1. `add_tags` a real tag (the real vote).
2. Send a spoiled ballot: `update_deck_options` with `{"new": 5}`, `{"name": 5}` or `{"new": {"perDay": "x"}}`; `add_notes` with `deck: True`, `deck: 5.5`, `deck: ["Bio"]`; `update_note_type` front `None`.
3. `undo` once and check the real vote is the one undone.
4. Repeat with a successful `update_deck_options` and `set_deck_preset` to a new preset.
**Payoff:** you find out whether spoiled ballots, or the options desk itself, shred the recount.
**Weirdness:** 4 🌀
**Strategies:** S15, S16

## 7. Peek Twice Between Writes
**The weird part:** after every write you look at the result twice, under two spellings, before taking it back.
**Steps:**
1. `add_tags` a probe tag.
2. Call a read tool with a doubled target: `get_notes [n, "n", n]`, `get_cards [c, " c"]`, `review_history`, `get_due_cards "bio"`, `get_deck_options "BIO"`, `study_stats`, `find_duplicates "front"`, `list_tags`, `list_media`, `search_cards`.
3. Check note/card rows didn't change and `undo` removes exactly the probe tag.
**Payoff:** reading never costs you your undo.
**Weirdness:** 3 🌀
**Strategies:** S1, S12

## 8. The Accent That Joined a Study Group
**The weird part:** a deck called "Café" is addressed only by its decomposed-accent twin while its cards are in odd states.
**Steps:**
1. Cards in Café: one learning, one suspended, one buried, one new.
2. `filtered_deck` "Cram" with `deck:Café`, then "cram " (twin), `filtered_deck_action` "CRAM", `get_due_cards` " cram".
3. `cards_move`, `cards_forget`, `cards_set_due` on the filtered card using the NFD name.
4. `rename_deck`/`delete_decks`/`set_deck_preset`/`get_deck_options` with twins.
**Payoff:** the accent finds its deck every time, whatever state its cards are in.
**Weirdness:** 4 🌀
**Strategies:** S9, C2

## 9. Stringly Reverse Gear
**The weird part:** every trip out uses one spelling of ids and the trip back uses another.
**Steps:**
1. `cards_suspend` with string ids, unsuspend with padded strings.
2. `cards_move` to a deck by string id and back by integer id; `rename_deck` the same way.
3. `cards_flag` "3" then "0"; `cards_reposition` start "5" step "2" and back.
4. `cards_move` and `set_deck_preset` with an integer deck id that no longer exists.
**Payoff:** the collection ends where it started, and stale ids are noticed.
**Weirdness:** 4 🌀
**Strategies:** S4, S6

## 10. Recite the Examples to a Twin
**The weird part:** you read every example from the tool descriptions aloud, but to the example's look-alike twin.
**Steps:**
1. `search_notes` 'deck:bio tag:EXAM front:*CELL*'; `search_cards` with each `order` example in other case.
2. `list_decks` 'Spanish*' and 'languages::SPANISH*'; `list_tags` 'BIO::*'.
3. `update_deck_options` example on deck "default"; `create_deck` 'languages::spanish'.
4. `cards_set_due` '10!' and '3-7'; `cards_edit` example; `find_replace` with `${1}`.
**Payoff:** the documentation and its twin agree.
**Weirdness:** 5 🌀
**Strategies:** S3, S9
