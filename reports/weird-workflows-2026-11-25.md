# 10 Weird Workflows: this repo's Anki MCP tools (2026-11-25)

## 1. Stopwatch Archaeology
**The weird part:** Dig through the collection with absurd time and size knobs (negative, zero, huge limits).
**Steps:**
1. Call `study_stats`, `review_history`, `get_due_cards` with days/limits of -1, 0 and 10^12.
2. Reposition cards with step 0 and a huge start.
3. Read what came back.
**Payoff:** A map of which knobs are safe.
**Weirdness:** 2 🌀
**Strategies:** S19

## 2. Refusal Paper Trail
**The weird part:** Deliberately get refused by every write tool and audit the undo log afterwards.
**Steps:**
1. Make a probe write.
2. Call a write tool with an input Anki refuses (bad regex, bad deck, bad field).
3. Check undo still names the probe.
**Payoff:** An undo history that survives mistakes.
**Weirdness:** 3 🌀
**Strategies:** S16

## 3. Wrong Badge Parade
**The weird part:** Hand every tool an id of the wrong kind inside a `::` hierarchy.
**Steps:**
1. Build `Par::Kid` and a `Parallel` twin with `med::cardio` tags.
2. Give a note type id, card id and note id to deck arguments.
3. List decks and compare.
**Payoff:** Confidence that ids never hit the wrong object.
**Weirdness:** 3 🌀
**Strategies:** C20, C16

## 4. Cram Deck Replay
**The weird part:** Borrow cards into a filtered deck, close and reopen the collection, and compare every card.
**Steps:**
1. Build a filtered deck from two cards.
2. Flag one, suspend another.
3. Reload and diff `get_cards`.
**Payoff:** Proof nothing lives only in memory.
**Weirdness:** 3 🌀
**Strategies:** C2, S11

## 5. Twin Tool Duel
**The weird part:** Run sibling tools (suspend/bury/flag) on cards in odd states and compare their rules.
**Steps:**
1. Make suspended, buried and learning cards.
2. Apply each sibling tool.
3. Compare the queues afterwards.
**Payoff:** One consistent rulebook.
**Weirdness:** 2 🌀
**Strategies:** S14, C2

## 6. Typed Chaos Casino
**The weird part:** Feed numbers, nulls, lists and look-alike tag names into free-form note specs.
**Steps:**
1. `update_notes` with fields as int, None, list, string.
2. `add_notes` with the same.
3. Read the notes back.
**Payoff:** A clear error for every bad shape.
**Weirdness:** 4 🌀
**Strategies:** S15, S9

## 7. Negative Index Tag Tree
**The weird part:** Page through a tag tree with negative offsets and limits.
**Steps:**
1. Tag notes `med::cardio::ecg`.
2. `search_notes` with offset/limit -1.
3. Compare totals with returned.
**Payoff:** Paging that never wraps around.
**Weirdness:** 3 🌀
**Strategies:** S20, C16

## 8. Neighbour Watch
**The weird part:** Snapshot every card before and after 15 write tools and report any change you didn't ask for.
**Steps:**
1. Make review, learning, new cards.
2. Run each write tool.
3. Diff all attributes.
**Payoff:** No side effects.
**Weirdness:** 2 🌀
**Strategies:** C5

## 9. Learning Cards on Leave
**The weird part:** Schedule, forget and reposition cards that are mid-learning.
**Steps:**
1. Answer Again on a new card.
2. Set due, forget, reposition.
3. Check counts.
**Payoff:** Learning states behave.
**Weirdness:** 2 🌀
**Strategies:** C2

## 10. Description Auditor
**The weird part:** Read each tool description as a contract and check it against what the tool does, with a snapshot of the neighbours.
**Steps:**
1. Pick a described claim (e.g. "only listed fields change").
2. Test it.
3. Diff neighbours.
**Payoff:** Honest descriptions.
**Weirdness:** 2 🌀
**Strategies:** C5, S7
