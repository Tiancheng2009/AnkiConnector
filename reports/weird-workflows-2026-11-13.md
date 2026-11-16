# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Chapter Numbers as Deck Names
**The weird part:** the decks are named only with digits ("1", "2", "3"), like a textbook's chapters.
**Steps:**
1. `create_deck` "1" and "2".
2. `cards_move` today's new cards to deck "1", then deck "2" (deck sent as a string, card ids as strings).
3. `get_due_cards` and `get_deck_options` for deck "1".
4. `rename_deck` "1" to "Chapter 1".
**Payoff:** chapter decks that read like a table of contents.
**Weirdness:** 2 🌀
**Strategies:** S4, S9

## 2. The Double-Booked Note
**The weird part:** two assistants send their edits to the same note in one batch.
**Steps:**
1. Pick one note.
2. `update_notes` with two updates for that note id: the first fixes Front, the second adds a tag.
3. `get_notes` and check both edits are there.
**Payoff:** one round trip for two people's edits.
**Weirdness:** 2 🌀
**Strategies:** S7

## 3. Pager-Code Review Session
**The weird part:** every number in the session arrives as a string, as if read off an old pager.
**Steps:**
1. `answer_card` with `card_id: "123..."`, `rating: "3"`, `seconds: "5"`.
2. `review_history`, `get_cards`, `get_notes` with string ids.
3. `cards_flag` flag "2", `cards_reposition` start "3", `get_due_cards` limit "5".
**Payoff:** an app that only speaks strings can still run a review session.
**Weirdness:** 3 🌀
**Strategies:** S4

## 4. Graveyard Shift Census
**The weird part:** the night watch counts every buried, suspended and filtered card, then tidies twice.
**Steps:**
1. Suspend one card, put others in a filtered deck "FD".
2. `cards_bury` bury=false on the suspended card; `cards_suspend` suspend=false on a normal one.
3. `cards_forget` a card in the filtered deck; `cards_set_due` a suspended one.
4. `delete_decks` ["Bio", "bio"] and compare each reported count with what changed.
**Payoff:** a census whose numbers you can trust.
**Weirdness:** 3 🌀
**Strategies:** S8, C2

## 5. Defaults Detective
**The weird part:** you leave every optional argument out and check each "default" the descriptions promise.
**Steps:**
1. `review_history` without a limit (default 500), `get_due_cards` without one (default 10).
2. `study_stats` without days ("1 = today").
3. `list_media` without a limit (default 500).
**Payoff:** you learn what the assistant gets when it says nothing.
**Weirdness:** 2 🌀
**Strategies:** S7

## 6. Example Recital Night
**The weird part:** you read the tool manual aloud and do exactly what each example says.
**Steps:**
1. `search_notes` "deck:Bio tag:exam front:*cell*"; `search_cards` with order 'c.ivl desc', 'n.sfld', 'c.due'.
2. `cards_set_due` '3-7' and '10!'.
3. `update_deck_options` {"new": {"perDay": 30}, "rev": {"perDay": 300}}.
4. `cards_edit` {"factor": 2500, "ivl": 30}.
**Payoff:** every example in the docs, proven to run.
**Weirdness:** 3 🌀
**Strategies:** S3

## 7. Glob Choir Practice
**The weird part:** only the glob and name examples from the descriptions are sung, in order.
**Steps:**
1. `create_deck` 'Languages::Spanish', then `list_decks` 'Spanish*' and 'Languages*'.
2. `list_tags` 'bio::*', `list_media` '*.mp3'.
3. `find_duplicates` field Front with query 'note:Basic'; `count` 'deck:Bio'.
**Payoff:** a choir that knows where every name lives.
**Weirdness:** 3 🌀
**Strategies:** S3

## 8. Lowercase Migration Map
**The weird part:** a migration script that writes every field name in lowercase.
**Steps:**
1. Add Basic notes with Front and Back.
2. `change_note_type` to "Basic (and reversed card)" with field_map {"front": "Front", "back": "Back"}.
3. Repeat with {"Front": "front", "Back": "Bak"} (a typo).
4. `get_notes` and check the text survived.
**Payoff:** a migration that tolerates a shouting-averse script.
**Weirdness:** 4 🌀
**Strategies:** S9

## 9. Name Echo Chamber
**The weird part:** every name is said back in a slightly different voice: lower case, other spacing.
**Steps:**
1. `get_note_type` "basic"; `add_notes` with note_type "basic" and field "front".
2. `update_notes` with field "front"; `note_type_fields` rename "back".
3. `find_duplicates` field "front"; `cards_move` to "default"; `rename_tag` "bio" for tag "Bio".
**Payoff:** you find out which tools hear the echo and which don't.
**Weirdness:** 4 🌀
**Strategies:** S9

## 10. Options Séance With a Mirror
**The weird part:** after each deck options change you smash the cache and ask the collection what it really stored.
**Steps:**
1. `update_deck_options` new.perDay 17, then reload the preset.
2. `set_deck_preset` "P2"; `update_note_type` with a bad sort field, then `col.models._clear_cache()`.
3. `update_deck_options` with values typed the way a form sends them: perDay "30", delays "1 10", perDay 25.7.
4. Compare what was reported with what is stored.
**Payoff:** options you can believe, not just options that were "updated".
**Weirdness:** 5 🌀
**Strategies:** C8
