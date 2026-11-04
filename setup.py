"""The AIConnector menu in Anki's menu bar (next to Help, like AnkiHub's): point-and-click AI setup on any OS.

- Connection details...: shows this computer's own MCP URL and token, with ready-to-paste setup for apps
  that connect to an MCP server by URL, and a button to replace the token.
- Connect Claude Code...: adds anki-plus to ~/.claude.json.
- Connect ChatGPT (Codex)...: adds anki-plus to Codex's config.toml, which Codex in the ChatGPT desktop app
  reads. Like everything else here, it only works on this computer while Anki is open.

The Claude desktop app is connected by installing the anki-plus.mcpb extension instead.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys

from aqt import mw
from aqt.qt import QAction, QMenu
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
                   title="AI Assistant Connector"):
        return
    lines = []
    for name, path, entry in config_targets():
        try:
            status = register(path, entry)
        except Exception as e:  # noqa: BLE001 - shown to the user
            status = f"failed: {e}"
        lines.append(f"{name}: {status}")
    msg = "\n".join(lines) + "\n\nRestart Claude Code to load it. Keep Anki open while using it."
    if sys.platform == "darwin":
        msg += ("\n\nmacOS power saving: to save battery, macOS puts apps in the background to sleep (App Nap), "
                "which can make the assistant's Anki actions slow while Anki isn't the front window. If that happens, set "
                "\"macos_power_saving\" to false in Tools > Add-ons > AI Assistant Connector > Config. "
                "It applies immediately and your Mac can still sleep as usual.")
    showInfo(msg, title="AI Assistant Connector")


# ---------------------------------------------------------------- ChatGPT (Codex)

# The bridge waits up to 330 s for Anki; let Codex wait as long instead of its 60 s default.
CODEX_TOOL_TIMEOUT = 330
CODEX_STARTUP_TIMEOUT = 20


def codex_config_path() -> str:
    home = os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex")
    return os.path.join(home, "config.toml")


def _toml_str(value: str) -> str:
    if "'" not in value and "\n" not in value:
        return f"'{value}'"  # literal string: Windows backslashes need no escaping
    return json.dumps(value)  # a JSON string is also a valid TOML basic string


def codex_block() -> str:
    cmd = bridge_command()
    args = ", ".join(_toml_str(a) for a in cmd["args"])
    return (f"[mcp_servers.{SERVER_KEY}]\n"
            f"command = {_toml_str(cmd['command'])}\n"
            f"args = [{args}]\n"
            f"startup_timeout_sec = {CODEX_STARTUP_TIMEOUT}\n"
            f"tool_timeout_sec = {CODEX_TOOL_TIMEOUT}\n")


_HEADER = re.compile(r"^\s*\[")
_OURS = re.compile(rf"^\s*\[\s*mcp_servers\s*\.\s*(?:{re.escape(SERVER_KEY)}|\"{re.escape(SERVER_KEY)}\")\s*(?:\]|\.)")


def merge_codex_config(text: str) -> str:
    """Replace our [mcp_servers.anki-plus] table (and its sub-tables) or append it; leave the rest untouched."""
    lines = text.splitlines(keepends=True)
    out, skipping, inserted = [], False, False
    for line in lines:
        if _HEADER.match(line):
            if _OURS.match(line):
                if not inserted:
                    out.append(codex_block())
                    inserted = True
                skipping = True
                continue
            skipping = False
        if not skipping:
            out.append(line)
    merged = "".join(out)
    if not inserted:
        if merged and not merged.endswith("\n"):
            merged += "\n"
        merged += ("\n" if merged.strip() else "") + codex_block()
    return merged


def _valid_toml(text: str) -> bool:
    try:
        import tomllib  # Python 3.11+
    except ImportError:
        return True  # older Python: nothing to check with
    try:
        tomllib.loads(text)
        return True
    except tomllib.TOMLDecodeError:
        return False


def register_codex(path: str) -> str:
    text = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        if not _valid_toml(text):
            return "your existing config.toml has a syntax error, so it was left unchanged"
    merged = merge_codex_config(text)
    if merged == text:
        return "already connected"
    if not _valid_toml(merged):
        return "could not update config.toml safely, so it was left unchanged"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    backup = path + ".bak-anki"
    if text and not os.path.exists(backup):
        shutil.copyfile(path, backup)
    tmp = path + ".tmp-anki"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(merged)
    os.replace(tmp, path)
    return "connected"


def connect_chatgpt() -> None:
    path = codex_config_path()
    if not askUser("Connect Anki to ChatGPT now?\n\nThis adds Anki to Codex in the ChatGPT desktop app "
                   f"(its settings file: {path}). It works only on this computer, while Anki is open.",
                   title="AI Assistant Connector"):
        return
    try:
        status = register_codex(path)
    except Exception as e:  # noqa: BLE001 - shown to the user
        status = f"failed: {e}"
    msg = f"ChatGPT (Codex): {status}"
    if status == "connected" or status == "already connected":
        msg += ("\n\nRestart the ChatGPT desktop app, then use Codex there and ask it about your Anki "
                "collection. Keep Anki open while you do.")
    showInfo(msg, title="AI Assistant Connector")


# ---------------------------------------------------------------- connection details (direct URL)

def connection_snippets(url: str, token: str) -> dict[str, str]:
    """Setup text for apps that connect to the add-on's MCP server directly, filled in with this install's details."""
    header = f"Bearer {token}"
    return {
        "Claude Code": f'claude mcp add --transport http {SERVER_KEY} {url} --header "Authorization: {header}"',
        "ChatGPT (Codex)": (f"# Add to {codex_config_path()}\n"
                            f"[mcp_servers.{SERVER_KEY}]\n"
                            f"url = {_toml_str(url)}\n"
                            f"http_headers = {{ Authorization = {_toml_str(header)} }}\n"
                            f"tool_timeout_sec = {CODEX_TOOL_TIMEOUT}\n"),
        "Other MCP apps (JSON)": json.dumps({"mcpServers": {SERVER_KEY: {
            "type": "http", "url": url, "headers": {"Authorization": header}}}}, indent=2),
    }


def show_connection_details() -> None:
    from aqt.qt import (QApplication, QComboBox, QDialog, QGridLayout, QLabel, QLineEdit, QPlainTextEdit,
                        QPushButton)
    from aqt.utils import tooltip

    from . import server

    dialog = QDialog(mw)
    dialog.setWindowTitle("AIConnector: Connection details")
    grid = QGridLayout(dialog)
    intro = QLabel("Your own MCP connection to Anki. Most people don't need this: the Connect items in this "
                   "AIConnector menu set everything up. Use these details for apps that connect to an MCP server by URL.\n\n"
                   "Keep the token private: anyone with it can use Anki through this connection on this "
                   "computer. It only works on this computer, while Anki is open.")
    intro.setWordWrap(True)
    grid.addWidget(intro, 0, 0, 1, 3)

    def copy(text: str, what: str) -> None:
        QApplication.clipboard().setText(text)
        tooltip(f"{what} copied", parent=dialog)

    url_box = QLineEdit(server.connection_url())
    url_box.setReadOnly(True)
    token_box = QLineEdit(server.current_token())
    token_box.setReadOnly(True)
    token_box.setEchoMode(QLineEdit.EchoMode.Password)
    rows = (("URL", url_box), ("Token", token_box))
    for i, (label, box) in enumerate(rows, start=1):
        grid.addWidget(QLabel(label), i, 0)
        grid.addWidget(box, i, 1)
        button = QPushButton("Copy")
        button.clicked.connect(lambda _=False, b=box, l=label: copy(b.text(), l))
        grid.addWidget(button, i, 2)
    show = QPushButton("Show token")
    show.setCheckable(True)
    grid.addWidget(show, 3, 1)

    app_choice = QComboBox()
    snippet = QPlainTextEdit()
    snippet.setReadOnly(True)

    def setup_text(reveal: bool) -> str:
        token = server.current_token()
        texts = connection_snippets(server.connection_url(), token if reveal else "•" * 12)
        if app_choice.count() == 0:
            app_choice.addItems(list(texts))
        return texts[app_choice.currentText()]

    def refresh() -> None:
        # The token stays hidden here too until "Show token" is on; Copy always copies the real text.
        snippet.setPlainText(setup_text(show.isChecked()))

    def on_show(on: bool) -> None:
        token_box.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password)
        show.setText("Hide token" if on else "Show token")
        refresh()

    show.toggled.connect(on_show)
    app_choice.currentIndexChanged.connect(lambda _: refresh())
    grid.addWidget(QLabel("Setup for"), 4, 0)
    grid.addWidget(app_choice, 4, 1)
    copy_snippet = QPushButton("Copy")
    copy_snippet.clicked.connect(lambda: copy(setup_text(True), "Setup"))
    grid.addWidget(copy_snippet, 4, 2)
    grid.addWidget(snippet, 5, 0, 1, 3)

    def new_token() -> None:
        if not askUser("Replace your token?\n\nApps connected with the Connect menu items or the Claude "
                       "extension keep working. Apps you set up with the old token must be given the new one.",
                       parent=dialog, title="AIConnector"):
            return
        token_box.setText(server.rotate_token())
        refresh()
        tooltip("New token created; the old one no longer works", parent=dialog)

    rotate = QPushButton("New token...")
    rotate.clicked.connect(new_token)
    grid.addWidget(rotate, 6, 0)
    close = QPushButton("Close")
    close.clicked.connect(dialog.accept)
    grid.addWidget(close, 6, 2)
    refresh()
    dialog.resize(640, 460)
    dialog.exec()


MENU_TITLE = "AIConnector"


def add_menu() -> QMenu:
    """Add the AIConnector menu to Anki's menu bar, just before Help (where AnkiHub puts its own)."""
    existing = getattr(mw.form, "menuAIConnector", None)
    if existing is not None:
        return existing
    menu = QMenu(MENU_TITLE, mw)
    for item in (("Connection details...", show_connection_details), None,
                 ("Connect Claude Code...", connect), ("Connect ChatGPT (Codex)...", connect_chatgpt)):
        if item is None:
            menu.addSeparator()
            continue
        action = QAction(item[0], menu)
        action.triggered.connect(item[1])
        menu.addAction(action)
    help_menu = getattr(mw.form, "menuHelp", None)
    if help_menu is not None:
        mw.form.menubar.insertMenu(help_menu.menuAction(), menu)
    else:
        mw.form.menubar.addMenu(menu)
    mw.form.menuAIConnector = menu
    return menu
