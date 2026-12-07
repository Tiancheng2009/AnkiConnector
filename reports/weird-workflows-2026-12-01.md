# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Twin Swap Meet
**The weird part:** You rename every deck and note type into a name that is the twin of a neighbour's, differing only in case or a trailing space.
**Steps:**
1. `create_deck` "Swap::Alpha" and "Swap::beta"; `create_note_type` "Twin" and "twin".
2. `rename_deck` "Swap::Alpha" to "swap::BETA" and to "Swap::beta ".
3. `update_note_type` rename "Twin" to "twin"; `list_decks` and `list_note_types`.
4. `undo` each step and compare names.
**Payoff:** A shelf of lookalike names that nobody can tell apart.
**Weirdness:** 2 🌀
**Strategies:** S21

## 2. Haunted Card Séance
**The weird part:** One card is buried, flagged, suspended and tagged leech at once, then every scheduling tool is asked to deal with it.
**Steps:**
1. `add_notes` one note; `cards_flag` 3, `cards_suspend`, `cards_bury`, add tag `leech`.
2. Call `cards_reposition`, `cards_set_due` "0", `answer_card`, `get_due_cards` on it.
3. `get_cards` after each call and note its queue.
**Payoff:** A card that proves which state wins.
**Weirdness:** 3 🌀
**Strategies:** C2

## 3. Cloze Siblings' Quarrel
**The weird part:** One cloze note's three cards are put into different states and then the note itself is edited and moved.
**Steps:**
1. `add_notes` a cloze with c1, c2, c3.
2. Bury c1, suspend c2, flag c3.
3. `update_notes` the text; `cards_move` only c2 to deck "Med" and then "Med " (a lookalike).
4. `get_cards` for all three.
**Payoff:** Siblings that keep their own states through an edit.
**Weirdness:** 2 🌀
**Strategies:** C5, S9

## 4. Write-Then-Peek Origami
**The weird part:** Every write is read straight back before it is folded away by undo.
**Steps:**
1. `cards_reposition` a few new cards.
2. `get_cards` and `search_cards` "prop:pos" to see the order.
3. `undo` and read again.
**Payoff:** Proof that reading in the middle never lies.
**Weirdness:** 1 🌀
**Strategies:** S1

## 5. Negative Position Parade
**The weird part:** Siblings and positions are given negative numbers, as if lists counted from the end.
**Steps:**
1. Add a cloze with two cards.
2. `cards_reposition` with start -5, step -1, and `shift` true.
3. `review_history` limit -1, `get_cards` with id list `[-1]`.
**Payoff:** A queue that runs backwards.
**Weirdness:** 3 🌀
**Strategies:** C5, S20

## 6. Cram the Leech
**The weird part:** A suspended, leech-tagged card is dragged into a filtered deck and answered there.
**Steps:**
1. Make a leech (lapse a review card), suspend it.
2. `filtered_deck` search `tag:leech`, then `answer_card`.
3. `filtered_deck_action` empty, check the card.
**Payoff:** A leech sent to cram school.
**Weirdness:** 3 🌀
**Strategies:** C2

## 7. Manual Reader's Dare
**The weird part:** Every example written in a tool description is typed in exactly as printed.
**Steps:**
1. Read descriptions of `search_notes`, `find_replace`, `cards_set_due`, `filtered_deck`.
2. Copy each example into a call, unchanged.
3. Compare the result with the description.
**Payoff:** The documentation tested like code.
**Weirdness:** 1 🌀
**Strategies:** S3

## 8. Note Type Wrong-Footed
**The weird part:** Odd-typed values are slipped inside the free-form `changes` of a note type, then undone.
**Steps:**
1. `create_note_type` "Odd".
2. `update_note_type` with a field option value of `null`, a number as a name, a list as a template.
3. `get_note_type`, then `undo`.
**Payoff:** A note type that survives nonsense.
**Weirdness:** 2 🌀
**Strategies:** S15, S1

## 9. One Deck, Three Spellings
**The weird part:** Deck "A::B" is addressed as "A::B", "a::b" and "A:: B" by different tools.
**Steps:**
1. `create_deck` "A::B", add a note.
2. `cards_move`, `filtered_deck` search and `list_decks` using each spelling.
3. `delete_decks` with another spelling.
**Payoff:** One deck, three keys that fit.
**Weirdness:** 2 🌀
**Strategies:** S12

## 10. The Rotten Batch Bake-off
**The weird part:** A batch of notes has one malformed item in the middle of each array-taking tool.
**Steps:**
1. `add_notes` with `[good, "oops", good]`.
2. `update_notes` and `delete_media` with a null item in the middle.
3. Check what was changed before the failure.
**Payoff:** A batch that fails whole or not at all.
**Weirdness:** 2 🌀
**Strategies:** S10, C26
