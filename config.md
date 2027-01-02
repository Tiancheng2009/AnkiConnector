**port** – Local port the add-on listens on (default `8767`). Restart Anki after changing it.

**enable_raw_access** – `false` (default) hides `run_python` (runs any Python inside Anki, with the same access
to your computer as Anki itself) and `sql_execute` (writes to the database directly, bypassing Anki's checks and
Undo). Set it to `true` only while you need them, then turn it back off. Applies immediately; restart your AI app to
refresh its tool list. Even when on, the assistant is told not to use them to change FSRS data, but that can't be enforced.

**grammar_check** – `false` (default). When `true`, the assistant gets two tools for checking the wording of every
note with a card due for review tomorrow, and fixing misspelled or wrong single words. Ask the assistant to "run the
grammar check". The add-on itself enforces the limits, whatever the assistant asks for:

- one word is replaced by one word; nothing is reworded, reordered, added or removed;
- HTML, cloze markers and hints, sound/image references, LaTeX/MathJax and links are never touched;
- the change must look like a typo or small grammar fix (at most 2 letter edits, 3 for words of 8+ letters);
- abbreviations (all capitals) are never changed;
- a spelling used in 3 or more of your other notes is treated as intentional and left alone;
- medical terms (extra careful): applied automatically only if your other notes already use the corrected
  spelling and never the original one. Otherwise the assistant must ask you about that exact fix first;
- only notes with a card due tomorrow can be changed; scheduling and FSRS data are not touched.

Each run is one Anki undo step, a backup is taken first, and every change is logged in
`user_files/grammar_log.jsonl`.

**Always asked first (not a setting):** deleting notes, decks or card types, and changing note types (converting
notes, editing a note type or its fields, deleting one) always show an Allow/Deny prompt in Anki first, whatever app
asks. So do `run_python` and `sql_execute` when raw access is on. Deny is the default; no answer in 2 minutes means
Deny.

**restrict_edits** – `false` (default): every editing tool is available, as before. `true`: The assistant can still read
everything, but the only editing tools it sees or can run are the ones named in **allowed_edit_tools**. Anything
else is refused by Anki, however the assistant asks. Applies immediately; restart your AI app to refresh its tool list.

**allowed_edit_tools** – the editing tools allowed while `restrict_edits` is on. Default:
`["grammar_fix_words"]`. A tool listed here still needs its own setting too (grammar fixes need `grammar_check`,
`run_python` / `sql_execute` need `enable_raw_access`). If this isn't a list, no edits are allowed. Editing tools
you can list:

- notes: `add_notes`, `update_notes`, `delete_notes`, `find_replace`, `change_note_type`, `grammar_fix_words`
- cards: `cards_move`, `cards_suspend`, `cards_bury`, `cards_flag`, `cards_set_due`, `cards_forget`,
  `cards_reposition`, `cards_edit`
- reviewing: `answer_card`, `gui_answer`
- decks: `create_deck`, `rename_deck`, `delete_decks`, `update_deck_options`, `set_deck_preset`,
  `filtered_deck`, `filtered_deck_action`
- note types: `create_note_type`, `update_note_type`, `note_type_fields`, `delete_note_type`
- tags: `add_tags`, `remove_tags`, `rename_tag`, `clear_unused_tags`
- media: `store_media`, `delete_media`, `check_media`
- other: `undo`, `sync`, `run_python`, `sql_execute`

Example, grammar fixes and quizzing only: `"restrict_edits": true, "allowed_edit_tools": ["grammar_fix_words",
"answer_card", "gui_answer"]`.

**remote_access** – `false` (default). Turned on and off in **AIConnector > Connect to AI...**. When
`true`, regular ChatGPT and Claude chats can use Anki through your own address on the AIConnector relay, after you
approve each app in Anki. Only works while Anki is open.

**relay_url** – the AIConnector relay this add-on uses for remote access. Set by whoever publishes the add-on; you
normally don't change it. Empty means remote access isn't available.

**macos_power_saving** – macOS only; ignored on Windows and Linux.

- `true` (default): normal macOS behaviour. To save power, macOS puts apps you aren't looking at to sleep
  ("App Nap"). While Anki sits in the background, the assistant's Anki actions can then be slow or time out.
- `false`: Anki stays responsive in the background, so the assistant's actions run at full speed. This uses a little
  more battery, but your Mac can still sleep as usual. It applies as soon as you save, needs no restart,
  and lasts only while Anki is open.

Turn power saving off if the assistant's Anki actions are slow while Anki isn't the front window.

**AI sidebar** – ChatGPT, Claude or Gemini in a panel beside the reviewer, with an **Explain** button at the
bottom of the review screen that asks the AI about the front of the card you're on. Easiest to change from
**Tools > 🤖 AI sidebar > AI sidebar settings...**.

- **sidebar_ai** – `"chatgpt"` (default), `"claude"` or `"gemini"`.
- **sidebar_prompt** – what Explain asks, put before the card. Empty (default) means the standard instructions:
  help you learn and remember the card for USMLE Step 1: its answer in one line, then
  at most 3 of the most important things Step 1 tests about it, each with a quick way to remember it (in Histology
  mode, for a histology image or diagram those 3 are the main things to look for to recognise it).
- **sidebar_explain_model** – `"Sonnet"` (default): on Claude, Explain picks this model in the chat's model menu
  the first time it sends a card after Anki starts (Sonnet answers quickly and costs less than Opus). `"Haiku"` or
  `"Opus"` pick those instead; `""` leaves the chat's model alone. If it can't be picked, the card still goes, on
  the model the chat was on, and the panel says why. A model you pick yourself afterwards is left alone.
- **sidebar_histology_mode** – `false` (default): general instructions for any card. `true`: histology instructions,
  and the AI is told when the card's deck or tags mention histology.
- **sidebar_projects** – your project with your lecture PDFs, per AI, e.g.
  `{"claude": "https://claude.ai/project/..."}` (a ChatGPT project, Claude project or Gemini Gem address). Explain
  opens it. Easiest to set in **AI sidebar settings...**.
- **sidebar_show_when_reviewing** – `false` (default): the sidebar opens only when you press Explain. `true`:
  it also opens whenever you start reviewing.
- **sidebar_keep_open** – `false` (default): after Explain, the keyboard goes back to the review screen and the next
  key or click there (Space for the answer, an answer button, the next card) closes the sidebar. `true`: the sidebar
  stays open until you close it (the keyboard still goes back to the review screen).
- **sidebar_stay_signed_in** – `true` (default): the AI's sign-in cookie is kept (in a private folder) so you
  stay signed in. `false`: nothing about the sign-in is saved on this computer; closing Anki signs you out.
  **Tools > 🤖 AI sidebar > Sign out of AI sidebar...** deletes the saved sign-in at any time.
- **sidebar_shortcut** – keyboard shortcut for Explain (default `"Ctrl+Shift+K"`).
- **step_deck** – the deck **To Step Deck** moves the card into. Empty (default): `AnKing Step Deck`. A subdeck
  is written `Parent::Child`; a deck that doesn't exist yet is made the first time. Also set in **AI sidebar
  settings...** (it can't be a filtered deck). The button's label follows it: `Med::Pharm` shows **To Pharm**.
- **step_deck_shortcut** – keyboard shortcut for **To Step Deck**, the button beside Explain that moves the card
  you are reviewing (only that card, not the note's other cards or clozes) into the `AnKing Step Deck` (default `"Ctrl+Shift+Y"`).

**sapbert_url** – where **Find matching AnKing cards** runs SapBERT, and where **Filter AnKing subdeck by lectures**
reads PDFs and checks cards (only those windows use it; ChatGPT and Claude can't). `"relay"` (default): the SapBERT service in the cloud, reached through the same relay
as remote access (needs internet; your card text goes to the service, which keeps nothing). Empty = SapBERT matching
off. While it's set, **Find matching AnKing cards** is greyed out in the AIConnector menu, marked
**(needs internet)**, whenever the service can't be reached; empty, it matches offline and is always clickable. For testing a service of your own, its address, for example `http://localhost:8080`.

**sapbert_key** – the key the SapBERT service expects (its `SAPBERT_KEY`), if it has one. Empty for a local test.

**head_gestures** – `false` (default). `true` opens a small camera window while you review, and nodding or turning
your head presses a reviewer button (**AIConnector > Head gestures** sets it). Works offline: head tracking
(MediaPipe) comes with the add-on. Closing the camera window sets this back to `false`.

**head_gestures_question** / **head_gestures_answer** – what each gesture (`up`, `down`, `left`, `right`; left and
right are your own) does on the question and on the answer. Any of: `none`, `show_answer`, `again`, `hard`, `good`,
`easy` (on the question: show the answer, then rate), `undo`, `replay_audio`, `pause_audio`, `mark_note`,
`flag_1` … `flag_7` (red, orange, green, blue, pink, turquoise, purple), `bury_card`, `bury_note`, `suspend_card`,
`suspend_note`, `edit_note`, `card_info`, or `key:<shortcut>` to press a keyboard shortcut (for example
`key:Ctrl+Shift+H`). Defaults: question, all `show_answer`; answer, up `hard`, down `good`, left `again`, right
`easy`. Anything else falls back to the default. **AIConnector > Head gesture settings...** sets these.

**head_gestures_turn_size**, **head_gestures_nod_size** – how big a head movement counts, for turns (the camera
window's ring's width) and nods (its height), each a tick from `1` (smallest ring: small movements count) to `7`
(biggest: only big ones). Default `4`. **Head gesture settings...** sets them by dragging the ring or with the
sliders. An older `head_gestures_sensitivity` (`"less"`, `"regular"`, `"more"`) is read as 6, 4 or 2 until you save.

**head_gestures_follow_face** – `true` (default): the camera window's ring moves, slowly, to where your face is in
the picture, so you don't have to sit in the middle of it. `false`: the ring stays in the middle.
