# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Cram Session at the Zero Line
**The weird part:** You search a borrowed-cards deck with limit 0, offset past the end and a single space, then try to move, rename and configure it.
**Steps:**
1. Create a filtered deck "Cram: 0" with `filtered_deck`; run `search_cards` on `deck:"Cram: 0"` with limit 0, -1, 10**9 and offset 10**9.
2. Pass the filtered deck by name and id to `get_due_cards`, `list_decks` and `study_stats`.
3. Call `cards_move`, `add_notes` and `set_deck_preset` aimed at it.
**Payoff:** A list of boundary values the filtered deck treats differently from a normal deck.
**Weirdness:** 2 🌀
**Strategies:** S5, S18

## 2. The Kelvin Sign Parcel Check
**The weird part:** Names written with the Kelvin sign and ß are handed to every tool that has a name argument, and the tool schemas are compared with what handlers read.
**Steps:**
1. Create deck "K::ß" and tag "Kelvin" (with U+212A), then ask for "k::SS" and "kelvin".
2. Walk `tools.specs()` and list each declared property no handler reads.
3. Feed the twin names to `list_decks`, `list_tags`, `rename_tag`, `remove_tags`.
**Payoff:** Twin-name verdicts that agree with Anki.
**Weirdness:** 2 🌀
**Strategies:** S23, C31

## 3. The Mailroom With Only Dots
**The weird part:** Every file name in the media drawer is made of nothing but punctuation.
**Steps:**
1. Call `store_media` with names ".", "..", "...", " ", "\\", "a/b", "CON".
2. Call `get_media` and `delete_media` with the same names.
3. Check `list_media` and `check_media` afterwards.
**Payoff:** Proof no raw OS error leaks out and no file escapes the drawer.
**Weirdness:** 3 🌀
**Strategies:** C25

## 4. The Hollow Delivery Truck
**The weird part:** Notes arrive with numbers, nulls and empty lists where text is expected, and every list is empty.
**Steps:**
1. `add_notes` with fields {"Front": 0, "Back": None}, tags [[]], deck 0.
2. `update_notes` with fields {"Front": []}, then every list-taking tool with [].
3. Compare undo status after each.
**Payoff:** Clear refusals, no stray undo steps.
**Weirdness:** 3 🌀
**Strategies:** S15, S24

## 5. The Bystander Audit of the Flag Parade
**The weird part:** You photograph every card before and after a write and blame the writer for any difference outside its remit.
**Steps:**
1. Build suspended, buried, learning, flagged and new cards.
2. Snapshot via `get_cards`; run `cards_flag`, `cards_bury`, `cards_set_due`.
3. Diff all attributes except the named one.
**Payoff:** Confirms writes touch only what they name.
**Weirdness:** 3 🌀
**Strategies:** C5

## 6. The Reposition Roll Call
**The weird part:** Reposition cards with shift and randomize, then check the unnamed siblings did not budge.
**Steps:**
1. Add 6 new notes, some with two cards.
2. `cards_reposition` one card with shift true, randomize true.
3. Snapshot all other cards' due, queue and flag before and after.
**Payoff:** Sibling state is untouched except the documented shift.
**Weirdness:** 4 🌀
**Strategies:** C5

## 7. The Dropped Phone Call About the Schema
**The weird part:** The relay line drops mid-call while you read every tool's declared arguments.
**Steps:**
1. Run the relay test harness and close the socket mid call.
2. After reconnect, check the same Anki holds the address.
3. Compare schema and handler keys for the remote tools.
**Payoff:** Reconnects are safe and schemas honest.
**Weirdness:** 4 🌀
**Strategies:** S25, C31

## 8. The Error Message Scavenger Hunt
**The weird part:** You collect every refusal text and hunt for words that are not arguments of that tool.
**Steps:**
1. Call each tool with empty, wrong-kind and out-of-range arguments.
2. Grep each message for backend jargon ("Value out of range", "InvalidInput", tracebacks).
3. Name the argument each message should mention.
**Payoff:** A list of refusals an assistant can act on.
**Weirdness:** 4 🌀
**Strategies:** S27

## 9. The Menu Board Liar's Dice
**The weird part:** Every enum and range on the menu is broken on purpose while a watch on the schema stamp counts the damage.
**Steps:**
1. Walk `tools.specs()` for enum/minimum/maximum.
2. Call with a violation of each and read `select scm from col` before and after.
3. Check state, not only the reply.
**Payoff:** No quiet full-sync trap or silent misreading.
**Weirdness:** 4 🌀
**Strategies:** S30, S26

## 10. The Ghost Names Registry
**The weird part:** Names that sanitize to nothing are used for decks, tags, note types and fields.
**Steps:**
1. `create_deck`, `create_note_type`, `note_type_fields`, `add_tags` with "::", " ", "​", "<br>".
2. List afterwards and compare with what was returned.
3. Rename each into the ghost and out again.
**Payoff:** No tool accepts a name Anki silently turns into something else without reporting it.
**Weirdness:** 5 🌀
**Strategies:** C25
