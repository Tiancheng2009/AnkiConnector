# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Ward Round That Only Wakes One Triplet
**The weird part:** three cards share one note like triplets share a room, and the nurse may only ever wake the one on the list.
**Steps:**
1. `create_note_type` with three card types, `add_notes` two notes, and let a `filtered_deck` borrow one card.
2. Turn sibling burying on with `update_deck_options`.
3. `cards_set_due`, `cards_forget`, `cards_bury`, `cards_flag`, `answer_card` and `cards_edit` one triplet at a time; `update_notes` and `find_replace` one field at a time.
4. After each, compare every card and note of the ward with `sql_query`.
**Payoff:** two siblings who slept through it all (except when Anki itself tucks them in).
**Weirdness:** 1 🌀
**Strategies:** C5

## 2. The Ticket Machine With the Buttons Fallen Off
**The weird part:** every tool is asked to work from a form with no answers on it, then from one where every answer is "null".
**Steps:**
1. Call each tool with no arguments at all.
2. Call it again with every declared argument set to null.
3. After each, photograph the collection: only `undo` may have changed it.
**Payoff:** a machine that never prints a ticket nobody asked for.
**Weirdness:** 2 🌀
**Strategies:** S30

## 3. The Lodger Who Tries to Buy the Boarding House
**The weird part:** a cram deck, which may only borrow cards, spends the day trying to become somebody's parent, home or heir.
**Steps:**
1. `filtered_deck` "Cram", then `rename_deck` it deep inside a normal family, and back.
2. `rename_deck` the normal deck onto it, then under it.
3. `cards_move`, `add_notes` (in a batch with good notes), `create_deck`, `set_deck_preset` and `update_deck_options` with Cram as the address.
4. Run Anki's own database check at the end.
**Payoff:** a lodger who still only lodges.
**Weirdness:** 2 🌀
**Strategies:** S18

## 4. The Art Gallery Where the Labels Were Written by Liars
**The weird part:** the paintings are fetched from addresses that answer "Access denied" in a frame, and hung under the wrong artist's name.
**Steps:**
1. `store_media` by `url` from a server that sends a sign-in page, a JSON error, an XML error, a compressed picture and a real one.
2. `store_media` a JPEG as `.png`, a WebP as `.jpg` and a picture with no extension.
3. `get_media` each: the label must say what hangs there.
**Payoff:** a gallery whose catalogue can be believed.
**Weirdness:** 3 🌀
**Strategies:** S64

## 5. The Tailor Who Measures Everyone Five Times
**The weird part:** one customer called "Größe" comes in five times in five disguises, and the tailor must either recognise them or say exactly which measurement is missing.
**Steps:**
1. Make a field, deck, tag and note type called "Größe".
2. Ask sixteen tools for it as `Gro¨ße` in two characters, `GRÖSSE`, with spaces around it and with an invisible space.
3. Read every refusal: it must name a box that is on this tool's form, and what it does have.
**Payoff:** one suit, not five.
**Weirdness:** 3 🌀
**Strategies:** S9, S29

## 6. The Spy School Where Every Code Name Is a Question
**The weird part:** the agents are called `rated:1`, `prop:ivl>1`, `a OR b` and `{{Front}}`, so saying a name out loud is the same as asking about everyone else.
**Steps:**
1. Give a deck, note type, card type and tag the same code name, 26 times over.
2. `get_due_cards`, `list_tags` with counts, and the deletion questions for each name.
3. `rename_tag` each agent to a cover name and back, then `remove_tags` it.
**Payoff:** a roll call answered by exactly one agent per name.
**Weirdness:** 3 🌀
**Strategies:** S51

## 7. The Shell Game at the Consent Desk
**The weird part:** the person says yes to "the 6 cards in this deck" while somebody swaps which 6 cards are in it.
**Steps:**
1. Start `delete_decks`, `delete_note_type`, `update_note_type`, `note_type_fields`, `change_note_type` and `delete_notes`.
2. While Anki asks, use another app to move one card out and another in, swap two card types' names, undo something, or switch profile.
3. Say yes, and see what went.
**Payoff:** a yes that only covers what was on the table.
**Weirdness:** 4 🌀
**Strategies:** S55

## 8. The Sign Painter Whose Brush Skips Letters
**The weird part:** every name has one letter in the middle that the paint may refuse to hold: a tab, a colon, a no-break space, a quotation mark.
**Steps:**
1. Put each of 24 characters in the middle of a deck, filtered deck, file, note type, field, card type, tag and preset name.
2. Ask for each thing by the name on the sign, and by the name you ordered.
3. Rename it, count it, remove it.
**Payoff:** you learn which shops can be found by their own sign.
**Weirdness:** 4 🌀
**Strategies:** S38

## 9. The Museum of Unmade Decisions, Entered Backwards
**The weird part:** you undo something, tour eighteen rooms counting from the wrong end, and expect the undone thing to be still waiting at the exit.
**Steps:**
1. `add_tags`, then `undo`.
2. Run each of 18 reading tools, with `limit` and `offset` -1, -2, -3 and -5 wherever they take one.
3. After each: does Edit > Redo still offer the tag, and is the last item of every list still there?
**Payoff:** a museum you can leave by the door you came in.
**Weirdness:** 4 🌀
**Strategies:** C52, S20

## 10. The Embassy That Must Turn Away Eighty Visitors Without Waking the Ambassador
**The weird part:** about eighty badly filled-in forms are handed over one by one, and the only thing that counts is whether the last good one can still be taken back.
**Steps:**
1. `add_tags` something worth undoing.
2. Hand in one bad form: `rename_tag` with two words, `cards_edit` with an interval of -5, `filtered_deck` with a list as its search, `store_media` with "!!" as the file.
3. A refusal must leave the good form on top; an accepted one must have done what it says, and only that.
4. `undo`, and call the next visitor.
**Payoff:** a quiet embassy, and a list of the visitors who got in by mistake.
**Weirdness:** 5 🌀
**Strategies:** S16
