# 10 Weird Workflows: this repo's Anki MCP tools

## 1. Echo Chamber With Numbers
**The weird part:** Feed a note back to itself after replacing its text with numbers
**Steps:**
1. get_notes on a Cloze note.
2. update_notes with the same fields, one value changed to 7.
3. get_cards, then cards_edit with the same values it read.
4. Re-read both.
**Payoff:** A tidy round trip proves reads and writes agree
**Weirdness:** 🌀🌀🌀
**Strategies:** S13, S15

## 2. Regex Mirror Hall
**The weird part:** Run find_replace on one note named twice, then compare with a reload
**Steps:**
1. Make notes with 'cat' in Front.
2. find_replace with note_ids [id, "id", id.0] regex 'c(a)t' -> 'k$1t'.
3. Clear Anki's caches and re-read.
4. Undo and compare.
**Payoff:** Counts and text that match what is stored
**Weirdness:** 🌀🌀🌀
**Strategies:** S11, S12

## 3. Field Case Choir
**The weird part:** Ask every field-taking tool for 'FRONT', 'front' and ' Front '
**Steps:**
1. search_notes fields, find_duplicates field, update_notes fields, find_replace field, all with case twins.
2. Compare what each did.
**Payoff:** One naming rule for all tools
**Weirdness:** 🌀🌀
**Strategies:** S14

## 4. Answer, Rewind, Answer
**The weird part:** Answer a card, undo it, answer again, and read the card from the database each time
**Steps:**
1. answer_card Good.
2. undo.
3. answer_card Again twice.
4. Reload card and revlog, compare with the returned values.
**Payoff:** A review log that matches the card
**Weirdness:** 🌀🌀🌀
**Strategies:** S11, S6

## 5. Tags That Are Numbers
**The weird part:** Tag notes with 2026, 1.5 and None
**Steps:**
1. add_notes with tags [2026, 1.5, None, True].
2. update_notes add_tags/remove_tags with the same.
3. list_tags.
**Payoff:** Numeric tags for years
**Weirdness:** 🌀🌀
**Strategies:** S15, S12

## 6. Emoji Media Cuckoo Clock
**The weird part:** Store sound files with emoji and `_*` names, put them in notes, and check media
**Steps:**
1. store_media '🔔_*.mp3'.
2. add note with [sound:...].
3. check_media, list_media, get_media, delete_media.
**Payoff:** A cuckoo clock that tells the truth
**Weirdness:** 🌀🌀🌀
**Strategies:** S2

## 7. Exact Change Cashier
**The weird part:** Make every count a tool returns match what happened
**Steps:**
1. find_replace with limit-like queries matching nothing.
2. delete_notes with query matching 0 and 2 notes.
3. cards_edit on a query.
4. Compare counts with a before/after census.
**Payoff:** Receipts that add up
**Weirdness:** 🌀🌀
**Strategies:** S8, S5

## 8. Sleeping Card Hotel
**The weird part:** Answer cards that are suspended, buried, new, learning and in a filtered deck, with odd ratings and seconds
**Steps:**
1. Put one card in each state.
2. answer_card rating 0, 5, 1 and seconds -1, 0, 10**9.
3. Read the state each time.
**Payoff:** A hotel where nobody is woken wrongly
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S5, C2

## 9. Half-Built Duo Deck
**The weird part:** Make a two-lane filtered deck whose second lane is broken
**Steps:**
1. filtered_deck with search2 bad.
2. Run the descriptions' examples.
3. list_decks to see leftovers.
**Payoff:** No ghost decks
**Weirdness:** 🌀🌀🌀
**Strategies:** S10, S3

## 10. Stringly Typed Cinema
**The weird part:** Ask count, review_history, study_stats and get_cards for ids and limits as strings
**Steps:**
1. get_cards card_ids ['12','13.0'].
2. review_history card_ids strings and limit '5'.
3. get_notes with string ids.
**Payoff:** Tools that accept what other apps send
**Weirdness:** 🌀🌀
**Strategies:** S4

