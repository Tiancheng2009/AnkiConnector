# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Suggestion Box Where Every Slip Comes Back "No"
**The weird part:** you ask for six demolitions on purpose, only to have each one turned down at the door.
**Steps:**
1. `add_tags` one note, as a bookmark in the undo history.
2. Ask for `delete_notes`, `delete_decks`, `delete_note_type`, `change_note_type`, `update_note_type` and `note_type_fields`, and click Deny each time.
3. Compare every note, card, deck and the schema stamp with before, then `undo` the bookmark.
**Payoff:** proof that "no" means nothing happened at all.
**Weirdness:** 1 🌀
**Strategies:** C39

## 2. The Choir With One Tone-Deaf Singer
**The weird part:** every list you hand in contains exactly one member who can't possibly be there.
**Steps:**
1. Give `update_notes`, `delete_notes`, `delete_decks`, `set_deck_preset`, `note_type_fields` and `cards_move` a good first item and an impossible second.
2. Read each refusal.
3. Check that the good first item didn't sneak in alone.
**Payoff:** a choir that sings together or not at all.
**Weirdness:** 1 🌀
**Strategies:** S10

## 3. The Coat Check for Odd-Shaped Parcels
**The weird part:** you check in a drawing, a scan, an icon and a file with no name ending, just to see how each is wrapped when it's handed back.
**Steps:**
1. `store_media` an SVG, TIFF, BMP, ICO, a text file and one with no extension.
2. `get_media` each and unwrap the reply.
3. `search_notes` with limit 0 on 120 mile-long notes and read how the parcel was cut.
**Payoff:** a field guide to envelopes.
**Weirdness:** 2 🌀
**Strategies:** S48

## 4. The Two Tag Clerks Who Were Given the Same Slip
**The weird part:** two clerks get the same handwritten slip, "heart failure", and one of them thinks it is a single word.
**Steps:**
1. `update_notes` with `add_tags` ["heart failure"], then hand the same slip back as `remove_tags`.
2. Give the slip to the `remove_tags` tool instead.
3. Compare the clerks, then have all the `limit` tools count to nothing, 0, "0" and -1.
**Payoff:** two clerks who read alike.
**Weirdness:** 2 🌀
**Strategies:** S19, S14

## 5. The Town Where Every Street Is Named After Punctuation
**The weird part:** the streets are called `a[b`, `x*y`, `-neg` and `and`, and the postman must find each by its own sign.
**Steps:**
1. `create_deck` and `add_notes` with a tag for each street name.
2. Hand every name back to `list_decks` filter, `list_tags` filter and `count`.
3. Hold each tool's printed form against the boxes its clerk really reads.
**Payoff:** no undeliverable mail.
**Weirdness:** 3 🌀
**Strategies:** C45, C31

## 6. The Surgeon Who Must Read the Consent Form Aloud
**The weird part:** you say yes to everything, then sue over anything the form didn't mention.
**Steps:**
1. Make two-card notes; leave one of them with only its second card.
2. Allow `update_note_type` removing that card type, `delete_decks`, and `change_note_type` to a smaller type.
3. Count what vanished against what the prompt said, and `undo` each.
**Payoff:** informed consent, for flashcards.
**Weirdness:** 3 🌀
**Strategies:** S45

## 7. The Bracket That Was Only Closed by a Stranger
**The weird part:** you order a study room with a sentence that is broken on its own but makes sense inside somebody else's brackets.
**Steps:**
1. `add_tags` a note.
2. `filtered_deck` with the search `deck:Bio) or (deck:Bio`, then with it as `search2`.
3. `undo`, and see whether the tag comes off.
**Payoff:** a broken sentence that breaks nothing else.
**Weirdness:** 4 🌀
**Strategies:** S32

## 8. The Appointment in the Year Eight Million
**The weird part:** you book a card so far ahead that the calendar goes round and it is due this morning.
**Steps:**
1. `cards_set_due` a card in "3000000000" days, then "1-3000000000".
2. `get_cards` and look at when it is due.
3. Give 70-bit numbers to every id, limit and second slot (`limit2`, `order2`).
**Payoff:** a calendar that admits where it ends.
**Weirdness:** 4 🌀
**Strategies:** S33, S28

## 9. The Museum of Rejected Paperwork
**The weird part:** fifty forms are filled in to be rejected, and only the paper under the stamp matters.
**Steps:**
1. Edit one note before each form.
2. Hand in card data with bad `custom_data`, tags holding Anki's own separators, impossible presets and broken regexes.
3. After each stamp, check that `undo` still offers your edit.
**Payoff:** a gallery of refusals, none of which cost you anything.
**Weirdness:** 4 🌀
**Strategies:** S31, C30

## 10. The Name Tag Printer That Swallows Punctuation
**The weird part:** you ask for name tags "Back:", "{Back}" and "#Back", and the printer quietly gives three guests the same name.
**Steps:**
1. `create_note_type` with fields Front and Back.
2. `note_type_fields`: add each name, then rename Front to it.
3. `get_note_type`: see who had to change their own name to make room.
4. Repeat with card types and quotation marks.
**Payoff:** the original Back keeps its name.
**Weirdness:** 5 🌀
**Strategies:** S38
