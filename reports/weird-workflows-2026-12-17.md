# 10 Weird Workflows: this repo's Anki MCP tools

## 1. The Reposition Queue With Twin Tickets
**The weird part:** you hand the queue clerk the same card twice, once as a number and once as a string, and ask for a neat line.
**Steps:**
1. `add_notes` five new cards into deck "Queue".
2. `cards_reposition` card_ids [a, "a", " a ", b] with start 0, step 1, shift_existing true.
3. `get_cards` all five and read their positions.
4. Compare with the same call done once with [a, b] on a fresh copy.
**Payoff:** a new-card queue that ignores ticket forgers.
**Weirdness:** 🌀
**Strategies:** S12

## 2. The Second Cram Lane at the Zero Line
**The weird part:** the first cram lane is perfectly ordinary; all the mischief is parked in the second lane's limit.
**Steps:**
1. `add_tags` a probe tag so there is an undo step to protect.
2. `filtered_deck` "Lane" with a good search, limit 5, and `search2` "tag:x" with `limit2` 0, -1, 10**10 and `order2` 99.
3. Read the reply, `list_decks` and the undo status after each.
4. `undo` once and check the probe tag is what goes.
**Payoff:** you learn which lane the guard actually watches.
**Weirdness:** 🌀🌀
**Strategies:** S33, S5

## 3. The Envelope Inside the Envelope
**The weird part:** you mail a tool call in an envelope addressed with padded names and extra stamps.
**Steps:**
1. Send `tools/call` with name " count ", "COUNT", "count\n".
2. Send it with `arguments` null, `{}` plus `_meta`, and an `id` of 2**70, 1.5 and "".
3. Send `tools/list` with `params` null and a cursor.
4. Check every reply is a JSON-RPC reply with the same id, never an exception.
**Payoff:** the post office never loses a letter, however odd the stamp.
**Weirdness:** 🌀🌀
**Strategies:** C44

## 4. The Leech Whose Schema Was Read Aloud
**The weird part:** you read a forget tool its own fine print while it wipes the memory of a card that is halfway through relearning.
**Steps:**
1. Build a learning card, a relearning card, a suspended review card and a borrowed one in a filtered deck.
2. `cards_forget` each with `restore_position` and `reset_counts` true, then false.
3. Compare each declared argument with what the handler reads.
4. `get_cards` and compare reps, lapses, queue and home deck.
**Payoff:** amnesia that keeps its promises.
**Weirdness:** 🌀🌀
**Strategies:** C2, C31

## 5. The Note Echo With a Typo in the Stamp
**The weird part:** you photocopy a note with `get_notes`, smudge one value into the wrong type, and hand it back.
**Steps:**
1. `get_notes` a Basic note.
2. Feed its output to `update_notes` with the Back field as 7, 1.5, true, null and ["x"].
3. Feed `get_cards` output into `cards_edit` with one value as a list.
4. Re-read and compare every field and card value.
**Payoff:** a copier that refuses smudges instead of printing them.
**Weirdness:** 🌀🌀🌀
**Strategies:** S15, S13

## 6. Rename the Deck by Registered Post
**The weird part:** deck renames into a sibling's look-alike, sent as raw JSON-RPC envelopes with odd shapes.
**Steps:**
1. `create_deck` "Bio" and "Chem".
2. Through `server.handle`, `rename_deck` "Bio" -> "chem", "CHEM ", and "Chem" -> "bio" with the call's id a list or false.
3. `list_decks` after each.
**Payoff:** no deck changes its name by misdirected mail.
**Weirdness:** 🌀🌀🌀
**Strategies:** S21, C44

## 7. The Error That Couldn't Be Mailed
**The weird part:** you try to make a tool's *refusal* hold things a JSON reply can't carry.
**Steps:**
1. Call tools with names and queries holding NUL, U+FFFF and huge numbers so the refusal echoes them.
2. Call `sql_query` with expressions whose error echoes 1e999 or NaN.
3. Push every reply through `server.handle` and a strict `json.dumps(..., allow_nan=False)`.
4. Read each error text: it must name the argument.
**Payoff:** even bad news arrives in a sealed envelope.
**Weirdness:** 🌀🌀🌀
**Strategies:** S27, C46

## 8. The Regex Clerk's Dollar Bill
**The weird part:** you pay with dollar-sign group tokens in every place a text gets written by a regex engine.
**Steps:**
1. `find_replace` regex mode with search `(a)(b)` and replacements `$2$1`, `${2}`, `$$`, `$name`, `\\$1`.
2. `rename_tag`/`rename_deck` to names with `$1` and `\1`.
3. Read the stored text.
**Payoff:** money that is spent exactly as written.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** C37

## 9. The Rating Ballot in Two Alphabets
**The weird part:** you vote with the menu's own numbers twice in one ballot, spelled differently each time.
**Steps:**
1. Read the `filtered_deck` order list and the flag list from the descriptions.
2. Build a filtered deck with `order` 1 and `order2` "1"; flag cards [a, "a"] with flag "7".
3. Compare with Anki's own `filtered_deck_order_labels()` and flag names.
4. Count each card once.
**Payoff:** every vote counted once, under the right name.
**Weirdness:** 🌀🌀🌀🌀
**Strategies:** S12, S34

## 10. The Slice That Ate the Last Template
**The weird part:** you hunt for Python slices in the tool code and feed them -1 until they eat something.
**Steps:**
1. Grep tools.py for `[:`, `.insert(`, `.pop(` on argument values.
2. Call each one with -1, -2 and one past the end (`list_tags`, `review_history`, `find_duplicates`, `search_*` offset, `note_type_fields` reposition).
3. Read each error text or count against `total`.
**Payoff:** a map of every slice that knows its own end.
**Weirdness:** 🌀🌀🌀🌀🌀
**Strategies:** S27, S20
