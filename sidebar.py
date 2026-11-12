"""The AI sidebar: ChatGPT, Claude or Gemini in a panel beside the reviewer, opened by a "Search card" button in
the review screen's bottom bar (next to Edit). The button opens the panel, puts the front of the current card (text
and images) into the chat and sends it. No API key: the user signs in to the chat site inside the panel once, and
stays signed in.

- The panel is only the chat site itself, so it looks and works like the normal chat. Which AI, the text put before
  the card, and whether the panel opens on its own are chosen in AIConnector > AI sidebar settings....
- The card goes in like the user pasting by hand: it goes onto the clipboard, the chat box is focused, and Qt
  WebEngine pastes it, so the site handles it as an ordinary paste (images included). The user's clipboard is put
  back afterwards. If the text didn't land, sidebar_paste.js types it in instead. Then Enter is pressed in the box,
  as a person would (retrying while images upload), with the site's send button as a fallback.
- The chat box is found with the selectors in sidebar_sites.json, which a daily check keeps up to date as the sites
  change (see sidebar_sites.py). If they stop matching, the most likely text box on the page is used meanwhile.

Nothing here loads Qt WebEngine until the panel is first opened.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Callable

from aqt import gui_hooks, mw
from aqt.qt import (QAction, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDockWidget, QEvent,
                    QImage, QKeyEvent, QKeySequence, QLabel, QLineEdit, QMimeData, QTimer, Qt, QVBoxLayout, QWidget)

from . import card_front, sidebar_sites

ADDON_KEY = __name__.split(".")[0]
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PROMPT = "Help me understand this Anki flashcard:"
DEFAULT_SHORTCUT = "Ctrl+Shift+K"  # unused by Anki (tests/test_sidebar.py checks Anki's own shortcuts)
PYCMD = "aiconnector:search_card"
PASTE_DELAY_MS = 500   # time for the page to take a paste before the next step
IMAGE_DELAY_MS = 900   # images take longer: the site reads and uploads them
FIND_TRIES = 16        # a just-opened page needs a few seconds before its chat box exists
SEND_TRIES = 20        # Enter is retried about once a second while images upload

_dock: Any = None
_sites: dict | None = None
_menu_actions: dict[str, QAction] = {}


# ---------------------------------------------------------------- settings

def _config() -> dict:
    return mw.addonManager.getConfig(ADDON_KEY) or {}


def _save_config(**changes: Any) -> None:
    config = _config()
    config.update(changes)
    mw.addonManager.writeConfig(ADDON_KEY, config)


def chosen_site() -> str:
    key = str(_config().get("sidebar_ai") or "").lower()
    return key if key in sidebar_sites.SITES else sidebar_sites.DEFAULT_SITE


def _user_files() -> str:
    path = os.path.join(HERE, "user_files")
    os.makedirs(path, exist_ok=True)
    return path


def _sites_cache() -> str:
    return os.path.join(_user_files(), "sidebar_sites.json")


def sites() -> dict:
    global _sites
    if _sites is None:
        _sites = sidebar_sites.load(_sites_cache())
    return _sites


def _refresh_sites_in_background() -> None:
    """Pick up selectors fixed since this add-on was released (see sidebar_sites.py)."""
    def work() -> bool:
        return sidebar_sites.fetch_latest(_sites_cache())

    def done(fut: Any) -> None:
        global _sites
        try:
            if fut.result():
                _sites = sidebar_sites.load(_sites_cache())
        except Exception as e:  # noqa: BLE001
            print(f"AI Assistant Connector: could not update the sidebar's site list: {e}")

    mw.taskman.run_in_background(work, done)


def _paste_js() -> str:
    with open(os.path.join(HERE, "sidebar_paste.js"), encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- the browser

def _private_folder(path: str) -> str:
    """A folder only this computer account can open (on macOS and Linux; Windows user folders already are)."""
    os.makedirs(path, exist_ok=True)
    if os.name == "posix":
        os.chmod(path, 0o700)
    return path


def _make_profile(parent: Any) -> Any:
    """The sidebar's own browser profile, kept apart from Anki's (whose pages run card templates' scripts), so
    nothing else in Anki can see the sign-in. It keeps the user signed in between Anki sessions, and stores no
    passwords: Qt WebEngine has no password saving."""
    from aqt.qt import QWebEngineProfile

    profile = QWebEngineProfile("AIConnectorSidebar", parent)
    folder = _private_folder(os.path.join(_user_files(), "sidebar_browser"))
    profile.setPersistentStoragePath(folder)
    profile.setCachePath(os.path.join(folder, "cache"))
    profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
    # Some sign-in pages turn away browsers that name themselves "QtWebEngine"; it is Chromium underneath.
    profile.setHttpUserAgent(re.sub(r"\s*QtWebEngine/\S+", "", profile.httpUserAgent()))
    profile.downloadRequested.connect(lambda item: item.cancel())  # nothing is ever saved to the computer
    return profile


def _lock_down(page: Any) -> None:
    """What a page in the sidebar may not do: read the clipboard (which may hold a password), use the camera,
    microphone, location or notifications, or accept a bad certificate."""
    from aqt.qt import QWebEnginePage, QWebEngineSettings

    settings = page.settings()
    for attr, on in [("JavascriptCanAccessClipboard", False), ("JavascriptCanPaste", False),
                     ("PluginsEnabled", False), ("LocalContentCanAccessRemoteUrls", False),
                     ("LocalContentCanAccessFileUrls", False), ("ScreenCaptureEnabled", False),
                     ("AllowRunningInsecureContent", False), ("AllowGeolocationOnInsecureOrigins", False)]:
        if hasattr(QWebEngineSettings.WebAttribute, attr):
            settings.setAttribute(getattr(QWebEngineSettings.WebAttribute, attr), on)
    if hasattr(page, "permissionRequested"):  # Qt 6.8+
        page.permissionRequested.connect(lambda permission: permission.deny())
    if hasattr(page, "featurePermissionRequested"):  # older Qt
        page.featurePermissionRequested.connect(
            lambda origin, feature: page.setFeaturePermission(
                origin, feature, QWebEnginePage.PermissionPolicy.PermissionDeniedByUser))
    if hasattr(page, "certificateError"):
        page.certificateError.connect(lambda error: error.rejectCertificate())


def _open_outside(url: Any) -> None:
    """Show a page that isn't the AI or its sign-in in the user's own browser, where they can see the address."""
    from aqt.qt import QDesktopServices

    if url.scheme() in ("http", "https"):
        QDesktopServices.openUrl(url)


def _page_class() -> type:
    from aqt.qt import QWebEnginePage, QWebEngineView

    class ExternalLink(QWebEnginePage):
        """Links that open a new tab go to the user's own browser instead."""

        def acceptNavigationRequest(self, url: Any, *_args: Any) -> bool:
            _open_outside(url)
            self.deleteLater()
            return False

    class Page(QWebEnginePage):
        """A page in the sidebar. It only ever shows the chosen AI's chat site and that AI's official sign-in pages
        (sidebar_sites.allowed_in_panel). Anything else opens in the user's own browser instead, so a look-alike
        sign-in page can never appear here, where there is no address bar to check."""

        def __init__(self, profile: Any, parent: Any, site_key: Callable[[], str]) -> None:
            super().__init__(profile, parent)
            self.site_key = site_key
            _lock_down(self)

        def acceptNavigationRequest(self, url: Any, kind: Any, is_main_frame: bool) -> bool:
            if not is_main_frame:
                return True  # frames inside an allowed page (e.g. a bot check); they can't change the address
            if url.scheme() == "about" or (url.scheme() == "data" and
                                           kind == QWebEnginePage.NavigationType.NavigationTypeTyped):
                return True  # blank pages and setHtml(), never from a link
            if sidebar_sites.allowed_in_panel(url.toString(), self.site_key()):
                return True
            _open_outside(url)
            return False

        def createWindow(self, kind: Any) -> Any:
            tabs = (QWebEnginePage.WebWindowType.WebBrowserTab, QWebEnginePage.WebWindowType.WebBrowserBackgroundTab)
            if kind in tabs:
                return ExternalLink(self.profile(), self)
            # Sign-in pop-ups (Google, Apple, Microsoft) stay inside, so the session lands in this profile. They
            # follow the same rules, and show their address with a lock.
            popup = QDialog(mw)
            popup.setWindowTitle("Sign in")
            popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            popup.resize(520, 680)
            layout = QVBoxLayout(popup)
            layout.setContentsMargins(0, 0, 0, 0)
            address = _address_label(popup)
            layout.addWidget(address)
            view = QWebEngineView(popup)
            page = Page(self.profile(), view, self.site_key)
            view.setPage(page)
            view.urlChanged.connect(lambda url: _show_address(address, url.toString(), self.site_key(), True))
            page.windowCloseRequested.connect(popup.close)
            layout.addWidget(view)
            popup.show()
            return page

    return Page


def _address_label(parent: Any) -> QLabel:
    label = QLabel("", parent)
    label.setContentsMargins(8, 4, 8, 4)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    label.hide()
    return label


def _show_address(label: QLabel, url: str, key: str, always: bool = False) -> None:
    """While signing in, show the real address of the page asking for the password, with a lock (https only;
    nothing else can be shown). Hidden on the chat page itself, so the chat looks like the normal one."""
    host = sidebar_sites.host_of(url)
    if host and (always or not sidebar_sites.is_chat_page(url, key)):
        label.setText(f"\U0001F512 Signing in at <b>{host}</b>")
        label.show()
    else:
        label.hide()


class SidebarDock(QDockWidget):
    def __init__(self) -> None:
        super().__init__("AI sidebar", mw)
        from aqt.qt import QWebEngineView

        self.setObjectName("AIConnectorSidebar")
        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.address = _address_label(body)
        layout.addWidget(self.address)
        self.status = QLabel("", body)
        self.status.setWordWrap(True)
        self.status.hide()
        layout.addWidget(self.status)
        self.view = QWebEngineView(body)
        layout.addWidget(self.view, 1)
        self.setWidget(body)
        # Created after the view, so Qt deletes the page before the profile when Anki closes.
        self.profile = _make_profile(self)
        self.site_key = ""
        self.view.setPage(_page_class()(self.profile, self.view, lambda: self.site_key))
        self.loaded = False
        self.sender: _Sender | None = None
        self.view.loadStarted.connect(lambda: setattr(self, "loaded", False))
        self.view.loadFinished.connect(lambda _ok: setattr(self, "loaded", True))
        self.view.urlChanged.connect(lambda url: _show_address(self.address, url.toString(), self.site_key))
        self.open_site(chosen_site())
        self.setMinimumWidth(320)
        self.visibilityChanged.connect(_sync_menu)

    def open_site(self, key: str) -> None:
        if key == self.site_key:
            return
        self.site_key = key
        self.setWindowTitle(sidebar_sites.SITES[key]["name"])
        from aqt.qt import QUrl

        self.view.setUrl(QUrl(sidebar_sites.SITES[key]["url"]))

    def on_chat_page(self) -> bool:
        return sidebar_sites.is_chat_page(self.view.page().url().toString(), self.site_key)

    def say(self, text: str, error: bool = False) -> None:
        self.status.setText(text)
        self.status.setStyleSheet("color: #c0392b;" if error else "color: palette(mid);")
        self.status.setVisible(bool(text))

    def press_enter(self) -> None:
        """A real Enter key press in the page, exactly as if typed."""
        target = self.view.focusProxy() or self.view
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            QApplication.sendEvent(target, QKeyEvent(kind, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier, "\r"))

    def run_js(self, call: str, done: Callable[[dict], None]) -> None:
        """Run a window.__aic call in the page, in its own JavaScript world out of the site's way. Only ever on the
        AI's chat page: never on a sign-in page or anything else."""
        from aqt.qt import QWebEngineScript

        if not self.on_chat_page():
            done({"found": False, "signIn": True})
            return

        def parse(result: Any) -> None:
            try:
                done(json.loads(result) if isinstance(result, str) else {})
            except ValueError:
                done({})

        self.view.page().runJavaScript(_paste_js() + "\n" + call, QWebEngineScript.ScriptWorldId.ApplicationWorld,
                                       parse)


# ---------------------------------------------------------------- sending the card

def _copy_mime(source: QMimeData | None) -> QMimeData:
    copy = QMimeData()
    if source is not None:
        for fmt in source.formats():
            copy.setData(fmt, source.data(fmt))
    return copy


class _Sender:
    """One press of "Search card": wait for the page, focus the box, paste the text, check it, paste each image,
    press Enter until the box empties (images may still be uploading), and put the user's clipboard back."""

    def __init__(self, dock: SidebarDock, text: str, images: list[str]) -> None:
        self.dock, self.text, self.images = dock, text, list(images)
        self.site = sites()["sites"][dock.site_key]
        self.args = json.dumps(self.site["input"])
        self.clipboard = QApplication.clipboard()
        self.saved: QMimeData | None = None
        self.skipped = 0
        self.tries = 0
        self.guessed = False

    def start(self) -> None:
        self.dock.say("Searching...")
        self._find()

    def _find(self) -> None:
        self.dock.view.setFocus()
        if not self.dock.loaded:
            return self._retry_find()
        self.dock.run_js(f"window.__aic.focus({self.args})", self._focused)

    def _retry_find(self) -> None:
        self.tries += 1
        if self.tries < FIND_TRIES:
            QTimer.singleShot(750, self._find)
            return
        name = self.site["name"]
        self._finish(f"Couldn't find {name}'s message box. If you aren't signed in, sign in here, then press "
                     "Search card again.", error=True)

    def _focused(self, r: dict) -> None:
        if not r.get("found") and r.get("signIn") and self.dock.loaded:
            return self._finish(f"Finish signing in to {self.site['name']} here, then press Search card again.",
                                error=True)
        if not r.get("found"):
            return self._retry_find()
        self.guessed = bool(r.get("guessed"))
        self.saved = _copy_mime(self.clipboard.mimeData())
        self._paste(lambda m: m.setText(self.text))
        QTimer.singleShot(PASTE_DELAY_MS, self._check_text)

    def _paste(self, fill: Callable[[QMimeData], None]) -> None:
        from aqt.qt import QWebEnginePage

        if not self.dock.on_chat_page():
            return  # the page moved on (e.g. to a sign-in page): nothing of ours goes there
        data = QMimeData()
        fill(data)
        self.clipboard.setMimeData(data)
        self.dock.view.setFocus()
        self.dock.view.page().triggerAction(QWebEnginePage.WebAction.Paste)

    def _snippet(self) -> str:
        first = next((line for line in self.text.splitlines() if line.strip()), self.text)
        return first.strip()[:60]

    def _contains(self, then: Callable[[dict], None]) -> None:
        self.dock.run_js(f"window.__aic.contains({self.args}, {json.dumps(self._snippet())})", then)

    def _check_text(self) -> None:
        self._contains(self._text_checked)

    def _text_checked(self, r: dict) -> None:
        if r.get("contains"):
            return self._next_image()
        # The paste didn't land in the box: put the text in directly instead.
        self.dock.run_js(f"window.__aic.insertText({self.args}, {json.dumps(self.text)})", self._typed)

    def _typed(self, r: dict) -> None:
        if not r.get("contains"):
            return self._finish("Couldn't put the card into the chat box. Click in the box and press Search card "
                                "again.", error=True)
        self._next_image()

    def _next_image(self) -> None:
        while self.images:
            image = QImage(self.images.pop(0))
            if image.isNull():
                self.skipped += 1
                continue
            self._paste(lambda m, img=image: m.setImageData(img))
            QTimer.singleShot(IMAGE_DELAY_MS, self._next_image)
            return
        self._restore_clipboard()
        self.tries = 0
        self._send()

    def _send(self) -> None:
        self.tries += 1
        # Put the caret back in the box first, in case the user clicked somewhere meanwhile.
        self.dock.run_js(f"window.__aic.focus({self.args})", self._enter)

    def _enter(self, _r: dict) -> None:
        self.dock.view.setFocus()
        self.dock.press_enter()
        QTimer.singleShot(900, lambda: self._contains(self._sent_checked))

    def _sent_checked(self, r: dict) -> None:
        if r.get("found") and not r.get("contains"):
            note = f" ({self.skipped} image(s) couldn't be read.)" if self.skipped else ""
            return self._finish(note.strip())
        if self.tries >= SEND_TRIES:
            return self._finish("The card is in the chat box but couldn't be sent. Press Enter in the box.",
                                error=True)
        if self.tries % 4 == 3:  # Enter isn't doing it: try the site's send button
            self.dock.run_js(f"window.__aic.submit({json.dumps(self.site['submit'])})",
                             lambda _r: QTimer.singleShot(900, lambda: self._contains(self._sent_checked)))
            self.tries += 1
            return
        QTimer.singleShot(300, self._send)

    def _restore_clipboard(self) -> None:
        if self.saved is not None:
            saved, self.saved = self.saved, None
            # Put the user's clipboard back once the page has finished reading ours.
            QTimer.singleShot(PASTE_DELAY_MS, lambda: self.clipboard.setMimeData(saved))

    def _finish(self, message: str, error: bool = False) -> None:
        self._restore_clipboard()
        if self.guessed and not error:
            print("AI Assistant Connector: sidebar used a guessed message box; the site may have changed.")
        self.dock.say(message, error)
        self.dock.sender = None


def current_front() -> tuple[str, list[str]] | None:
    card = getattr(getattr(mw, "reviewer", None), "card", None)
    if mw.state != "review" or card is None:
        return None
    return card_front.extract(card.question(), mw.col.media.dir())


def send_card() -> None:
    dock = show(True)
    if dock.sender is not None:
        return
    front = current_front()
    if front is None:
        dock.say("Start reviewing a deck, then press Search card to bring the card you're on into the chat.", True)
        return
    text, images = front
    prompt = str(_config().get("sidebar_prompt", DEFAULT_PROMPT))
    dock.sender = _Sender(dock, card_front.message(prompt, text, len(images)), images)
    dock.sender.start()


# ---------------------------------------------------------------- showing it

def show(visible: bool = True) -> SidebarDock:
    global _dock
    if _dock is None:
        _dock = SidebarDock()
        mw.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, _dock)
        _refresh_sites_in_background()
    _dock.setVisible(visible)
    if visible:
        _dock.raise_()
    _sync_menu()
    return _dock


def toggle(checked: bool) -> None:
    if checked or _dock is not None:
        show(checked)


def _sync_menu(*_args: Any) -> None:
    action = _menu_actions.get("show")
    if action is not None:
        action.setChecked(bool(_dock is not None and _dock.isVisible()))
    if _dock is not None and mw.state == "review" and _dock.status.text().startswith("Start reviewing"):
        _dock.say("")


def _on_state_change(new_state: str, _old_state: str) -> None:
    if new_state == "review" and _config().get("sidebar_show_when_reviewing", False) is True:
        show(True)
    _sync_menu()


def apply_config() -> None:
    """Called when the add-on's config changes (settings window or Tools > Add-ons > Config)."""
    if _dock is not None:
        _dock.open_site(chosen_site())
    action = _menu_actions.get("send")
    if action is not None:
        _set_shortcut(action)


def _set_shortcut(action: QAction) -> None:
    """Give Search card its shortcut, unless something else in Anki (another add-on) already uses it."""
    keys = QKeySequence(_shortcut())
    taken = [a.text() for a in mw.findChildren(QAction) if a is not action and not keys.isEmpty()
             and a.shortcut().matches(keys) == QKeySequence.SequenceMatch.ExactMatch]
    if taken:
        print(f"AI Assistant Connector: {keys.toString()} is already used by {taken[0]!r}; Search card has no "
              "shortcut. Change sidebar_shortcut in the add-on's config.")
        keys = QKeySequence()
    action.setShortcut(keys)


def _shortcut() -> str:
    return str(_config().get("sidebar_shortcut") or DEFAULT_SHORTCUT)


# ---------------------------------------------------------------- settings window

def show_settings() -> None:
    dialog = QDialog(mw)
    dialog.setWindowTitle("AI sidebar settings")
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Which AI should the sidebar use?"))
    choice = QComboBox(dialog)
    for key, site in sidebar_sites.SITES.items():
        choice.addItem(site["name"], key)
    choice.setCurrentIndex(list(sidebar_sites.SITES).index(chosen_site()))
    layout.addWidget(choice)
    auto = QCheckBox("Also open the sidebar whenever I start reviewing", dialog)
    auto.setChecked(_config().get("sidebar_show_when_reviewing", False) is True)
    layout.addWidget(auto)
    layout.addWidget(QLabel("Text put before the card when you press Search card:"))
    prompt = QLineEdit(str(_config().get("sidebar_prompt", DEFAULT_PROMPT)), dialog)
    layout.addWidget(prompt)
    tip = QLabel(f"Search card ({_shortcut()}, or the button at the bottom of the review screen) opens the "
                 "sidebar and asks the AI about the front of the card you're on. Sign in to the AI inside the "
                 "sidebar the first time; it remembers you.")
    tip.setWordWrap(True)
    layout.addWidget(tip)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.setMinimumWidth(420)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        _save_config(sidebar_ai=choice.currentData(), sidebar_show_when_reviewing=auto.isChecked(),
                     sidebar_prompt=prompt.text().strip())
        apply_config()


# ---------------------------------------------------------------- menu and hooks

def add_menu_items(menu: Any) -> None:
    """The AI sidebar's entries in the AIConnector menu."""
    show_action = QAction("AI sidebar", menu)
    show_action.setCheckable(True)
    show_action.toggled.connect(toggle)
    menu.addAction(show_action)
    send_action = QAction("Search card in AI sidebar", menu)
    _set_shortcut(send_action)
    send_action.triggered.connect(send_card)
    menu.addAction(send_action)
    settings_action = QAction("AI sidebar settings...", menu)
    settings_action.triggered.connect(show_settings)
    menu.addAction(settings_action)
    _menu_actions.update(show=show_action, send=send_action, settings=settings_action)


# The "Search card" button, put next to Edit in the review screen's bottom bar.
BUTTON_JS = """
<script>
(function () {
  if (document.getElementById("aic-search-card")) return;
  var b = document.createElement("button");
  b.id = "aic-search-card";
  b.textContent = "Search card";
  b.title = %(title)s;
  b.onclick = function () { pycmd(%(cmd)s); return false; };
  var edit = document.querySelector("button[onclick*=\\"pycmd('edit')\\"]");
  var cell = edit ? edit.parentNode : document.querySelector("td.stat");
  if (!cell) return;
  if (edit) cell.insertBefore(b, edit.nextSibling); else cell.appendChild(b);
})();
</script>
"""


def _bottom_bar_button(web_content: Any, context: Any) -> None:
    from aqt.reviewer import ReviewerBottomBar

    if isinstance(context, ReviewerBottomBar):
        title = f"Ask the AI about this card ({_shortcut()})"
        web_content.body += BUTTON_JS % {"title": json.dumps(title), "cmd": json.dumps(PYCMD)}


def _on_js_message(handled: tuple[bool, Any], message: str, _context: Any) -> tuple[bool, Any]:
    if message == PYCMD:
        send_card()
        return True, None
    return handled


def init() -> None:
    gui_hooks.state_did_change.append(_on_state_change)
    gui_hooks.webview_will_set_content.append(_bottom_bar_button)
    gui_hooks.webview_did_receive_js_message.append(_on_js_message)
