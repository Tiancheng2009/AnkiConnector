# AI Assistant Connector (Anki add-on)

Lets **ChatGPT** and **Claude** chats read and change your Anki cards, safely. Ask things like "quiz me on today's
cards" or "fix the typos in tomorrow's cards". Works on Windows, macOS and Linux, with the chats on your computer,
in the browser, or on your phone, as long as Anki is open.

## Install

#### First, in Anki

1. **Install:** **Tools > Add-ons > Install from file...**, pick **ai_assistant_connector.ankiaddon** (from the
   latest release), then restart Anki.
2. **Turn on:** **AIConnector > Connect to AI...**, tick the switch, and click **Copy** to copy your
   address.

#### Then, for Claude

1. In Claude, open **Settings > Connectors** and click **Add custom connector**.
2. Name it `Anki`, paste your address, and click **Add**.
3. When Anki asks, click **Allow**.

<details>
<summary>More about Claude</summary>

- Works on the Claude website, desktop app and phone app.
- If Claude doesn't open a sign-in page by itself, click **Connect** next to Anki in **Settings > Connectors**.
- If Claude doesn't use Anki in a chat, turn it on from the **+** menu in that chat.
- Using the Claude desktop app and want it to work without the internet? Skip "Turn on" and the steps above:
  download **anki-plus.mcpb** and double-click it.
</details>

#### Or, for ChatGPT

1. In ChatGPT, open **Settings > Apps** and click **Create**.
2. Name it `Anki`, paste your address, choose **OAuth**, and click **Create**.
3. When Anki asks, click **Allow**.
4. In your chat, click **+** and turn on **Anki**.

<details>
<summary>More about ChatGPT</summary>

- Needs a paid ChatGPT plan.
- Don't see **Create**? Open **Settings > Apps > Advanced settings** and turn on **Developer mode**, then try again.
  In some versions **Apps** is called **Connectors**.
- ChatGPT shows a warning about custom connectors; accept it to continue.
- Turn Anki on from the **+** menu in each new chat where you want it.
</details>

#### Good to know

Keep Anki open while you chat. Stuck? In Anki, click **AIConnector > Connection Status**.

<details>
<summary>More details</summary>

- **Menus look different?** ChatGPT and Claude rename their menus from time to time. Look for "connector" or
  "custom MCP server".
- **Work or school account?** An admin may have to allow custom connectors.
- **Connection Status** checks everything by itself and says what to do. **Copy report** gives a summary to send
  for help (no passwords included).
- **Try asking:** "Quiz me on 5 cards from my Biology deck" or "Fix the typos in tomorrow's cards".
</details>

## Find matching AnKing cards

**AIConnector > Find matching AnKing cards...** compares one of your own decks with **AnKing Step 1 v12**:

1. Pick your deck. Matches always go to your AnKing deck, found by the name AnKing downloads as
   (**AnKing Step Deck**, **AnKingMed** or **AnKing**); that deck and its subdecks aren't listed.
2. Optionally tick the systems it covers (Cardio, Renal, ...) in the **Hints** list. Leave them all unticked and
   each card is routed to its likely systems by itself.
3. Click **Find matches**. A banner at the top of the window always says which way it matches:
   - **Online (green): SapBERT in the cloud.** With internet, each of your cards is compared with *all* of AnKing
     by SapBERT, a biomedical meaning model, on the add-on's own service. The Score column is SapBERT's (0.80 and
     up = the same fact; about a minute for a 2,400-card deck). Your deck's card text is sent to that service,
     which keeps nothing; untick **Use SapBERT in the cloud** next to Find matches to match offline instead.
   - **Offline (grey):** nothing leaves your computer; the steps below.
   - **Offline (amber):** SapBERT couldn't be reached (the banner says why), so these results come from the
     offline matcher. Click Find matches again once you're back online.

   Offline, matching runs in two passes:
   - **Topic:** the bundled index finds up to 8 AnKing cards on the same topic as each of your cards (keywords
     and medical terms anywhere on the card).
   - **Concept:** the concept check (`anking_concept.py`) then scores each pair with two medical text-embedding
     models that ship with the add-on: PubMedBERT embeddings (trained on PubMed) and SapBERT (trained to put
     names of the same medical concept together and different ones apart), plus the topic score. Pairs that
     share a topic but test something else are dropped, and the best 3 left per card are kept, best first.
     The models are "static" versions (a word-vector lookup), so they run in plain Python inside Anki,
     offline, in about a second for a deck of 1,500 notes.

   You get the AnKing systems that fit the deck best and, for each of your cards, the closest AnKing card with
   its topic **Score** and **Concept match** (0-1, the chance they test the same concept). **Show in Browser** opens the matched AnKing cards; **Copy
   results** copies the table.
4. Click **Move to subdeck** (it shows up once you click Find matches). It moves the matched AnKing cards into a
   new subdeck of the AnKing deck with the same name as your deck: matches for `Pharm` go to
   `AnKing Step Deck::Pharm`. It asks first, and it's one **Edit > Undo** step. Only cards sitting directly in the
   AnKing deck move: if two of your decks overlap, a card already moved into a subdeck for the first one stays
   there. Cards in a filtered deck at the time are left alone.

Steps 1-4 work with **no internet**: offline, both matching passes run on bundled data, and moving happens in Anki. With internet, Find matches uses SapBERT in the cloud unless you untick it.

**Optional, with internet: Check with AI.** Before moving, you can have an AI drop the matches the concept check
let through (related but different facts). Find matches saves every pair of (your note, matched AnKing note) to a
small match cache (`user_files/anking_matches.json`), each side labelled as yours or AnKing, with each side's
answer. **Check with AI** opens the **AI sidebar** (the AI you chose in **AIConnector > AI sidebar settings...**)
and sends one short request, with no card text in it. The AI, connected to Anki (see above), pulls the pairs from
the cache (`anking_matches` tool, short plain text, each of your notes sent once, with both answers and the concept
score), judges whether each AnKing note tests the *same concept* as your note, starting from the answers, and
removes the ones that don't (`anking_matches_prune`). It only changes the cache, never your cards. The window
watches the cache and reloads by itself as the AI works, with its verdict in the **AI check** column (**Reload**
does the same by hand, also after reopening the window); **Move to subdeck** then moves only what's left. If the
sidebar can't send the request (for example you aren't signed in there yet), the window says why; you can also say
**"Check my AnKing matches"** to ChatGPT or Claude yourself. Nothing is sent to an AI unless you do one of these.

Finding matches only reads your collection (it writes the match cache); moving changes nothing but the moved cards'
deck. `tests/test_anking_isolation.py`
checks that the collection (byte for byte, apart from the moved cards' deck), Anki's hooks and menus, the config,
the add-on's other tools and other add-ons' modules are untouched, and that undo restores everything. It runs offline on the bundled index in `anking_bundle/` (from the
AnKing_Step1_v12 matcher; ~0.4 s to load, ~5 ms a card) plus the concept check (~1 ms a pair). Topic scores
below 0.35 count as "no close match" (an untuned default).

The concept check's weights and cutoff were fitted on 246 hand-labelled pairs from real decks (SFoM) and tested
once on 262 held-out pairs from another deck (IIH), each pair judged "studying the AnKing card covers this card's
fact". On the held-out pairs, ranking quality (average precision) went from 0.28 with the topic score alone to
0.62, the same as running the full SapBERT transformer. End to end, the matches to review fell from 152 to 85 and
the share that really match rose from 24% to 42%, while as many cards (23 of 27) still had their true match.
Comparing whole cards beat comparing answers alone, and beat word and synonym tables, which did no better than the
topic score on real cards. Embeddings rate related but different findings (hyperkalemia vs hypokalemia) as close,
so Check with AI is still the judge for those. Refit with `scripts/fit_concept_match.py`; the model files are made
by `scripts/build_concept_embeddings.py` (licences in `anking_bundle/EMBEDDINGS_NOTICE.txt`).

## Find AnKing cards for a PDF

**AIConnector > Find AnKing cards for a PDF...** does the same for a PDF (lecture slides, notes, a review chapter)
instead of one of your decks:

1. Click **Choose PDF...**. The PDF's text is read (with pypdf, bundled in `pdf_bundle/` since Anki has no PDF
   reader) and cut into card-sized passages of a sentence or two. Page numbers and headers/footers that repeat on
   most pages are left out. A scanned PDF (pictures of pages) has no text: run it through OCR first.
2. Optionally tick the systems the PDF covers, then click **Find matches**. **This needs internet: with no
   Wi-Fi it stops and says so** (the deck window falls back to offline matching; the PDF window doesn't).
   Each passage is compared with all of AnKing by **SapBERT in the cloud**, the same service and the same
   `sapbert_url` / `sapbert_min_score` settings as Find matching AnKing cards (through your relay, so there is no
   token to set). Only AnKing notes **in your AnKing deck that carry a Step 1 tag** (for example
   `#AK_Step1_v12::...`) count. The table shows each passage with its page and its best match.
3. A **Cutoff** box (the same setting as in the deck window, `sapbert_min_score`) sets the SapBERT score a match
   needs; changing it updates the table at once without asking SapBERT again. The pairs go into the match cache
   (marked as coming from a PDF). Finding matches never opens the AI sidebar. Optional: **Check with AI** asks
   the AI in the AI sidebar to remove the ones where the AnKing note doesn't test something the passage teaches,
   and the window reloads by itself.
4. **Move to subdeck** (on right after Find matches; it doesn't need the AI check) moves the kept AnKing cards into a new subdeck named after the PDF: matches for
   `Cardio lecture 3.pdf` go to `AnKing Step Deck::Cardio lecture 3`. It asks first and is one **Edit > Undo**
   step; the same rules as for decks apply (only cards directly in the AnKing deck move).

Reading the PDF is offline and never changes the collection; matching needs internet. Only the PDF's passages are
sent, never your own decks. `tests/test_pdf_finder.py` covers it end to end with real PDFs (written by `tests/pdf_maker.py`) and a fake
SapBERT service.

## AI sidebar: Explain

Ask ChatGPT, Claude or Gemini about the card you're studying without typing it out, and without an API key.

1. **Pick your AI:** **AIConnector > AI sidebar settings...** (ChatGPT, Claude or Gemini). This is also where you
   add your lecture PDFs and change what Explain asks (see below).
2. **While reviewing, click Explain** at the bottom of the screen, next to **Edit** (or press
   **Ctrl+Shift+K**, which Anki doesn't use). The AI opens in a panel beside the card, the front of the card (text
   and images) is pasted into the chat, and it's sent.
3. The first time, sign in to the AI inside the panel. It remembers you after that.

The panel is the AI's own chat page, so it looks and works like the normal chat. It stays out of the way until you
press Explain. Close it with its **×** or untick **AIConnector > AI sidebar**. To have it open every time you
start reviewing, tick that box in the settings.

**What Explain asks for** (you can change it in the settings):

- For a **histology** image or diagram: the **3 main things to look for** to recognise it.
- **Your lecture PDFs first:** the answer uses your lectures when they cover the card, and says which lecture.
  Otherwise the AI searches the web and gives **at most 3 big main points**.
- If the card's deck or tags mention histology, the AI is told so.

**Your lecture PDFs:** upload them once to a ChatGPT project, a Claude project or a Gemini Gem, then paste its
address into **AI sidebar settings...** under that AI. Explain then opens your project, so every card is answered
with your lectures at hand. Only that exact address is used: someone else's custom GPT or Gem is still kept out.

Good to know:

- Only what you can **see** on the **front** of the card is sent: it's read from the review screen itself, so text
  or images a shared deck hides (with styling or scripts) never reach the AI. Sound is left out. Image occlusion
  cards aren't supported.
- If you've already typed something in the chat box, Explain adds nothing (so your draft isn't sent along).
- The card only goes into your own chats with the AI: never someone else's custom GPT, Gem or shared chat.
- Your clipboard is put back the way it was afterwards.
- Google sometimes refuses to sign in inside apps. If Gemini won't let you sign in, try ChatGPT or Claude.
- **When a chat site changes its page:** a check runs every day (`.github/workflows/watch-sidebar-sites.yml`). If
  the AI's page changed, it finds the new message box and opens a pull request; the fix reaches users in the next
  add-on release (the add-on never downloads anything itself). Until then, the sidebar uses the most likely text
  box on the page.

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
- **Sign out any time:** **AIConnector > Sign out of AI sidebar...** deletes the saved sign-in from this computer.
  Or untick **Keep me signed in after closing Anki** in the settings: then nothing about your sign-in is ever written
  to disk, and closing Anki signs you out.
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

## Is it safe?

In short: you approve every app in Anki, you can undo its changes, and it's off until you turn it on.

- **Off until you turn it on.** Nothing can reach your Anki until you switch it on, and it only works while Anki is
  open.
- **You approve every app.** Your address alone isn't enough: each app has to be approved in Anki by you, at your
  computer. Anki shows the app's real web address, warns you if it isn't ChatGPT or Claude, and assumes "Deny" if
  you don't answer. You can remove an app at any time; it loses access immediately.
- **Your address is private.** It's long and random. If you think someone else has it, click **Get a new address**;
  the old one stops working.
- **Deleting cards and changing note types need your OK.** Before ChatGPT or Claude deletes notes, decks or card
  types, or changes a note type, Anki shows exactly what would happen (for example "Claude wants to delete 12 notes
  from Biology::Cells", with examples) and waits for you to click **Allow**. **Deny** is the default, and no answer
  within 2 minutes counts as Deny. This happens whatever the chat app's own settings are.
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
  drops; if a second copy of Anki connects with the same address, the first one stops instead of fighting.
- The relay only passes messages along; it keeps no content, and it answers "Anki isn't open" when the add-on
  isn't connected. Limits: 120 requests a minute per address, 1 MB per message, 10 new addresses an hour per
  network.
- Sign-in is OAuth 2.1 with PKCE (S256) and dynamic client registration, and it's served by the **add-on**
  (`remote.py`), not the relay. Every new app needs approval in Anki (at most 5 prompts per 10 minutes; no answer in
  2 minutes means Deny). Access tokens last an hour; refresh tokens last 60 days and work once each. Codes, tokens
  and the relay secret are stored hashed or locally in `user_files/remote.json`.
- Requests that arrive this way go through the same tools and settings as everything else.
- Set `relay_url` in `config.json` to your deployed relay before publishing a build; see `relay/README.md`.

## macOS power saving

To save battery, macOS puts apps you aren't looking at to sleep ("App Nap"). While Anki is in the background,
the assistant's Anki actions can then be slow. The `macos_power_saving` setting
(Tools > Add-ons > AI Assistant Connector > Config) controls this:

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
- `anking_finder.py` – AIConnector > Find matching AnKing cards. `pdf_finder.py` – Find AnKing cards for a PDF (reuses anking_finder and the SapBERT cloud matcher; `pdf_bundle/` is the vendored pypdf it reads PDFs with). `anking_concept.py` is its second pass, the
  concept check, and `anking_embed.py` runs the two bundled embedding models (stdlib only, no Anki). `anking_cache.py` is the match cache the AI
  checks through the `anking_matches` / `anking_matches_prune` tools (in `tools.py`). `anking_bundle/` holds the vendored AnKing Step 1
  v12 matcher (`anking_match.py`, `cardbreakdown.py`, `anking_index.bin.gz`); refresh it by copying a new
  `addon_bundle/` over it.
- `sidebar.py` – the AI sidebar, its Explain button and its settings window. `card_front.py` turns the front
  of a card into text and image files. `sidebar_paste.js` finds the chat box and fills it (also used by the daily
  site check, `scripts/watch_sidebar_sites.py`). `sidebar_sites.json` holds where each site's message box, send
  button and attachments are; `sidebar_sites.py` loads it and fetches newer copies from this repository's `main`.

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
something stays off `main`. Every other Sunday at 15:37 New York time `.github/workflows/biweekly-merge-anking.yml`
merges it into `main`, but only if every test suite still passes after the merge (the run fails, and main is left
alone, otherwise). Changes to `.github/workflows/` on that branch can't be merged by the workflow and need a pull
request. Undo a merge with `git revert -m 1 <commit>` (the commit is in the run summary).

## License

MIT. See [LICENSE](LICENSE).
