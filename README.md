# AIConnector (Anki add-on)

Lets **ChatGPT** and **Claude** chats read and change your Anki cards, safely. Ask things like "quiz me on today's
cards" or "fix the typos in tomorrow's cards". Works on Windows, macOS and Linux, with the chats on your computer,
in the browser, or on your phone, as long as Anki is open.

## What's in it

Once the add-on is installed (Parts 1 and 2 below), you have:

| Feature | Where | What it does |
| --- | --- | --- |
| **Chat with your cards** | **AIConnector > Connect to AI...** | ChatGPT and Claude read and change your cards. Needs Parts 3 and 4 below. |
| [**AI sidebar: Explain**](#ai-sidebar-explain) | **Explain** button while reviewing | Asks ChatGPT, Claude or Gemini about the card you're on, in a panel beside it. No API key. |
| [**Match your deck with AnKing**](#match-your-deck-with-anking) | **AIConnector > Find matching AnKing cards...** | Finds the AnKing Step 1 cards that cover your own deck's facts and moves them into a subdeck. |
| [**Filter an AnKing subdeck by your lectures**](#filter-an-anking-subdeck-by-your-lectures) | **AIConnector > Filter AnKing subdeck by lectures...** | Finds the cards in an AnKing subdeck that your lecture PDFs don't cover. |
| [**Head gestures**](#head-gestures) | **AIConnector > Head gestures** | Answer cards by nodding or turning your head in front of the camera. |
| [**Deck list buttons**](#deck-list-buttons) | Hover over a deck in the deck list | Sort a deck into subdecks with your AI (when connected), or suspend or unsuspend all its cards, in one click. |

Everything except the first works without Parts 3 and 4.

## Install

It takes about 5 minutes. You need Anki 26.9 or newer on a computer (Windows, Mac or Linux) and a Claude or ChatGPT account.

#### Part 1: Download the add-on

An add-on is a small extra program for Anki. This one comes as a single file.

1. On the release page (from the [latest release](https://github.com/Tiancheng2009/AnkiConnector/releases/latest)),
   scroll down to **Assets**. If you don't see any file names under it, click **Assets** to open the list.
2. Click **ai_assistant_connector.ankiaddon**. Your browser saves the file, usually in your **Downloads** folder.

![On the release page, under Assets, click ai_assistant_connector.ankiaddon](docs/install/0-download.png)

#### Part 2: Add it to Anki

Open Anki. Then:

1. At the top of the Anki window, click **Tools**. (On a Mac, the menus are at the very top of the screen.) A menu
   opens.
2. Click **Add-ons**. A window called **Add-ons** opens.

![In Anki, click Tools, then click Add-ons](docs/install/1-tools-addons.png)

3. On the right, click **Install from file...**.

![In the Add-ons window, click Install from file...](docs/install/2-install-from-file.png)

4. A window for choosing a file opens. Go to your **Downloads** folder and double-click
   **ai_assistant_connector.ankiaddon**. **AIConnector** now shows in the list.
5. Close Anki completely (on a Mac, press **⌘Q**), then open it again. A new menu called **AIConnector** is now at
   the top.

#### Part 3: Turn it on and copy your address

1. At the top of the Anki window, click **AIConnector**.
2. Click **Connect to AI...**. A window called **AIConnector: Connect to AI** opens.

![Click AIConnector, then click Connect to AI...](docs/install/3-aiconnector-menu.png)

3. Tick the box **Let my ChatGPT and Claude chats use Anki**. After a few seconds, **Your address** appears: a long
   web link that belongs to you alone. It is how your chats find your Anki.

![In the Connect to AI window, tick the box Let my ChatGPT and Claude chats use Anki](docs/install/4-turn-on.png)

4. Click **Copy**, next to your address. Your address is now copied, ready to paste. Leave Anki open.

![Click Copy, next to your address (the address itself is hidden in this picture)](docs/install/5-copy-address.png)

Now follow the part for the chat you use: **Claude** or **ChatGPT**. You don't need both.

#### Part 4 for Claude: add Anki to Claude

Open Claude: the website (claude.ai), the desktop app or the phone app. Then:

1. Click **Customize**, then click **Connectors**.
2. Click **+ Add**, then click **Add custom connector**.

![In Claude, click Customize, then Connectors, then + Add, then Add custom connector](docs/install/claude-1-settings.png)

Fill in the form:

1. Click the box for the server **URL** (URL means web address). Paste your address: press **Ctrl+V** on Windows, or
   **⌘V** on a Mac. Click **Continue**.
2. Check the name Claude fills in. `Anki` is a good name.
3. If it asks for a sign-in method, choose **OAuth** and leave the other options as they are.
4. Click **Add**.

![Paste your address as the URL, click Continue, check the name Anki, then click Add](docs/install/claude-2-add.png)

Let Claude in:

1. Claude opens a new page and waits. If no page opens, click **Connect** next to **Anki** in **Customize >
   Connectors**.
2. Go back to Anki. A box asks if Claude may use your Anki. Click **Allow**. (No answer within 2 minutes counts as
   **Deny**. Then just click **Connect** in Claude again.)

![In Anki, the box says Claude is asking to use your Anki; click Allow](docs/install/6-allow-claude.png)

Done! In a Claude chat, try "Quiz me on 5 cards from my Biology deck". If Claude doesn't use Anki in a chat, click
**+** in that chat, click **Connectors**, and turn on **Anki**.

<details>
<summary>More about Claude</summary>

- Using the Claude desktop app and want it to work without the internet? Skip Part 3 and Part 4: download
  **anki-plus.mcpb** from the same release page and double-click it.
- Free Claude accounts can add one custom connector.
- Work or school account? Your admin may have to allow custom connectors first.
</details>

#### Part 4 for ChatGPT: add Anki to ChatGPT

Open ChatGPT. Then:

1. Open **Settings**, then look for **Apps**. (In some versions it's called **Connectors**.)
2. Click **Create**. No **Create** button? Look for **Developer mode** in the same area (often under **Advanced
   settings**), turn it on, and look again.

![In ChatGPT, open Settings, then Apps, then click Create](docs/install/chatgpt-1-settings.png)

Fill in the form:

1. In **Name**, type `Anki`.
2. Click the **URL** box (URL means web address). Paste your address: press **Ctrl+V** on Windows, or **⌘V** on a
   Mac.
3. Next to **Authentication**, choose **OAuth**.
4. Click **Create**. If ChatGPT warns you about custom apps, accept the warning to go on.

![Type Anki as the name, paste your address as the URL, choose OAuth, then click Create](docs/install/chatgpt-2-create.png)

Let ChatGPT in:

1. ChatGPT opens a new page and waits.
2. Go back to Anki. A box asks if ChatGPT may use your Anki. Click **Allow**. (No answer within 2 minutes counts as
   **Deny**. Then go back to ChatGPT and try again.)

![In Anki, the box says ChatGPT is asking to use your Anki; click Allow](docs/install/7-allow-chatgpt.png)

Turn Anki on in your chat (do this in each new chat where you want Anki):

1. Open the tools menu next to where you type (often a **+**).
2. Turn on **Anki**.

![In a ChatGPT chat, open the tools menu, then turn on Anki](docs/install/chatgpt-3-chat.png)

Done! Try "Quiz me on 5 cards from my Biology deck".

<details>
<summary>More about ChatGPT</summary>

- Work or school account? Your admin may have to allow custom apps first.
</details>

#### Stuck?

Anki can check the connection for you:

1. At the top of the Anki window, click **AIConnector**.
2. Click **Connection Status**. It checks everything by itself and tells you what to do.

![Click AIConnector, then click Connection Status](docs/install/8-connection-status.png)

To ask someone for help, click **Copy report** in that window and send them what it copies. It has no passwords
in it.

#### Good to know

- **Keep Anki open while you chat.** Your chats can only reach Anki while it's open.
- **Menus look different?** Claude and ChatGPT rename their menus from time to time. Look for the words
  "connector", "app" or "custom MCP server" (all mean the same thing here).
- **Try asking:** "Quiz me on 5 cards from my Biology deck" or "Fix the typos in tomorrow's cards".

## Match your deck with AnKing

This is for medical students who use the **AnKing Step 1** deck. If you have a deck of your own (for example cards
from a lecture), this finds the AnKing cards that cover the same facts. It takes about 2 minutes. You need the AnKing
deck in Anki already, and an internet connection.

The pictures use made-up sample cards. Yours will show your own.

1. At the top of the Anki window, click **AIConnector**.
2. Click **Find matching AnKing cards...**. A window opens. (Is it grey, and does it say **needs internet**? Connect
   to the internet, then open the menu again.)

![In Anki, click AIConnector, then click Find matching AnKing cards...](docs/install/anking-1-menu.png)

3. Next to **Your deck**, click the long box and choose **your own** deck, not an AnKing one. Next to it you see how
   many notes it has.
4. Click **Find matches**. A big deck can take about a minute.

![Click the box next to Your deck and choose your deck, then click Find matches](docs/install/anking-2-window.png)

5. The results appear. Each row has one of your cards and, next to it, the AnKing card that tests the same fact.
   (A card can have more than one match: the extra ones are on the rows below it.) The **Match chance** column says
   how likely it is that the AnKing card tests the same fact as yours, from 0 to 1. The closer to 1, the surer the
   match. **No close match** means AnKing has nothing for that card.

![The results: your card, the AnKing card that matches it, and its match chance](docs/install/anking-3-results.png)

Nothing has changed yet: finding matches only looks at your cards. If you like the results:

6. Nothing is selected at the start. Click each AnKing card you want to move: it turns green. (Purple means that
   AnKing card matches several of your cards, so it turns purple on all their rows.) Click it again to unselect it.
   Cramming a deck? Click **Cram picks** instead: it selects the single surest AnKing match for each of your cards,
   and you can still click matches to change it. Then click **Move to subdeck** at the bottom.

![Click the AnKing matches you want to move (they turn green), then click Move to subdeck](docs/install/anking-4-move.png)

7. Anki asks what it is about to do, in plain words. It moves the AnKing cards you selected into a **subdeck** (a
   deck inside a deck) of the AnKing deck, named after your deck. It **suspends** (pauses) your own cards whose AnKing
   match you selected is now in that subdeck, so they stop coming up when you study. (To keep one of them un-paused
   anyway, click it in the **Your card** column before you move: it turns green.) Your other cards are left exactly
   as they are, and AnKing cards are never paused. Read it, then click **Yes**. (Pressing Enter means **No**, so you can't do this by
   accident.)

![Anki asks what it will do; click Yes](docs/install/anking-5-confirm.png)

Done! Open the AnKing deck: your new subdeck is inside it.

Changed your mind?

- Right away: click **Edit**, then **Undo**.
- Later (even after other changes): click **AIConnector**, then **Revert last AnKing subdeck move...**. It puts
  everything back.

![After a move, AIConnector > Revert last AnKing subdeck move... puts everything back](docs/install/anking-6-revert.png)

Good to know:

- To find matches, the text of the cards in the deck you pick is sent over the internet to a matching service, which
  doesn't keep it.
- Only the cards you clicked change: your cards whose AnKing match you selected (paused), your green cards
  (un-paused) and the AnKing cards you selected (moved). Cards you paused on purpose stay paused, and an AnKing card
  is never paused, even one you moved into your own deck.

More about it, for the curious: [How AnKing matching works](#how-anking-matching-works) below.

## How AnKing matching works

This is the detail behind **AIConnector > Find matching AnKing cards...** (the steps are in
[Match your deck with AnKing](#match-your-deck-with-anking) above). It compares one of your own decks with
**AnKing Step 1 v12**.

**Which decks.** You pick your deck. Matches always go to your AnKing deck, found by the name AnKing downloads as
(**AnKing Step Deck**, **AnKingMed** or **AnKing**); that deck and its subdecks aren't in the list.

**The banner** at the top of the window says how it matched:

- **Online (green, the normal case):** SapBERT, a biomedical meaning model, compares each of your cards with *all*
  of AnKing on the add-on's own service. MedCPT, a second medical model, then reads each card with its top matches
  and gives the **Match chance**: how likely (0 to 1) the AnKing card tests the same fact as yours. About a
  minute for a 2,400-card deck. If MedCPT can't run, the score comes from SapBERT alone and the window says so. Your
  deck's card text is sent to the service, which keeps nothing.
- **Couldn't reach the matching service (amber):** the connection dropped (the banner says why), so the results come
  from the offline matcher below. Click Find matches again once you're back online.
- **Offline (grey):** only when SapBERT is switched off (`sapbert_url` empty in the config); nothing leaves your
  computer.

While the service is set up but can't be reached, the menu item is greyed out and says **(needs internet)**.

**The results.** Each row is one of your notes with an AnKing match; a row with a blank **Your card** cell is another
match for the note above. Every match with a match chance of **0.15** and up is shown, including AnKing cards
already in another subdeck. **Advanced** (bottom right, online matching only, this window only) changes that cutoff,
and can show subdeck matches from a lower match chance than new ones. Hover over a column header for what it means.

**Selecting.** Nothing starts selected. Click an AnKing match to select it to move (green; purple when it matches
several of your notes). Click one of your own cards to keep it unsuspended even though it has a match (green; this is
remembered for later moves). The text above the table counts what's selected.

**Move to subdeck** moves the selected AnKing cards into a subdeck of the AnKing deck named after your deck (matches
for `Pharm` go to `AnKing Step Deck::Pharm`). The same click tidies your deck: your cards whose selected match is in
that subdeck afterwards (moved by this click) are **suspended**, and your green cards are **unsuspended**.
Every other card keeps its state (cards you paused on purpose stay paused), an AnKing card is never suspended, a
buried card stays buried, and cards in a filtered deck are left alone. It asks first (the question defaults to
**No**) and is one **Edit > Undo** step.

**Revert.** **AIConnector > Revert last AnKing subdeck move...** puts the cards from the most recent move back,
undoes its suspending and unsuspending, and removes the subdeck it created if it's empty, even after other edits.
Only that one move is remembered (a few KB in the add-on's `user_files`). Greyed out until there's a move.

**Tuning log.** Each online try is logged on your computer (the scores, the card and AnKing text, and which matches
you selected when you moved). On Sundays the log is sent to your relay, which holds it only until the weekly tuning
job collects and deletes it.

<details>
<summary>The offline matcher, and how it was tested</summary>

Offline, matching runs in two passes on data that ships with the add-on (`anking_bundle/`):

- **Topic:** the bundled index finds up to 8 AnKing cards on the same topic as each of your cards (keywords and
  medical terms anywhere on the card). Topic scores below 0.35 count as "no close match".
- **Concept:** `anking_concept.py` scores each pair with two static medical text-embedding models (PubMedBERT and
  SapBERT word vectors) plus the topic score, drops pairs that share a topic but test something else, and keeps the
  best 3 per card. It runs in plain Python inside Anki, in about a second for 1,500 notes. Offline, the table shows
  this as the **Concept match** column.

The concept check's weights and cutoff were fitted on 246 hand-labelled pairs from real decks (SFoM) and tested once
on 262 held-out pairs from another deck (IIH). Ranking quality (average precision) went from 0.28 with the topic
score alone to 0.62, the same as the full SapBERT transformer. End to end, the matches to review fell from 152 to 85
and the share that really match rose from 24% to 42%, while as many cards (23 of 27) still had their true match.
Refit with `scripts/fit_concept_match.py`; the model files are made by `scripts/build_concept_embeddings.py`
(licences in `anking_bundle/EMBEDDINGS_NOTICE.txt`).

Finding matches only reads your collection. `tests/test_anking_isolation.py` checks that the collection (byte for
byte, apart from the moved cards' deck), Anki's hooks and menus, the config, the add-on's other tools and other
add-ons' modules are untouched, and that undo restores everything.
</details>

## Filter an AnKing subdeck by your lectures

**AIConnector > Filter AnKing subdeck by lectures...** finds the cards in an AnKing subdeck that go beyond what your
lectures teach: cards testing material that isn't in your lecture PDFs, and cards whose material is in a PDF but
labelled as not assessed ("not tested", "not examinable", "FYI", "for your interest only", "beyond the scope"...).
It needs an internet connection.

1. Pick the **AnKing subdeck** (any deck under your AnKing deck).
2. Click **Add PDFs...** and choose your lecture PDFs (slides or notes). Each PDF is read once, on your computer:
   its text, and the text inside its pictures (labelled diagrams, tables pasted as images) with OCR. No PDF or picture
   leaves your computer. Add the same PDF again before you close Anki and it isn't read a second time; the saved
   reading is deleted when you close Anki or switch profiles. A long lecture full of pictures can
   take a few minutes on an older laptop; the window shows which page it's on. The list shows each PDF's pages and the not-assessed labels found:
   a label in a heading covers that section, a label standing alone on a slide covers the slide, a label inside a
   sentence covers that sentence. If a PDF marks material another way (a red box, a strikethrough), type those pages
   in the **Also not assessed** column (for example `3, 7-9`).
3. Click **Check scope**. Every card is compared with every passage of the PDFs: the words they share (BM25) and
   SapBERT find each card's closest passages, MedCPT (a medical model) reads the card together with each one, and
   the card's answer (its cloze) has to be in the passage too: a passage on the same topic that leaves out the
   tested fact doesn't count. The verdict is **In scope**, **Beyond the PDFs** or **Not assessed**, with the
   **Coverage** (how likely the best passage supports the card, 0 to 1) and that passage, with its PDF and page.
   **Show** picks which cards are listed (out-of-scope ones by default, least covered first).
4. Out-of-scope cards start ticked; change the ticks as you like. **Suspend ticked** suspends their cards; **Tag
   ticked** tags the notes `OutOfScope::beyond_lectures` or `OutOfScope::not_assessed`. Both ask first and are one
   **Edit > Undo** step.

The cutoff for In scope (0.50) is under **Advanced**. It's a starting point: look over the cards near it and move it
if the split looks wrong (higher puts more cards out of scope). Only text goes to the service: the subdeck's card
text (Text field) and the passages read from the PDFs; nothing is stored there, and ChatGPT and Claude can't use this window.

## AI sidebar: Explain

Ask ChatGPT, Claude or Gemini about the card you're studying without typing it out, and without an API key.

Find it in three places: the **AI** link in Anki's top toolbar (after Sync) opens the sidebar, its menu is **Tools >
🤖 AI sidebar**, and **AIConnector > 🤖 AI sidebar settings...** opens its settings.

1. **Pick your AI:** tick **Use Claude**, **Use Gemini** or **Use ChatGPT** in **Tools > 🤖 AI sidebar** (it switches
   at once), or choose it in **AI sidebar settings...**. Settings is also where you add your lecture PDFs and change what Explain asks (see below).
2. **While reviewing, click Explain** at the bottom of the screen, next to **Edit** (or press
   **Ctrl+Shift+K**, which Anki doesn't use). The AI opens in a panel beside the card, the front of the card (text
   and images) is pasted into the chat, and it's sent.
3. The first time, sign in to the AI inside the panel. It remembers you after that.

The panel is the AI's own chat page, so it looks and works like the normal chat. It stays out of the way until you
press Explain. Close it with its **×**, by clicking the **AI** link in the top toolbar again, or by unticking
**Tools > 🤖 AI sidebar > Show AI sidebar**. To have it open every time you start reviewing, tick **Open when I start
reviewing** in the settings.

After Explain, your keyboard stays on the card: Space, 1–4 and Anki's other keys keep working. The next key or click
on the review screen (showing the answer, answering, moving to the next card) closes the panel. Clicking in the panel
to read or scroll doesn't take the keyboard away from the card; clicking in its chat box does, so you can type a
follow-up question. To keep the panel open instead, tick **Keep the sidebar open after Explain** in the settings.

**What Explain asks for** (to change it, open the settings and click **Edit the instructions and see what's sent**, under **What Explain asks**):

- Help to **learn and remember the card for USMLE Step 1**: first the card's answer in one line, then
  **at most 3 of the most important things** Step 1 tests about it, most important first, each with a
  quick way to remember it (a mnemonic, a vivid picture, or a link to something you already know), and no
  background Step 1 doesn't test.
- The card comes after the instructions, under **The card I'm reviewing:**, and if it has pictures the AI is told
  they're attached.
- **On Claude, Explain uses Sonnet**: quick and cheaper than Opus, with Claude's accuracy. The first Explain after
  Anki starts picks Sonnet in the chat's model menu (if it can't, the card still goes on the chat's model and the
  panel says why); a model you pick yourself after that is left alone. `sidebar_explain_model` in the add-on's
  config picks another (`"Haiku"`, `"Opus"`), or `""` to never change it.
- **Histology mode** (off by default; tick it in the settings, under **What Explain asks**): for a histology image or
  diagram, those 3 things are the **3 main things to look for** to recognise it, and if the card's deck or tags
  mention histology, the AI is told so.

**Your lecture PDFs:** upload them once to a ChatGPT project, a Claude project or a Gemini Gem, then paste its
address into **AI sidebar settings...** (under **Sidebar**, with that AI chosen). Explain then opens your project, so every card is answered
with your lectures at hand. Only that exact address is used: someone else's custom GPT or Gem is still kept out.

Good to know:

- Only what you can **see** on the **front** of the card is sent: it's read from the review screen itself, so text
  or images a shared deck hides (with styling or scripts) never reach the AI. Sound is left out. Image occlusion
  cards aren't supported.
- If you've already typed something in the chat box, Explain adds nothing (so your draft isn't sent along).
- The card only goes into your own chats with the AI: never someone else's custom GPT, Gem or shared chat.
- Your clipboard is put back the way it was afterwards.
- Google sometimes refuses to sign in inside apps. If Gemini won't let you sign in, try ChatGPT or Claude.
- **If a chat site changes its page,** the sidebar uses the most likely text box on it until the next add-on release
  fixes it. A daily check (`.github/workflows/watch-sidebar-sites.yml`) spots such changes and proposes the fix; the
  add-on never downloads anything itself.

**Signing in safely.** Your password goes only to the AI company or its sign-in partner (Google, Apple, Microsoft),
never to this add-on:

- **Only the real sites:** the panel only ever shows the AI you chose (https only) and that AI's official sign-in
  pages. That list is fixed in the add-on's code (`sidebar_sites.py`), not downloaded. Any other link opens in your
  own browser, so a fake sign-in page can't appear in the panel.
- **You can see where you are:** while you sign in, the panel shows the page's real address with a lock (for example
  "🔒 Signing in at accounts.google.com"). Pages with bad certificates are refused.
- **The add-on stays out of sign-in:** it never runs anything on a sign-in page. Its paste script refuses any page
  with a password box, and only ever touches the chat's message box.
- **No passwords are stored:** the panel has no password saving. What keeps you signed in is the site's sign-in
  cookie, kept in a separate browser profile apart from Anki's own pages (where card templates run their own
  scripts). It's stored in `user_files/sidebar_browser`, a folder only your computer account can open.
- **Sign out any time:** **Tools > 🤖 AI sidebar > Sign out of AI sidebar...** deletes the saved sign-in from this computer.
  Or untick **Stay signed in** in the settings: then nothing about your sign-in is ever written to disk, and closing
  Anki signs you out.
- **Card text is only ever text:** it's never built into code that runs on the AI's page, and never inserted as HTML,
  so a card can't run anything on the AI's site with your sign-in.
- **Pages in the panel can't** read your clipboard, paste by script, open pop-ups without a click, use your camera,
  microphone or location, show notifications, or download files. A sign-in pop-up only appears once it has
  reached a real sign-in page. The add-on's own paste puts your clipboard back afterwards, whatever happens.
- **Only you press Explain:** a card's own scripts can't press it, and frames embedded in the chat page can't
  take the card, its images or the Enter press.
- **The daily site check never signs in:** no account, cookie or password is ever stored on GitHub. To check a site
  signed in, run `scripts/watch_sidebar_sites.py --profile <folder>` on your own computer (it refuses to run that
  way on a server). The job that visits the websites can't change the repository, runs its code where the
  websites' scripts can't interfere, and the selectors it proposes are checked and reviewed in a pull request
  before they go into a release.

`tests/test_sidebar_attacks.py` and `tests/test_site_check.py` try these attacks (hidden text, hidden images, a card
pressing the button, focus-stealing frames, fake pop-ups, poisoned selectors, a site faking the check, card text
built to run as code...) and pass
only if they fail.

As with any app, other add-ons you install and anything else running as you on your computer can read your files,
including that folder. Only install add-ons you trust.

## Head gestures

Review without touching the keyboard: nod or turn your head in front of your computer's camera. Works on Windows,
macOS and Linux.

1. **AIConnector > Head gestures** turns it on. Head tracking (Google's MediaPipe) comes with the add-on and runs
   on your computer, so it works offline; no picture leaves it.
2. Start reviewing. A small camera window opens in the corner; look straight at the screen for a moment until it
   says **Ready**. A dot shows where your head points; when it reaches the dashed ring, that's a gesture. The ring
   slowly follows your face, so you don't have to sit in the middle of the picture (untick **Keep the ring on my
   face** in the settings to keep it in the middle).
3. What each gesture does is up to you, in **AIConnector > Head gesture settings...**. The defaults (left and
   right are *your* left and right):

   | | Nod up | Nod down | Turn left | Turn right |
   |---|---|---|---|---|
   | **Question** | Show answer | Show answer | Show answer | Show answer |
   | **Answer** | Hard | Good | Again | Easy |

   Any gesture, on the question or the answer, can instead do any of: Show answer, Again, Hard, Good, Easy (on the
   question these show the answer and rate), Undo, Replay or Pause audio, Mark note, a flag, Bury or Suspend the card
   or note, Edit note, Card info, Nothing, or **Keyboard shortcut...**: press any shortcut, so anything that has one
   (in Anki or another add-on) can go on a gesture. **Restore defaults** puts the table above back.

   **How big a movement counts:** the settings show the camera window's ring. A gesture counts when the dot (your
   head) reaches it, so drag the ring's sides to set how far you turn, and its top or bottom to set how far you nod.
   The sliders under and beside it do the same in ticks (1 to 7): a smaller ring counts small movements, a bigger one
   needs you to move further.

- The camera is only on while that window is open, which is only while you review. Closing it turns head gestures
  off; leaving the reviewer just closes it.
- Each gesture counts once: come back to looking straight ahead before the next one. If you sit differently, hold
  still for a few seconds (or click **Recenter**) and that becomes straight ahead.
- Nothing is pressed while a dialog is open or another app is in front.
- **Mac:** Anki's Mac app doesn't tell macOS why it would use the camera, so macOS won't let it when Anki is
  started from the Dock or Finder. Start Anki from Terminal instead: **Head gestures** shows the command (with a
  **Copy** button), and macOS then asks to let Terminal use the camera. If you've already said no, allow Terminal
  in **System Settings > Privacy & Security > Camera**.
- **Windows:** if the camera doesn't start, turn on **Camera access** and **Let desktop apps access your camera** in
  **Settings > Privacy & security > Camera**, and close other apps using the camera (Windows lets only one at a
  time).
- Head tracking needs graphics acceleration; if the window says so, try another **Video driver** in
  **Tools > Preferences**.

## Deck list buttons

Hover over a deck in Anki's deck list and small buttons appear just to the right of the list:

- **🗂️** sends the deck to your AI to sort into subdecks. It's there only while Anki is connected to the AI you chose
  for the [AI sidebar](#ai-sidebar-explain): ChatGPT or Claude, with [remote access](#how-remote-access-works) on and that AI
  approved. It sends the deck's full name and asks the AI to read the deck through this add-on (only its first 2
  fields: the text and Extra) and organise it into subdecks of about 15-25 cards, ordered so each builds on the last.
  On Claude it first picks **Haiku** in the chat's model menu (it uses the fewest tokens; Sonnet if your menu has no
  Haiku; both are on Claude's free plan, Opus isn't), and sends nothing if it can't: the note says so instead of
  letting the request run on another model, and what the page showed is saved in the add-on's
  `user_files/model_menu_report.txt` so the menu can be fixed.
  The sidebar stays closed; open it to read the answer. If it can't be sent (you aren't signed in there, or its
  message box already has text), a note says why.
- **▶️** unsuspends every suspended card in the deck and its subdecks.
- **⏸️** suspends every card in the deck and its subdecks.
- **🆕** suspends every new card in the deck and its subdecks, or, when they're all suspended already,
  unsuspends them. Learning and review cards are never touched.
- After ▶️, ⏸️ or 🆕 a note says how many cards changed; **Edit > Undo** puts them back.

Buried cards are left alone either way. A small message says how many cards changed, and **Edit > Undo** puts them
back.

## Is it safe?

In short: you approve every app in Anki, you can undo its changes, and it's off until you turn it on.

- **Off until you turn it on.** Nothing can reach your Anki until you switch it on, and it only works while Anki is
  open.
- **You approve every app.** Your address alone isn't enough: each app has to be approved in Anki by you, at your
  computer. Anki shows the app's real web address, warns you if it isn't ChatGPT or Claude, and assumes "Deny" if
  you don't answer within 2 minutes (the prompt shows a countdown). You can remove an app at any time; it loses access immediately.
- **Your address is private.** It's long and random. If you think someone else has it, click **Get a new address**;
  the old one stops working.
- **Deleting cards and changing note types need your OK.** Before ChatGPT or Claude deletes notes, decks or card
  types, or changes a note type, Anki shows exactly what would happen (for example "Claude wants to delete 12 notes
  from Biology::Cells", with examples) and waits for you to click **Allow**. **Deny** is the default, and no answer
  within 2 minutes counts as Deny (the prompt counts down). This happens whatever the chat app's own settings are.
- **You can undo its changes.** Each change the assistant makes is a single step in **Edit > Undo**, and Anki
  backs up your collection before big changes such as deleting. The exceptions are syncing with AnkiWeb and the
  raw database tool (which is off unless you turn it on).
- **Your study schedule is protected.** The assistant can read your FSRS settings and how well you know each card,
  but it can't change them. Reviewing cards still updates them, the same as studying in Anki.
- **Risky powers are off.** Running code and editing the database directly are off unless you turn them on in
  the add-on's settings. Read-only database searches can't change anything.
- **You decide what it can change.** Turn on "restrict edits" in the add-on's settings to allow only the kinds of
  changes you list, for example only grammar fixes.
- **What leaves your computer:** what ChatGPT or Claude reads from your cards goes to OpenAI or Anthropic so it can
  answer you, just like anything you type in a chat. On the way it passes through the AIConnector relay, which
  doesn't keep it. With the Claude desktop extension, nothing passes through the relay.

The technical details are below.

## Limits (by design)

- **Anki must be open.** Everything runs inside the Anki desktop app and is refused unless Anki's main window is
  open. There is no headless mode.
- **Local server (Claude desktop extension).** Listens on 127.0.0.1 only, rejects connections that don't come from
  this computer, and needs the per-computer token in `user_files/token.txt`.
- **Remote access (off by default).** See "How remote access works" below.
- **FSRS is read-only.** The assistant can read FSRS parameters, desired retention and card memory states, but the tools
  refuse to change them (deck options, switching presets, raw card edits). Normal reviews still update memory
  states, as in Anki itself.
- **No raw code or SQL by default.** `run_python` and `sql_execute` are off unless you set `enable_raw_access`
  (see config). `sql_query` is enforced read-only.
- **Grammar check (off by default).** With `grammar_check` on, the assistant can fix misspelled single words in
  tomorrow's review cards, within strict limits enforced by the add-on (see config). Medical terms get stricter
  limits. Changes are logged to `user_files/grammar_log.jsonl`.
- **Restrict edits (off by default).** With `restrict_edits` on, the only editing tools the assistant can see or run are
  the ones you list in `allowed_edit_tools`; reading is unaffected. No tool can change the add-on's config.
- `store_media` only copies media-type files, never from Anki's own folders, and only downloads public http(s) URLs.

## How remote access works

ChatGPT and Claude chats run on OpenAI's and Anthropic's servers, so they can't reach `127.0.0.1` on your computer.
When remote access is on, the add-on keeps one WebSocket open to the **AIConnector relay**
(`relay/`, a small Cloudflare Worker), which gives this install a stable, unguessable address:
`https://<relay>/u/<id>/mcp`.

- The connection costs almost nothing while idle: the relay uses Cloudflare's WebSocket hibernation (no charge
  for waiting), and the add-on's once-a-minute "ping" is answered by Cloudflare without waking the relay. Each
  request from ChatGPT or Claude costs about one relay request. The add-on reconnects by itself after network
  drops; if a second copy of Anki connects with the same address, the first one pauses instead of fighting
  and takes the address back once the other copy closes.
- The relay only passes messages along; it keeps no content, and it answers "Anki isn't open" when the add-on
  isn't connected. Limits: 120 requests a minute per address, 32 MB per request or answer (so large images
  pass through; messages over 512 KB travel down the connection in pieces), 10 new addresses an hour per network.
  An add-on older than this keeps the old 1 MB limit for requests and is told to update.
- Sign-in is OAuth 2.1 with PKCE (S256) and dynamic client registration, and it's served by the **add-on**
  (`remote.py`), not the relay. Every new app needs approval in Anki (at most 5 prompts per 10 minutes; no answer in
  2 minutes means Deny). Access tokens last an hour; refresh tokens last 60 days and work once each. Codes, tokens
  and the relay secret are stored hashed or locally in `user_files/remote.json`.
- Requests that arrive this way go through the same tools and settings as everything else.
- Set `relay_url` in `config.json` to your deployed relay before publishing a build; see `relay/README.md`.

## macOS power saving

To save battery, macOS puts apps you aren't looking at to sleep ("App Nap"). While Anki is in the background,
the assistant's Anki actions can then be slow. The `macos_power_saving` setting
(Tools > Add-ons > AIConnector > Config) controls this:

- `true` (default) – normal macOS behaviour; Anki may nap in the background.
- `false` – Anki stays responsive in the background. Uses a little more battery; the Mac can still sleep.
  Applies immediately, no restart, and lasts only while Anki is open (nothing system-wide is changed).

The setting is ignored on Windows and Linux.

## Files

- `server.py` – MCP over HTTP on `127.0.0.1:8767/mcp` (port in `config.json`), bearer token in `user_files/token.txt`
  (generated per computer, never shipped in the package).
- `tools.py` – the 64 tools (58 by default: raw access and grammar check add 2 each). Writes are merged into one Anki undo step per call; destructive tools back up the
  collection first (at most every 10 minutes); schema changes refuse to run without `confirm_full_sync=true`.
- `bridge.ps1` (Windows) / `bridge.sh` (macOS, Linux; needs only `/bin/sh` and `curl`) – the stdio bridge the
  Claude desktop app launches. The same scripts ship inside `anki-plus.mcpb`; from there they find this add-on in Anki's default
  add-ons folder (override with the `ANKI_MCP_ADDON_DIR` environment variable).
- `setup.py` – the AIConnector menu and its "Connect to AI" window (turn remote access on or off,
  your address, connected apps, and the Allow/Deny prompt).
- `remote.py` – remote access: the connection to the relay and the OAuth sign-in.
- `diagnostics.py` – AIConnector > Connection Status: every check, in plain words, with what to do.
- `relay/` – the relay (Cloudflare Worker). Not part of the add-on download.
- `appnap.py` – applies the macOS power saving setting.
- `anking_finder.py` – AIConnector > Find matching AnKing cards. `anking_concept.py` is its second pass, the
  concept check, and `anking_embed.py` runs the two bundled embedding models (stdlib only, no Anki). `anking_bundle/` holds the vendored AnKing Step 1
  v12 matcher (`anking_match.py`, `cardbreakdown.py`, `anking_index.bin.gz`); refresh it by copying a new
  `addon_bundle/` over it.
- `sapbert_client.py` – talks to the matching service (`sapbert_server/`, reached through the relay) for Find
  matching AnKing cards and Filter AnKing subdeck by lectures. `anking_feedback.py` keeps the finder's tuning log
  (`user_files/anking_feedback.jsonl`).
- `anking_scope.py` – AIConnector > Filter AnKing subdeck by lectures. `anking_pdf.py` reads the lecture PDFs on this
  computer, in a hidden page (`pdf_read.html`) with PDF.js and Tesseract OCR from `pdf_bundle/`.
- `deck_actions.py` – the deck list's hover buttons (sort into subdecks with the AI, unsuspend all, suspend all).
- `sidebar.py` – the AI sidebar, its Explain button and its settings window. `card_front.py` turns the front
  of a card into text and image files. `sidebar_paste.js` finds the chat box and fills it (also used by the daily
  site check, `scripts/watch_sidebar_sites.py`). `sidebar_sites.json` holds where each site's message box, send
  button and attachments are; `sidebar_sites.py` loads it (it ships with the add-on and is never downloaded; the
  site addresses and sign-in pages the panel may show are fixed in its code).
- `head_gestures.py` – AIConnector > Head gestures: the camera window and turning head movements into reviewer
  buttons. `head_gestures.html` is the window's page, served by Anki's own web server; MediaPipe's Face Landmarker
  tracks the head there. `head_gestures_bundle/` holds MediaPipe itself (Apache 2.0, unchanged; pinned SHA-256s in
  `head_gestures.py`), refreshed by `scripts/update_head_gestures_bundle.py`.

## Changing it

After editing `tools.py`, restart Anki, or hot-reload from Anki's Debug Console (Ctrl+Shift+;):

```python
import importlib, sys
importlib.reload(sys.modules["claude_anki_mcp.tools"])
sys.modules["claude_anki_mcp.server"]._write_tool_cache()
```

To revoke access: disable the add-on in Tools > Add-ons, or delete `user_files/token.txt` and restart Anki
(a new token is generated).

## Releases

When a new version lands on `main`, GitHub Actions runs the tests, builds `ai_assistant_connector.ankiaddon` and
`anki-plus.mcpb`, and publishes them as the `vX.Y.Z` release (`.github/workflows/release.yml`). Nothing is
published if a test fails, and a version that already has a release is skipped. The release text comes from that
version's section in `CHANGELOG.md`, so add one before bumping the version (editing it later updates the text).
A new version is also held back until its downloadable instructions were updated for it: the
`release-instructions-updater` agent records the version in `.claude/release-instructions-version`, and
`scripts/check_release_instructions.py` stops the release while that file and `manifest.json` disagree. Merging the
agent's update into `main` then publishes it.

```
python scripts/package.py --set-version 0.2.0
git commit -am "Version 0.2.0"
git push origin main
```

To build locally without Anki: `python scripts/package.py` (output in `dist/`). Tests need `pip install anki aqt
requests`; `tests/test_remote.py` also starts the relay with `npx wrangler dev` (needs Node), or uses `$RELAY_URL`.

All test suites (`tests/test_*.py`, including the edge-case and safety checks in `test_edge.py` and the AnKing
finder's `test_anking.py`, `test_anking_isolation.py` and `test_anking_concept.py`) also run every day at 04:00 US Central time
(`.github/workflows/daily-tests.yml`); every file in `tests/` is picked up automatically. Start a run by hand from
the Actions tab.

The "Find matching AnKing cards" feature is developed on its own branch, `matchAnKingDeck`, so a change that breaks
something stays off `main`. `.github/workflows/weekly-merge.yml` merges the daily "weird workflow fixes" branch. It is scheduled three times, Friday
12:23, Saturday 00:23 and Saturday 12:23 UTC, because GitHub starts scheduled runs hours late (or not at all): a run whose
branch has nothing new ends in seconds, so the extra slots only catch up a late or dropped one and everything is done before
Sunday. When it finishes, `.github/workflows/biweekly-merge-anking.yml` starts by itself and (every other week) merges `matchAnKingDeck`
into `main`, but only if every test suite still passes after the merge (the run fails, and main is left alone, otherwise).
Changes to `.github/workflows/` on that branch can't be merged by the workflow and need a pull request. Undo a merge with
`git revert -m 1 <commit>` (the commit is in the run summary). The AI sidebar's branch, `AISideBar`, is merged the same
way right after it (`.github/workflows/biweekly-merge-sidebar.yml`). Each can also be started by hand from the Actions tab
(a manual run doesn't start the next one).

## Credits

The AI sidebar is based on ideas and code from **[Anki Terminator](https://github.com/shigeyukey/Anki-Terminator-)**
by [Shige (shigeyukey)](https://github.com/shigeyukey), which puts ChatGPT and other chat sites in a panel beside the
reviewer with no API key. Its layout (a **Tools** submenu and an **AI** link in the top toolbar) and its approach of
embedding the chat sites themselves, signing in inside the panel, are borrowed from it. This version is adapted for
my own study needs (Explain button, card pasted in automatically, lecture PDFs, per-site selectors). Thank you to
Shige for the original; if you want the full-featured sidebar, use
[Anki Terminator](https://ankiweb.net/shared/info/1428126516).

## License

Two licences, by file:

- **The AI sidebar is AGPL-3.0** ([LICENSE-AGPL](LICENSE-AGPL)), because it is based on
  [Anki Terminator](https://github.com/shigeyukey/Anki-Terminator-), which is AGPL-licensed. That covers `sidebar.py`,
  `sidebar_sites.py`, `sidebar_sites.json`, `sidebar_paste.js`, the sidebar's tests and its site-check scripts.
- **Everything else is MIT** ([LICENSE](LICENSE)).

The add-on is shipped as one package, so as distributed it's AGPL-governed: anyone who gets it can have the source (it's
all in this repository), and the MIT files stay usable on their own under MIT. See [Credits](#credits).
