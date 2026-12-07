"""Build both installers from the live add-on folder. Run inside Anki's Debug Console (Ctrl+Shift+;):
    BUILD_SCRIPT = r"path/to/build.py"; exec(open(BUILD_SCRIPT).read())

- ai_assistant_connector.ankiaddon : the Anki add-on (Tools > Add-ons > Install from file)
- anki-plus.mcpb            : the Claude desktop extension (double-click to install in Claude)
"""

import json
import os
import zipfile

from aqt import mw
from aqt.qt import QColor, QFont, QImage, QPainter, QRectF, Qt

VERSION = "0.3.0"
ADDON = os.path.join(mw.addonManager.addonsFolder(), "claude_anki_mcp")
OUT = os.path.dirname(os.path.abspath(BUILD_SCRIPT))  # noqa: F821 - set by the caller
SKIP = {"meta.json", "user_files", "__pycache__", "build.py", ".gitignore", "CHANGELOG.md"}


def build_ankiaddon() -> str:
    path = os.path.join(OUT, "ai_assistant_connector.ankiaddon")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(os.listdir(ADDON)):
            full = os.path.join(ADDON, name)
            if (name not in SKIP and os.path.isfile(full) and not name.endswith((".bak", ".tmp"))
                    and not name.startswith("test_") and not name.endswith("_test.py") and name != "conftest.py"):
                z.write(full, name)
        bundle = os.path.join(ADDON, "anking_bundle")  # the AnKing matcher used by anking_finder.py
        for name in sorted(os.listdir(bundle)):
            if (os.path.isfile(os.path.join(bundle, name)) and name.endswith((".py", ".gz", ".txt"))
                    and not name.startswith("test_") and not name.endswith("_test.py") and name != "conftest.py"):
                z.write(os.path.join(bundle, name), f"anking_bundle/{name}")
        heads = os.path.join(ADDON, "head_gestures_bundle")  # MediaPipe, for head_gestures.py (offline)
        for name in sorted(os.listdir(heads)):
            if os.path.isfile(os.path.join(heads, name)) and not name.endswith((".bak", ".tmp")):
                z.write(os.path.join(heads, name), f"head_gestures_bundle/{name}")
    return path


def make_icon(path: str) -> None:
    img = QImage(256, 256, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#2b5cab"))
    p.drawRoundedRect(QRectF(8, 8, 240, 240), 52, 52)
    p.setBrush(QColor("#d97757"))
    p.drawEllipse(QRectF(170, 30, 52, 52))
    p.setPen(QColor("white"))
    font = QFont("Arial")
    font.setPixelSize(150)
    font.setBold(True)
    p.setFont(font)
    p.drawText(QRectF(8, 18, 240, 240), Qt.AlignmentFlag.AlignCenter, "A")
    p.end()
    img.save(path, "PNG")


def first_sentence(text: str) -> str:
    end = text.find(". ")
    return text if end == -1 else text[: end + 1]


EXT_README = """# anki-plus (Claude desktop extension)

Lets Claude read and change your Anki collection: notes, cards, decks, note types, tags, media, scheduling,
statistics and Anki's own windows. FSRS settings and memory states are read-only. Raw Python / SQL writes are off
unless you enable them in the add-on's config.

This extension is only the Claude desktop app side. It needs the **AIConnector** Anki add-on
(ai_assistant_connector.ankiaddon). Anki must be open on this computer while you use it; nothing works without it.

If Anki is installed somewhere unusual, set the environment variable ANKI_MCP_ADDON_DIR to the add-on folder.
"""


def build_mcpb() -> str:
    import importlib

    tools = importlib.import_module(f"{os.path.basename(ADDON)}.tools").all_specs()
    manifest = {
        "manifest_version": "0.3",
        "name": "anki-plus",
        "display_name": "Anki (AIConnector)",
        "version": VERSION,
        "description": "Read/write control of your open Anki collection from Claude (FSRS read-only).",
        "long_description": (
            "Connects Claude to the Anki desktop app on this computer: search, add and edit notes; reschedule, "
            "suspend, flag and move cards; manage decks, deck options (FSRS read-only), note types, tags and "
            "media; and study statistics. FSRS settings and memory states are read-only, and raw Python / SQL "
            "writes are off unless enabled in the add-on config. Every change is one Anki undo step, and risky "
            "changes back up your collection first. Works only with Anki open on this computer.\n\nRequires the 'AIConnector' Anki "
            "add-on (ai_assistant_connector.ankiaddon). Keep Anki open while using it."),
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
        "tools": [{"name": t["name"], "description": first_sentence(t["description"])} for t in tools],
        "keywords": ["anki", "flashcards", "spaced repetition", "study"],
        "compatibility": {"platforms": ["win32", "darwin", "linux"]},
    }
    icon = os.path.join(OUT, "icon.png")
    make_icon(icon)
    path = os.path.join(OUT, "anki-plus.mcpb")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        z.writestr("README.md", EXT_README)
        z.write(icon, "icon.png")
        z.write(os.path.join(ADDON, "LICENSE"), "LICENSE")
        for name in ("bridge.ps1", "bridge.sh"):
            z.write(os.path.join(ADDON, name), name)
    os.remove(icon)
    return path


result = {"ankiaddon": build_ankiaddon(), "mcpb": build_mcpb()}
