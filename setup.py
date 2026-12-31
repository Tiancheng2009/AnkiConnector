"""The AIConnector menu in Anki's menu bar (next to Help, like AnkiHub's), for people who aren't developers.

"Connect to AI...": turn on remote access, copy your own address into ChatGPT or Claude as a
custom connector, approve it in Anki, and see or remove connected apps. The Claude desktop app can also use the
anki-plus.mcpb extension instead, which works without the internet.

"Connection Status": one click, no questions; runs every check (diagnostics.py) and explains what to do.

"Find matching AnKing cards...": pick one of your own decks and find the AnKing Step 1 cards that fit it
(anking_finder.py).
"Filter AnKing subdeck by lectures...": pick an AnKing subdeck and your lecture PDFs and find its out-of-scope cards
(anking_scope.py).

The AI sidebar (sidebar.py) is not in this menu: like AnkiTerminator, it has its own submenu under Tools
(Tools > 🤖 AI sidebar) and an "AI" link in Anki's top toolbar.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from aqt import mw
from aqt.qt import QAction, QMenu

from . import diagnostics, remote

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


# Relay addresses that no longer work. Turning remote access on saves the whole config, relay_url included, and a
# saved value overrides config.json's default; so replace a saved old address with the current default.
RETIRED_RELAY_URLS = ("https://aiconnector-relay.tiancheng2009.workers.dev",)


def replace_retired_relay_url() -> bool:
    """True if the saved relay_url was a retired address and is now config.json's current one."""
    saved = str(_config().get("relay_url") or "").strip().rstrip("/")
    if saved not in RETIRED_RELAY_URLS:
        return False
    default = (mw.addonManager.addonConfigDefaults(ADDON_KEY) or {}).get("relay_url")
    if not default or default.strip().rstrip("/") in RETIRED_RELAY_URLS:
        return False
    _save_config(relay_url=default)
    return True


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
        return "off", OFF_MESSAGE
    if _client is None or _client.status == "off":
        return "connecting", "Starting..."
    if _client.status == "online":
        since = f" since {diagnostics.local_time(_client.connected_at)}" if _client.connected_at else ""
        return "online", f"Connected{since}. ChatGPT and Claude can reach your Anki while it's open."
    if _client.status == "error":
        return "error", _client.error
    return "connecting", _client.error or "Connecting..."


OFF_MESSAGE = ("Off. Tick the box above to get your private address, then paste it into Claude or ChatGPT "
               "(the steps appear here).")


def countdown_text(seconds_left: float) -> str:
    """The line under an Allow/Deny prompt saying when it answers Deny by itself."""
    s = max(0, int(seconds_left + 0.999))
    return f"No answer means Deny, automatically in {s // 60}:{s % 60:02d}."


def _start_countdown(box: Any, seconds: float) -> None:
    """Show (and tick down, once a second) how long until the prompt answers Deny by itself."""
    from aqt.qt import QTimer

    end = time.monotonic() + seconds
    timer = QTimer(box)
    timer.setInterval(1000)

    def tick() -> None:
        box.setInformativeText(countdown_text(end - time.monotonic()))

    timer.timeout.connect(tick)
    tick()
    timer.start()


def init() -> None:
    """Called once Anki's main window is ready."""
    remote.user_files_dir = _user_files
    remote.ask_approval = ask_approval
    remote.on_change = lambda: mw.taskman.run_on_main(_refresh_dialog)
    from . import server

    remote.handle_mcp = server.handle
    from . import tools

    tools.ask_change = ask_change
    try:
        replace_retired_relay_url()
    except Exception as e:  # noqa: BLE001 - never let this break Anki startup
        print(f"AI Assistant Connector: could not update the relay address: {e}")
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
                f"You can remove it later in AIConnector > Connect to AI.\n\n"
                f"Only allow this if you just added the connector in {name} yourself.")
    return ("Unknown app wants to use your Anki",
            f"An app at {host} (it calls itself \"{name}\") is asking to use your Anki.\n\n"
            f"This is NOT ChatGPT or Claude. Don't allow it unless you set it up yourself and trust it.")


_open_prompt: dict = {}   # the Allow/Deny prompt on screen now, if any (main thread only)


def ask_approval(name: str, host: str, known: bool) -> bool:
    """Ask the person at the computer; called from a background thread. No answer in time means Deny.

    The prompt is kept on top of other windows, because the person is usually looking at their browser when it
    appears. A newer sign-in attempt replaces a prompt that is still open: that older attempt was abandoned (the
    person clicked Connect again), so answering it would only fail the attempt they're actually waiting on."""
    from aqt.qt import QApplication, QMessageBox, Qt

    done, answer, mine = threading.Event(), {"allowed": False}, {}

    def finished(box, allow) -> None:
        answer["allowed"] = box.clickedButton() is allow
        if _open_prompt.get("box") is box:
            _open_prompt.clear()
        done.set()

    def show() -> None:
        old = _open_prompt.get("box")
        if old is not None:
            old.reject()                      # the older attempt gets Deny; its browser tab is no longer used
        title, text = approval_text(name, host, known)
        box = QMessageBox(QMessageBox.Icon.Question if known else QMessageBox.Icon.Warning, title, text,
                          parent=mw)
        allow = box.addButton("Allow", QMessageBox.ButtonRole.AcceptRole)
        deny = box.addButton("Deny", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(deny)
        box.setTextFormat(Qt.TextFormat.PlainText)   # the app chose its own name: never show it as HTML
        _start_countdown(box, remote.APPROVAL_WAIT)
        box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        box.finished.connect(lambda _result: finished(box, allow))
        _open_prompt["box"] = mine["box"] = box
        if mw.isMinimized():
            mw.showNormal()
        box.open()                            # not exec(): a second prompt mustn't nest inside the first
        box.raise_()
        box.activateWindow()
        QApplication.alert(mw)                # flash the taskbar/Dock icon in case the window can't come forward

    mw.taskman.run_on_main(show)
    if not done.wait(remote.APPROVAL_WAIT):
        def close() -> None:
            if mine.get("box") is not None and not done.is_set():
                mine["box"].reject()          # only this attempt's prompt, never a newer one
        mw.taskman.run_on_main(close)
        return False
    return answer["allowed"]


# ---------------------------------------------------------------- deleting cards / changing note types (shown in Anki)

def change_text(app: str, title: str, details: str, can_undo: bool) -> tuple[str, str]:
    """(window title, message) for the Allow/Deny prompt before a deletion or note type change."""
    message = f"{app} wants to {title}.\n\n" + (details + "\n\n" if details else "")
    message += ("You can undo this afterwards with Edit > Undo." if can_undo else "This can't be undone.")
    return f"Allow {app} to make this change?", message


def ask_change(app: str, title: str, details: str, can_undo: bool) -> bool:
    """Runs on Anki's main thread (inside the tool call). Deny is the default; no answer in time means Deny."""
    from aqt.qt import QMessageBox, Qt, QTimer

    from . import tools

    heading, message = change_text(app, title, details, can_undo)
    box = QMessageBox(QMessageBox.Icon.Warning, heading, message, parent=mw)
    # Names come from the collection: with a note type called "Cards <b>new</b>", Qt took the whole question for HTML: the
    # name lost its tags, and the lines saying what goes ran together.
    box.setTextFormat(Qt.TextFormat.PlainText)
    allow = box.addButton("Allow", QMessageBox.ButtonRole.AcceptRole)
    deny = box.addButton("Deny", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(deny)
    box.setEscapeButton(deny)
    _start_countdown(box, tools.ASK_TIMEOUT)
    QTimer.singleShot(int(tools.ASK_TIMEOUT * 1000), box.reject)
    mw.activateWindow()
    box.exec()
    return box.clickedButton() is allow


# ---------------------------------------------------------------- the window

STEPS_TITLE = "How to add your address to Claude or ChatGPT"
PRIVACY_TITLE = "What passes through the relay?"


def _fold_button(title: str, bold: bool = True) -> Any:
    """A flat heading that folds the section below it in and out (▸ closed, ▾ open); the caller shows the section.
    Drawn like the window's other headings (bold, no button frame or fill, even while open)."""
    from aqt.qt import QPushButton

    button = QPushButton(f"{title} ▸")
    button.setCheckable(True)
    button.setFlat(True)
    button.setAutoDefault(False)
    button.setStyleSheet("QPushButton { text-align: left; padding: 2px 0; border: none; background: transparent;"
                         + (" font-weight: bold;" if bold else "") + " }")
    button.toggled.connect(lambda on: button.setText(f"{title} {'▾' if on else '▸'}"))
    return button


PRIVACY = ("When this is on, what ChatGPT or Claude reads from your cards passes through the AIConnector relay on "
           "its way to them. The relay doesn't keep it. It's sent to OpenAI or Anthropic just like anything you "
           "type in a chat.")


def show_connect_window() -> None:
    from aqt.qt import (QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                        QVBoxLayout, QWidget)
    from aqt.utils import askUser, tooltip

    global _dialog
    dialog = QDialog(mw)
    dialog.setWindowTitle("AIConnector: Connect to AI")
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
    title_row = QHBoxLayout()
    title_row.addWidget(QLabel("<b>Your address</b>"))
    title_row.addStretch()
    new_address = QPushButton("Get a new address...")
    new_address.setToolTip("Stops your current address and gives you a new one. Connected apps are removed.")
    new_address.setAutoDefault(False)     # never the button Enter presses: it replaces the address
    title_row.addWidget(new_address)
    on_layout.addLayout(title_row)
    row = QHBoxLayout()
    address_box = QLineEdit()
    address_box.setReadOnly(True)
    row.addWidget(address_box)
    copy = QPushButton("Copy")
    copy.setAutoDefault(False)
    row.addWidget(copy)
    on_layout.addLayout(row)
    keeps = QLabel("This address stays the same, even after restarts or a lost connection: add it once, and Anki "
                   "reconnects by itself.")
    keeps.setWordWrap(True)
    keeps.setStyleSheet("color: gray")
    on_layout.addWidget(keeps)
    def fit() -> None:
        """Resize to the shown sections once Qt has laid out the wrapped text (sizing at once can clip it)."""
        from aqt.qt import QTimer

        def size() -> None:
            # adjustSize() stops at 2/3 of the screen's height, which clips the text once a few sections are
            # open: size to the content instead, up to the screen's usable height.
            screen = dialog.screen() or mw.screen()
            room = screen.availableGeometry().height() - 60 if screen is not None else 10_000
            layout.activate()
            want = (layout.totalHeightForWidth(dialog.width()) if layout.hasHeightForWidth()
                    else dialog.sizeHint().height())
            dialog.resize(dialog.width(), max(120, min(want, room)))

        size()
        QTimer.singleShot(0, size)

    # How to add the address: unfolded until an app is connected, then folded away under its heading (click to show).
    how = _fold_button(STEPS_TITLE)
    how.setObjectName("how_to_add")
    on_layout.addWidget(how)
    steps = []                           # one label per app, added straight to the window so each wraps properly
    for text in ("<b>For Claude:</b> Customize &gt; Connectors &gt; + Add &gt; Add custom connector. Paste your "
                 "address, click Continue, name it Anki, click Add.",
                 "<b>For ChatGPT:</b> Settings &gt; Apps (or Connectors) &gt; Create. Name it Anki, paste your address, "
                 "choose OAuth, click Create. Then turn Anki on from the tools menu in your chat.",
                 "<b>Then:</b> when Anki asks, click <b>Allow</b>."):
        line = QLabel(text)
        line.setWordWrap(True)
        line.setContentsMargins(14, 0, 0, 0)
        steps.append(line)
    exact = _fold_button("More help", bold=False)
    exact_text = QLabel("<b>Claude:</b> if no sign-in page opens, click Connect next to Anki in Customize &gt; "
                        "Connectors. Works on the website, desktop and phone apps.<br><br>"
                        "<b>ChatGPT:</b> don't see Create? Turn on Developer mode under Settings "
                        "&gt; Apps &gt; Advanced settings. In some versions Apps is called Connectors.<br><br>"
                        "Menus look different? Look for \"connector\" or \"custom MCP server\".")
    exact_text.setWordWrap(True)
    exact_text.setContentsMargins(14, 0, 0, 0)
    exact_text.setVisible(False)
    exact.setContentsMargins(14, 0, 0, 0)
    exact.setStyleSheet(exact.styleSheet().replace("padding: 2px 0", "padding: 2px 0 2px 14px"))
    exact.toggled.connect(lambda on: (exact_text.setVisible(on and how.isChecked()), fit()))
    for line in steps:
        on_layout.addWidget(line)
    on_layout.addWidget(exact)
    on_layout.addWidget(exact_text)

    def show_steps(on: bool) -> None:
        """Each step is its own widget in the window (a box around them would clip their wrapped text)."""
        for w in steps + [exact]:
            w.setVisible(on)
        exact_text.setVisible(on and exact.isChecked())
    how_state = {"chosen": None}          # None: follow the apps (open while none); True/False: the user's click

    def how_toggled(on: bool) -> None:
        show_steps(on)
        fit()
    how.toggled.connect(how_toggled)
    how.clicked.connect(lambda on: how_state.update(chosen=on))
    on_layout.addWidget(QLabel("<b>Connected apps</b>"))
    apps_slot = QVBoxLayout()           # holds one widget listing the apps; rebuilt on every refresh
    on_layout.addLayout(apps_slot)
    privacy_fold = _fold_button(PRIVACY_TITLE)
    privacy_fold.setObjectName("privacy")
    on_layout.addWidget(privacy_fold)
    privacy = QLabel(PRIVACY)
    privacy.setWordWrap(True)
    privacy.setStyleSheet("color: gray")
    privacy.setContentsMargins(14, 0, 0, 0)
    privacy.setVisible(False)
    privacy_fold.toggled.connect(lambda on: (privacy.setVisible(on), fit()))
    on_layout.addWidget(privacy)
    layout.addWidget(on_box)

    extension = QLabel("Using the Claude desktop app? You can also install the <b>anki-plus.mcpb</b> extension "
                       "instead, which works without the internet.")
    extension.setWordWrap(True)
    extension.setStyleSheet("color: gray")
    layout.addWidget(extension)
    close_row = QHBoxLayout()
    close_row.addStretch()
    close = QPushButton("Close")
    close.setAutoDefault(False)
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
        # Enter copies the address when there is one (the thing people came for), and closes the window otherwise.
        # Keyboard focus starts on Copy too, so a stray key never lands on "Get a new address...".
        has_address = on and bool(state.get("base"))
        copy.setDefault(has_address)
        close.setDefault(not has_address)
        (copy if has_address else switch).setFocus()
        while apps_slot.count():
            old = apps_slot.takeAt(0).widget()
            if old:
                old.hide()                   # hide at once; deleted on the next event loop pass
                old.deleteLater()
        holder = QWidget()
        apps_box = QVBoxLayout(holder)
        apps_box.setContentsMargins(0, 0, 0, 0)
        apps_slot.addWidget(holder)
        apps = remote.connected_apps()
        open_steps = how_state["chosen"] if how_state["chosen"] is not None else not apps
        how.setChecked(open_steps)
        show_steps(open_steps)
        if not apps:
            none = QLabel("None yet.")
            none.setStyleSheet("color: gray")
            apps_box.addWidget(none)
        for app in apps:
            line = QHBoxLayout()
            since = diagnostics.local_time(app["since"]) if app["since"] else ""
            line.addWidget(QLabel(f"{app['name']}" + (f"  <span style='color:gray'>since {since}</span>" if since else "")))
            line.addStretch()
            remove = QPushButton("Remove")
            remove.setAutoDefault(False)
            remove.clicked.connect(lambda _=False, a=app: (
                askUser(f"Remove {a['name']}? It will lose access to your Anki right away.", parent=dialog,
                        title="AIConnector") and remote.remove_app(a["client_id"])))
            line.addWidget(remove)
            apps_box.addLayout(line)
        holder.show()                    # filled first, then shown, so everything appears at once
        fit()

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
                mw.taskman.run_on_main(lambda: (start_remote(), update_menu(), refresh()))
            except Exception as e:  # noqa: BLE001 - shown to the user
                def failed(err: Exception = e) -> None:
                    _save_config(remote_access=False)
                    update_menu()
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
            update_menu()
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
    dialog.setFixedWidth(560)            # a fixed width keeps wrapped text from being clipped
    _dialog = dialog
    try:
        dialog.exec()
    finally:
        _dialog = None


def _refresh_dialog() -> None:
    if _dialog is not None:
        _dialog.refresh()


# ---------------------------------------------------------------- Connection Status

def _diagnostics_env() -> diagnostics.Env:
    from . import server

    def restart() -> None:
        if _client is not None:
            _client.stop()
        start_remote()

    return diagnostics.Env(
        config=_config, collection_open=lambda: mw.col is not None, call_mcp=server.handle, remote=remote,
        client=lambda: _client, restart_client=restart, http=_http(), local_url=server.connection_url,
        local_token=server.current_token, version=server.SERVER_VERSION)


ICONS = {diagnostics.OK: ("✓", "#2e7d32"), diagnostics.WARN: ("⚠", "#b26a00"), diagnostics.FAIL: ("✗", "#c62828"),
         diagnostics.SKIP: ("–", "gray")}


def show_check_window() -> None:
    """Runs every check straight away and shows the results; nothing to fill in."""
    import html as _html

    from aqt.qt import (QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout,
                        QWidget)
    from aqt.utils import tooltip

    dialog = QDialog(mw)
    dialog.setWindowTitle("AIConnector: Connection Status")
    layout = QVBoxLayout(dialog)
    headline = QLabel()
    headline.setWordWrap(True)
    headline.setStyleSheet("font-weight: bold; font-size: 14px")
    layout.addWidget(headline)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    holder = QWidget()
    rows = QVBoxLayout(holder)
    rows.addStretch()
    scroll.setWidget(holder)
    layout.addWidget(scroll)
    buttons = QHBoxLayout()
    again = QPushButton("Check again")
    copy = QPushButton("Copy report")
    close = QPushButton("Close")
    buttons.addWidget(again)
    buttons.addWidget(copy)
    buttons.addStretch()
    buttons.addWidget(close)
    layout.addLayout(buttons)
    close.clicked.connect(dialog.accept)
    found: list[diagnostics.Check] = []
    running = {"now": False}
    from . import server

    def add_row(check: diagnostics.Check) -> None:
        mark, colour = ICONS[check.status]
        text = (f"<span style='color:{colour};font-size:15px'>{mark}</span>&nbsp; <b>{_html.escape(check.title)}</b>"
                f"<br><span>{_html.escape(check.found)}</span>")
        if check.fix and check.status in (diagnostics.WARN, diagnostics.FAIL):
            text += f"<br><span style='color:{colour}'>What to do: {_html.escape(check.fix)}</span>"
        row = QLabel(text)
        row.setWordWrap(True)
        rows.insertWidget(rows.count() - 1, row)

    def finished() -> None:
        running["now"] = False
        headline.setText(diagnostics.summary(found))
        again.setEnabled(True)
        copy.setEnabled(True)

    def run() -> None:
        if running["now"]:
            return
        running["now"] = True
        found.clear()
        while rows.count() > 1:
            old = rows.takeAt(0).widget()
            if old:
                old.hide()                   # hide at once; deleted on the next event loop pass
                old.deleteLater()
        headline.setText("Checking everything... (this takes a few seconds)")
        again.setEnabled(False)
        copy.setEnabled(False)

        def progress(check: diagnostics.Check) -> None:
            found.append(check)
            mw.taskman.run_on_main(lambda c=check: add_row(c))

        def work() -> None:
            try:
                diagnostics.run_checks(_diagnostics_env(), progress)
            except Exception as e:  # noqa: BLE001 - the check itself must never crash Anki
                progress(diagnostics.Check(diagnostics.FAIL, "The check finished", f"The check stopped early "
                         f"({type(e).__name__}).", "Restart Anki and try again."))
            mw.taskman.run_on_main(finished)

        threading.Thread(target=work, name="aiconnector-check", daemon=True).start()

    def copy_report() -> None:
        QApplication.clipboard().setText(diagnostics.report(found, server.SERVER_VERSION))
        tooltip("Report copied (it contains no passwords or private addresses)", parent=dialog)

    again.clicked.connect(run)
    copy.clicked.connect(copy_report)
    dialog.resize(560, 560)
    run()
    dialog.exec()


# ---------------------------------------------------------------- the menu

_check_action: Any = None


def _show_anking_window() -> None:
    from . import anking_finder

    anking_finder.show_window()


# "Find matching AnKing cards" uses SapBERT in the cloud by default, so the menu item can only be clicked while this
# computer can reach that service (any internet connection: Wi-Fi or cable). Offline it stays in the menu, greyed out
# and saying it needs internet, so people can still find it. Checked in the background when the add-on starts and each
# time the AIConnector menu opens; the menu never waits for it.
ANKING_TITLE = "Find matching AnKing cards..."
ANKING_TITLE_OFFLINE = "Find matching AnKing cards... (needs internet)"
REVERT_TITLE = "Revert last AnKing subdeck move..."
REVERT_TITLE_NOTHING = "Revert last AnKing subdeck move (nothing to revert yet)"
_anking_action: Any = None
_online_check: threading.Thread | None = None


def _sapbert_address() -> tuple[str, int] | None:
    """(host, port) of the SapBERT service, or None when SapBERT isn't set up (then the finder matches offline and
    needs no internet, so its menu item is always shown)."""
    import urllib.parse

    config = _config()
    url = str(config.get("sapbert_url") or "").strip()
    if url.lower() == "relay":
        url = str(config.get("relay_url") or "").strip()
    if not url:
        return None
    parts = urllib.parse.urlsplit(url)
    if not parts.hostname:
        return None
    return parts.hostname, parts.port or (80 if parts.scheme == "http" else 443)


def _can_reach(address: tuple[str, int]) -> bool:
    """One TCP connection to the service, closed at once (nothing is sent). Tests replace this."""
    import socket

    try:
        with socket.create_connection(address, timeout=4):
            return True
    except OSError:
        return False


def _set_anking_online(online: bool) -> None:
    if _anking_action is None:
        return
    _anking_action.setVisible(True)
    _anking_action.setEnabled(online)
    _anking_action.setText(ANKING_TITLE if online else ANKING_TITLE_OFFLINE)
    _anking_action.setToolTip("" if online else "Connect to the internet, then open this menu again.")


def _apply_online_check(address: tuple[str, int], online: bool) -> None:
    """Show a finished check's result, unless the SapBERT setting changed while it ran (then it's stale: a check of
    an address no longer used, e.g. SapBERT was switched off, must not grey the item out)."""
    current = _sapbert_address()
    if current is None:
        _set_anking_online(True)
    elif current == address:
        _set_anking_online(online)


def check_online() -> None:
    """Update the Find matching AnKing cards menu item to whether SapBERT can be reached (in the background)."""
    global _online_check
    address = _sapbert_address()
    if address is None:
        _set_anking_online(True)
        return
    if _online_check is not None and _online_check.is_alive():
        return

    def work() -> None:
        online = _can_reach(address)
        mw.taskman.run_on_main(lambda: _apply_online_check(address, online))

    _online_check = threading.Thread(target=work, name="aiconnector-online-check", daemon=True)
    _online_check.start()


def _show_scope_window() -> None:
    from . import anking_scope

    anking_scope.show_window()


SCOPE_TITLE = "Filter AnKing subdeck by lectures..."


def _revert_anking_move() -> None:
    from . import anking_finder

    anking_finder.revert_last_move()


def _update_revert_action(action: Any) -> None:
    """Only clickable when there is a Move to subdeck to revert (checked each time the menu opens)."""
    try:
        from . import anking_finder

        can = anking_finder.can_revert()
    except Exception:  # noqa: BLE001 - leave it clickable; it says so if there is nothing to revert
        can = True
    action.setEnabled(can)
    action.setText(REVERT_TITLE if can else REVERT_TITLE_NOTHING)   # a greyed-out item says why


def update_menu() -> None:
    """"Connection Status" is always in the menu, so people can find it before switching access on: with access off
    it says so and how to switch it on."""
    if _check_action is not None:
        _check_action.setVisible(True)


def add_menu() -> QMenu:
    """Add the AIConnector menu to Anki's menu bar, just before Help (where AnkiHub puts its own)."""
    existing = getattr(mw.form, "menuAIConnector", None)
    if existing is not None:
        return existing
    menu = QMenu(MENU_TITLE, mw)
    menu.setToolTipsVisible(True)         # Qt menus hide tooltips unless asked; ours explain greyed-out items
    global _check_action
    connect_action = QAction("Connect to AI...", menu)
    connect_action.triggered.connect(show_connect_window)
    menu.addAction(connect_action)
    _check_action = QAction("Connection Status", menu)
    _check_action.triggered.connect(show_check_window)
    menu.addAction(_check_action)
    menu.addSeparator()
    global _anking_action
    anking_action = QAction(ANKING_TITLE, menu)
    anking_action.triggered.connect(_show_anking_window)
    menu.addAction(anking_action)
    _anking_action = anking_action
    menu.aboutToShow.connect(check_online)
    revert_action = QAction(REVERT_TITLE, menu)
    revert_action.setToolTip("Put the AnKing cards back where they were before the last Move to subdeck")
    revert_action.triggered.connect(_revert_anking_move)
    menu.addAction(revert_action)
    menu.aboutToShow.connect(lambda: _update_revert_action(revert_action))
    menu.addSeparator()   # its own feature: kept apart from Find matching AnKing cards and its Revert
    scope_action = QAction(SCOPE_TITLE, menu)
    scope_action.setToolTip("Find the cards in an AnKing subdeck that go beyond your lecture PDFs, or that the PDFs "
                            "label as not assessed")
    scope_action.triggered.connect(_show_scope_window)
    menu.addAction(scope_action)
    update_menu()
    check_online()
    help_menu = getattr(mw.form, "menuHelp", None)
    if help_menu is not None:
        mw.form.menubar.insertMenu(help_menu.menuAction(), menu)
    else:
        mw.form.menubar.addMenu(menu)
    mw.form.menuAIConnector = menu
    return menu
