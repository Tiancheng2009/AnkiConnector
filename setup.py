"""The AIConnector menu in Anki's menu bar (next to Help, like AnkiHub's), for people who aren't developers.

One item, "Connect ChatGPT or Claude...": turn on remote access, copy your own address into ChatGPT or Claude as a
custom connector, approve it in Anki, and see or remove connected apps. The Claude desktop app can also use the
anki-plus.mcpb extension instead, which works without the internet.
"""

from __future__ import annotations

import datetime
import threading
from typing import Any

from aqt import mw
from aqt.qt import QAction, QMenu

from . import remote

MENU_TITLE = "AIConnector"
ADDON_KEY = __name__.split(".")[0]

_client: remote.RelayClient | None = None
_dialog: Any = None


# ---------------------------------------------------------------- settings

def _config() -> dict:
    return mw.addonManager.getConfig(ADDON_KEY) or {}


def _save_config(**changes: Any) -> None:
    config = _config()
    config.update(changes)
    mw.addonManager.writeConfig(ADDON_KEY, config)


def relay_url() -> str:
    return str(_config().get("relay_url") or "").strip().rstrip("/")


def remote_on() -> bool:
    return _config().get("remote_access") is True


# ---------------------------------------------------------------- background connection

def _http() -> Any:
    import requests  # bundled with Anki

    session = requests.Session()
    session.headers["User-Agent"] = "AIConnector-Anki"
    return session


def start_remote() -> None:
    """Start the background connection if remote access is on and this install has an address."""
    global _client
    if not remote_on() or not remote.load_state().get("base"):
        return
    if _client is None:
        _client = remote.RelayClient(_http())
    _client.start()


def stop_remote() -> None:
    if _client is not None:
        _client.stop()


def status() -> tuple[str, str]:
    """(status, message) for the window."""
    if not remote_on():
        return "off", "Off"
    if _client is None or _client.status == "off":
        return "connecting", "Starting..."
    if _client.status == "online":
        return "online", "On: ChatGPT and Claude can reach your Anki while it's open."
    if _client.status == "error":
        return "error", _client.error
    return "connecting", _client.error or "Connecting..."


def init() -> None:
    """Called once Anki's main window is ready."""
    remote.user_files_dir = _user_files
    remote.ask_approval = ask_approval
    remote.on_change = lambda: mw.taskman.run_on_main(_refresh_dialog)
    from . import server

    remote.handle_mcp = server.handle
    add_menu()
    start_remote()


def _user_files() -> str:
    from . import server

    return server.user_files()


# ---------------------------------------------------------------- approving a new app (shown in Anki)

def approval_text(name: str, host: str, known: bool) -> tuple[str, str]:
    """(title, message) for the Allow/Deny prompt."""
    if known:
        return (f"Allow {name} to use your Anki?",
                f"{name} ({host}) is asking to use your Anki.\n\n"
                f"It will be able to read your cards and make changes, within your AIConnector settings. "
                f"You can remove it later in AIConnector > Connect ChatGPT or Claude.\n\n"
                f"Only allow this if you just added the connector in {name} yourself.")
    return ("Unknown app wants to use your Anki",
            f"An app at {host} (it calls itself \"{name}\") is asking to use your Anki.\n\n"
            f"This is NOT ChatGPT or Claude. Don't allow it unless you set it up yourself and trust it.")


def ask_approval(name: str, host: str, known: bool) -> bool:
    """Ask the person at the computer; called from a background thread. No answer in time means Deny."""
    from aqt.qt import QMessageBox

    done, answer, box_ref = threading.Event(), {"allowed": False}, {}

    def show() -> None:
        title, text = approval_text(name, host, known)
        box = QMessageBox(QMessageBox.Icon.Question if known else QMessageBox.Icon.Warning, title, text,
                          parent=mw)
        allow = box.addButton("Allow", QMessageBox.ButtonRole.AcceptRole)
        deny = box.addButton("Deny", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(deny)
        box_ref["box"] = box
        mw.activateWindow()
        box.exec()
        answer["allowed"] = box.clickedButton() is allow
        done.set()

    mw.taskman.run_on_main(show)
    if not done.wait(remote.APPROVAL_WAIT):
        mw.taskman.run_on_main(lambda: box_ref.get("box") and box_ref["box"].reject())
        return False
    return answer["allowed"]


# ---------------------------------------------------------------- the window

PRIVACY = ("When this is on, what ChatGPT or Claude reads from your cards passes through the AIConnector relay on "
           "its way to them. The relay doesn't keep it. It's sent to OpenAI or Anthropic just like anything you "
           "type in a chat.")


def show_connect_window() -> None:
    from aqt.qt import (QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                        QVBoxLayout, QWidget)
    from aqt.utils import askUser, tooltip

    global _dialog
    dialog = QDialog(mw)
    dialog.setWindowTitle("AIConnector: Connect ChatGPT or Claude")
    layout = QVBoxLayout(dialog)

    switch = QCheckBox("Let my ChatGPT and Claude chats use Anki")
    switch.setChecked(remote_on())
    layout.addWidget(switch)
    status_label = QLabel()
    status_label.setWordWrap(True)
    layout.addWidget(status_label)

    on_box = QWidget()
    on_layout = QVBoxLayout(on_box)
    on_layout.setContentsMargins(0, 0, 0, 0)
    on_layout.addWidget(QLabel("<b>Your address</b>"))
    row = QHBoxLayout()
    address_box = QLineEdit()
    address_box.setReadOnly(True)
    row.addWidget(address_box)
    copy = QPushButton("Copy")
    row.addWidget(copy)
    on_layout.addLayout(row)
    steps = QLabel("<b>To connect:</b><ol style='margin-left:-20px'>"
                   "<li>In ChatGPT or Claude, open Settings and add a <b>custom connector</b>.</li>"
                   "<li>Paste your address.</li>"
                   "<li>Anki will ask you to <b>Allow</b> it. Click Allow.</li></ol>")
    steps.setWordWrap(True)
    on_layout.addWidget(steps)
    on_layout.addWidget(QLabel("<b>Connected apps</b>"))
    apps_slot = QVBoxLayout()           # holds one widget listing the apps; rebuilt on every refresh
    on_layout.addLayout(apps_slot)
    privacy = QLabel(PRIVACY)
    privacy.setWordWrap(True)
    privacy.setStyleSheet("color: gray")
    on_layout.addWidget(privacy)
    new_address = QPushButton("Get a new address...")
    new_address.setFlat(True)
    new_address.setStyleSheet("text-align: left; padding: 2px 0; color: gray")
    on_layout.addWidget(new_address)
    layout.addWidget(on_box)

    extension = QLabel("Using the Claude desktop app? You can also install the <b>anki-plus.mcpb</b> extension "
                       "instead, which works without the internet.")
    extension.setWordWrap(True)
    extension.setStyleSheet("color: gray")
    layout.addWidget(extension)
    close_row = QHBoxLayout()
    close_row.addStretch()
    close = QPushButton("Close")
    close.clicked.connect(dialog.accept)
    close_row.addWidget(close)
    layout.addLayout(close_row)

    def refresh() -> None:
        state = remote.load_state()
        on = remote_on()
        if switch.isChecked() != on:
            switch.blockSignals(True)
            switch.setChecked(on)
            switch.blockSignals(False)
        _, message = status()
        status_label.setText(message)
        address_box.setText(remote.address(state) or "")
        address_box.setCursorPosition(0)   # show the start of the address
        on_box.setVisible(on and bool(state.get("base")))
        while apps_slot.count():
            old = apps_slot.takeAt(0).widget()
            if old:
                old.deleteLater()
        holder = QWidget()
        apps_box = QVBoxLayout(holder)
        apps_box.setContentsMargins(0, 0, 0, 0)
        apps_slot.addWidget(holder)
        apps = remote.connected_apps()
        if not apps:
            none = QLabel("None yet.")
            none.setStyleSheet("color: gray")
            apps_box.addWidget(none)
        for app in apps:
            line = QHBoxLayout()
            since = datetime.date.fromtimestamp(app["since"]).strftime("%b %d, %Y") if app["since"] else ""
            line.addWidget(QLabel(f"{app['name']}" + (f"  <span style='color:gray'>since {since}</span>" if since else "")))
            line.addStretch()
            remove = QPushButton("Remove")
            remove.clicked.connect(lambda _=False, a=app: (
                askUser(f"Remove {a['name']}? It will lose access to your Anki right away.", parent=dialog,
                        title="AIConnector") and remote.remove_app(a["client_id"])))
            line.addWidget(remove)
            apps_box.addLayout(line)
        dialog.adjustSize()

    def turn_on() -> None:
        url = relay_url()
        if not url:
            switch.setChecked(False)
            status_label.setText("Remote access isn't available in this version (no relay is set up).")
            return
        _save_config(remote_access=True)
        status_label.setText("Getting your address...")

        def work() -> None:
            try:
                remote.register(url, _http())
                mw.taskman.run_on_main(lambda: (start_remote(), refresh()))
            except Exception as e:  # noqa: BLE001 - shown to the user
                def failed(err: Exception = e) -> None:
                    _save_config(remote_access=False)
                    refresh()
                    status_label.setText(f"Couldn't turn it on: {err}")
                mw.taskman.run_on_main(failed)

        threading.Thread(target=work, daemon=True).start()

    def toggled(on: bool) -> None:
        if on:
            turn_on()
        else:
            _save_config(remote_access=False)
            stop_remote()
            refresh()

    def copy_address() -> None:
        QApplication.clipboard().setText(address_box.text())
        tooltip("Address copied", parent=dialog)

    def get_new_address() -> None:
        if not askUser("Get a new address?\n\nYour current address stops working, and every connected app is "
                       "removed. You'll need to add the new address in ChatGPT or Claude again.",
                       parent=dialog, title="AIConnector"):
            return
        stop_remote()
        remote.forget_everything()
        turn_on()

    switch.toggled.connect(toggled)
    copy.clicked.connect(copy_address)
    new_address.clicked.connect(get_new_address)
    dialog.refresh = refresh
    refresh()
    dialog.setMinimumWidth(500)
    _dialog = dialog
    try:
        dialog.exec()
    finally:
        _dialog = None


def _refresh_dialog() -> None:
    if _dialog is not None:
        _dialog.refresh()


# ---------------------------------------------------------------- the menu

def add_menu() -> QMenu:
    """Add the AIConnector menu to Anki's menu bar, just before Help (where AnkiHub puts its own)."""
    existing = getattr(mw.form, "menuAIConnector", None)
    if existing is not None:
        return existing
    menu = QMenu(MENU_TITLE, mw)
    action = QAction("Connect ChatGPT or Claude...", menu)
    action.triggered.connect(show_connect_window)
    menu.addAction(action)
    help_menu = getattr(mw.form, "menuHelp", None)
    if help_menu is not None:
        mw.form.menubar.insertMenu(help_menu.menuAction(), menu)
    else:
        mw.form.menubar.addMenu(menu)
    mw.form.menuAIConnector = menu
    return menu
