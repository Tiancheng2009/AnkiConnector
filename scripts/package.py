"""Build the release files without Anki: ai_assistant_connector.ankiaddon and anki-plus.mcpb.

    python scripts/package.py                    # build into dist/
    python scripts/package.py --expect 0.2.0     # also fail unless every file says version 0.2.0
    python scripts/package.py --set-version 0.2.0  # bump the version everywhere, then build
    python scripts/package.py --release-notes notes.md  # also write the GitHub release text
    python scripts/package.py --pdf              # also build the two instructions PDFs: quick start and full (needs: pip install reportlab)

GitHub Actions runs this for every pushed version tag (.github/workflows/release.yml). build.py does the same
job from inside Anki; keep the manifest text in both in step.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import types
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
ADDON_FILES = ["LICENSE", "LICENSE-AGPL", "README.md", "__init__.py", "appnap.py", "diagnostics.py", "bridge.ps1", "bridge.sh", "config.json", "config.md",
               "manifest.json", "remote.py", "server.py", "setup.py", "tools.py", "anking_finder.py", "anking_scope.py", "anking_concept.py", "anking_embed.py", "anking_feedback.py",
               "deck_actions.py", "sidebar.py", "sidebar_sites.py", "sidebar_sites.json", "sidebar_paste.js", "card_visible.js", "card_front.py",
               "sapbert_client.py", "head_gestures.py", "head_gestures.html", "anking_pdf.py", "pdf_read.html",
               "pdf_bundle/pdf.min.mjs", "pdf_bundle/pdf.worker.min.mjs", "pdf_bundle/tesseract.min.js",
               "pdf_bundle/worker.min.js", "pdf_bundle/tesseract-core-simd-lstm.wasm.js",
               "pdf_bundle/tesseract-core-lstm.wasm.js", "pdf_bundle/eng.traineddata.gz", "pdf_bundle/NOTICE.txt",
               "head_gestures_bundle/vision_bundle.mjs", "head_gestures_bundle/vision_wasm_internal.js",
               "head_gestures_bundle/vision_wasm_internal.wasm", "head_gestures_bundle/face_landmarker.task",
               "head_gestures_bundle/NOTICE.txt",
               "anking_bundle/__init__.py", "anking_bundle/anking_match.py", "anking_bundle/cardbreakdown.py",
               "anking_bundle/anking_index.bin.gz",
               "anking_bundle/embed_pubmedbert.bin.gz", "anking_bundle/embed_sapbert.bin.gz", "anking_bundle/EMBEDDINGS_NOTICE.txt"]
# Every place the version is written: (file, regex whose group 1 is the version).
VERSION_SPOTS = [
    ("manifest.json", r'"human_version":\s*"([^"]+)"'),
    ("server.py", r'SERVER_VERSION = "([^"]+)"'),
    ("build.py", r'VERSION = "([^"]+)"'),
    ("bridge.sh", r'"serverInfo":\{"name":"anki-plus","version":"([^"]+)"\}'),
    ("bridge.ps1", r'`"name`":`"anki-plus`",`"version`":`"([^`]+)`"'),
]
SEMVER = re.compile(r"\d+\.\d+\.\d+")
# Development-only files that must never ship to users (tests, fixtures, CI helpers): build() refuses them.
DEV_ONLY = re.compile(r"(^|/)(tests?|scripts|docs|reports|relay|sapbert_server|try-it|\.github|\.claude)/"
                      r"|(^|/)(test_[^/]*|[^/]*_test\.py|conftest\.py|pytest\.ini|build\.py)$")

EXT_README = """# anki-plus (Claude desktop extension)

Lets Claude read and change your Anki collection: notes, cards, decks, note types, tags, media, scheduling,
statistics and Anki's own windows. FSRS settings and memory states are read-only. Raw Python / SQL writes are off
unless you enable them in the add-on's config.

This extension is only the Claude desktop app side. It needs the **AIConnector** Anki add-on
(ai_assistant_connector.ankiaddon). Anki must be open on this computer while you use it; nothing works without it.

## Install, step by step

You need Anki and the Claude desktop app on the same computer. This way works without the internet.

1. From the release page, download both files: **ai_assistant_connector.ankiaddon** and **anki-plus.mcpb**.
   Your browser saves them, usually in your Downloads folder.
2. Open Anki.
3. At the top of the Anki window (on a Mac, at the top of the screen), click **Tools**.
4. Click **Add-ons**. A window called Add-ons opens.
5. Click **Install from file...**.
6. In your Downloads folder, double-click **ai_assistant_connector.ankiaddon**. AIConnector now shows in the list.
7. Close Anki completely (on a Mac, press Cmd+Q), then open it again.
8. Double-click **anki-plus.mcpb** in your Downloads folder. The Claude desktop app opens and offers to install
   the extension.
9. Click **Install** in Claude.
10. Keep Anki open, and ask Claude something like "Quiz me on 5 cards from my Biology deck".

You don't need **AIConnector > Connect to AI...** for this extension; that is only for Claude on the web or phone,
and for ChatGPT.

Stuck? In Anki, click **AIConnector** at the top, then **Connection Status**. It checks everything by itself and
tells you what to do.

If Anki is installed somewhere unusual, set the environment variable ANKI_MCP_ADDON_DIR to the add-on folder.
"""


def read(name: str) -> str:
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def versions() -> dict[str, list[str]]:
    return {name: re.findall(pattern, read(name)) for name, pattern in VERSION_SPOTS}


def set_version(new: str) -> None:
    for name, pattern in VERSION_SPOTS:
        text = read(name)
        text, n = re.subn(pattern, lambda m: m.group(0).replace(m.group(1), new), text)
        if n != 1:
            sys.exit(f"{name}: expected one version string, found {n}")
        with open(os.path.join(ROOT, name), "w", encoding="utf-8", newline="") as f:
            f.write(text)


def check_version(expect: str | None) -> str:
    found = versions()
    bad = {k: v for k, v in found.items() if len(v) != 1}
    if bad:
        sys.exit(f"Version string missing or repeated in: {bad}")
    values = {v[0] for v in found.values()}
    if len(values) != 1:
        sys.exit(f"Files disagree on the version: { {k: v[0] for k, v in found.items()} }")
    version = values.pop()
    if not SEMVER.fullmatch(version):
        sys.exit(f"Version {version!r} is not X.Y.Z")
    if expect and version != expect:
        sys.exit(f"Files say version {version}, but the tag says {expect}. Run "
                 f"`python scripts/package.py --set-version {expect}` and commit before tagging.")
    return version


def tool_specs() -> list[dict]:
    """Import tools.py with stand-ins for Anki's modules, just to read the tool list."""
    stub = types.SimpleNamespace()
    aqt = types.ModuleType("aqt")
    aqt.mw, aqt.gui_hooks = None, stub
    sys.modules.setdefault("aqt", aqt)
    if importlib.util.find_spec("anki") is None:
        sys.modules["anki"] = types.ModuleType("anki")
    pkg = types.ModuleType("claude_anki_mcp")
    pkg.__path__ = [ROOT]
    sys.modules["claude_anki_mcp"] = pkg
    spec = importlib.util.spec_from_file_location("claude_anki_mcp.tools", os.path.join(ROOT, "tools.py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.all_specs()


def first_sentence(text: str) -> str:
    end = text.find(". ")
    return text if end == -1 else text[: end + 1]


def manifest(version: str) -> dict:
    return {
        "manifest_version": "0.3",
        "name": "anki-plus",
        "display_name": "Anki (AIConnector)",
        "version": version,
        "description": "Read/write control of your open Anki collection from Claude (FSRS read-only).",
        "long_description": (
            "Connects Claude to the Anki desktop app on this computer: search, add and edit notes; reschedule, "
            "suspend, flag and move cards; manage decks, deck options (FSRS read-only), note types, tags and "
            "media; and study statistics. FSRS settings and memory states are read-only, and raw Python / SQL "
            "writes are off unless enabled in the add-on config. Every change is one Anki undo step, and risky "
            "changes back up your collection first. Works only with Anki open on this computer.\n\nRequires "
            "the 'AIConnector' Anki add-on (ai_assistant_connector.ankiaddon). Keep Anki open while using it."),
        "author": {"name": "Tiancheng Zheng"},
        "license": "MIT",
        "icon": "icon.png",
        "server": {
            "type": "binary",
            "entry_point": "bridge.ps1",
            "mcp_config": {
                "command": "powershell.exe",
                "args": ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "${__dirname}/bridge.ps1"],
                "env": {},
                "platform_overrides": {
                    "darwin": {"command": "/bin/sh", "args": ["${__dirname}/bridge.sh"]},
                    "linux": {"command": "/bin/sh", "args": ["${__dirname}/bridge.sh"]},
                },
            },
        },
        "tools": [{"name": t["name"], "description": first_sentence(t["description"])} for t in tool_specs()],
        "keywords": ["anki", "flashcards", "spaced repetition", "study"],
        "compatibility": {"platforms": ["win32", "darwin", "linux"]},
    }


RELEASE_NOTES = """\
## Download

Lets **ChatGPT** and **Claude** chats use your Anki cards.

It takes about 5 minutes. You need Anki 26.9 or newer on a computer (Windows, Mac or Linux) and a Claude or ChatGPT account.

### Part 1: Download the add-on

An add-on is a small extra program for Anki. This one comes as a single file.

1. On the release page, scroll down to **Assets**. If you don't see any file names under it, click **Assets** to
   open the list.
2. Click **ai_assistant_connector.ankiaddon**. Your browser saves the file, usually in your **Downloads** folder.

![On the release page, under Assets, click ai_assistant_connector.ankiaddon](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/0-download.png)

### Part 2: Add it to Anki

Open Anki. Then:

1. At the top of the Anki window, click **Tools**. (On a Mac, the menus are at the very top of the screen.) A menu
   opens.
2. Click **Add-ons**. A window called **Add-ons** opens.

![In Anki, click Tools, then click Add-ons](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/1-tools-addons.png)

3. On the right, click **Install from file...**.

![In the Add-ons window, click Install from file...](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/2-install-from-file.png)

4. A window for choosing a file opens. Go to your **Downloads** folder and double-click
   **ai_assistant_connector.ankiaddon**. **AIConnector** now shows in the list.
5. Close Anki completely (on a Mac, press **⌘Q**), then open it again. A new menu called **AIConnector** is now at
   the top.

### Part 3: Turn it on and copy your address

1. At the top of the Anki window, click **AIConnector**.
2. Click **Connect to AI...**. A window called **AIConnector: Connect to AI** opens.

![Click AIConnector, then click Connect to AI...](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/3-aiconnector-menu.png)

3. Tick the box **Let my ChatGPT and Claude chats use Anki**. After a few seconds, **Your address** appears: a long
   web link that belongs to you alone. It is how your chats find your Anki.

![In the Connect to AI window, tick the box Let my ChatGPT and Claude chats use Anki](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/4-turn-on.png)

4. Click **Copy**, next to your address. Your address is now copied, ready to paste. Leave Anki open.

![Click Copy, next to your address (the address itself is hidden in this picture)](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/5-copy-address.png)

Now follow the part for the chat you use: **Claude** or **ChatGPT**. You don't need both.

### Part 4 for Claude: add Anki to Claude

Open Claude: the website (claude.ai), the desktop app or the phone app. Then:

1. Click **Customize**, then click **Connectors**.
2. Click **+ Add**, then click **Add custom connector**.

![In Claude, click Customize, then Connectors, then + Add, then Add custom connector](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/claude-1-settings.png)

Fill in the form:

1. Click the box for the server **URL** (URL means web address). Paste your address: press **Ctrl+V** on Windows, or
   **⌘V** on a Mac. Click **Continue**.
2. Check the name Claude fills in. `Anki` is a good name.
3. If it asks for a sign-in method, choose **OAuth** and leave the other options as they are.
4. Click **Add**.

![Paste your address as the URL, click Continue, check the name Anki, then click Add](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/claude-2-add.png)

Let Claude in:

1. Claude opens a new page and waits. If no page opens, click **Connect** next to **Anki** in **Customize >
   Connectors**.
2. Go back to Anki. A box asks if Claude may use your Anki. Click **Allow**. (No answer within 2 minutes counts as
   **Deny**. Then just click **Connect** in Claude again.)

![In Anki, the box says Claude is asking to use your Anki; click Allow](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/6-allow-claude.png)

Done! In a Claude chat, try "Quiz me on 5 cards from my Biology deck". If Claude doesn't use Anki in a chat, click
**+** in that chat, click **Connectors**, and turn on **Anki**.

<details>
<summary>More about Claude</summary>

- Using the Claude desktop app and want it to work without the internet? Skip Part 3 and Part 4: download
  **anki-plus.mcpb** from the same release page and double-click it.
- Free Claude accounts can add one custom connector.
- Work or school account? Your admin may have to allow custom connectors first.
</details>

### Part 4 for ChatGPT: add Anki to ChatGPT

Open ChatGPT. Then:

1. Open **Settings**, then look for **Apps**. (In some versions it's called **Connectors**.)
2. Click **Create**. No **Create** button? Look for **Developer mode** in the same area (often under **Advanced
   settings**), turn it on, and look again.

![In ChatGPT, open Settings, then Apps, then click Create](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/chatgpt-1-settings.png)

Fill in the form:

1. In **Name**, type `Anki`.
2. Click the **URL** box (URL means web address). Paste your address: press **Ctrl+V** on Windows, or **⌘V** on a
   Mac.
3. Next to **Authentication**, choose **OAuth**.
4. Click **Create**. If ChatGPT warns you about custom apps, accept the warning to go on.

![Type Anki as the name, paste your address as the URL, choose OAuth, then click Create](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/chatgpt-2-create.png)

Let ChatGPT in:

1. ChatGPT opens a new page and waits.
2. Go back to Anki. A box asks if ChatGPT may use your Anki. Click **Allow**. (No answer within 2 minutes counts as
   **Deny**. Then go back to ChatGPT and try again.)

![In Anki, the box says ChatGPT is asking to use your Anki; click Allow](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/7-allow-chatgpt.png)

Turn Anki on in your chat (do this in each new chat where you want Anki):

1. Open the tools menu next to where you type (often a **+**).
2. Turn on **Anki**.

![In a ChatGPT chat, open the tools menu, then turn on Anki](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/chatgpt-3-chat.png)

Done! Try "Quiz me on 5 cards from my Biology deck".

<details>
<summary>More about ChatGPT</summary>

- Work or school account? Your admin may have to allow custom apps first.
</details>

### Stuck?

Anki can check the connection for you:

1. At the top of the Anki window, click **AIConnector**.
2. Click **Connection Status**. It checks everything by itself and tells you what to do.

![Click AIConnector, then click Connection Status](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/8-connection-status.png)

To ask someone for help, click **Copy report** in that window and send them what it copies. It has no passwords
in it.

### Good to know

- **Keep Anki open while you chat.** Your chats can only reach Anki while it's open.
- **Menus look different?** Claude and ChatGPT rename their menus from time to time. Look for the words
  "connector", "app" or "custom MCP server" (all mean the same thing here).
- **Try asking:** "Quiz me on 5 cards from my Biology deck" or "Fix the typos in tomorrow's cards".

You can ignore the "Source code" downloads; GitHub adds them to every release.

## Match your deck with AnKing

This is for medical students who use the **AnKing Step 1** deck. If you have a deck of your own (for example cards
from a lecture), this finds the AnKing cards that cover the same facts. It takes about 2 minutes. You need the AnKing
deck in Anki already, and an internet connection.

The pictures use made-up sample cards. Yours will show your own.

1. At the top of the Anki window, click **AIConnector**.
2. Click **Find matching AnKing cards...**. A window opens. (Is it grey, and does it say **needs internet**? Connect
   to the internet, then open the menu again.)

![In Anki, click AIConnector, then click Find matching AnKing cards...](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/anking-1-menu.png)

3. Next to **Your deck**, click the long box and choose **your own** deck, not an AnKing one. Next to it you see how
   many notes it has.
4. Click **Find matches**. A big deck can take about a minute.

![Click the box next to Your deck and choose your deck, then click Find matches](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/anking-2-window.png)

5. The results appear. Each row has one of your cards and, next to it, the AnKing card that tests the same fact.
   (A card can have more than one match: the extra ones are on the rows below it.) The **Match chance** column says
   how likely it is that the AnKing card tests the same fact as yours, from 0 to 1. The closer to 1, the surer the
   match. **No close match** means AnKing has nothing for that card.

![The results: your card, the AnKing card that matches it, and its match chance](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/anking-3-results.png)

Nothing has changed yet: finding matches only looks at your cards. If you like the results:

6. Nothing is selected at the start. Click each AnKing card you want to move: it turns green. (Purple means that
   AnKing card matches several of your cards, so it turns purple on all their rows.) Click it again to unselect it.
   Cramming a deck? Click **Cram picks** instead: it selects the single surest AnKing match for each of your cards,
   and you can still click matches to change it. Then click **Move to subdeck** at the bottom.

![Click the AnKing matches you want to move (they turn green), then click Move to subdeck](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/anking-4-move.png)

7. Anki asks what it is about to do, in plain words. It moves the AnKing cards you selected into a **subdeck** (a
   deck inside a deck) of the AnKing deck, named after your deck. It **suspends** (pauses) your own cards whose AnKing
   match you selected is now in that subdeck, so they stop coming up when you study. (To keep one of them un-paused
   anyway, click it in the **Your card** column before you move: it turns green.) Your other cards are left exactly
   as they are, and AnKing cards are never paused. Read it, then click **Yes**. (Pressing Enter means **No**, so you can't do this by
   accident.)

![Anki asks what it will do; click Yes](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/anking-5-confirm.png)

Done! Open the AnKing deck: your new subdeck is inside it.

Changed your mind?

- Right away: click **Edit**, then **Undo**.
- Later (even after other changes): click **AIConnector**, then **Revert last AnKing subdeck move...**. It puts
  everything back.

![After a move, AIConnector > Revert last AnKing subdeck move... puts everything back](https://github.com/Tiancheng2009/AnkiConnector/raw/v{version}/docs/install/anking-6-revert.png)

Good to know:

- To find matches, the text of the cards in the deck you pick is sent over the internet to a matching service, which
  doesn't keep it.
- Only the cards you clicked change: your cards whose AnKing match you selected (paused), your green cards
  (un-paused) and the AnKing cards you selected (moved). Cards you paused on purpose stay paused, and an AnKing card
  is never paused, even one you moved into your own deck.

"""


QUICK_START = """## AIConnector quick start, version {version}

About 5 minutes. Every step with pictures is in the full guide on the same release page.

You need Anki 26.9 or newer, and either Claude or ChatGPT. [wifi] means you need internet.

### Install the add-on (2 minutes)

1. Download **ai_assistant_connector.ankiaddon** from **Assets** on the release page.
2. In Anki, go to **Tools > Add-ons** and click **Install from file...**. Pick the file.
3. Close Anki and open it again.
4. Go to **AIConnector > Connect to AI...**.
5. Tick **Let my ChatGPT and Claude chats use Anki**.
6. Click **Copy** next to your address.

### Connect Claude (1 minute)

1. In Claude, go to **Customize > Connectors**.
2. Click **+ Add**, then **Add custom connector**.
3. Paste your address and click **Continue**.
4. Name it `Anki` and click **Add**.
5. In Anki, click **Allow**.
6. In a chat, click **+ > Connectors** and turn on **Anki**.

### Connect ChatGPT (1 minute)

1. In ChatGPT, go to **Settings > Apps** and click **Create**.
2. Name it `Anki` and paste your address as the URL.
3. Choose **OAuth** and click **Create**.
4. In Anki, click **Allow**.
5. In a chat, turn on **Anki** from the tools menu.

### Match your deck with AnKing (2 minutes) [wifi]

1. Go to **AIConnector > Find matching AnKing cards...**.
2. Choose your deck and click **Find matches**.
3. Click the AnKing cards you want, or click **Cram picks**.
4. Click **Move to subdeck**, then **Yes**.

Changed your mind? Press **Edit > Undo**.

### Study faster: more features

- **Ask your AI** [wifi]. For example: "Quiz me on today's cards."
- **Explain button** [wifi]. First, choose ChatGPT, Claude or Gemini in **Tools > AI sidebar**. Then sign in to it in the side panel. After that, click **Explain** while reviewing (or press **Ctrl+Shift+K**) to get the card explained.
- **Only what your lectures cover** [wifi]. Go to **AIConnector > Filter AnKing subdeck by lectures...**. Add your slides and click **Check scope**.
- **Hands-free review.** Tick **AIConnector > Head gestures**, then nod or turn your head.
- **Deck shortcuts.** Hover over a deck for buttons to copy its name or suspend it.

### If it doesn't work

- Keep Anki open while you chat.
- Go to **AIConnector > Connection Status**. It tells you what to fix.
- No **Create** button in ChatGPT? Turn on **Developer mode** in its settings.
"""


PDF_NAME = "AI-Assistant-Connector-instructions.pdf"
QS_PDF_NAME = "AI-Assistant-Connector-quick-start.pdf"
PDF_LINE = (f"Short on time? Download **{QS_PDF_NAME}** (2 pages). Prefer every step with pictures, on paper or a second screen? "
            f"Download **{PDF_NAME}**. Both have a clickable contents list.\n")
SOURCE_LINE = 'You can ignore the "Source code" downloads; GitHub adds them to every release.\n'
PICTURE = re.compile(r"!\[([^\]]*)\]\(https://github\.com/[^/]+/[^/]+/raw/v[^/]+/(docs/install/[^)]+)\)")


def release_notes(version: str, pdf: bool = False, ref: str | None = None) -> str:
    """The GitHub release text; with pdf=True it also points to the two instructions PDFs.

    The pictures are pinned to the version's tag, so a release always shows its own. When the notes of an existing release
    are refreshed after the instructions were fixed, `ref` (a commit) pins them to the fixed pictures instead.
    """
    text = RELEASE_NOTES.format(version=version)
    if ref:
        text = text.replace(f"/raw/v{version}/docs/install/", f"/raw/{ref}/docs/install/")
    return text.replace(SOURCE_LINE, SOURCE_LINE + "\n" + PDF_LINE, 1) if pdf else text


FEATURES = r"""
## Everything else it can do

The steps above get you connected. This part covers every other feature, one by one. You never need all of it: pick the parts you want.

### The AIConnector menu at a glance

Everything lives in Anki's top menu bar under **AIConnector**:

- **Connect to AI...** turns the connection on or off and shows your address (Parts 3 and 4).
- **Connection Status** checks that everything works and tells you what to fix. Its **Copy report** button copies a report you can send when you ask for help. It has no passwords in it.
- **Find matching AnKing cards...** and **Revert last AnKing subdeck move...** (the AnKing part above).
- **Filter AnKing subdeck by lectures...** (below).
- **Head gestures** (a tick box) and **Head gesture settings...** (below).
- **AI sidebar settings...** (below). The sidebar's own menu is **Tools > AI sidebar**.

### What your AI can do with your cards

Once connected (Parts 3 and 4), you just talk to ChatGPT or Claude in a normal chat. Anki must be open. Say what you want in plain words, for example "quiz me on today's cards" or "fix the typos in tomorrow's cards". It can:

- **Find and read:** search notes and cards, count them, read their fields, review history and card details, find duplicates, list your decks, note types and tags, and show your study stats and collection info.
- **Quiz and review:** list the cards due and answer them for you, or show the answer and rate a card on the screen you are looking at.
- **Add and change notes:** add notes, update their fields, find and replace text across notes, and delete notes.
- **Move and manage cards:** move cards between decks; suspend, bury or flag them; set their due date; reset them to new; move them in the new-card queue; edit them.
- **Decks:** create, rename and delete decks, read and change deck options and presets, and build or rebuild filtered decks.
- **Note types:** list, read, create, change and delete note types and their fields, and convert notes from one type to another.
- **Tags:** add, remove and rename tags, and clear unused ones.
- **Pictures and sounds:** list, add, read and delete media files, and check for missing or unused ones.
- **Open Anki screens:** open the Browse window on a search, the editor on a note, the Add window, or the card you are reviewing now.
- **Housekeeping:** sync, make a backup now, and undo its last change.

Your study schedule is protected: the assistant can read your FSRS settings and memory states but cannot change them.

### Safety and settings

Anki always asks you first (an **Allow** / **Deny** box, with the exact details) before anything is deleted or any note type is changed, whatever app asks. Deny is the default: no answer in 2 minutes means Deny. Each change the assistant makes is one step in **Edit > Undo**, and Anki backs up your cards before big changes. Changes are only possible while Anki is open.

You can change the rest in **Tools > Add-ons > AIConnector > Config**. Each setting is off or normal until you change it:

- **Run code and edit the database directly (`enable_raw_access`):** off. Two risky tools stay hidden until you turn this on. Turn it back off after use.
- **Grammar check (`grammar_check`):** off. When on, say "run the grammar check" and the assistant fixes misspelled single words in notes that have a card due tomorrow. One word becomes one other word; nothing is reworded, HTML, cloze markers, images, sounds and links are never touched; abbreviations are left alone; a spelling you use in 3 or more other notes is treated as intentional; medical terms are only changed automatically if your other notes already use the corrected spelling, otherwise it asks you first. Every run is one Undo step, a backup is taken first, and each change is logged in `user_files/grammar_log.jsonl`.
- **Restrict edits (`restrict_edits` and `allowed_edit_tools`):** off. When on, the assistant can still read everything, but may only use the editing tools you list.
- **Remote access (`remote_access`):** switched on and off in **Connect to AI...**. It lets regular ChatGPT and Claude chats (also on your phone or in the browser) reach Anki through your own private address. You approve each app in Anki first (at most 5 requests per 10 minutes). The relay in between only passes messages along and keeps nothing.
- **Mac power saving (`macos_power_saving`, Mac only):** if the assistant's actions are slow while Anki is in the background, set it to `false`. It costs a little battery and applies at once.
- **Port (`port`):** only for the Claude desktop app's local connection; leave it alone unless something else on your computer uses the same port (restart Anki after changing it).

Limits to know about: Anki has to be open, there is no way to use it without the Anki app, and the assistant can't change the add-on's own settings.

### AI sidebar: Explain

Ask ChatGPT, Claude or Gemini about the card you are studying, without typing it out and without an API key.

1. **Pick your AI** in **Tools > AI sidebar** (tick **Use Claude**, **Use Gemini** or **Use ChatGPT**) or in **AI sidebar settings...**.
2. **Sign in first.** Click the **AI** link in Anki's top toolbar to open the panel, then sign in to your AI inside it. You only do this once; it remembers you after that. Explain does not work until you are signed in.
3. **While reviewing, click Explain** at the bottom of the screen next to **Edit**, or press **Ctrl+Shift+K**. You can also right-click and choose **Explain in AI sidebar**. The AI opens in a panel beside the card, the front of the card (text and pictures) is pasted into the chat, and it is sent.

The panel is the AI's own chat page. Open or close it with the **AI** link in Anki's top toolbar, its **x**, or **Tools > AI sidebar > Show AI sidebar**. Tick **Open when I start reviewing** in the settings to have it open every time.

After Explain your keyboard stays on the card (Space, 1 to 4 and other keys keep working); the next key or click on the review screen closes the panel. Clicking in the panel's chat box lets you type a follow-up. Tick **Keep the sidebar open after Explain** to leave it open.

What Explain asks, and the extras in the settings:

- It helps you learn and remember the card for Step 1: the card's answer in one line, then at most 3 of the most important things Step 1 tests about it, each with a quick way to remember it. You can change that wording under **What Explain asks** (click **Edit the instructions and see what's sent**).
- **On Claude, Explain uses Sonnet** (quick and cheaper than Opus). It picks it in Claude's model menu the first time; a model you pick yourself after that is left alone.
- **Histology mode** (off): for a histology picture, those 3 things are the 3 main things to look for to recognise it.
- **Your lecture PDFs:** upload them once to a ChatGPT project, Claude project or Gemini Gem, and paste its address into **AI sidebar settings...**. Explain then answers with your lectures at hand.
- **To Step Deck:** the button just right of Explain (or **Ctrl+Shift+Y**) moves the card you are reviewing into your **AnKing Step Deck**. Only that card moves: if the note has several clozes, the others stay where they are. A card already in it or its subdecks stays put. One **Edit > Undo** puts it back. To send cards to another deck, choose it under **To Step Deck button** in **AI sidebar settings...**; the button then names that deck (for example **To Pharm**).
- **Stay signed in:** untick it and nothing about your sign-in is saved, so closing Anki signs you out. **Tools > AI sidebar > Sign out of AI sidebar...** deletes the saved sign-in at any time.

Good to know: only what you can see on the front of the card is sent (never hidden text, never sound), if you have already typed in the chat box nothing is added, image occlusion cards are not supported, and your clipboard is put back afterwards. Your password goes only to the AI company or its sign-in partner (Google, Apple, Microsoft), never to the add-on. If Gemini won't let you sign in (Google sometimes refuses inside apps), use ChatGPT or Claude.

### Filter an AnKing subdeck by your lectures

**AIConnector > Filter AnKing subdeck by lectures...** finds the cards in an AnKing subdeck that go beyond what your lectures teach. It needs internet.

1. Pick the **AnKing subdeck**.
2. Click **Add PDFs...** and choose your lecture PDFs. They are read on your computer, including the text inside pictures; no PDF leaves it. If a PDF marks material another way (a red box, a strikethrough), type those page numbers in **Also not assessed** (for example `3, 7-9`).
3. Click **Check scope**. Each card gets a verdict: **In scope**, **Beyond the PDFs** (not in your lectures) or **Not assessed** (your lectures label it "not tested", "FYI" and so on), with a **Coverage** score from 0 to 1 and the best matching passage (PDF and page). **Show** picks which cards are listed.
4. Out-of-scope cards start ticked; change the ticks as you like. **Suspend ticked** suspends them, **Tag ticked** tags them `OutOfScope::beyond_lectures` or `OutOfScope::not_assessed`. Both ask first and are one **Edit > Undo** step.

The cutoff for In scope (0.50) is under **Advanced**. Look over the cards near it and move it if the split looks wrong.

### Head gestures

Review without touching the keyboard: nod or turn your head in front of your camera. It works on Windows, macOS and Linux, runs on your computer and sends no picture anywhere.

1. Tick **AIConnector > Head gestures**.
2. Start reviewing. A small camera window opens; look straight at the screen until it says **Ready**. A dot shows where your head points, and a gesture counts when it reaches the dashed ring.
3. Defaults, on the question side every gesture shows the answer. On the answer side: nod up is **Hard**, nod down is **Good**, turn left is **Again**, turn right is **Easy**. (Left and right are your own.)
4. Change what each gesture does in **AIConnector > Head gesture settings...**: any of Show answer, Again, Hard, Good, Easy, Undo, Replay or Pause audio, Mark note, a flag, Bury or Suspend, Edit note, Card info, Nothing, or any **Keyboard shortcut...**. **Restore defaults** resets them. Drag the ring's sides to set how far you must turn, and its top or bottom for how far you must nod, or use the sliders.

The camera is only on while that window is open, which is only while you review. Each gesture counts once, so look straight ahead again before the next. If you sit differently, hold still a few seconds or click **Recenter**. Nothing is pressed while a dialog is open or another app is in front.

On a Mac, start Anki from Terminal the first time: **Head gestures** shows the command with a **Copy** button, and macOS then asks to let Terminal use the camera. On Windows, turn on **Camera access** and **Let desktop apps access your camera** in Settings > Privacy & security > Camera.

### Deck list buttons

Hover over a deck in Anki's deck list and small buttons appear to the right:

- the card dividers button (only while Anki is connected to the AI sidebar's AI, ChatGPT or Claude) sends the deck to
  that AI to sort into subdecks of about 15-25 cards that build on each other; open the sidebar for the answer;
- the play button unsuspends every suspended card in the deck and its subdecks;
- the pause button suspends every card in the deck and its subdecks;
- the NEW button suspends every new card in the deck and its subdecks, or, when they're all suspended already, unsuspends them (learning and review cards are never touched).

Buried cards are left alone. A small message says how many cards changed, and **Edit > Undo** puts them back.
"""


def instructions_markdown(version: str) -> str:
    """The install / connect / safety part of the release notes (the whole release text), as Markdown."""
    text = RELEASE_NOTES.format(version=version)
    text = text.replace("## Download", f"## AI Assistant Connector {version}: instructions", 1).strip()
    return text + "\n\n" + FEATURES.strip() + "\n"


def quick_start_markdown(version: str) -> str:
    """The short version for busy people: the same steps as the full instructions, with no pictures."""
    return QUICK_START.format(version=version).strip() + "\n"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "section"


def _inline(text: str) -> str:
    """Markdown bold / code to ReportLab's mini-HTML (everything else is escaped)."""
    text = text.replace("\u2318", "Cmd+")  # the PDF's built-in font has no Command-key symbol
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"`([^`]+)`", r'<font face="Courier">\1</font>', text)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)


def render_pdf(markdown: str, path: str) -> None:
    """Write the small Markdown subset used by the release notes (headings, lists, bold, code, <details>) as a PDF.

    Needs reportlab (pip install reportlab); only the release workflow and --pdf use it.
    """
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image, KeepTogether, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer

    class Doc(SimpleDocTemplate):
        """A document whose headings are also PDF bookmarks (the outline pane), next to the clickable contents list."""

        def afterFlowable(self, flowable):
            outline = getattr(flowable, "outline", None)
            if outline:
                key, text, level = outline
                self.canv.bookmarkPage(key)
                self.canv.addOutlineEntry(text, key, level, closed=False)

    base = getSampleStyleSheet()["BodyText"]
    body = ParagraphStyle("body", parent=base, fontSize=10.5, leading=15, alignment=TA_LEFT)
    h1 = ParagraphStyle("h1", parent=body, fontName="Helvetica-Bold", fontSize=20, leading=25, spaceAfter=10)
    h2 = ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=14, leading=18, spaceBefore=14, spaceAfter=5)
    h3 = ParagraphStyle("h3", parent=body, fontName="Helvetica-Bold", fontSize=11.5, leading=15, spaceBefore=8, spaceAfter=3)

    link = ParagraphStyle("link", parent=body, leftIndent=0, spaceAfter=2)

    heads, seen = [], {}
    for raw in markdown.splitlines():
        if m := re.match(r"(#{1,3}) (.*)", raw.rstrip()):
            slug = _slug(m.group(2))
            seen[slug] = seen.get(slug, 0) + 1
            heads.append((len(m.group(1)), m.group(2), slug if seen[slug] == 1 else f"{slug}-{seen[slug]}"))
    head_ids = iter(heads)

    def contents() -> list:
        """The clickable contents list: every heading after the title, each linking to its place in the document."""
        out = [Paragraph("Contents (click a title to jump to it)", h3)]
        for level, text, slug in heads[1:]:
            style = ParagraphStyle(f"toc{level}", parent=link, leftIndent=0 if level <= 2 else 16)
            out.append(Paragraph(f'<a href="#{slug}" color="#1a56db">{_inline(text)}</a>', style))
        return out + [Spacer(1, 6)]

    story: list = []
    items: list[str] = []
    ordered = False
    first = 1

    def flush() -> None:
        nonlocal items
        if items:
            story.append(ListFlowable([ListItem(Paragraph(_inline(t), body), leftIndent=18) for t in items],
                                      bulletType="1" if ordered else "bullet", bulletFormat="%s." if ordered else None, start=first if ordered else "•",
                                      leftIndent=18, bulletFontSize=10.5))
            story.append(Spacer(1, 4))
        items = []

    for raw in markdown.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if re.fullmatch(r"</?details>", stripped):
            flush()
        elif picture := PICTURE.fullmatch(stripped):
            flush()
            local = os.path.join(ROOT, picture.group(2))  # the release text links the tag's copy; use the same file from here
            if os.path.exists(local):
                width, height = ImageReader(local).getSize()
                scale = min(6.5 * inch / width, 3.6 * inch / height)
                story.append(KeepTogether([Image(local, width * scale, height * scale), Spacer(1, 8)]))
        elif summary := re.fullmatch(r"<summary>(.*)</summary>", stripped):
            flush()
            story.append(Paragraph(_inline(summary.group(1)), h3))
        elif heading := re.match(r"(#{1,3}) (.*)", line):
            flush()
            level, text, slug = next(head_ids)
            para = Paragraph(f'<a name="{slug}"/>' + _inline(text), {1: h1, 2: h2, 3: h3}[len(heading.group(1))])
            para.outline = (slug, text, 0 if level <= 2 else 1)
            story.append(para)
            if len(story) == 1 and len(heads) > 2:
                story.extend(contents())
        elif item := re.match(r"(\d+\.|-) (.*)", line):
            if items and ordered != item.group(1).endswith("."):
                flush()
            if not items:
                ordered = item.group(1).endswith(".")
                first = int(item.group(1)[:-1]) if ordered else 1  # a list resumes at its own number after a picture
            items.append(item.group(2))
        elif stripped and items and raw.startswith(" "):
            items[-1] += " " + stripped  # a wrapped list line
        elif stripped:
            flush()
            story.append(Paragraph(_inline(stripped), body))
        else:
            flush()
    flush()
    title = heads[0][1] if heads else "AI Assistant Connector"
    Doc(path, pagesize=letter, leftMargin=inch, rightMargin=inch, topMargin=0.9 * inch, bottomMargin=0.9 * inch,
        title=title, author="AI Assistant Connector").build(story)


def render_styled_pdf(markdown: str, path: str, callouts: bool = True) -> None:
    """A styled PDF (the quick start; with callouts=False also the full guide, pictures included): a title banner, tappable section buttons, a coloured bar per section
    with a link back to the top, numbered step badges and tinted notes. Same small Markdown subset as render_pdf."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Flowable, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    NAVY, BLUE, PALE, INK, GREY = (colors.HexColor(c) for c in ("#0f2a5f", "#1a56db", "#eaf1ff", "#1f2937", "#6b7280"))
    WIDTH = letter[0] - 1.6 * inch

    def wifi_icon() -> str:
        """A small wifi symbol (PNG in a temp folder) that stands in for "needs internet"."""
        import tempfile
        from PIL import Image, ImageDraw
        size = 96
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        blue = (26, 86, 219, 255)
        cx, cy = size // 2, int(size * 0.80)
        for r in (62, 42, 22):
            draw.arc([cx - r, cy - r, cx + r, cy + r], 225, 315, fill=blue, width=9)
        draw.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=blue)
        path = os.path.join(tempfile.mkdtemp(), "wifi.png")
        img.save(path)
        return path

    WIFI = wifi_icon()

    def inline(text: str) -> str:
        return _inline(text).replace("[wifi]", f'<img src="{WIFI}" width="11" height="11" valign="-1"/>')

    class Doc(SimpleDocTemplate):
        def afterFlowable(self, flowable):
            outline = getattr(flowable, "outline", None)
            if outline:
                key, text, level = outline
                self.canv.bookmarkPage(key)
                self.canv.addOutlineEntry(text, key, level, closed=False)

    class Badge(Flowable):
        """A blue circle with a step number."""
        def __init__(self, n):
            super().__init__()
            self.n, self.width, self.height = n, 22, 20

        def draw(self):
            self.canv.setFillColor(BLUE)
            self.canv.circle(11, 11, 10.5, stroke=0, fill=1)
            self.canv.setFillColor(colors.white)
            self.canv.setFont("Helvetica-Bold", 10.5 if self.n < 10 else 9)
            self.canv.drawCentredString(11, 7.4, str(self.n))

    base = getSampleStyleSheet()["BodyText"]
    body = ParagraphStyle("body", parent=base, fontName="Helvetica", fontSize=10, leading=13, textColor=INK, alignment=TA_LEFT)
    note = ParagraphStyle("note", parent=body, textColor=NAVY)
    title_style = ParagraphStyle("title", parent=body, fontName="Helvetica-Bold", fontSize=24, leading=28, textColor=colors.white)
    sub_style = ParagraphStyle("sub", parent=body, fontSize=11, leading=15, textColor=colors.HexColor("#cfe0ff"))
    sect_major = ParagraphStyle("sect_major", parent=body, fontName="Helvetica-Bold", fontSize=16, leading=20, textColor=colors.white)
    plain = ParagraphStyle("plain", parent=body, spaceAfter=5)
    sub_head = ParagraphStyle("sub_head", parent=body, fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=NAVY, spaceBefore=6, spaceAfter=3)
    sect = ParagraphStyle("sect", parent=body, fontName="Helvetica-Bold", fontSize=14, leading=18, textColor=NAVY)
    back = ParagraphStyle("back", parent=body, fontSize=8.5, leading=11, textColor=BLUE, alignment=2)
    button = ParagraphStyle("button", parent=body, fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=colors.white, alignment=TA_CENTER)

    heads, seen = [], {}
    for raw in markdown.splitlines():
        if m := re.match(r"(#{2,3}) (.*)", raw.rstrip()):
            slug = _slug(m.group(2))
            seen[slug] = seen.get(slug, 0) + 1
            heads.append((m.group(2), slug if seen[slug] == 1 else f"{slug}-{seen[slug]}"))
    head_ids = iter(heads)
    title_text = heads[0][0] if heads else "Quick start"

    def label(text):
        text = re.sub(r"^(Part \d):\s*", r"\1 ", text.replace("[wifi]", ""))
        return re.sub(r"\s*\(.*?\)", "", text).split(":")[0].replace("Match your deck with AnKing", "AnKing match").replace("If it doesn't work", "Help").strip()

    def banner(sub):
        cells = [[Paragraph(inline(title_text), title_style)]] + ([[Paragraph(inline(sub), sub_style)]] if sub else [])
        t = Table(cells, colWidths=[WIDTH])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), NAVY), ("LEFTPADDING", (0, 0), (-1, -1), 16), ("RIGHTPADDING", (0, 0), (-1, -1), 16),
                               ("TOPPADDING", (0, 0), (0, 0), 16), ("BOTTOMPADDING", (0, -1), (-1, -1), 16), ("BOTTOMPADDING", (0, 0), (0, -2), 2),
                               ("ROUNDEDCORNERS", [8, 8, 8, 8])]))
        return t

    def nav():
        links = [Paragraph(f'<a href="#{slug}" color="white">{inline(label(text))}</a>', button) for text, slug in heads[1:]]
        cols = 3
        rows = [links[i:i + cols] + [""] * (cols - len(links[i:i + cols])) for i in range(0, len(links), cols)]
        t = Table(rows, colWidths=[WIDTH / cols] * cols, rowHeights=[26] * len(rows))
        style = [("BACKGROUND", (0, 0), (-1, -1), colors.white), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                if cell != "":
                    style += [("BACKGROUND", (c, r), (c, r), BLUE), ("LINEABOVE", (c, r), (c, r), 3, colors.white), ("LINEBELOW", (c, r), (c, r), 3, colors.white),
                              ("LINEBEFORE", (c, r), (c, r), 3, colors.white), ("LINEAFTER", (c, r), (c, r), 3, colors.white), ("ROUNDEDCORNERS", [6, 6, 6, 6])]
        t.setStyle(TableStyle(style))
        return t

    def section(text, slug, major=False, outline_level=0):
        t = Table([[Paragraph(f'<a name="{slug}"/>' + inline(text), sect_major if major else sect),
                        Paragraph(f'<a href="#{head_ids_first}" color="{"#ffffff" if major else "#1a56db"}">Back to top</a>', back)]],
                  colWidths=[WIDTH - 80, 80])
        t.setStyle(TableStyle([("LINEBEFORE", (0, 0), (0, 0), 5, BLUE), ("BACKGROUND", (0, 0), (-1, -1), BLUE if major else PALE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("LEFTPADDING", (0, 0), (0, 0), 12), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        t.outline = (slug, text.replace("[wifi]", "").strip(), outline_level)
        return t

    def steps(items, ordered, first):
        rows = []
        for i, text in enumerate(items):
            mark = Badge(first + i) if ordered else Paragraph('<font color="#1a56db" size="14">&bull;</font>', body)
            rows.append([mark, Paragraph(inline(text), body)])
        t = Table(rows, colWidths=[30, WIDTH - 30])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
                               ("LEFTPADDING", (0, 0), (0, -1), 4), ("RIGHTPADDING", (0, 0), (0, -1), 4), ("LINEBELOW", (0, 0), (-1, -2), 0.4, colors.HexColor("#e5e7eb"))]))
        return t

    def callout(text):
        t = Table([[Paragraph(inline(text), note)]], colWidths=[WIDTH])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fff7e0")), ("LINEBEFORE", (0, 0), (0, 0), 4, colors.HexColor("#f59e0b")),
                               ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        return t

    head_ids_first = heads[0][1] if heads else "top"
    story, pending, items, ordered, first, before_first = [], [], [], False, 1, True
    seen_major = False

    def flush():
        nonlocal items
        if items:
            story.append(steps(items, ordered, first))
            story.append(Spacer(1, 2))
        items = []

    for raw in markdown.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if picture := PICTURE.fullmatch(stripped):
            flush()
            local = os.path.join(ROOT, picture.group(2))
            if os.path.exists(local):
                width, height = ImageReader(local).getSize()
                scale = min(WIDTH / width, 3.4 * inch / height)
                frame = Table([[Image(local, width * scale, height * scale)]], colWidths=[width * scale + 8])
                frame.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#c7d2e5")), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
                frame.hAlign = "CENTER"
                story += [frame, Spacer(1, 8)]
        elif summary := re.fullmatch(r"<summary>(.*)</summary>", stripped):
            flush()
            story.append(Paragraph(inline(summary.group(1)), sub_head))
        elif re.fullmatch(r"</?details>", stripped):
            flush()
        elif m := re.match(r"(#{2,3}) (.*)", line):
            flush()
            text, slug = next(head_ids)
            if before_first:
                before_first = False
                story.append(('<banner>', None))
                story.append(('<anchor>', slug))
            else:
                major = len(m.group(1)) == 2
                seen_major = seen_major or major
                story.append(Spacer(1, 10 if major else 7))
                story.append(section(text, slug, major, 1 if (seen_major and not major) else 0))
                story.append(Spacer(1, 3))
        elif item := re.match(r"(\d+\.|-) (.*)", line):
            if items and ordered != item.group(1).endswith("."):
                flush()
            if not items:
                ordered = item.group(1).endswith(".")
                first = int(item.group(1)[:-1]) if ordered else 1
            items.append(item.group(2))
        elif stripped and items and raw.startswith(" "):
            items[-1] += " " + stripped
        elif stripped:
            flush()
            story.append(Paragraph(inline(stripped), plain) if not callouts else callout(stripped) if not before_first else ('<intro>', stripped))
        else:
            flush()
    flush()
    # the title banner holds the first paragraph as its subtitle; the section buttons follow it
    out, intro = [], [s[1] for s in story if isinstance(s, tuple) and s[0] == '<intro>']
    for s in story:
        if isinstance(s, tuple):
            if s[0] == '<banner>':
                b = banner(" ".join(intro[:1]))
                b.outline = None
                out += [Paragraph(f'<a name="{head_ids_first}"/>', body), b, Spacer(1, 8), nav(), Spacer(1, 6)]
        else:
            out.append(s)
    # keep each section's bar with its steps (a section moves to the next page whole rather than splitting)
    from reportlab.platypus import KeepTogether
    grouped, group = [], None
    for f in out:
        if getattr(f, "outline", None):
            if group:
                grouped.append(KeepTogether(group))
            group = [f]
        elif group is not None:
            group.append(f)
            if not callouts and len(group) >= 3 and not isinstance(f, Spacer):
                grouped.append(KeepTogether(group))  # a heading always travels with the first lines under it
                group = None
        else:
            grouped.append(f)
    if group:
        grouped.append(KeepTogether(group))
    out = grouped

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(GREY)
        canvas.drawString(0.8 * inch, 0.5 * inch, title_text)
        canvas.drawRightString(letter[0] - 0.8 * inch, 0.5 * inch, f"Page {doc.page}")
        canvas.restoreState()

    Doc(path, pagesize=letter, leftMargin=0.8 * inch, rightMargin=0.8 * inch, topMargin=0.45 * inch, bottomMargin=0.7 * inch,
        title=title_text, author="AI Assistant Connector").build(out, onFirstPage=footer, onLaterPages=footer)


def changelog_section(version: str) -> str:
    text = read("CHANGELOG.md")
    match = re.search(rf"^## {re.escape(version)}\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not match or not match.group(1).strip():
        sys.exit(f"CHANGELOG.md has no section for {version}. Add a '## {version}' section before releasing.")
    return match.group(1).strip()


def dev_only_files(names) -> list[str]:
    """The names that are tests or other development-only files (they would only add bloat for users)."""
    return [n for n in names if DEV_ONLY.search(n.replace("\\", "/"))]


def build(version: str) -> list[str]:
    bad = dev_only_files(ADDON_FILES)
    if bad:
        sys.exit(f"Refusing to ship development-only files in the add-on: {', '.join(bad)}")
    os.makedirs(DIST, exist_ok=True)
    addon = os.path.join(DIST, "ai_assistant_connector.ankiaddon")
    with zipfile.ZipFile(addon, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ADDON_FILES:
            z.write(os.path.join(ROOT, name), name)
    with zipfile.ZipFile(addon) as z:  # belt and braces: check what actually went in
        bad = dev_only_files(z.namelist())
    if bad:
        os.remove(addon)
        sys.exit(f"The built add-on contains development-only files: {', '.join(bad)}")
    mcpb = os.path.join(DIST, "anki-plus.mcpb")
    with zipfile.ZipFile(mcpb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest(version), indent=2, ensure_ascii=False))
        z.writestr("README.md", EXT_README)
        z.write(os.path.join(ROOT, "assets", "icon.png"), "icon.png")
        z.write(os.path.join(ROOT, "LICENSE"), "LICENSE")
        for name in ("bridge.ps1", "bridge.sh"):
            z.write(os.path.join(ROOT, name), name)
    return [addon, mcpb]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--expect", help="Fail unless every file has this version (e.g. from the git tag).")
    parser.add_argument("--set-version", help="Write this version into every file before building.")
    parser.add_argument("--release-notes", metavar="FILE", help="Also write the GitHub release text to FILE.")
    parser.add_argument("--pictures-ref", metavar="COMMIT", help="Pin the release text's pictures to this commit instead of the version's tag (used when the notes of an existing release are refreshed).")
    parser.add_argument("--pdf", action="store_true", help=f"Also build dist/{PDF_NAME} and dist/{QS_PDF_NAME} (needs reportlab) and link them in the notes.")
    args = parser.parse_args()
    if args.set_version:
        if not SEMVER.fullmatch(args.set_version):
            sys.exit("Use X.Y.Z, e.g. 0.2.0")
        set_version(args.set_version)
    version = check_version(args.expect.lstrip("v") if args.expect else None)
    if args.release_notes:
        with open(args.release_notes, "w", encoding="utf-8") as f:
            f.write(release_notes(version, args.pdf, args.pictures_ref))
    paths = build(version)
    if args.pdf:
        pdf = os.path.join(DIST, PDF_NAME)
        render_styled_pdf(instructions_markdown(version), pdf, callouts=False)
        paths.append(pdf)
        quick = os.path.join(DIST, QS_PDF_NAME)
        render_styled_pdf(quick_start_markdown(version), quick)
        paths.append(quick)
    for path in paths:
        print(path)


if __name__ == "__main__":
    main()
