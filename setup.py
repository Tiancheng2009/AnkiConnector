"""Tools > Connect Claude Code (MCP): registers the bridge with Claude Code on any OS.

The Claude desktop app is connected by installing the anki-plus.mcpb extension instead.
"""

from __future__ import annotations

import json
import os
import shutil
import sys

from aqt import mw
from aqt.qt import QAction
from aqt.utils import askUser, showInfo

SERVER_KEY = "anki-plus"
ADDON_DIR = os.path.dirname(os.path.abspath(__file__))


def bridge_command() -> dict:
    if sys.platform == "win32":
        return {"command": "powershell.exe",
                "args": ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(ADDON_DIR, "bridge.ps1")]}
    # Run through /bin/sh so the script needs no execute bit (zip installs drop it).
    return {"command": "/bin/sh", "args": [os.path.join(ADDON_DIR, "bridge.sh")]}


def config_targets() -> list[tuple[str, str, dict]]:
    home = os.path.expanduser("~")
    return [("Claude Code", os.path.join(home, ".claude.json"), {"type": "stdio", **bridge_command()})]


def register(path: str, entry: dict) -> str:
    """Add or update the anki-plus server in one Claude config file; returns a status line."""
    if not os.path.exists(path):
        if path.endswith(".claude.json") or not os.path.isdir(os.path.dirname(path)):
            return "not installed on this computer (skipped)"
        data: dict = {}
    else:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("mcpServers", {}).get(SERVER_KEY) == entry:
            return "already connected"
        backup = path + ".bak-anki"
        if not os.path.exists(backup):
            shutil.copyfile(path, backup)
    data.setdefault("mcpServers", {})[SERVER_KEY] = entry
    tmp = path + ".tmp-anki"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    return "connected"


def connect() -> None:
    if not askUser("Connect Anki to Claude Code now?\n\n(For the Claude desktop app, install the anki-plus.mcpb "
                   "extension instead: double-click it, or drag it into Claude's Settings > Extensions.)",
                   title="Claude MCP Server"):
        return
    lines = []
    for name, path, entry in config_targets():
        try:
            status = register(path, entry)
        except Exception as e:  # noqa: BLE001 - shown to the user
            status = f"failed: {e}"
        lines.append(f"{name}: {status}")
    msg = "\n".join(lines) + "\n\nRestart Claude Code to load it. Keep Anki open while using the connector."
    if sys.platform == "darwin":
        msg += ("\n\nmacOS power saving: to save battery, macOS puts apps in the background to sleep (App Nap), "
                "which can make Claude's Anki actions slow while Anki isn't the front window. If that happens, set "
                "\"macos_power_saving\" to false in Tools > Add-ons > Claude MCP Server > Config. "
                "It applies immediately and your Mac can still sleep as usual.")
    showInfo(msg, title="Claude MCP Server")


def add_menu() -> None:
    action = QAction("Connect Claude Code (MCP)...", mw)
    action.triggered.connect(connect)
    mw.form.menuTools.addAction(action)
