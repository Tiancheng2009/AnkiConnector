# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Half-Stamped Passport
**The weird part:** You hand the border office a stack of ten passports where only the last one is forged.
**Steps:**
1. `create_deck` "Border" and `add_notes` with nine good Basic notes and a tenth that names a missing note type.
2. `count` "deck:Border" to see whether any of the nine got stamped.
3. Repeat with the bad entry in the middle and a bad deck name at the end.
4. `undo` once and `count` again.
**Payoff:** Proof that a refused batch leaves no half-stamped passports.
**Weirdness:** 🌀
**Strategies:** S10

## 2. Return to Sender With a Space
**The weird part:** You mail a note back to itself with one tag swapped for something Anki hates.
**Steps:**
1. `add_notes` one note tagged `post`.
2. `get_notes` it, and `update_notes` with the echoed fields plus a tag "has space" and, in another try, an unknown field name.
3. `undo_status` through `undo` to see what the refusal left behind.
4. `get_notes` again and compare with the first read.
**Payoff:** A mail route that never loses the original letter.
**Weirdness:** 🌀🌀
**Strategies:** C18, S13

## 3. Wrong Key, Right Door
**The weird part:** You try your house key in every other door of the street.
**Steps:**
1. `add_notes` one note; keep its note id, card id, a deck id and a note type id.
2. Give the note id to `cards_flag`, `cards_suspend`, `get_cards`, `review_history`.
3. Give the card id to `get_notes`, `delete_notes`, `update_notes`.
4. `count` to see what changed.
**Payoff:** A map of which doors open with the wrong key.
**Weirdness:** 🌀🌀
**Strategies:** C20, S14

## 4. Refused Telegram, Honest Undo
**The weird part:** You send a telegram you know will bounce, then try to recall the last good one.
**Steps:**
1. `add_tags` ["keep"] on a note.
2. `answer_card` with rating 5, then `cards_set_due` "soon", then `cards_flag` 12.
3. `undo`.
4. `search_notes` "tag:keep" to see whether the real write was undone.
**Payoff:** Recall the right telegram.
**Weirdness:** 🌀🌀🌀
**Strategies:** S16, S14

## 5. Empty Suitcase Parade
**The weird part:** Every tool gets asked to carry an empty list and a missing argument.
**Steps:**
1. Call each list-taking tool with `[]`: `add_tags`, `remove_tags`, `delete_notes`, `delete_decks`, `cards_move`, `get_notes`.
2. Repeat with the argument left out.
3. `undo_status` and `collection_info` after each.
**Payoff:** A parade where nobody crashes.
**Weirdness:** 🌀🌀🌀
**Strategies:** S4

## 6. Read the Fine Print to the Media Drawer
**The weird part:** You perform the media tools' own example calls like a recitation.
**Steps:**
1. `list_media` "*.mp3" and `store_media` with each documented source.
2. `check_media` and `get_media` of the stored name.
3. `delete_media` the stored name.
**Payoff:** Examples that actually work.
**Weirdness:** 🌀🌀🌀
**Strategies:** S3

## 7. Receipt for Every Shelf
**The weird part:** Each write tool must hand you a receipt (an undo step) before you leave the shop.
**Steps:**
1. Before each write tool, `add_tags` a probe.
2. Call `clear_unused_tags`, `cards_reposition`, `cards_forget`, `cards_bury`, `rename_tag`.
3. Check `undo_status().undo` names the tool and one `undo` leaves the probe.
**Payoff:** An audit of the receipt printer.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S22

## 8. Same Card, Two Passports at Review Time
**The weird part:** You report one card under two spellings and ask the historian to count it once.
**Steps:**
1. `answer_card` a card twice.
2. `review_history` with `card_ids` [id, id] and with `query` of the same card.
3. Compare the entries against `sql_query` on revlog.
**Payoff:** A history without double bookkeeping.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S12

## 9. Odometer Between Writes
**The weird part:** You fill the odometer with 10**30 while a write waits to be undone.
**Steps:**
1. `add_tags` a probe.
2. Call `search_cards` with offset 10**30, `answer_card` with seconds 10**30, `cards_reposition` start 10**30, `get_media`/`list_media` with limit 10**30.
3. `undo` and see what happens.
**Payoff:** Absurd numbers get plain refusals and keep the undo history.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** C23, S1

## 10. Nameless Drawer Census
**The weird part:** You label every drawer with a blank name and ask what is inside.
**Steps:**
1. `store_media` filename " ", `list_media` pattern "", `get_media` " ".
2. `create_deck` "", `add_tags` [" "], `create_note_type` " ".
3. List everything again and compare.
**Payoff:** Blank labels are refused clearly or reported as stored.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S17
