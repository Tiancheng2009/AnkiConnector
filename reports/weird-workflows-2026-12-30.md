# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Conductor Who Waves at an Empty Stage
**The weird part:** every order is given to a choir that isn't there, and the audience is watched for anyone who starts to sing.
**Steps:**
1. Write down every row of the collection with `sql_query`.
2. Give 13 writing tools the query `deck:nope`, with every optional switch on (`shift_existing`, `reset_counts`, `randomize`).
3. `cards_reposition` a review card, which has no place in the line of new cards.
4. Compare the rows after each call.
**Payoff:** proof that an order to nobody moves nobody.
**Weirdness:** 1 🌀
**Strategies:** S14, S37

## 2. The Taxi Driver Who Only Takes Addresses by Barcode
**The weird part:** one deck, "Straße::Kid", is reached by shouting, by number, by number with a decimal point and by number in quotes.
**Steps:**
1. Give `STRASSE::KID`, the id as text, as a float and with spaces around it to `get_due_cards`, `get_deck_options`, `cards_move`, `rename_deck` and `add_notes`.
2. `answer_card` with the rating and the seconds as text.
3. `filtered_deck` "GROSSE", then "große".
4. `list_decks`: there must still be one street.
**Payoff:** a driver who always stops at the same door.
**Weirdness:** 1 🌀
**Strategies:** S4, S23

## 3. The Librarian Who Takes Every Book Back by the Label on Its Spine
**The weird part:** files are dropped into the media folder by hand, and each must be fetched and thrown away under exactly the name the list gives it.
**Steps:**
1. Copy files called `größe b.png` (as a Mac writes it), `pic[1].png`, ` lead.txt` and `a\b.txt` straight into the folder.
2. `list_media`, also with `limit` -1, 0 and a trillion.
3. `get_media` each name as listed.
4. `delete_media` each name as listed.
**Payoff:** a library where the label on the spine always works.
**Weirdness:** 2 🌀
**Strategies:** C45, S20

## 4. The Customs Officer Who Must Quote the Form
**The weird part:** 1,600 wrong declarations are filed just to check that every refusal names a box that is on the form.
**Steps:**
1. Give every argument of every tool twelve wrong values, one at a time.
2. Keep the refusals.
3. Look in each for the name of a box this tool doesn't have.
**Payoff:** refusals the assistant can act on.
**Weirdness:** 2 🌀
**Strategies:** S29

## 5. The Hotel for Guests Windows Won't Name
**The weird part:** the guests are called CON, COM1, `...` and "written backwards", and every one must get a key that opens a door.
**Steps:**
1. `store_media` files named `CON.png`, `COM1.txt`, `..`, `a/../b.png`, a 300-letter name and one with a right-to-left mark.
2. Note the name on the key (the reply).
3. `list_media`, `get_media` and `delete_media` with that name.
**Payoff:** no guest locked out by the name on their own key.
**Weirdness:** 3 🌀
**Strategies:** C25

## 6. The Exchange Student From Berlin
**The weird part:** a whole school day is lived in a collection born in German, then again in one born in Arabic.
**Steps:**
1. Make the collection with Anki in German: deck "Standard", card types "Karte 1".
2. `add_notes`, `answer_card`, `filtered_deck`, `update_deck_options`, `change_note_type`, `check_media`, naming things as a person would type them.
3. `update_note_type` the front of "Karte 1".
4. List decks, presets and card types: nothing may have been added in English, or twice.
**Payoff:** a report card that reads the same in every language.
**Weirdness:** 3 🌀
**Strategies:** S40

## 7. The Locksmith With Thirty-Seven Broken Keys
**The weird part:** the same broken search is tried in ten locks, and what counts is that no lock jams.
**Steps:**
1. Give `(`, `prop:ivl>`, `re:(`, `and x`, `\` and 32 more to ten tools that take a query, and to `filtered_deck`.
2. `update_note_type` with fifteen half-finished fronts.
3. `cards_set_due` with "1-", "0x1", "１", "1!!".
4. After each: is the last real change still the one to undo?
**Payoff:** every lock still opens with the right key.
**Weirdness:** 3 🌀
**Strategies:** C22

## 8. The Bouncer Who Checks for Invisible Hats
**The weird part:** guests try to get into the filtered deck's back room wearing em spaces, tabs and zero-width hats; the rest answer every question with "true".
**Steps:**
1. `create_deck` and `filtered_deck` "Cram" + twelve kinds of invisible space + "::x".
2. Give fourteen tools true, false, 1.0, 0, null and "true" where a name or number belongs.
3. `undo` back to the door after each.
**Payoff:** a back room nobody sneaks into.
**Weirdness:** 4 🌀
**Strategies:** S50, C21

## 9. The Census Held in a Hailstorm of Broken Emoji
**The weird part:** half emoji rain on every form while someone stands in the field counting sheep that weren't mentioned.
**Steps:**
1. Photograph every table.
2. Send half an emoji in every text, list and object argument of every tool, through the server.
3. Photograph again: not one bystander may have moved.
**Payoff:** dry sheep.
**Weirdness:** 4 🌀
**Strategies:** C5, S36

## 10. The Time Machine With Sand in Its Gears
**The weird part:** you undo a change, look around the past with a pocket full of Anki's own field separators, and expect the way forward to stay open.
**Steps:**
1. `add_tags` a tag with a U+001F in it, then `undo`.
2. Run fifteen reading tools with U+001F in their queries and names.
3. After each: does Edit > Redo still offer the change?
4. `update_notes` with separators in the fields and tags, then Check Database.
**Payoff:** a past you can visit without closing the future.
**Weirdness:** 5 🌀
**Strategies:** C52, C30
