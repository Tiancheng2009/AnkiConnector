# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Sigma Complaint Desk
**The weird part:** You file a complaint with every tool by calling it with nothing, then with a final-sigma deck name, and grade the refusals like a customer.
**Steps:**
1. Create decks "ΟΔΟΣ" and "Straße::Kid"; call each tool with `{}` and with each argument empty.
2. Repeat with the twin names "οδοσ" and "STRASSE::kid" as the deck/preset/target.
3. Read every refusal for argument names the tool does not have.
**Payoff:** A tidy ledger of which refusals send an assistant down a dead end.
**Weirdness:** 2 🌀
**Strategies:** S29, S23

## 2. The Zip Code Longer Than the Planet
**The weird part:** Every id argument gets a 31-digit zip code, in every tool that takes an id.
**Steps:**
1. Make a probe write.
2. Send 10**30 / "1"+"0"*30 as card, note, deck, note type and preset ids to each tool taking one.
3. Check each answer is "not found", then check undo still reverses the probe.
**Payoff:** Proof that no tool shows Anki's raw range errors for ids.
**Weirdness:** 2 🌀
**Strategies:** S28

## 3. The Stopwatch That Asks Permission
**The weird part:** Ask-first tools get fractional and negative knobs while the person clicks Deny.
**Steps:**
1. Snapshot collection state; probe write.
2. Call ask-first tools with 0.5, -1 and 10**9 knobs, answering Deny.
3. Compare the snapshot and the undo top.
**Payoff:** A denied call with odd numbers leaves nothing behind.
**Weirdness:** 3 🌀
**Strategies:** S19, C39

## 4. The Same Tag, Two Spellings, Across a Reboot
**The weird part:** One tag is named in two spellings in one call, and the collection is closed and reopened between steps.
**Steps:**
1. Add tags "Ünï" (NFC) and the NFD twin to notes in one `update_notes` call.
2. Close and reopen the collection.
3. `rename_tag`, `list_tags`, `remove_tags` with each spelling and count.
**Payoff:** One tag, counted once, before and after the reboot.
**Weirdness:** 3 🌀
**Strategies:** S25, S12

## 5. The Page Walker Under Escort
**The weird part:** Walk the pages of every list tool while a denied write happens between pages.
**Steps:**
1. Create 12 notes with tied sort fields and tags.
2. Walk `list_tags`, `get_cards`, `get_due_cards`, `list_media` page by page; Deny a write between pages.
3. Join the pages and compare with an unpaged read.
**Payoff:** Stable pages and no trace from the denied writes.
**Weirdness:** 2 🌀
**Strategies:** C38, C39

## 6. The Photocopier With a Unit Separator
**The weird part:** Photocopy a note type whose names hide control characters.
**Steps:**
1. Create a note type with U+001F and a tab in field, template and note type names.
2. `get_note_type`, then `create_note_type` and `update_note_type` from that output.
3. Run Check Database and read the stored names.
**Payoff:** The copy matches the original and the collection stays clean.
**Weirdness:** 3 🌀
**Strategies:** S13, C30

## 7. The Twin Deck at the Zero Gate
**The weird part:** Stand a look-alike deck at the edge of every boundary value.
**Steps:**
1. Make decks "Café" (NFD), "café " and "A::::B".
2. Give each limit 0, -1 and 10**10 in the deck-taking read tools.
3. Compare results with the plain-named deck.
**Payoff:** Twins and edges give the same answers as the plain deck.
**Weirdness:** 2 🌀
**Strategies:** S9, S5

## 8. The Tag Shelf and the Search Box Quarrel
**The weird part:** Ask every tool that takes a tag name for the same awkward tag and compare.
**Steps:**
1. Make tags `a_b`, `a%b`, `A::B`, `a::b::c`.
2. Give each to `add_tags`, `remove_tags`, `rename_tag`, `list_tags`, `count`, `search_notes`.
3. Compare which notes each tool touched.
**Payoff:** One tag name, one meaning across the tools.
**Weirdness:** 2 🌀
**Strategies:** S14

## 9. The Media Drawer Past Its Ceiling
**The weird part:** Raw ints too large for 64 bits in media, review and count tools.
**Steps:**
1. Store a file; make a probe write.
2. `review_history` limit/offset/card_ids, `count` and `study_stats` days with 2**64 and 10**30.
3. Check for clear answers and a kept undo.
**Payoff:** No raw SQLite or Rust errors reach the assistant.
**Weirdness:** 2 🌀
**Strategies:** S28

## 10. The Telegram With the Wrong Letterhead
**The weird part:** Send each tool a telegram whose arguments are the wrong type and whose refusals must name real arguments.
**Steps:**
1. For each tool, pass its string arguments as numbers/lists and its numbers as strings.
2. Collect every message.
3. Flag messages naming arguments outside the tool's schema.
**Payoff:** Refusals that say something true.
**Weirdness:** 2 🌀
**Strategies:** S29, S4
