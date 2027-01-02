# Changelog

Each version's section is kept here; the GitHub release page carries only the install instructions.

## Unreleased

- **AI sidebar: Explain now helps you learn and remember the card for USMLE Step 1.** It asks for the card's answer
  in one line, then at most 3 of the most important things Step 1 tests about it, most important first, each in a
  line or two with a quick way to remember it (a mnemonic, a vivid picture, or a link to something you already
  know), and no background Step 1 doesn't test. The card follows under "The card I'm reviewing:", and when it has
  pictures the message says they're attached. In Histology mode, a histology image's 3 things are what to look for
  to recognise it. If you kept the old standard instructions, they are upgraded; instructions you wrote yourself
  are left alone.
- **AI sidebar: on Claude, Explain uses Sonnet.** Sonnet answers quickly and costs less than Opus, with Claude's
  accuracy. The first Explain after Anki starts picks it in Claude's model menu (zooming the page out for a moment
  if the panel is too narrow to show the model's name); after that the card goes straight in, and a model you pick
  yourself is left alone. If Sonnet can't be picked, the card still goes, on the chat's model, and the panel says
  why. `sidebar_explain_model` in the config picks another model, or `""` to never change it.
- **A rating or flag that isn't a whole number is refused.** Asked to answer a card with 2.9, the assistant's tool
  saved a 2 (Hard); flag 2.9 became orange. Now nothing is saved and the error says which numbers are allowed.
- **Choosing Claude asks you to sign in right away.** Picking Claude (Tools > 🤖 AI sidebar > Use Claude, or in AI
  sidebar settings) opens the sidebar on Claude at once; if you aren't signed in yet, a note asks you to sign in there
  and then, so your first Explain doesn't stop at a sign-in page. Already signed in, nothing is said.
- **🗂️ sorts with Haiku on Claude.** Before sending the deck, the button picks **Haiku** in Claude's model menu
  (the fewest tokens; **Sonnet** if your menu has no Haiku; both free, where Opus isn't) with the sidebar still
  closed. If neither can be picked (the menu isn't found, they're greyed out or ask to upgrade, or the chat stays on
  another model), nothing is sent, the note says why, and what the page showed is saved in the add-on's
  `user_files/model_menu_report.txt`. Picking it changes the model Claude's own menu shows for that chat, as choosing
  it yourself would.
- **Find matching AnKing cards never pauses an AnKing card, and changes only what you clicked.** Move to subdeck
  used to pause every card in the deck you picked that had a match, AnKing cards included: an AnKing card you had
  moved into your own deck (or that a filtered deck you picked held) could be paused, and so could a card of yours
  whose only match was hidden because it was already in the subdeck. Now an AnKing card is never paused. Move to
  subdeck pauses only your cards whose match you selected, un-pauses only your green ones, and leaves every other
  card as it is (it no longer un-pauses cards you paused on purpose). Answering No still changes nothing.
- **AI sidebar settings fit on the screen.** The instructions to the AI and the preview of what Explain sends are
  folded under **Edit the instructions and see what's sent** (it says "(your own)" when you've changed them), so the
  window no longer needs scrolling. The **Stay signed in** tooltip now says that unticking it signs you out when you
  save.
- **Find matching AnKing cards is easier to read.** The steps are one line at the top, with the details (what green
  and purple mean, what Move to subdeck does) folded under **How it works**. Above the results, the bold lines say
  only what matched and what's selected; the cutoff and where Move to subdeck goes are in smaller grey text under
  them. Online, the **Score** column is now called **Match chance**, the same words the headline uses.
- **Filter AnKing subdeck by lectures is laid out in three numbered steps:** 1. pick the subdeck, 2. add your PDFs,
  3. check scope and suspend or tag the ticked cards, each in its own box, with a shorter explanation at the top.
- **Connect to AI is shorter once you're set up.** The steps for adding your address to Claude or ChatGPT are under
  their own heading: open while no app is connected, folded away once one is (click the heading to see them again).
  The note on what passes through the relay is folded under **What passes through the relay?**. More help for Claude
  now names the same menu as the steps (**Customize > Connectors**). The window grows to show what's open instead of
  cutting text off.
- **Deck list buttons say what they did.** After ▶️ or ⏸️ the note counts the cards ("Suspended 12 cards in
  Pharm"), says **Edit > Undo** puts them back, and says so when there was nothing to change. Their tooltips say
  subdecks are included. If the 🗂️ button can't send, the note points to **AIConnector >
  Connect to AI...** (it named a menu that no longer exists).
- **Deck list: the 🆕 button is gone.** Suspending or unsuspending only a deck's new cards duplicated what ⏸️, ▶️
  and Anki's own Browse already do.

- **To Step Deck button beside Explain.** While reviewing, **To Step Deck** (or **Ctrl+Shift+Y**) moves the card you're on, only that one (a note's other clozes stay), into your **AnKing Step Deck** (made if
  it doesn't exist). A card already in it or its subdecks stays put; one **Edit > Undo** puts it back. Choose another
  deck in **AI sidebar settings...** (`step_deck`) and the button names it (`Med::Pharm` shows **To Pharm**); change the shortcut with `step_deck_shortcut`.

- **New 🗂️ deck list button: sort a deck into subdecks with your AI.** It replaces the copy-deck-name button and
  appears only while Anki is connected to the AI sidebar's AI (ChatGPT or Claude, through remote access). It sends
  the deck's full name and asks the AI to organise the deck into subdecks of about 15-25 cards that build on each
  other, using the text and Extra fields. The sidebar stays closed (open it for the answer); if it can't be sent, a
  note says why.

- **Large images pass through remote access:** the relay now carries requests and answers of up to 32 MB (it was
  1 MB), so ChatGPT and Claude can store or read large images in your media folder through your address. Big
  messages travel in 512 KB pieces. Needs the updated relay and this add-on version; an older add-on keeps the
  1 MB limit and is told to update.

## 0.4.0

- **Fixed the install instructions:** they no longer say ChatGPT needs a paid plan (the README, the release's Download text and
  the Connect to AI window). The Claude and ChatGPT steps now match the current menus, and Anki 26.9 or newer is
  stated as the minimum.
- **Two instruction PDFs with clickable contents:** every release now carries a two-page quick start for busy
  students and the full step-by-step guide with pictures. The release page and both PDFs leave out the "Is it safe?" and "What's new" sections. The full guide now also describes every feature (the menu, what the assistant can do, settings, AI sidebar, lecture filter, head gestures, deck buttons), and the quick start has a short part on the high-yield ones. The Explain steps now say to sign in to the AI first. Both PDFs are styled, with a title banner, tappable section buttons, section bars and numbered steps.
- **Head gestures: set how big a movement counts with the ring.** The Less / More sensitive choice is gone: **Head
  gesture settings...** now shows the camera window's ring, and a gesture counts when the dot reaches it. Drag its
  sides for how far you turn and its top or bottom for how far you nod, or use the tick sliders beside it; turns and
  nods are set separately, and the camera window draws the ring at the size you chose. A saved Less / Regular / More
  carries over.
- **AI sidebar: Anki keeps the keyboard after Explain.** Once the card is sent, Space, 1–4 and the other review keys
  work right away, and the next key or click on the review screen closes the sidebar. Clicking in the sidebar to read
  doesn't take the keyboard (clicking its chat box does, for follow-up questions). A new setting, **Keep the sidebar
  open after Explain**, leaves it open instead. The **AI** link in the top toolbar now closes the sidebar too when
  it's open.
- **AI sidebar: Explain no longer asks the AI to use lecture PDFs first.** It asks for at most 3 big main points.
- **AI sidebar: new Histology mode** (off by default, in AI sidebar settings). Off, Explain uses general instructions
  for any card. On, it also asks for the 3 main things to look for on a histology image and tells the AI when a
  card's deck or tags mention histology. Instructions you wrote yourself are used either way.

- **Find matching AnKing cards: new Cram picks button.** Cramming a deck? One click selects each of your cards' single
  surest AnKing match and unselects the rest, so the fewest AnKing cards stand in for yours. Cards with no sure match stay
  unsuspended for you to study. Online, a match needs a match chance of 0.50 or more; offline, it's the best concept match.
  On two judged first-year test decks it picked the right AnKing card for 64 of 67 facts (reports/anking-cram-eval.md).
- **Find matching AnKing cards offline: more right matches, fewer wrong ones.** Every likely AnKing card is now checked
  for the same concept (some right ones, such as digoxin → Na+/K+ ATPase, were skipped before), each card keeps its best
  2 matches instead of 3, and an AnKing card no longer shows twice for one card of yours.

- **Find matching AnKing cards learns from your tries.** Each try is logged on your computer (scores, card and AnKing
  text, and which matches you left ticked when you moved). On Sundays the log is sent to your relay; a weekly job
  collects it, reports how many shown matches were wrong and what cutoff would fix it, refits the match chance, and
  deletes the batches.

## 0.3.0

- **The AI sidebar is now AGPL-3.0** (the rest stays MIT), to match Anki Terminator, which it's based on. Added
  `LICENSE-AGPL`, licence headers on the sidebar's files, and a two-licence section in the README.

- **Credits:** the AI sidebar is based on [Anki Terminator](https://github.com/shigeyukey/Anki-Terminator-) by Shige
  (shigeyukey). Added a Credits section to the README and a note in `sidebar.py`.

- **New: AIConnector > Filter AnKing subdeck by lectures...** Pick an AnKing subdeck and add your lecture PDFs: it
  finds the cards that test material beyond the PDFs, and the ones whose material the PDFs label as not assessed
  ("not tested", "FYI", ...), and can suspend or tag them (one Edit > Undo step). The PDFs are read on your
  computer, text in pictures included (PDF.js and Tesseract OCR, shipped with the add-on, work offline and on older
  laptops); no PDF or picture leaves the computer. Each card is checked against the PDFs' passages (only that text goes
  to the add-on's service, which keeps nothing) with SapBERT and MedCPT and must find its answer in them.

## 0.2.5

- **Your ChatGPT/Claude address stays the same.** Add it once: when the connection breaks (no internet, the
  computer slept, a Wi-Fi sign-in page or firewall got in the way, the relay had a bad moment), Anki keeps the
  same address and reconnects by itself. It no longer stops and asks you to **Get a new address**; only clicking
  that button makes a new one.
- If another copy of Anki uses the same address, this one now pauses and takes the address back by itself once the
  other copy closes, instead of stopping for good.
- ChatGPT and Claude no longer have to sign in again when the connection broke just as they were renewing their
  sign-in.
- Turning remote access off and on again quickly (or getting a new address) no longer leaves it stuck on
  "Starting...".

## 0.2.4

- **Find matching AnKing cards finds the right cards with far less pruning.** Each match now has a **match chance**
  (0 to 1: how likely the AnKing card tests the same fact as yours) instead of SapBERT's closeness score. The matching
  service's new second reader (MedCPT, trained on PubMed searches) reads your card and each of its top AnKing matches
  together, and each match is judged against your card's other matches and your deck's other cards. On hand-checked
  IIH Exam 2 decks it showed about half as many matches as the old 0.70 cutoff, a third as many wrong ones, and found
  a right match for more cards. There is no "top 3" limit: every match above the cutoff is kept. Defaults: keep from
  0.15, tick matches already in another subdeck from 0.50 (both still in **Advanced**).

## 0.2.3

- **New: Head gestures (AIConnector > Head gestures).** Review by nodding or turning your head in front of your
  computer's camera, on Windows, macOS and Linux. By default any gesture shows the answer, then turn left = Again,
  nod up = Hard, nod down = Good, turn right = Easy. All of it is yours to change in **Head gesture settings...**:
  any gesture, on the question or the answer, can do any reviewer action (rate, undo, flag, mark, bury, suspend,
  replay audio, edit...) or press any keyboard shortcut, and how big a movement counts is **Less sensitive**,
  **Regular** or **More sensitive**. A small camera window shows while you review; the camera is off otherwise.
  Head tracking is Google's MediaPipe, which comes with the add-on (it's about 7 MB bigger) and runs on your
  computer, offline: no picture leaves it. On a Mac, start Anki from Terminal to use it (the add-on shows how).

- **Find matching AnKing cards: the "Move to subdeck" checkbox is now on every matched AnKing card**, not only those
  already in a subdeck. A match still in the master deck starts ticked (it moves, as before); untick it to keep it out
  of the move. Matches already in another subdeck keep their score-based default. Nothing moves until you click
  **Move to subdeck**.

## 0.2.2

- **The install steps now come with pictures.** The Install steps in the README and on each release page are written
  for beginners: one action per step, with a screenshot of what to click (the add-on's own windows in real Anki, and
  drawn "click path" cards for Claude, ChatGPT and the release page). The Claude desktop extension's README has the
  same plain step-by-step words. The add-on itself is unchanged from 0.2.1.

## 0.2.1

- **Find matching AnKing cards is leaner.** The "Also match a second deck" option and the **Show in Browser** /
  **Copy results** buttons are gone, and so is the **Systems** hint list (SapBERT compares each card with all
  of AnKing, so the hints could only hide matches). The window's text is much shorter.

- **Find matching AnKing cards: Move to subdeck now also suspends / unsuspends your own cards.** In the deck you
  picked, a card that has a matching AnKing card is suspended, and a card with no matching AnKing card is unsuspended.
  It asks first, it's the same Edit > Undo step as the move, and **Revert last AnKing subdeck move** puts it back too.
  Cards outside the picked deck are never touched, and a buried card stays buried. With no matches at all, the button
  still shows, to unsuspend your unmatched cards.

- **The install instructions come as a PDF.** Each release now includes **AI-Assistant-Connector-instructions.pdf**,
  the same steps as the release page (install, connect Claude or ChatGPT, is it safe) in a file you can print or keep.

- **Removed: Find AnKing cards for a PDF.** The menu item, `pdf_finder.py` and the bundled pypdf are gone.
  **Find matching AnKing cards** (your own decks) is unchanged.

- **AI sidebar: Explain no longer says "click once on the card" right after a page reloads.** A page that had just
  loaded could leave the sidebar without keyboard focus, so Explain refused to send; it now takes the focus itself.
- **The AI sidebar moved out of the AIConnector menu.** Like AnkiTerminator, it now has its own submenu,
  **Tools > 🤖 AI sidebar** (open it, Explain, settings, sign out), and an **AI** link in Anki's top toolbar opens it.
- **AI sidebar: pick the AI straight from the menu.** **Tools > 🤖 AI sidebar** now ends with **Use Claude**,
  **Use Gemini** and **Use ChatGPT**; the ticked one is the AI in use, and choosing another switches the sidebar at once.
- **AI sidebar: signing in works like a normal browser.** The sign-in window (Google, Apple) opens at once and
  stays open until the page closes it; the browser no longer pretends to be plain Chrome, which broke Google sign-in.
  A page that isn't on the sidebar's list is blocked and named, so it can be added.
- **AI sidebar: the Explain button lines up with Edit.** It used to sit lower than the other bottom-bar buttons, cut
  off at the bottom, and too far right; it's now placed level with Edit, just to its right, and stays there when
  the window is resized.
- **AI sidebar: easier to find and clearer to use.** The AIConnector menu has a shortcut, **🤖 AI sidebar settings...**;
  the on/off item in **Tools > 🤖 AI sidebar** is now called **Show AI sidebar**; and when the card can't be sent
  because something else had the focus, the panel says what to do: click once on the card, then press Explain again.

- **Find matching AnKing cards is simpler.** It always uses SapBERT in the cloud (the "Use SapBERT in the cloud"
  box is gone), so the menu item only shows while Anki can reach the matching service. Matches are kept from a
  score of **0.70**; AnKing cards already in another subdeck are shown too, ticked in the **Move to subdeck**
  column from **0.90** (so one click moves them) and unticked below. Shorter, plain-language wording throughout.
- **Advanced** (folded away at the bottom of the window): change both numbers for that window, and show the
  **Show in Browser** and **Copy results** buttons, which are now hidden by default.
- **Find matching AnKing cards is clearer.** Offline, the menu item stays in the menu, greyed out and saying
  **(needs internet)**, instead of disappearing; **Revert last AnKing subdeck move** says "(nothing to revert yet)"
  while it's greyed out. **Move to subdeck** and **Revert** now default to **No**, so Enter never moves cards by
  accident. Counts say notes throughout ("8 notes (9 cards)", "7/8 notes matched 16 AnKing notes"), every column
  header explains itself on hover, row numbers count your notes (a note's extra matches get no number), and offline
  the Advanced cut-offs are greyed out with a note, since they only apply to online matching.

- **Revert last AnKing subdeck move** (AIConnector menu): before each **Move to subdeck**, the add-on remembers which deck each of those cards was in. The new menu item
  puts them back and removes the subdeck the move created if it's left empty, as one Edit > Undo step. Only the most
  recent move is kept (card and deck ids only, a few KB); each new move replaces it, and reverting deletes it.

- **Connecting Claude or ChatGPT is faster and doesn't fail on retries.** The Allow/Deny prompt in Anki now
  stays on top of your browser, and clicking Connect again replaces a prompt you missed instead of waiting behind it
  (before, Allow answered the old attempt Claude had already given up on). After your computer sleeps or the Wi-Fi
  changes, Anki reconnects within seconds, and requests sent in that moment are passed on or answered at once
  instead of hanging for up to 5 minutes.
- **Per-row "Move to subdeck" checkbox** in Find matching AnKing cards: a match that already sits in an AnKing subdeck
  gets an unchecked checkbox; ticking it only selects the card, and **Move to subdeck** then moves it into the subdeck named like your deck together with the cards still in the master deck (ticking moves nothing by itself). A card with several AnKing matches now shows each match on its own row (its text on the
  first row only, the rest blank), so every row, and every checkbox, is for exactly one AnKing note.
- **Connect to AI is easier to start with.** While it's off, the window says what ticking the box does. Once you
  have an address, Enter copies it and the Copy button has the focus, so a stray key can no longer start
  **Get a new address**.
- **Connection Status is always in the AIConnector menu**, so it can be found before access is switched on (it then
  says access is off and how to switch it on).
- **Allow/Deny prompts count down.** The boxes asking you to approve an app or a deletion now show how long until
  they answer Deny by themselves.
- **One name: AIConnector.** The add-on is listed as **AIConnector** in Tools > Add-ons (matching its menu), and the
  Claude desktop extension shows as **Anki (AIConnector)**. The download files keep their names.
- **README: the install step links straight to the latest release.**

## 0.2.0

- **SapBERT matching to AnKing (new, with internet).** In **AIConnector > Find matching AnKing cards**, **Find
  matches** now uses SapBERT, a biomedical meaning model, whenever you're online: every card of your deck is compared
  with *all* of AnKing Step 1 (v12), and the Score column is SapBERT's (0.80 and up = the same fact; about a minute
  for a 2,400-card deck). A banner at the top of the window always says which way it matches: **Online** (SapBERT
  in the cloud; your deck's card text is sent to the add-on's own SapBERT service, which keeps nothing),
  **Offline** (nothing leaves your computer), or **Offline because SapBERT couldn't be reached** (with the reason;
  the results then come from the offline matcher). Untick **Use SapBERT in the cloud** to match offline. The **Cutoff** box next to it sets the score a match needs
  (0.80 by default); changing it updates the results at once and is remembered. Each of your cards keeps *every*
  AnKing card at or above the cutoff (not just the best one); the table shows the best with "+N more" under it,
  and Move to subdeck moves them all. If the subdeck to move into already exists, the cards are added to it (no
  second deck is made) and the prompt says so. Nothing to
  install or set up. SapBERT is only used by this window; ChatGPT and Claude can't send cards to it. Finding
  matches only reads: no AnKing card is changed unless you click **Move to subdeck**.
- **AI sidebar: signing out** now keeps deleting the saved sign-in until it's really gone.
- **AI sidebar: Explain.** A **Explain** button in the review screen opens ChatGPT, Claude or Gemini in a
  panel beside the card, pastes the front of the card (text and images) into the chat and sends it. No API key:
  you sign in once inside the panel. Choose the AI in **AIConnector > AI sidebar settings...**. A daily check spots it
  when the chat sites change their pages, and fixes ship in add-on releases. Sign-in is locked down: the panel only shows the AI's own
  site and its official sign-in pages (with their address), never runs the add-on's script on them, and can't read
  your clipboard. Only what's visible on the card is sent, never hidden text or images.
  Explain asks for the 3 main things to look for on histology images, uses your lecture PDFs first (add a ChatGPT
  project, Claude project or Gemini Gem in the settings) and otherwise searches the web for at most 3 main points.
  **AIConnector > Sign out of AI sidebar...** deletes the saved sign-in, and **Keep me signed in** can be turned off
  so nothing about it is stored.
- **Find matching AnKing cards:** AIConnector > Find matching AnKing cards... picks one of your own decks, lets you
  tick the systems it covers as hints, and finds the AnKing Step 1 v12 cards that fit each card best, plus the
  AnKing systems that fit the deck. Matches always resolve into your AnKing deck ("AnKing Step Deck",
  "AnKingMed" or "AnKing"). **Move to subdeck** moves the matched cards into a new AnKing subdeck named like
  your deck (asks first, one undo step); cards already in a subdeck, for example from an overlapping deck, stay
  where they are. Finding and moving work fully offline.
  The deck dropdown is a collapsible deck tree like Anki's deck list, with a filter box: type part of a deck's
  name and press Enter.
- **Find matching AnKing cards: concept check.** A second offline matching pass scores each match with two
  medical text-embedding models that ship with the add-on (PubMedBERT and SapBERT) and drops AnKing cards on the
  same topic that test something else, so there's much less to prune. On held-out real cards the matches to review
  fell from 152 to 85 and the share that really match rose from 24% to 42%, with as many cards still finding their
  true match. The results show a **Concept match** column.
- **Find AnKing cards for a PDF:** AIConnector > Find AnKing cards for a PDF... reads a PDF (lecture slides,
  notes), cuts it into card-sized passages, and finds the Step 1 tagged AnKing cards in your AnKing deck that fit
  it best. Matching uses **SapBERT in the cloud** (the same service as Find matching AnKing cards, through your
  relay, so there is no token to set): each passage is compared with all of AnKing. SapBERT needs internet, so with
  no connection Find matches doesn't run and says to connect to Wi-Fi (unlike the deck window, there is no offline
  fallback). A **Cutoff** box (shared with the deck window) sets the score a match needs. **Move to
  subdeck** moves the matches into a new AnKing subdeck named after the PDF. PDFs are read with a bundled copy of pypdf (BSD license).

## 0.1.0

First testing version.

- **Safer by default:** raw Python and SQL writes are off unless you enable them; read-only SQL can't write.
- **Works only while Anki is open.** Nothing runs without the Anki desktop app.
- **FSRS is read-only:** the assistant can read FSRS settings and memory states but not change them.
- **Grammar check (off by default):** fixes misspelled single words in tomorrow's review cards, with extra care
  for medical terms.
- **Restrict edits (off by default):** limit the assistant to the editing tools you list.
- **ChatGPT and Claude chats:** AIConnector > Connect ChatGPT or Claude... gives you your own address to add as a
  custom connector in ChatGPT or Claude (web, desktop or phone). You approve each app in Anki and can remove it at
  any time. Off until you turn it on.
- **Claude desktop app without the internet:** the anki-plus.mcpb extension.
- **Check my connection:** one click in the AIConnector menu checks everything and says what to fix.
- **Asks before deleting cards or changing note types:** Anki shows exactly what would happen and waits for you
  to click Allow; Deny is the default.
