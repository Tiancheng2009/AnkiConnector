"""Build the release files without Anki: ai_assistant_connector.ankiaddon and anki-plus.mcpb.

    python scripts/package.py                    # build into dist/
    python scripts/package.py --expect 0.2.0     # also fail unless every file says version 0.2.0
    python scripts/package.py --set-version 0.2.0  # bump the version everywhere, then build
    python scripts/package.py --release-notes notes.md  # also write the GitHub release text
    python scripts/package.py --pdf              # also build the instructions PDF (needs: pip install reportlab)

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
ADDON_FILES = ["LICENSE", "README.md", "__init__.py", "appnap.py", "diagnostics.py", "bridge.ps1", "bridge.sh", "config.json", "config.md",
               "manifest.json", "remote.py", "server.py", "setup.py", "tools.py", "anking_finder.py", "anking_concept.py", "anking_embed.py",
               "sidebar.py", "sidebar_sites.py", "sidebar_sites.json", "sidebar_paste.js", "card_visible.js", "card_front.py",
               "sapbert_client.py",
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

EXT_README = """# anki-plus (Claude desktop extension)

Lets Claude read and change your Anki collection: notes, cards, decks, note types, tags, media, scheduling,
statistics and Anki's own windows. FSRS settings and memory states are read-only. Raw Python / SQL writes are off
unless you enable them in the add-on's config.

This extension is only the Claude desktop app side. It needs the **AI Assistant Connector** Anki add-on
(ai_assistant_connector.ankiaddon). Anki must be open on this computer while you use it; nothing works without it.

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
        "display_name": "Anki (anki-plus)",
        "version": version,
        "description": "Read/write control of your open Anki collection from Claude (FSRS read-only).",
        "long_description": (
            "Connects Claude to the Anki desktop app on this computer: search, add and edit notes; reschedule, "
            "suspend, flag and move cards; manage decks, deck options (FSRS read-only), note types, tags and "
            "media; and study statistics. FSRS settings and memory states are read-only, and raw Python / SQL "
            "writes are off unless enabled in the add-on config. Every change is one Anki undo step, and risky "
            "changes back up your collection first. Works only with Anki open on this computer.\n\nRequires "
            "the 'AI Assistant Connector' Anki add-on (ai_assistant_connector.ankiaddon). Keep Anki open while using it."),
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

### First, in Anki

1. **Install:** **Tools > Add-ons > Install from file...**, pick **ai_assistant_connector.ankiaddon**, then restart
   Anki.
2. **Turn on:** **AIConnector > Connect to AI...**, tick the switch, and click **Copy** to copy your
   address.

### Then, for Claude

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

### Or, for ChatGPT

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

### Good to know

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

You can ignore the "Source code" downloads; GitHub adds them to every release.
{pdf_line}
## Is it safe?

- **Off until you turn it on,** and it only works while Anki is open.
- **You approve every app in Anki.** Anki shows the app's real web address and warns you if it isn't ChatGPT or
  Claude. Remove an app at any time.
- **You approve deleting cards and changing note types.** Anki shows exactly what would happen and waits for you
  to click **Allow**.
- **You can undo its changes.** Each change is one step in **Edit > Undo**, and Anki backs up your cards before
  big changes.
- **Your study schedule is protected.** The assistant can read your FSRS settings but can't change them.
- **Risky powers are off.** Running code and editing the database directly stay off unless you turn them on.
- **What leaves your computer:** cards the assistant reads go to OpenAI or Anthropic so it can answer you, passing
  through the AIConnector relay, which doesn't keep them.

## What's new in {version}

{changes}
"""


PDF_NAME = "AI-Assistant-Connector-instructions.pdf"
PDF_LINE = f"\nPrefer paper or a second screen? Download **{PDF_NAME}**: these same instructions as a PDF.\n"


def instructions_markdown(version: str) -> str:
    """The install / connect / safety part of the release notes (everything before "What's new"), as Markdown."""
    text = RELEASE_NOTES.split("## What's new")[0].format(version=version, changes="", pdf_line="")
    return text.replace("## Download", f"## AI Assistant Connector {version}: instructions", 1).strip() + "\n"


def _inline(text: str) -> str:
    """Markdown bold / code to ReportLab's mini-HTML (everything else is escaped)."""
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
    from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer

    base = getSampleStyleSheet()["BodyText"]
    body = ParagraphStyle("body", parent=base, fontSize=10.5, leading=15, alignment=TA_LEFT)
    h1 = ParagraphStyle("h1", parent=body, fontName="Helvetica-Bold", fontSize=20, leading=25, spaceAfter=10)
    h2 = ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=14, leading=18, spaceBefore=14, spaceAfter=5)
    h3 = ParagraphStyle("h3", parent=body, fontName="Helvetica-Bold", fontSize=11.5, leading=15, spaceBefore=8, spaceAfter=3)

    story: list = []
    items: list[str] = []
    ordered = False

    def flush() -> None:
        nonlocal items
        if items:
            story.append(ListFlowable([ListItem(Paragraph(_inline(t), body), leftIndent=18) for t in items],
                                      bulletType="1" if ordered else "bullet", bulletFormat="%s." if ordered else None, start=1 if ordered else "•",
                                      leftIndent=18, bulletFontSize=10.5))
            story.append(Spacer(1, 4))
        items = []

    for raw in markdown.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if re.fullmatch(r"</?details>", stripped):
            flush()
        elif summary := re.fullmatch(r"<summary>(.*)</summary>", stripped):
            flush()
            story.append(Paragraph(_inline(summary.group(1)), h3))
        elif heading := re.match(r"(#{1,3}) (.*)", line):
            flush()
            story.append(Paragraph(_inline(heading.group(2)), {1: h1, 2: h2, 3: h3}[len(heading.group(1))]))
        elif item := re.match(r"(\d+\.|-) (.*)", line):
            if items and ordered != item.group(1).endswith("."):
                flush()
            ordered = item.group(1).endswith(".")
            items.append(item.group(2))
        elif stripped and items and raw.startswith(" "):
            items[-1] += " " + stripped  # a wrapped list line
        elif stripped:
            flush()
            story.append(Paragraph(_inline(stripped), body))
        else:
            flush()
    flush()
    SimpleDocTemplate(path, pagesize=letter, leftMargin=inch, rightMargin=inch, topMargin=0.9 * inch, bottomMargin=0.9 * inch,
                      title="AI Assistant Connector: instructions", author="AI Assistant Connector").build(story)


def changelog_section(version: str) -> str:
    text = read("CHANGELOG.md")
    match = re.search(rf"^## {re.escape(version)}\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not match or not match.group(1).strip():
        sys.exit(f"CHANGELOG.md has no section for {version}. Add a '## {version}' section before releasing.")
    return match.group(1).strip()


def build(version: str) -> list[str]:
    os.makedirs(DIST, exist_ok=True)
    addon = os.path.join(DIST, "ai_assistant_connector.ankiaddon")
    with zipfile.ZipFile(addon, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ADDON_FILES:
            z.write(os.path.join(ROOT, name), name)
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
    parser.add_argument("--pdf", action="store_true", help=f"Also build dist/{PDF_NAME} (needs reportlab) and link it in the notes.")
    args = parser.parse_args()
    if args.set_version:
        if not SEMVER.fullmatch(args.set_version):
            sys.exit("Use X.Y.Z, e.g. 0.2.0")
        set_version(args.set_version)
    version = check_version(args.expect.lstrip("v") if args.expect else None)
    if args.release_notes:
        with open(args.release_notes, "w", encoding="utf-8") as f:
            f.write(RELEASE_NOTES.format(version=version, changes=changelog_section(version),
                                         pdf_line=PDF_LINE if args.pdf else ""))
    paths = build(version)
    if args.pdf:
        pdf = os.path.join(DIST, PDF_NAME)
        render_pdf(instructions_markdown(version), pdf)
        paths.append(pdf)
    for path in paths:
        print(path)


if __name__ == "__main__":
    main()
