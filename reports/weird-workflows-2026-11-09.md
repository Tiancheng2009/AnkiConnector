# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Pendulum Suspender
**The weird part:** Suspend, unsuspend and bury the same card back and forth like a pendulum.
**Steps:**
1. `cards_suspend` card X
2. `cards_suspend` X again
3. `cards_bury` X
4. `cards_bury` with bury=false, then `cards_suspend` with suspend=false
5. `get_cards` to confirm X ends as it began
**Payoff:** A card that provably returns to its starting state.
**Weirdness:** 🌀
**Strategies:** C3

## 2. Learning-Step Séance
**The weird part:** Push cards into odd scheduling states on purpose, then ask tools built for ordinary cards to cope.
**Steps:**
1. `answer_card` rating 1 on a new card (it enters learning)
2. `cards_suspend` it, then `answer_card` it again
3. `cards_set_due` days '5' on it
4. `cards_forget` it
5. `get_cards` after each step
**Payoff:** A map of which tools tolerate which card states.
**Weirdness:** 🌀🌀
**Strategies:** C2

## 3. Glob Lantern
**The weird part:** Find decks, tags and media files with the glob examples in the tool descriptions, on awkward names.
**Steps:**
1. `create_deck` 'Spanish*' lookalikes and one named with brackets
2. `list_decks` filter 'Spanish*'
3. `list_tags` filter 'bio::*'
4. `store_media` a.mp3 and `list_media` pattern '*.mp3'
5. Compare every result with what you expect
**Payoff:** Proof that the documented globs behave as documented.
**Weirdness:** 🌀🌀
**Strategies:** S3, S2

## 4. Revlog Echo Chamber
**The weird part:** Answer a card, peek at history and stats, then undo the answer.
**Steps:**
1. `answer_card` rating 3
2. `review_history` with limit 0 and limit -1
3. `study_stats` with days 0
4. `undo`
5. `search_cards` with limit 0 to check nothing else moved
**Payoff:** A review that leaves no trace.
**Weirdness:** 🌀🌀🌀
**Strategies:** S1, C1

## 5. Tag Ping-Pong
**The weird part:** Rename a tag family away and back, adding and removing the same tag twice.
**Steps:**
1. `add_tags` a::b and a::c
2. `rename_tag` a to z, twice
3. `rename_tag` z back to a
4. `remove_tags` a::b twice
5. `list_tags` with_counts
**Payoff:** Tags exactly as they started.
**Weirdness:** 🌀🌀🌀
**Strategies:** C3

## 6. String-Typed Sorting Hat
**The weird part:** Drive the tools the way a sloppy client would: everything as strings.
**Steps:**
1. `cards_flag` with string ids and flag '3'
2. `cards_suspend` with suspend 'false'
3. `find_replace` with regex 'false'
4. `cards_set_due` days '0'
5. `search_notes` limit '0'
**Payoff:** A list of which tools forgive strings.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S4, C1

## 7. Deck Rename Boomerang
**The weird part:** Rename a deck to an emoji/bracket name and back.
**Steps:**
1. `create_deck` twice with the same emoji name
2. `rename_deck` to a name with brackets and quotes
3. `list_decks` filter by the new name
4. `rename_deck` back
5. `cards_move` with an empty deck name
**Payoff:** A deck that came home unchanged.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** C3, S2

## 8. Prophecy Reader
**The weird part:** Run every example from the tool descriptions, word for word.
**Steps:**
1. `update_deck_options` with the documented {new, rev} example
2. `cards_edit` {factor 2500, ivl 30}
3. `cards_set_due` '10!' and '3-7'
4. `filtered_deck` with every order 0-8
5. `create_note_type` cloze example
**Payoff:** Confidence that the docs are honest.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S3

## 9. Backslash Cabaret
**The weird part:** Make a note type, fields, deck and tags full of regex and glob characters, then use every tool on them.
**Steps:**
1. `create_note_type` with `*_\` in names
2. `add_notes` into a deck named with `*_`
3. `find_replace` on the odd field
4. `note_type_fields` rename
5. `change_note_type` to Basic and `delete_decks`
**Payoff:** Anki's quoting rules, stress-tested.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S2

## 10. Filtered Deck Haunting
**The weird part:** Fill a filtered deck with suspended, buried and learning cards and then evict them.
**Steps:**
1. `filtered_deck` over a deck with mixed states
2. `cards_move` a card out of it
3. `cards_forget` and `cards_set_due` a card inside it
4. `filtered_deck_action` on a normal deck
5. check each tool's promises (created if missing, one undo step)
**Payoff:** A ghost-free filtered deck.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** C2, C4
