# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Tiancheng Zheng. Based on Anki Terminator by Shige (https://github.com/shigeyukey/Anki-Terminator-).
# Licensed under the GNU Affero General Public License v3; see LICENSE-AGPL. The rest of the add-on is MIT (LICENSE).
"""The AI sidebar: ChatGPT, Claude or Gemini in a panel beside the reviewer, opened by an "Explain" button in
the review screen's bottom bar (next to Edit). The button opens the panel, puts the front of the current card (text
and images) into the chat and sends it. No API key: the user signs in to the chat site inside the panel once, and
stays signed in.

- The panel is only the chat site itself, so it looks and works like the normal chat. Which AI, the text put before
  the card, and whether the panel opens on its own are chosen in Tools > 🤖 AI sidebar > AI sidebar settings....
- The card goes in like the user pasting by hand: it goes onto the clipboard, the chat box is focused, and Qt
  WebEngine pastes it, so the site handles it as an ordinary paste (images included). The user's clipboard is put
  back afterwards. If the text didn't land, sidebar_paste.js types it in instead. Then Enter is pressed in the box,
  as a person would (retrying while images upload), with the site's send button as a fallback.
- The chat box is found with the selectors in sidebar_sites.json, shipped with the add-on (it never downloads
  anything); a daily check spots site changes so fixes go into the next release (see sidebar_sites.py). If they
  stop matching, the most likely text box on the page is used meanwhile.

Nothing here loads Qt WebEngine until the panel is first opened.

Credit: this sidebar is based on Anki Terminator by Shige (shigeyukey),
https://github.com/shigeyukey/Anki-Terminator- (AnkiWeb 1428126516). The idea, the Tools submenu and toolbar link, and
the way the chat sites are embedded and signed in to come from it; this version is adapted for different needs.
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Callable

from aqt import gui_hooks, mw
from aqt.qt import (QAction, QActionGroup, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDockWidget, QEvent,
                    QImage, QKeyEvent, QKeySequence, QLabel, QLineEdit, QMenu, QMimeData, QObject, QTimer, Qt,
                    QVBoxLayout, QWidget)

from . import card_front, sidebar_sites

ADDON_KEY = __name__.split(".")[0]
HERE = os.path.dirname(os.path.abspath(__file__))
# What Explain asks for, before the card: general, or for histology with Histology mode on (AI sidebar settings,
# off by default). Users can also write their own there, which is used in either mode.
# Both aim at one thing: learning and remembering the (up to) 3 things about the card that matter most for Step 1.
DEFAULT_PROMPT = (
    "I'm studying for USMLE Step 1. Help me learn and remember this Anki card.\n"
    "1. Give its answer in one line (fill in any [...]).\n"
    "2. Then teach me at most 3 of the most important things Step 1 tests about it, most important first, "
    "one or two short lines each.\n"
    "3. Give each one a quick way to remember it: a mnemonic, a vivid picture, or a link to something I already know.\n"
    "Keep it short and high-yield: no background or details Step 1 doesn't test."
)
HISTOLOGY_PROMPT = (
    "I'm studying for USMLE Step 1. Help me learn and remember this Anki card.\n"
    "1. Give its answer in one line (fill in any [...]).\n"
    "2. Then teach me at most 3 of the most important things Step 1 tests about it, most important first, "
    "one or two short lines each. If it shows a histology image or diagram, make them the 3 main things to look for "
    "to recognise it.\n"
    "3. Give each one a quick way to remember it: a mnemonic, a vivid picture, or a link to something I already know.\n"
    "Keep it short and high-yield: no background or details Step 1 doesn't test."
)
STANDARD_PROMPTS = (DEFAULT_PROMPT, HISTOLOGY_PROMPT)
# Stands in for the card in the settings window's "What Explain sends" when you aren't reviewing.
SAMPLE_CARD = "(the front of the card you're on, as you see it)"
OLD_DEFAULT_PROMPTS = {  # saved by earlier versions: upgraded
    "Help me understand this Anki flashcard:",
    "Explain this Anki flashcard.\n"
    "- If it shows a histology image or diagram, give the 3 main things to look for to recognise it.\n"
    "- Use my lecture PDFs as the source if you have them (in this project or chat), and say which lecture. "
    "If they don't cover it, search the web and give at most 3 big main points.",
    "Explain this Anki flashcard.\n- Give at most 3 big main points.",
    "Explain this Anki flashcard.\n"
    "- If it shows a histology image or diagram, give the 3 main things to look for to recognise it.\n"
    "- Give at most 3 big main points.",
    # this version's first Step 1 texts
    "Help me learn and remember this Anki flashcard for USMLE Step 1.\n"
    "- Give at most 3 of the most important things Step 1 tests about it, most important first, "
    "each in one or two short lines.\n"
    "- For each one, add a quick way to remember it (a mnemonic, a picture, or a link to something I already know).\n"
    "- Leave out background and details Step 1 doesn't test.",
    "Help me learn and remember this Anki flashcard for USMLE Step 1.\n"
    "- Give at most 3 of the most important things Step 1 tests about it, most important first, "
    "each in one or two short lines.\n"
    "- If it shows a histology image or diagram, make them the 3 main things to look for to recognise it.\n"
    "- For each one, add a quick way to remember it (a mnemonic, a picture, or a link to something I already know).\n"
    "- Leave out background and details Step 1 doesn't test.",
}
DEFAULT_SHORTCUT = "Ctrl+Shift+K"  # unused by Anki (tests/test_sidebar.py checks Anki's own shortcuts)
PYCMD = "aiconnector:search_card"
# The "To Step Deck" button beside Explain: moves the card being reviewed (only that card, not its siblings: one
# cloze of a note with several) into the AnKing Step Deck.
STEP_DECK = "AnKing Step Deck"  # the default; step_deck in the config (AI sidebar settings) picks another
STEP_PYCMD = "aiconnector:step_deck"
DEFAULT_STEP_SHORTCUT = "Ctrl+Shift+Y"  # unused by Anki, like Explain's (tests/test_sidebar.py checks)
PASTE_DELAY_MS = 500   # time for the page to take a paste before the next step
FOCUS_LOST = "The card wasn't sent: click once on the card or in Anki, then press Explain again."
IMAGE_DELAY_MS = 900   # images take longer: the site reads and uploads them
FIND_TRIES = 16        # a just-opened page needs a few seconds before its chat box exists
SEND_POLL_MS = 300     # how often to look whether the card has gone out
MODEL_POLL_MS = 400    # the deck sort's model pick: how long to let the page's model menu react between steps
MODEL_LOOKS = 12       # ...and how many looks before giving up (about 5 s)
MODEL_NAME_WIDTH = 760 # Claude's model button shows the model's name only in a page at least this wide (CSS px)
SEND_WAIT_MS = 5000    # how long the box may keep the card after Enter before pressing again (slow sites, uploads)
MAX_ENTERS = 6
TIME_LIMIT_MS = 60000  # an Explain never runs longer than this, whatever the page does
PRESS_GAP_S = 2.0      # presses of the button closer together than this count as one
SIDEBAR_MIN_WIDTH = 320
SIDEBAR_START_WIDTH = 480  # the panel's usual width (the daily site check looks at the sites at this width too)
PARKED_HEIGHT = 800        # the page's height while it works with the panel closed (SidebarDock.park)
PARKED_WIDE = 1100         # ...and its width for the deck sort: wide enough that Claude's model button shows the name
MODEL_REPORT = os.path.join(HERE, "user_files", "model_menu_report.txt")  # what the page showed when a pick failed

_dock: Any = None
_sites: dict | None = None
_menu_actions: dict[str, QAction] = {}
_tools_menu: Any = None


# ---------------------------------------------------------------- settings

def _config() -> dict:
    return mw.addonManager.getConfig(ADDON_KEY) or {}


def _save_config(**changes: Any) -> None:
    config = _config()
    config.update(changes)
    mw.addonManager.writeConfig(ADDON_KEY, config)


def projects() -> dict[str, str]:
    """The user's project address for each AI (AI sidebar settings), as typed."""
    raw = _config().get("sidebar_projects") or {}
    return {k: str(v) for k, v in raw.items() if k in sidebar_sites.SITES and v} if isinstance(raw, dict) else {}


def project_url(key: str) -> str | None:
    return sidebar_sites.project_url(projects().get(key, ""), key)


def project_path(key: str) -> str | None:
    return sidebar_sites.project_path(projects().get(key, ""), key)


def histology_mode() -> bool:
    """Histology mode (off by default): Explain asks histology questions and says when a card is from histology."""
    return _config().get("sidebar_histology_mode", False) is True


def explain_model(site_key: str) -> tuple[str, ...]:
    """The model Explain picks in the chat's model menu first, where the site has one (Claude: Sonnet by default,
    faster and cheaper than Opus for a card). sidebar_explain_model in the config picks another ("Haiku", "Opus"),
    or "" to leave the chat's model alone."""
    if site_key not in sidebar_sites.EXPLAIN_MODEL:
        return ()
    saved = _config().get("sidebar_explain_model")
    if saved is None:
        return sidebar_sites.EXPLAIN_MODEL[site_key]
    word = str(saved).strip()
    return (word,) if re.fullmatch(r"[A-Za-z][A-Za-z0-9 .-]{0,30}", word) else ()


def standard_prompt(histology: bool | None = None) -> str:
    return HISTOLOGY_PROMPT if (histology_mode() if histology is None else histology) else DEFAULT_PROMPT


def prompt_text() -> str:
    saved = str(_config().get("sidebar_prompt") or "").strip()
    if not saved or saved in OLD_DEFAULT_PROMPTS or saved in STANDARD_PROMPTS:
        return standard_prompt()
    return saved


def _card_context(card: Any, histology: bool | None = None) -> str:
    """A note for the AI from the card's deck and tags (that it's histology, in Histology mode); empty if there's
    nothing to say. `histology` overrides the saved mode (the settings window, before saving)."""
    if not (histology_mode() if histology is None else histology):
        return ""
    try:
        deck = mw.col.decks.name(getattr(card, "odid", 0) or card.did)
        tags = list(card.note().tags)
    except Exception:  # noqa: BLE001 - no note about the card then
        return ""
    return card_front.context_note(deck, tags)


def chosen_site() -> str:
    key = str(_config().get("sidebar_ai") or "").lower()
    return key if key in sidebar_sites.SITES else sidebar_sites.DEFAULT_SITE


def _user_files() -> str:
    path = os.path.join(HERE, "user_files")
    os.makedirs(path, exist_ok=True)
    return path


def sites() -> dict:
    global _sites
    if _sites is None:
        _sites = sidebar_sites.load()
    return _sites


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


def _profile_folder() -> str:
    return os.path.join(_user_files(), "sidebar_browser")


def _sign_out_marker() -> str:
    return os.path.join(_user_files(), "sidebar_sign_out_pending")


def _forget_saved_sign_in() -> bool:
    """Delete everything the sidebar's browser saved (sign-in cookies, site storage, cache). True if it's gone.
    If files are still in use, they are deleted the next time the sidebar opens (before anything loads)."""
    import shutil

    folder = _profile_folder()
    try:
        if os.path.exists(folder):
            shutil.rmtree(folder)
        if os.path.exists(_sign_out_marker()):
            os.remove(_sign_out_marker())
        return True
    except OSError:
        _note_sign_out_pending()
        return False


FORGET_RETRY_MS = 500
FORGET_RETRY_FOR_MS = 30000
FORGET_STABLE_MS = 2000  # keep checking at least this long, even when nothing is left to wait for
_closing_profiles = [0]  # closed sidebars whose browser profile Qt hasn't destroyed yet (it may still write files)


def _forget_saved_sign_in_soon(waited_ms: int = 0, quiet_ms: int = 0) -> None:
    """Delete the saved sign-in, retrying until it's gone. Chromium keeps writing to the folder for a moment after the
    sidebar closes (seconds on a slow machine): a delete can fail half way, or the folder can come back right after
    it. So keep trying every half second until it's gone and stays gone, for up to 30 seconds. If that runs out, the
    marker file makes the next opening of the sidebar delete it first. Stops if the sidebar is opened again with
    "Stay signed in" on (opening it already deleted the folder, and its new browser now owns it). A sidebar opened
    with it off keeps nothing on disk and doesn't own the folder, so the deleting goes on: otherwise the closed
    browser's last writes would leave the saved sign-in behind.
    "Stays gone" is counted from when the closed browser's profile is fully shut down (quiet_ms), not from when
    sign-out started: on a slow machine the profile can go away just before the 2 seconds are up, and Chromium can
    still write the folder back after that, which used to leave it behind for good."""
    if _dock is not None and not _dock.profile.isOffTheRecord():
        return
    existed = os.path.exists(_profile_folder())
    gone = _forget_saved_sign_in()
    quiet_ms = quiet_ms + FORGET_RETRY_MS if gone and not existed and _closing_profiles[0] == 0 else 0
    if waited_ms >= FORGET_RETRY_FOR_MS:
        _note_sign_out_pending()  # never saw it stay gone: the next opening of the sidebar deletes it first
        return
    if gone and quiet_ms >= FORGET_STABLE_MS:
        return  # shut down and gone for a while with nothing writing it back
    if not gone:
        _note_sign_out_pending()
    QTimer.singleShot(FORGET_RETRY_MS, lambda: _forget_saved_sign_in_soon(waited_ms + FORGET_RETRY_MS, quiet_ms))


def _note_sign_out_pending() -> None:
    with open(_sign_out_marker(), "w", encoding="utf-8") as f:
        f.write("delete sidebar_browser before the sidebar opens again\n")


def keep_open() -> bool:
    """Keep the sidebar open after Explain, instead of closing it at the next key or click on the review screen."""
    return _config().get("sidebar_keep_open", False) is True


def stay_signed_in() -> bool:
    return _config().get("sidebar_stay_signed_in", True) is not False


def _make_profile(parent: Any) -> Any:
    """The sidebar's own browser profile, kept apart from Anki's (whose pages run card templates' scripts), so
    nothing else in Anki can see the sign-in. It stores no passwords (Qt WebEngine has no password saving).
    With "Stay signed in" (the default) it keeps the site's sign-in cookie in a private folder between Anki
    sessions; without it, nothing is written to disk at all and closing Anki signs out."""
    from aqt.qt import QWebEngineProfile

    if os.path.exists(_sign_out_marker()):
        _forget_saved_sign_in()  # a sign-out that couldn't finish last time
    if stay_signed_in():
        profile = QWebEngineProfile("AIConnectorSidebar", parent)
        folder = _private_folder(_profile_folder())
        profile.setPersistentStoragePath(folder)
        profile.setCachePath(os.path.join(folder, "cache"))
        profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
    else:
        profile = QWebEngineProfile(parent)  # off the record: memory only
    # The browser keeps its own name ("... QtWebEngine/... Chrome/..."). Passing it off as plain Chrome made Google
    # sign-in pick methods only real Chrome has, then give up and close its window (AnkiTerminator, whose Google
    # sign-in works, leaves the name alone too).
    profile.downloadRequested.connect(lambda item: item.cancel())  # nothing is ever saved to the computer
    return profile


def _lock_down(page: Any) -> None:
    """What a page in the sidebar may not do: read the clipboard (which may hold a password), use the camera,
    microphone, location or notifications, or accept a bad certificate."""
    from aqt.qt import QWebEnginePage, QWebEngineSettings

    settings = page.settings()
    for attr, on in [("JavascriptCanAccessClipboard", False), ("JavascriptCanPaste", False),
                     ("JavascriptCanOpenWindows", False),  # pop-ups only from a real click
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

        def __init__(self, profile: Any, parent: Any, site_key: Callable[[], str],
                     on_blocked: Callable[[str], None] | None = None) -> None:
            super().__init__(profile, parent)
            self.site_key = site_key
            self.on_blocked = on_blocked  # set in a sign-in window: say a page was blocked, keep the window
            self.navigated = False
            self.last_blocked = False  # a navigation was just refused: the next address change is Qt reporting a blank page, not a new page
            self.trail: list[str] = []  # where a sign-in window went (no queries), for the note if it closes
            _lock_down(self)

        def acceptNavigationRequest(self, url: Any, kind: Any, is_main_frame: bool) -> bool:
            if not is_main_frame:
                return True  # frames inside an allowed page (e.g. a bot check); they can't change the address
            ok = self._allowed(url, kind)
            self.last_blocked = not ok
            self.trail = (self.trail + [("" if ok else "blocked ") + _short_address(url.toString())])[-6:]
            if not ok:
                if self.on_blocked:
                    self.on_blocked(url.toString())
                else:
                    _open_outside(url)
            return ok

        def _allowed(self, url: Any, kind: Any) -> bool:
            first, self.navigated = not self.navigated, True
            if url.scheme() == "about" and (first or self.on_blocked):
                # a fresh page starts blank. In the panel, never later (a blank page can be written into by others);
                # a sign-in window may pass through one, and its address bar then warns not to type anything.
                return True
            if url.scheme() == "data" and kind == QWebEnginePage.NavigationType.NavigationTypeTyped:
                return True  # setHtml(), never from a link
            return sidebar_sites.allowed_in_panel(url.toString(), self.site_key())

        def createWindow(self, kind: Any) -> Any:
            tabs = (QWebEnginePage.WebWindowType.WebBrowserTab, QWebEnginePage.WebWindowType.WebBrowserBackgroundTab)
            if kind in tabs:
                return ExternalLink(self.profile(), self)
            # Sign-in pop-ups (Google, Apple) stay inside, so the session lands in this profile. Like a normal
            # browser (and AnkiTerminator), the window opens at once and stays open until the page closes it or the
            # user does. It follows the same rules as the panel: only the AI's own site and its official sign-in
            # pages, never anything else. Its address bar shows the real address with a lock, or a warning on any
            # other page; a page that isn't on the list is blocked and named, so it can be added if it should be.
            popup = QDialog(mw)
            popup.setWindowTitle("Sign in")
            popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            popup.resize(520, 680)
            layout = QVBoxLayout(popup)
            layout.setContentsMargins(0, 0, 0, 0)
            address = _address_label(popup)
            address.setWordWrap(True)
            layout.addWidget(address)
            view = QWebEngineView(popup)
            page = Page(self.profile(), view, self.site_key)
            view.setPage(page)
            layout.addWidget(view)
            key = self.site_key

            def warn(text: str) -> None:
                address.setText(text)
                address.setStyleSheet("color: #c0392b;")
                address.show()

            def url_changed(url: Any) -> None:
                text = url.toString()
                refused, page.last_blocked = page.last_blocked, False
                if refused and not sidebar_sites.allowed_in_panel(text, key()):
                    return  # a refused page: keep the "Blocked" note instead of the blank address Qt reports for it
                if sidebar_sites.allowed_in_panel(text, key()):
                    address.setStyleSheet("")
                    _show_address(address, text, key(), True)
                elif url.scheme() == "about" or not text:
                    warn("\u26A0 Blank page: not a sign-in page. Don't type anything here.")
                else:
                    warn(f"\u26A0 Not a sign-in page: {_short_address(text)}")

            def blocked(url: str) -> None:
                note = _sign_in_blocked_note(url)
                warn(note)
                if _dock is not None:
                    _dock.say(note, error=True)
                    _dock.sign_in_note = True

            def load_finished(ok: bool) -> None:
                if not ok:
                    page.trail = (page.trail + ["couldn't load"])[-6:]

            def close_requested() -> None:
                """The page closed its window: normal once signing in is done. If the panel still isn't on the
                chat a moment later, say so, with where the window went."""
                steps = " \u2192 ".join(page.trail) or "none"
                popup.close()

                def check() -> None:
                    if _dock is not None and _dock.site_key == key() and not _dock.on_chat_page():
                        _dock.say(f"{_sign_in_closed_note()}\nSteps: {steps}", error=True)
                        _dock.sign_in_note = True
                QTimer.singleShot(4000, check)

            page.on_blocked = blocked
            view.urlChanged.connect(url_changed)
            view.loadFinished.connect(load_finished)
            page.windowCloseRequested.connect(close_requested)
            warn("Opening the sign-in page\u2026")
            address.setStyleSheet("color: palette(mid);")
            QTimer.singleShot(0, popup.show)
            return page

    return Page


def _short_address(url: str) -> str:
    """An address without its query or fragment (those can hold one-time sign-in codes), kept short."""
    head = re.split(r"[?#]", url, 1)[0]
    return head[:90] + ("…" if len(head) > 90 else "")


def _sign_in_blocked_note(url: str) -> str:
    """A sign-in window tried to open a page that isn't on the sidebar's list."""
    host = sidebar_sites.host_of(url)
    where = host or _short_address(url) or "a page"
    extra = "" if host else " (not a secure https page)"
    return (f"\u26A0 Blocked: {where}{extra} isn't on the sidebar's list of sign-in pages, so sign-in stopped "
            "there. If you trust it, ask for it to be added to the list.")


def _sign_in_closed_note() -> str:
    """The sign-in page closed its own window, but the sidebar still isn't signed in."""
    return ("The sign-in window closed, but the sidebar still isn't signed in. Press the sign-in button again; if "
            "this keeps happening, copy this note (including the steps) and send it along.")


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
    if host and (always or not sidebar_sites.is_chat_page(url, key, project_path(key))):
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
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)  # so it can be copied
        self.status.hide()
        layout.addWidget(self.status)
        self.view = QWebEngineView(body)
        layout.addWidget(self.view, 1)
        self.setWidget(body)
        self.body_layout = layout
        self.holder: Any = None  # while the panel is closed and something is sent, the page is drawn off screen here
        # Created after the view, so Qt deletes the page before the profile when Anki closes.
        self.profile = _make_profile(self)
        self.site_key = ""
        self.view.setPage(_page_class()(self.profile, self.view, lambda: self.site_key))
        self.loaded = False
        self.sender: Any = None  # the search in progress (or a note that the card is being read)
        self.view.loadStarted.connect(lambda: setattr(self, "loaded", False))
        self.view.loadFinished.connect(self._load_finished)
        self.sign_in_note = False  # a note about the sign-in window, cleared once the chat page is reached
        self.sign_in_prompt = False  # the user just chose an AI that asks to sign in right away (prompt_sign_in)
        self.explain_model_done = ""  # the AI whose model Explain has already picked (Sonnet on Claude) this session
        self.view.urlChanged.connect(self._url_changed)
        self.open_site(chosen_site())
        self.setMinimumWidth(SIDEBAR_MIN_WIDTH)
        self.visibilityChanged.connect(_sync_menu)
        self.visibilityChanged.connect(lambda visible: visible or setattr(_keeper, "armed", False))
        self.visibilityChanged.connect(lambda visible: visible and self.unpark())

    def park(self, width: int = SIDEBAR_START_WIDTH) -> None:
        """Let the page work with the panel closed. A hidden web view is a 0x0 page with nothing on it to type into,
        so the view moves into a window that Qt lays out and draws but never puts on the screen (and that never takes
        the keyboard), at the panel's usual size (or `width`). unpark() puts it back; opening the panel does that by
        itself."""
        if self.holder is not None or self.isVisible():
            return
        holder = QWidget(self, Qt.WindowType.Window)
        holder.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        holder.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        holder.resize(width, PARKED_HEIGHT)
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.view)
        self.holder = holder
        holder.show()

    def unpark(self) -> None:
        if self.holder is None:
            return
        holder, self.holder = self.holder, None
        self.body_layout.addWidget(self.view, 1)
        holder.hide()
        holder.deleteLater()

    def _url_changed(self, url: Any) -> None:
        _show_address(self.address, url.toString(), self.site_key)
        self._clear_sign_in_note()

    def _load_finished(self, _ok: bool) -> None:
        self.loaded = True
        self._clear_sign_in_note()
        self._ask_to_sign_in()

    def _ask_to_sign_in(self) -> None:
        """Right after the user chose an AI in SIGN_IN_RIGHT_AWAY: once its page has loaded, ask them to sign in
        if it isn't on the chat (its sign-in page). Already signed in: nothing is said."""
        if not self.sign_in_prompt or not self.loaded:
            return
        self.sign_in_prompt = False
        if not self.on_chat_page():
            self.say(sign_in_prompt_text(self.site_key), error=True)
            self.sign_in_note = True  # cleared once the chat page is reached

    def _clear_sign_in_note(self) -> None:
        if self.sign_in_note and self.on_chat_page():
            self.sign_in_note = False
            self.say("")

    def open_site(self, key: str) -> None:
        """Open the chosen AI: the user's project with their lecture PDFs if they set one, else a new chat."""
        url = project_url(key) or sidebar_sites.SITES[key]["url"]
        if key == self.site_key and url == getattr(self, "site_url", None):
            return
        if key != self.site_key:
            self.explain_model_done = ""
        self.site_key, self.site_url = key, url
        self.setWindowTitle(sidebar_sites.SITES[key]["name"])
        from aqt.qt import QUrl

        self.view.setUrl(QUrl(url))

    def on_chat_page(self) -> bool:
        return sidebar_sites.is_chat_page(self.view.page().url().toString(), self.site_key, project_path(self.site_key))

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
    """One press of "Explain". Each step checks the page before acting:

    - only on the AI's own chat page (never a sign-in page, someone else's GPT/Gem, or any other page);
    - only into an empty box (a draft the user typed is never sent along);
    - frames on the page are made inert while it works, and the box must have the focus right before every paste
      and every Enter, so nothing goes anywhere else;
    - Enter is pressed again only once the box has kept the card for a while (images still uploading), so a slow
      site doesn't get it twice;
    - whatever happens (the page reloads, a step never answers), it gives up after TIME_LIMIT_MS, and the user's
      clipboard is always put back."""

    def __init__(self, dock: SidebarDock, text: str, images: list[str]) -> None:
        self.dock, self.text, self.images = dock, text, list(images)
        self.site = sites()["sites"][dock.site_key]
        self.args = json.dumps(self.site["input"])
        self.clipboard = QApplication.clipboard()
        self.saved: QMimeData | None = None
        self.skipped = 0
        self.tries = 0
        self.enters = 0
        self.guessed = False
        self.over = False
        self.guarded = False

    def start(self) -> None:
        self.dock.say("Asking...")
        self.dock.view.loadStarted.connect(self._page_left)
        QTimer.singleShot(TIME_LIMIT_MS, lambda: self._finish(
            "That took too long, so nothing more was done. Press Explain to try again.", error=True))
        self._find()

    def _js(self, call: str, then: Callable[[dict], None]) -> None:
        self.dock.run_js(call, lambda r: None if self.over else then(r))

    def _later(self, ms: int, then: Callable[[], None]) -> None:
        QTimer.singleShot(ms, lambda: None if self.over else then())

    def _page_left(self) -> None:
        if self.saved is not None or self.guarded:  # the page changed while the card was going in
            self._finish("The page changed while the card was going in. Press Explain to try again.",
                         error=True)

    def _focus_page(self) -> None:
        # setFocus() does nothing when the Qt view already has the focus, even if the page inside it lost
        # its own focus (a page loaded in place does that), so let go first.
        view = self.dock.view
        view.clearFocus()
        view.setFocus()

    def _find(self) -> None:
        self._focus_page()
        if not self.dock.loaded:
            return self._retry_find()
        if not self.dock.on_chat_page():
            if sidebar_sites.host_of(self.dock.view.url().toString()) in sidebar_sites.CHAT_HOSTS[self.dock.site_key]:
                return self._finish(f"This page isn't one of your own {self.site['name']} chats (it may be someone "
                                    "else's GPT, Gem or shared page), so the card wasn't put here. Start a new "
                                    "chat, then press Explain again.", error=True)
        self._js(f"window.__aic.focus({self.args})", self._focused)

    def _retry_find(self) -> None:
        self.tries += 1
        if self.tries < FIND_TRIES:
            self._later(750, self._find)
            return
        self._finish(f"Couldn't find {self.site['name']}'s message box. If you aren't signed in, sign in here, then "
                     "press Explain again.", error=True)

    def _focused(self, r: dict) -> None:
        if not r.get("found") and r.get("signIn") and self.dock.loaded:
            return self._finish(f"Finish signing in to {self.site['name']} here, then press Explain again.",
                                error=True)
        if not r.get("found"):
            return self._retry_find()
        if r.get("length"):
            return self._finish(f"{self.site['name']}'s message box already has text in it, so nothing was added "
                                "(it would have been sent too). Send or clear it, then press Explain again.",
                                error=True)
        self.guessed = bool(r.get("guessed"))
        self._js("window.__aic.guard(true)", lambda _r: self._guarded())

    def _guarded(self) -> None:
        self.guarded = True
        # Claude: Explain asks Sonnet (quick, and cheaper than Opus), once per AI opened in this Anki session: after
        # that the card goes straight in, and a model you pick yourself in the chat is left alone.
        wants = explain_model(self.dock.site_key)
        if not wants or self.dock.explain_model_done == self.dock.site_key:
            return self._paste_card()
        self.dock.explain_model_done = self.dock.site_key
        # Claude's model button shows no name in a narrow page: zoom out while picking so it does (put back after).
        self.zoom = self.dock.view.zoomFactor()
        width = max(1, self.dock.view.width())
        if width / self.zoom < MODEL_NAME_WIDTH:
            self.dock.view.setZoomFactor(max(0.25, width / MODEL_NAME_WIDTH))
        self._later(MODEL_POLL_MS, lambda: self._pick_model(wants, strict=False, then=self._model_picked))

    def _unzoom(self) -> None:
        zoom = getattr(self, "zoom", None)
        if zoom is not None:
            self.zoom = None
            self.dock.view.setZoomFactor(zoom)

    def _model_picked(self) -> None:
        self._unzoom()
        self._later(MODEL_POLL_MS, self._paste_card)  # the page lays out again at its own width first

    def _paste_card(self) -> None:
        self.saved = _copy_mime(self.clipboard.mimeData())
        self._paste(lambda m: m.setText(self.text), lambda: self._later(PASTE_DELAY_MS, self._check_text))

    # ---- picking the model first: the deck sort's (sidebar_sites.DECK_MODEL, strict: nothing is sent unless the
    # page then shows it) and Explain's (explain_model(): if it can't be picked, the card goes on the chat's model)

    def _pick_model(self, wants: tuple[str, ...], strict: bool, then: Callable[[], None]) -> None:
        self.wants, self.strict, self.after_model = tuple(wants), strict, then
        self.model = ""
        self.model_note = ""
        if not self.wants:
            return then()
        self.picked = ""          # the model word chosen in the menu, once it has been
        self.model_looks = 0
        self.opens = 0            # how many ways of opening the menu were tried (mouse, click, keyboard)
        self.model_js = (json.dumps(self.site.get("model_button", [])), json.dumps(self.site.get("model_option", [])))
        self._model_state()

    def _shows(self, word: str, label: str) -> bool:
        return bool(word) and re.search(rf"\b{re.escape(word)}\b", label or "", re.I) is not None

    def _no_model(self, why: str) -> None:
        buttons, options = self.model_js

        def report(r: dict) -> None:
            try:
                os.makedirs(os.path.dirname(MODEL_REPORT), exist_ok=True)
                with open(MODEL_REPORT, "w", encoding="utf-8") as f:
                    f.write(f"{why}\nPage: {self.dock.view.url().toString().split('?')[0]}\n"
                            + json.dumps(r, indent=1, ensure_ascii=False) + "\n")
            except OSError:
                pass
            self._js("window.__aic.closeMenu()", lambda _r: None)
            if not self.strict:  # Explain: still send the card, on the model the chat already has
                self.model_note = f"{why}, so it went to the model the chat was on."
                return self._later(MODEL_POLL_MS, self.after_model)
            self._finish(f"{why}, so nothing was sent (it would have used a model other than "
                         f"{' or '.join(self.wants)}).", error=True)

        self._js(f"window.__aic.modelReport({buttons}, {options})", report)

    def _model_state(self) -> None:
        buttons, _ = self.model_js

        def seen(r: dict) -> None:
            label = r.get("label", "")
            if r.get("found") and (self._shows(self.wants[0], label) or self._shows(self.picked, label)) \
                    and not r.get("open"):
                self.model = next(w for w in self.wants if self._shows(w, label))
                return self.after_model()
            self.model_looks += 1
            if self.model_looks >= MODEL_LOOKS:
                name = self.site["name"]
                if not r.get("found"):
                    return self._no_model(f"Couldn't find {name}'s model menu to pick {self.wants[0]}")
                return self._no_model(f"{name} stayed on {label or 'another model'} instead of "
                                      f"{self.picked or self.wants[0]}")
            if not r.get("found"):  # the message box is drawn before its model button
                return self._later(MODEL_POLL_MS, self._model_state)
            if self.picked:  # chosen: wait for the button to show it (answering a "Switch model?" question)
                return self._js("window.__aic.confirmSwitch()", lambda _r: self._later(MODEL_POLL_MS, self._model_state))
            self._open_models()

        self._js(f"window.__aic.model({buttons}, {self.args})", seen)

    def _open_models(self) -> None:
        buttons, _ = self.model_js
        way, self.opens = self.opens, self.opens + 1
        self.option_looks = 0
        self.more_tried = False
        self._js(f"window.__aic.openModels({buttons}, {way})",
                 lambda r: self._later(MODEL_POLL_MS, self._choose) if r.get("pressed") else self._model_state())

    def _choose(self) -> None:
        buttons, options = self.model_js
        call = (f"window.__aic.chooseModel({buttons}, {options}, {json.dumps(list(self.wants))}, "
                f"{json.dumps(self.more_tried)})")

        def chose(r: dict) -> None:
            if r.get("chosen"):
                self.picked = r["chosen"]
                self.model_looks = 0
                return self._later(MODEL_POLL_MS, self._model_state)  # checks the page now shows it
            if r.get("more"):
                self.more_tried = True
                return self._later(MODEL_POLL_MS, self._choose)
            self.option_looks += 1
            if not r.get("rows"):
                if self.option_looks < 3:
                    return self._later(MODEL_POLL_MS, self._choose)  # the menu is still opening
                if self.opens < 3:
                    self._js("window.__aic.closeMenu()", lambda _r: None)
                    return self._later(MODEL_POLL_MS, self._open_models)  # that way didn't open it: try the next
                return self._no_model(f"{self.site['name']}'s model menu didn't open")
            if self.option_looks < 3:
                return self._later(MODEL_POLL_MS, self._choose)  # rows still coming in
            self._no_model(f"{' and '.join(self.wants)} aren't in {self.site['name']}'s model menu"
                           if len(self.wants) > 1 else f"{self.wants[0]} isn't in {self.site['name']}'s model menu")

        self._js(call, chose)


    def _when_focused(self, then: Callable[[], None]) -> None:
        """Run `then` only if the message box has the keyboard focus right now (refocusing it once if not)."""
        def check(r: dict, again: bool) -> None:
            if r.get("focused"):
                return then()
            if not again:
                return self._finish(FOCUS_LOST, error=True)
            self._js(f"window.__aic.focus({self.args})",
                     lambda _r: self._js(f"window.__aic.focused({self.args})", lambda r2: check(r2, False)))

        if not self.dock.on_chat_page():
            return self._finish("The page changed while the card was going in.", error=True)
        self._focus_page()
        self._js(f"window.__aic.focused({self.args})", lambda r: check(r, True))

    def _paste(self, fill: Callable[[QMimeData], None], then: Callable[[], None]) -> None:
        from aqt.qt import QWebEnginePage

        def go() -> None:
            data = QMimeData()
            fill(data)
            self.clipboard.setMimeData(data)
            self.dock.view.page().triggerAction(QWebEnginePage.WebAction.Paste)
            then()

        self._when_focused(go)

    def _snippet(self) -> str:
        first = next((line for line in self.text.splitlines() if line.strip()), self.text)
        return first.strip()[:60]

    def _contains(self, then: Callable[[dict], None]) -> None:
        self._js(f"window.__aic.contains({self.args}, {json.dumps(self._snippet())})", then)

    def _check_text(self) -> None:
        self._contains(self._text_checked)

    def _text_checked(self, r: dict) -> None:
        if r.get("contains"):
            return self._next_image()
        # The paste didn't land in the box: put the text in directly (straight into the box, focus or not).
        self._js(f"window.__aic.insertText({self.args}, {json.dumps(self.text)})", self._typed)

    def _typed(self, r: dict) -> None:
        if not r.get("contains"):
            return self._finish("Couldn't put the card into the chat box. Click in the box and press Explain "
                                "again.", error=True)
        self._next_image()

    def _next_image(self) -> None:
        while self.images:
            image = QImage(self.images.pop(0))
            if image.isNull():
                self.skipped += 1
                continue
            self._paste(lambda m, img=image: m.setImageData(img), lambda: self._later(IMAGE_DELAY_MS, self._next_image))
            return
        self._restore_clipboard()
        self._enter()

    def _enter(self) -> None:
        def press() -> None:
            self.enters += 1
            self.dock.press_enter()
            self.waited = 0
            self._later(SEND_POLL_MS, lambda: self._contains(self._sent_checked))

        self._when_focused(press)

    def _sent_checked(self, r: dict) -> None:
        if r.get("found") and not r.get("contains"):
            note = f" ({self.skipped} image(s) couldn't be read.)" if self.skipped else ""
            return self._finish(note.strip())
        self.waited += SEND_POLL_MS
        if self.waited < SEND_WAIT_MS:  # slow sites clear the box late: wait before pressing again
            return self._later(SEND_POLL_MS, lambda: self._contains(self._sent_checked))
        if self.enters >= MAX_ENTERS:
            return self._finish("The card is in the chat box but couldn't be sent. Press Enter in the box.",
                                error=True)
        if self.enters == 2:  # Enter isn't doing it: try the send button in the box's own form, once
            self.enters += 1
            self.waited = 0
            return self._js(f"window.__aic.submit({json.dumps(self.site['submit'])}, {self.args})",
                            lambda _r: self._later(SEND_POLL_MS, lambda: self._contains(self._sent_checked)))
        self._enter()

    def _restore_clipboard(self) -> None:
        if self.saved is not None:
            saved, self.saved = self.saved, None
            # Put the user's clipboard back once the page has finished reading ours.
            QTimer.singleShot(PASTE_DELAY_MS, lambda: self.clipboard.setMimeData(saved))

    def _finish(self, message: str, error: bool = False) -> None:
        if self.over:
            return
        self.over = True
        self._restore_clipboard()
        try:
            self.dock.view.loadStarted.disconnect(self._page_left)
        except (TypeError, RuntimeError):
            pass
        if self.guarded:
            self.dock.run_js("window.__aic.guard(false)", lambda _r: None)
        if self.guessed and not error:
            print("AI Assistant Connector: sidebar used a guessed message box; the site may have changed.")
        self._unzoom()
        if not error and getattr(self, "model_note", ""):
            message = f"{message} {self.model_note}".strip()
        self.dock.say(message, error)
        self.dock.sender = None
        if not error:
            _after_explain()
        else:
            # The card was going into the page, so the keyboard is there: give it back, or Anki's review keys (Space,
            # 1-4, a phone remote) would go to the chat page and do nothing in Anki. The message stays in view.
            _focus_reviewer()


# ---------------------------------------------------------------- sending from the deck list, panel closed

# What the deck list's 🗂️ button sends (deck_actions.py; it's shown only while Anki is connected to the sidebar's AI).
# The AI reads the deck itself through this add-on's connector, so only the name goes.
DECK_PROMPT = (
    "Look at the provided anki deck based on the name.\n\n"
    "Pull data from just the first 2 fields.\n\n"
    "Organize conceptually into subdecks of around 15-25 cards and order the subdecks so that they conceptually "
    "build on each other. Only pull the text field and the text in the \"extra\" field."
)


def deck_message(name: str) -> str:
    return f"Deck name: {name}\n\n{DECK_PROMPT}"


def connected_ai() -> str | None:
    """The sidebar's AI (its name) if it can read this Anki right now: remote access is online and that AI is one of
    the apps approved to use it (AIConnector > Connect to AI...). None otherwise (Gemini never: it can't use
    connectors)."""
    from . import remote, setup

    name = sidebar_sites.SITES[chosen_site()]["name"]
    try:
        if setup.status()[0] != "online":
            return None
        if not any(app.get("name") == name for app in remote.connected_apps()):
            return None
    except Exception:  # noqa: BLE001 - can't tell, so not connected
        return None
    return name


class _QuietSender(_Sender):
    """Sends text to the AI without opening the panel (the deck list's 🗂️ button). The same checks as Explain (only
    on the AI's own chat page, only into an empty box, frames made inert, a time limit), but it never touches the
    clipboard or the keyboard focus: the text is put straight into the box and Enter is sent to the page, which works
    while the page is drawn off screen (SidebarDock.park). `done(sent, why)` is called once, with why it wasn't."""

    def __init__(self, dock: SidebarDock, text: str, done: Callable[[bool, str], None]) -> None:
        super().__init__(dock, text, [])
        self.done = done

    def start(self) -> None:
        self.dock.park(PARKED_WIDE if sidebar_sites.DECK_MODEL.get(self.dock.site_key) else SIDEBAR_START_WIDTH)
        super().start()

    def _focus_page(self) -> None:
        pass  # the keyboard stays where the user is

    def _guarded(self) -> None:
        self.guarded = True
        # The deck sort is strict: nothing is sent unless the page shows one of these models.
        if sidebar_sites.DECK_MODEL.get(self.dock.site_key):
            self.dock.explain_model_done = ""  # it may leave the chat on Haiku: the next Explain picks its model again
        self._pick_model(sidebar_sites.DECK_MODEL.get(self.dock.site_key, ()), strict=True, then=self._type)

    def _type(self) -> None:
        self._js(f"window.__aic.insertText({self.args}, {json.dumps(self.text)})", self._typed)

    def _enter(self) -> None:
        def press(r: dict) -> None:
            if not r.get("active"):
                return self._finish(f"{self.site['name']}'s message box lost its place.", error=True)
            self.enters += 1
            self.dock.press_enter()
            self.waited = 0
            self._later(SEND_POLL_MS, lambda: self._contains(self._sent_checked))

        if not self.dock.on_chat_page():
            return self._finish("The page changed while the text was going in.", error=True)
        self._js(f"window.__aic.focus({self.args})", lambda _r: self._js(f"window.__aic.holds({self.args})", press))

    def _finish(self, message: str, error: bool = False) -> None:
        if self.over:
            return
        self.over = True
        try:
            self.dock.view.loadStarted.disconnect(self._page_left)
        except (TypeError, RuntimeError):
            pass
        if self.guarded:
            self.dock.run_js("window.__aic.guard(false)", lambda _r: None)
        self.dock.sender = None
        self.dock.say("")  # Explain's "Asking..." isn't left for the next time the panel opens
        if not self.dock.isVisible():
            self.dock.unpark()  # stop drawing the page off screen
        self.done(not error, _reason(message, self.site["name"]) if error else getattr(self, "model", ""))


def _reason(message: str, site_name: str) -> str:
    """Explain's messages say what to do next in the panel. With the panel closed, say it for the deck list."""
    low = message.lower()
    if "sign in" in low or "signing in" in low:
        return f"sign in to {site_name} in the AI sidebar first (Tools > 🤖 AI sidebar > Show AI sidebar)."
    if "already has text" in low:
        return f"{site_name}'s message box in the AI sidebar already has text in it. Send or clear it first."
    if "isn't one of your own" in low:
        return f"the AI sidebar is on a page that isn't one of your own {site_name} chats. Start a new chat there."
    if "too long" in low:
        return "it took too long."
    return message.split(". ")[0].rstrip(".") + "."


def send_quietly(text: str, done: Callable[[bool, str], None]) -> None:
    """Send text to the sidebar's AI without opening the panel; the panel's browser starts (off screen) if it hasn't
    yet. done(sent, why_not) is called once."""
    dock = _dock if _dock is not None else show(False)
    if dock.sender is not None:
        return done(False, "the AI sidebar is busy with another message.")
    dock.sender = _QuietSender(dock, text, done)
    dock.sender.start()


# ---------------------------------------------------------------- the front of the card, as the user sees it

_front_cache: dict[int, dict] = {}


def _card_visible_js() -> str:
    with open(os.path.join(HERE, "card_visible.js"), encoding="utf-8") as f:
        return f.read()


def _read_reviewer(done: Callable[[dict | None], None]) -> None:
    """What the reviewer shows right now (card_visible.js), run in its own JavaScript world so card scripts
    can't interfere."""
    from aqt.qt import QWebEngineScript

    web = getattr(mw.reviewer, "web", None)
    if web is None:
        return done(None)

    def parse(result: Any) -> None:
        try:
            done(json.loads(result) if isinstance(result, str) else None)
        except ValueError:
            done(None)

    web.page().runJavaScript(_card_visible_js(), QWebEngineScript.ScriptWorldId.ApplicationWorld, parse)


def _remember_front(card: Any) -> None:
    """Keep what the front looked like, for cards whose answer side doesn't repeat the front (no <hr id=answer>, e.g.
    AnKing's cloze back). Kept even while the sidebar is closed: Explain is often pressed for the first time with the
    answer already showing."""
    card_id = getattr(card, "id", None)

    def capture() -> None:
        if getattr(mw.reviewer, "state", "") == "question" and getattr(mw.reviewer.card, "id", None) == card_id:
            _read_reviewer(lambda r: r and _front_cache.update({card_id: r}))

    _front_cache.clear()
    QTimer.singleShot(700, capture)


def read_front(done: Callable[[tuple[str, list[str]] | None, str], None]) -> None:
    """(text, image files) of the front of the card being studied, only what the user can see; or None and why.
    With the answer showing on a card whose back doesn't repeat the front and whose front wasn't kept, it's what the
    answer side shows (still only what the user can see), marked as such."""
    card = getattr(getattr(mw, "reviewer", None), "card", None)
    if mw.state != "review" or card is None:
        return done(None, "Start reviewing a deck, then press Explain to bring the card you're on into the chat.")
    answer_showing = getattr(mw.reviewer, "state", "") == "answer"

    def got(r: dict | None) -> None:
        answer_side = False
        if r is not None and answer_showing and not r.get("frontShown"):
            # The answer side doesn't repeat the front: use what it looked like, else what's on screen now.
            kept = _front_cache.get(card.id)
            if kept is not None:
                r = kept
            else:
                answer_side = True
        if r is None:
            return done(None, "Couldn't read this card. Press Explain again.")
        text, files = card_front.resolve(r.get("text", ""), r.get("images", []), mw.col.media.dir())
        if answer_side:
            text = card_front.ANSWER_SIDE_NOTE + "\n\n" + text
        done((text, files), "")

    _read_reviewer(got)


_last_press = 0.0
_last_step_press = 0.0


def send_card() -> None:
    dock = show(True)
    if dock.sender is not None:
        return
    _keeper.armed = False
    dock.sender = "reading the card"  # busy from the press on: a second press while reading does nothing

    def go(front: tuple[str, list[str]] | None, why: str) -> None:
        dock.sender = None
        if front is None:
            dock.say(why, True)
            return
        text, images = front
        context = _card_context(getattr(mw.reviewer, "card", None))
        dock.sender = _Sender(dock, card_front.message(prompt_text(), text, len(images), context), images)
        dock.sender.start()

    read_front(go)


# ---------------------------------------------------------------- after Explain: Anki keeps the keyboard

CLOSE_CHECK_MS = 250   # a key or click that was itself Explain (shortcut, button) starts a new one within this
MODIFIER_KEYS = {Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta, Qt.Key.Key_AltGr,
                 Qt.Key.Key_CapsLock}
# Whether a click in the panel was meant for its page: typing in a text box, or selecting text to copy.
_WANTS_KEYS_JS = """(function () {
  var a = document.activeElement, sel = String(window.getSelection ? window.getSelection() : "");
  var edit = !!a && (a.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName));
  return JSON.stringify({edit: edit, selected: sel.length > 0});
})()"""


def _focus_reviewer() -> None:
    web = getattr(getattr(mw, "reviewer", None), "web", None)
    if mw.state == "review" and web is not None:
        web.setFocus()


def _after_explain() -> None:
    """The card went out: give the keyboard back to the review screen, and close the panel at the next key or click
    there (it still does what it normally does, e.g. Space shows the answer), unless "Keep the sidebar open" is on."""
    if _dock is None or not _dock.isVisible():
        return
    _keeper.install()
    _keeper.armed = True
    _focus_reviewer()


def _in_dock(widget: Any) -> bool:
    return _dock is not None and widget is not None and (widget is _dock or _dock.isAncestorOf(widget))


class _FocusKeeper(QObject):
    """Watches Anki's keys and clicks after an Explain (`armed`):

    - a key pressed or a click in Anki's main window, outside the panel, closes the panel;
    - a click in the panel hands the keyboard straight back to the review screen, unless it went into a text box (a
      follow-up question) or selected text, so review keys keep working."""

    def __init__(self) -> None:
        super().__init__()
        self.armed = False
        self.installed = False
        self.close_pending = False

    def install(self) -> None:
        if not self.installed:
            QApplication.instance().installEventFilter(self)
            self.installed = True

    def eventFilter(self, obj: Any, event: Any) -> bool:  # noqa: N802 - Qt's name
        try:
            if self.armed and _dock is not None and _dock.isVisible():
                kind = event.type()
                # Anki's review keys (Space, 1-4, ...) are shortcuts: Qt asks first (ShortcutOverride), runs the
                # shortcut and never sends a KeyPress. Keys from a phone remote are the same keys.
                if kind in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):
                    self._key(event)
                elif kind == QEvent.Type.MouseButtonPress and isinstance(obj, QWidget):
                    self._click(obj)
        except RuntimeError:  # a widget Qt has already deleted
            pass
        return False  # never swallow anything: the key or click still does its normal job

    def _key(self, event: Any) -> None:
        if event.key() in MODIFIER_KEYS:
            return
        focus = QApplication.focusWidget()
        if focus is not None and focus.window() is mw and not _in_dock(focus):
            self._close_soon()

    def _click(self, widget: QWidget) -> None:
        if widget.window() is not mw:
            return
        if not _in_dock(widget):
            return self._close_soon()
        QTimer.singleShot(0, self._give_back_focus)

    def _give_back_focus(self) -> None:
        from aqt.qt import QWebEngineScript

        dock = _dock
        if dock is None or not self.armed:
            return

        def got(result: Any) -> None:
            try:
                r = json.loads(result) if isinstance(result, str) else {}
            except ValueError:
                r = {}
            if self.armed and _dock is dock and not r.get("edit") and not r.get("selected"):
                _focus_reviewer()

        # Run after the page has handled the click (focus moved, selection made).
        QTimer.singleShot(50, lambda: dock.view.page().runJavaScript(
            _WANTS_KEYS_JS, QWebEngineScript.ScriptWorldId.ApplicationWorld, got))

    def _close_soon(self) -> None:
        if self.close_pending or keep_open():
            return
        self.close_pending = True

        def close() -> None:
            self.close_pending = False
            # Not if that key or click was Explain itself (its shortcut or button), which is running again now.
            if self.armed and _dock is not None and _dock.sender is None:
                self.armed = False
                _dock.hide()
                _focus_reviewer()

        QTimer.singleShot(CLOSE_CHECK_MS, close)


_keeper = _FocusKeeper()


def _review_moved_on(*_args: Any) -> None:
    """The answer was shown or the card answered, by any means: a phone remote, another add-on, the MCP tools, as well
    as Anki's own keys and buttons. None of the first ones press a key or click in Anki, so the keeper never sees
    them; this closes the panel after an Explain all the same (unless "Keep the sidebar open" is on)."""
    if _keeper.armed and _dock is not None and _dock.isVisible():
        _keeper._close_soon()


# ---------------------------------------------------------------- signing out

def _close_browser() -> None:
    """Take the sidebar (and its browser profile) down; the next show() starts a fresh one."""
    global _dock
    if _dock is None:
        return
    dock, _dock = _dock, None
    if dock.sender not in (None, "reading the card") and hasattr(dock.sender, "_finish"):
        dock.sender._finish("Signed out.", error=True)
    try:
        dock.profile.cookieStore().deleteAllCookies()
        dock.profile.clearHttpCache()
    except Exception:  # noqa: BLE001 - deleting the folder below covers it
        pass
    try:
        _closing_profiles[0] += 1
        dock.profile.destroyed.connect(lambda *_: _closing_profiles.__setitem__(0, max(0, _closing_profiles[0] - 1)))
    except Exception:  # noqa: BLE001 - then the retries just run until the folder stays gone or time runs out
        _closing_profiles[0] = max(0, _closing_profiles[0] - 1)
    mw.removeDockWidget(dock)
    dock.hide()
    dock.deleteLater()
    _sync_menu()


def sign_out(ask: bool = True) -> bool:
    """Sign out of the AI in the sidebar: its cookies, site storage and cache are deleted from this computer."""
    from aqt.qt import QMessageBox

    if ask:
        answer = QMessageBox.question(
            mw, "Sign out of AI sidebar",
            "Sign out of the AI in the sidebar and delete its saved sign-in from this computer?\n\n"
            "You'll need to sign in again the next time you use Explain.")
        if answer != QMessageBox.StandardButton.Yes:
            return False
    _close_browser()
    _front_cache.clear()
    _forget_saved_sign_in_soon()
    return True


# ---------------------------------------------------------------- showing it

# AIs whose sidebar opens as soon as the user chooses them, asking them to sign in there and then, so the first
# Explain doesn't stop at a sign-in page.
SIGN_IN_RIGHT_AWAY = ("claude",)


def sign_in_prompt_text(key: str) -> str:
    name = sidebar_sites.SITES[key]["name"]
    return f"Sign in to {name} here now, so Explain can send your cards to it. You only need to do this once."


def prompt_sign_in(key: str) -> None:
    """The user chose this AI: if it's one that asks for sign-in right away, open the sidebar on it now and ask
    them to sign in (unless they already are)."""
    if key not in SIGN_IN_RIGHT_AWAY or key != chosen_site():
        return
    dock = show(True)
    dock.open_site(key)
    dock.sign_in_prompt = True
    dock._ask_to_sign_in()  # the page may already be loaded (it was open on this AI)


def show(visible: bool = True) -> SidebarDock:
    global _dock
    if _dock is None:
        _dock = SidebarDock()
        mw.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, _dock)
        # Leave the review area at least ~600px wide when the window allows, so Anki keeps showing the bottom bar's
        # Edit / Explain / More buttons (it hides them below 584px).
        width = max(SIDEBAR_MIN_WIDTH, min(SIDEBAR_START_WIDTH, mw.width() - 600))
        mw.resizeDocks([_dock], [width], Qt.Orientation.Horizontal)
    if visible:
        _dock.unpark()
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
    _sync_ai_menu()
    action = _menu_actions.get("send")
    if action is not None:
        _set_shortcut(action)
    if _step_key is not None:
        _install_step_shortcut()
    _refresh_step_title()


_step_key: Any = None  # To Step Deck's keyboard shortcut (a QShortcut on the main window: it has no menu item)


def _install_step_shortcut() -> None:
    """Give To Step Deck its shortcut, unless something else in Anki (another add-on) already uses it."""
    from aqt.qt import QShortcut

    global _step_key
    if _step_key is None:
        _step_key = QShortcut(mw)
        _step_key.activated.connect(lambda: move_to_step_deck())
    keys = QKeySequence(_step_shortcut())
    exact = QKeySequence.SequenceMatch.ExactMatch
    taken = [] if keys.isEmpty() else (
        [a.text() for a in mw.findChildren(QAction) if a.shortcut().matches(keys) == exact]
        + ["another add-on's shortcut" for q in mw.findChildren(QShortcut)
           if q is not _step_key and q.key().matches(keys) == exact])
    if taken:
        print(f"AI Assistant Connector: {keys.toString()} is already used by {taken[0]!r}; To Step Deck has no "
              "shortcut. Change step_deck_shortcut in the add-on's config.")
        keys = QKeySequence()
    _step_key.setKey(keys)


def _set_shortcut(action: QAction, shortcut: str | None = None, what: str = "Explain",
                  key: str = "sidebar_shortcut") -> None:
    """Give Explain (or To Step Deck) its shortcut, unless something else in Anki (another add-on) already uses it."""
    keys = QKeySequence(shortcut if shortcut is not None else _shortcut())
    taken = [a.text() for a in mw.findChildren(QAction) if a is not action and not keys.isEmpty()
             and a.shortcut().matches(keys) == QKeySequence.SequenceMatch.ExactMatch]
    if taken:
        print(f"AI Assistant Connector: {keys.toString()} is already used by {taken[0]!r}; {what} has no "
              f"shortcut. Change {key} in the add-on's config.")
        keys = QKeySequence()
    action.setShortcut(keys)


def _shortcut() -> str:
    return str(_config().get("sidebar_shortcut") or DEFAULT_SHORTCUT)


def _step_shortcut() -> str:
    return str(_config().get("step_deck_shortcut") or DEFAULT_STEP_SHORTCUT)


# ---------------------------------------------------------------- To Step Deck: the card into the AnKing Step Deck

def step_deck() -> str:
    """Where To Step Deck moves the card: the deck in the config's step_deck (a subdeck as "Parent::Child"), or
    the AnKing Step Deck when that's empty. Spaces around each part are dropped, as Anki does."""
    raw = _config().get("step_deck")
    name = "::".join(p.strip() for p in raw.split("::")) if isinstance(raw, str) else ""
    return name if name.strip(":") and all(p for p in name.split("::")) else STEP_DECK


def step_deck_cards(col: Any, card_ids: list[int], deck_id: int) -> list[int]:
    """The cards that aren't in the target deck yet. A card already in it or in one of its subdecks
    stays where it is; a card in a filtered deck counts by its home deck."""
    inside = set(col.decks.deck_and_child_ids(deck_id))
    out = []
    for cid in card_ids:
        card = col.get_card(cid)
        if (card.odid or card.did) not in inside:
            out.append(cid)
    return out


def move_to_step_deck() -> None:
    """Move the card being reviewed, and only that card (its siblings, such as the note's other clozes, stay put),
    into the To Step Deck target (step_deck(): the AnKing Step Deck unless changed; made if it doesn't exist yet),
    as one Edit > Undo step."""
    from aqt.utils import tooltip

    card = getattr(getattr(mw, "reviewer", None), "card", None)
    if mw.state != "review" or card is None or mw.col is None:
        tooltip("Start reviewing a deck, then press To Step Deck to move the card you're on.")
        return
    col = mw.col
    target = step_deck()
    deck_id = col.decks.id_for_name(target)
    if deck_id is not None and col.decks.is_filtered(deck_id):
        tooltip(f"{target} is a filtered deck, so no cards can be moved into it. Choose another deck in "
                "AI sidebar settings.")
        return
    created = deck_id is None
    cids = [card.id] if created else step_deck_cards(col, [card.id], deck_id)
    if not cids:
        tooltip(f"This card is already in {target}.")
        return
    made = f" (made the deck {target})" if created else ""
    done = lambda _out: tooltip(f"Moved this card to {target}{made}. Edit > Undo puts it back.")
    if not created:
        from aqt.operations.card import set_card_deck

        set_card_deck(parent=mw, card_ids=cids, deck_id=deck_id).success(done).run_in_background()
        return
    from aqt.operations import CollectionOp

    def make_and_move(col: Any) -> Any:
        """Make the deck and move the cards as one Edit > Undo step (undo takes the new deck away too)."""
        pos = col.add_custom_undo_entry(f"Move to {target}")
        col.set_deck(cids, col.decks.id(target, create=True))
        return col.merge_undo_entries(pos)

    CollectionOp(parent=mw, op=make_and_move).success(done).run_in_background()


# ---------------------------------------------------------------- settings window

def _typed_step_deck(text: str) -> str:
    """What to save for the deck typed in the settings: empty for the default, so the config stays default."""
    name = "::".join(p.strip() for p in text.split("::"))
    return "" if name in ("", STEP_DECK) else name


def _fit_on_screen(dialog, content, scroll) -> None:
    """Size the settings window to show everything, but never taller than the screen (the groups scroll then)."""
    hint = dialog.sizeHint()
    # The scroll area's own hint is small: add what its content needs to show without a scroll bar.
    want_h = hint.height() - scroll.sizeHint().height() + content.sizeHint().height()
    want_w = max(hint.width(), content.sizeHint().width() + scroll.verticalScrollBar().sizeHint().width())
    screen = (dialog.screen() or mw.screen()).availableGeometry()
    room = screen.height() - 60  # the title bar and a little margin
    dialog.resize(min(want_w, screen.width() - 40), max(200, min(want_h, room)))


INSTRUCTIONS_FOLD = "Edit the instructions and see what's sent"


def show_settings() -> None:
    from aqt.qt import QFrame, QGroupBox, QHBoxLayout, QPlainTextEdit, QPushButton, QScrollArea, QToolButton, QWidget

    dialog = QDialog(mw)
    dialog.setWindowTitle("AI sidebar settings")
    window = QVBoxLayout(dialog)
    # The groups scroll; the tip and Save/Cancel stay pinned below them, so they are on screen even when the
    # settings are taller than the screen (a laptop, or Windows scaled to 150%).
    scroll = QScrollArea(dialog)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    content = QWidget(scroll)
    outer = QVBoxLayout(content)
    outer.setContentsMargins(0, 0, 0, 0)
    scroll.setWidget(content)
    window.addWidget(scroll)
    # Two groups: the panel itself (which AI, when it opens, sign-in), then what Explain asks.
    panel_box = QGroupBox("Sidebar", dialog)
    layout = QVBoxLayout(panel_box)
    outer.addWidget(panel_box)
    layout.addWidget(QLabel("AI to use:"))
    choice = QComboBox(dialog)
    for key, site in sidebar_sites.SITES.items():
        choice.addItem(site["name"], key)
    choice.setCurrentIndex(list(sidebar_sites.SITES).index(chosen_site()))
    chosen_before = chosen_site()
    layout.addWidget(choice)

    # The project with the user's lecture PDFs, one per AI.
    typed = dict(projects())
    project_label = QLabel("", dialog)
    project_label.setWordWrap(True)
    layout.addWidget(project_label)
    project = QLineEdit(dialog)
    layout.addWidget(project)
    project_error = QLabel("", dialog)
    project_error.setStyleSheet("color: #c0392b;")
    project_error.setWordWrap(True)
    project_error.hide()
    layout.addWidget(project_error)
    examples = {"chatgpt": ("a ChatGPT project", "https://chatgpt.com/g/g-p-.../project"),
                "claude": ("a Claude project", "https://claude.ai/project/..."),
                "gemini": ("a Gemini Gem", "https://gemini.google.com/gem/...")}
    current = {"key": choice.currentData()}

    def show_project(_index: int = 0) -> None:
        typed[current["key"]] = project.text().strip()
        key = current["key"] = choice.currentData()
        what, example = examples[key]
        project_label.setText(f"Lecture PDFs (optional): address of {what} holding them.")
        project.setPlaceholderText(example)
        project.setText(typed.get(key, ""))
        project_error.hide()

    show_project()
    choice.currentIndexChanged.connect(show_project)

    auto = QCheckBox("Open when I start reviewing", dialog)
    auto.setChecked(_config().get("sidebar_show_when_reviewing", False) is True)
    layout.addWidget(auto)
    stay_open = QCheckBox("Keep the sidebar open after Explain", dialog)
    stay_open.setToolTip("Off: your next key or click closes it.")
    stay_open.setChecked(keep_open())
    layout.addWidget(stay_open)
    keep = QCheckBox("Stay signed in", dialog)
    keep.setToolTip("Off: saving signs you out now, and closing Anki signs you out each time.")
    keep.setChecked(stay_signed_in())
    layout.addWidget(keep)

    explain_box = QGroupBox("What Explain asks", dialog)
    layout = QVBoxLayout(explain_box)
    outer.addWidget(explain_box)
    histology = QCheckBox("Histology mode", dialog)
    histology.setToolTip("Also asks what to look for on a histology image or slide.")
    histology.setChecked(histology_mode())
    layout.addWidget(histology)
    # The instructions and the preview of what's sent are folded away (most people never change them): a heading
    # shows them; it says "(your own)" when the instructions aren't the built-in ones.
    edit_fold = QToolButton(dialog)
    edit_fold.setObjectName("edit_instructions")
    edit_fold.setCheckable(True)
    edit_fold.setAutoRaise(True)
    edit_fold.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    edit_fold.setArrowType(Qt.ArrowType.RightArrow)
    layout.addWidget(edit_fold)
    edit_panel = QWidget(dialog)
    edit_panel.setObjectName("instructions_panel")
    layout.addWidget(edit_panel)
    layout = QVBoxLayout(edit_panel)
    layout.setContentsMargins(0, 0, 0, 0)
    heading = QHBoxLayout()
    heading.addWidget(QLabel("Instructions to the AI:"))
    heading.addStretch()
    reset = QPushButton("Reset to default", dialog)
    reset.setToolTip("Restore the built-in instructions.")
    reset.setAutoDefault(False)
    reset.clicked.connect(lambda: prompt.setPlainText(standard_prompt(histology.isChecked())))
    heading.addWidget(reset)
    layout.addLayout(heading)
    prompt = QPlainTextEdit(prompt_text(), dialog)
    prompt.setMinimumHeight(90)
    layout.addWidget(prompt)

    # Exactly what Explain sends: the instructions above, then (Histology mode) the note about the card, then the
    # card. The card you're on when reviewing, else a stand-in.
    layout.addWidget(QLabel("What Explain sends to the AI:"))
    sent = QPlainTextEdit(dialog)
    sent.setReadOnly(True)
    sent.setMinimumHeight(150)
    sent.setStyleSheet("QPlainTextEdit { background: palette(window); }")
    layout.addWidget(sent)
    card_now: dict = {"text": SAMPLE_CARD, "images": 0, "card": None}

    def show_sent() -> None:
        context = _card_context(card_now["card"], histology.isChecked()) if card_now["card"] is not None else ""
        sent.setPlainText(card_front.message(prompt.toPlainText(), card_now["text"], card_now["images"], context))

    def mode_switched(on: bool) -> None:
        # Standard instructions follow the mode; instructions the user wrote are left alone.
        if prompt.toPlainText().strip() in STANDARD_PROMPTS:
            prompt.setPlainText(standard_prompt(on))
        show_sent()

    histology.toggled.connect(mode_switched)
    prompt.textChanged.connect(show_sent)
    show_sent()

    def name_fold() -> None:
        own = prompt.toPlainText().strip() not in STANDARD_PROMPTS
        edit_fold.setText(INSTRUCTIONS_FOLD + (" (your own)" if own else ""))

    def fold(on: bool) -> None:
        edit_fold.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        edit_panel.setVisible(on)
    prompt.textChanged.connect(name_fold)
    edit_fold.toggled.connect(fold)
    name_fold()
    fold(False)

    def got_card(front: tuple[str, list[str]] | None, _why: str) -> None:
        if front is None:
            return
        try:
            card_now.update(text=front[0], images=len(front[1]), card=getattr(mw.reviewer, "card", None))
            show_sent()
        except RuntimeError:  # the window was closed first
            pass

    if mw.state == "review":
        read_front(got_card)

    # Where the To Step Deck button (beside Explain) moves the card on screen.
    step_box = QGroupBox("To Step Deck button", dialog)
    layout = QVBoxLayout(step_box)
    outer.addWidget(step_box)
    layout.addWidget(QLabel("Moves the card on screen into this deck (it is made if it doesn't exist):"))
    step_choice = QComboBox(dialog)
    step_choice.setEditable(True)
    step_choice.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    names = [STEP_DECK]
    try:
        names += sorted((d.name for d in mw.col.decks.all_names_and_ids(include_filtered=False)
                         if d.name != STEP_DECK), key=str.lower)
    except Exception:  # noqa: BLE001 - no collection open: the default and whatever is typed
        pass
    step_choice.addItems(names)
    step_choice.setCurrentText(step_deck())
    step_choice.setToolTip(f"Pick a deck or type one; a subdeck as Parent::Child. Empty: {STEP_DECK}.")
    layout.addWidget(step_choice)
    step_error = QLabel("", dialog)
    step_error.setStyleSheet("color: #c0392b;")
    step_error.setWordWrap(True)
    step_error.hide()
    layout.addWidget(step_error)
    tip = QLabel(f"Explain: {_shortcut()} or the Explain button while reviewing.")
    tip.setWordWrap(True)
    window.addWidget(tip)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    window.addWidget(buttons)
    dialog.setMinimumWidth(520)

    def save() -> None:
        typed[current["key"]] = project.text().strip()
        for key, url in typed.items():
            if url and not sidebar_sites.project_url(url, key):
                choice.setCurrentIndex(list(sidebar_sites.SITES).index(key))
                project_error.setText(f"That isn't the address of {examples[key][0]}. It should look like "
                                      f"{examples[key][1]}")
                project_error.show()
                return
        name = "::".join(p.strip() for p in step_choice.currentText().split("::"))
        if name and not all(name.split("::")):
            step_error.setText("That isn't a deck name: an empty part between the :: marks.")
            step_error.show()
            return
        try:
            did = mw.col.decks.id_for_name(name) if name else None
            filtered = did is not None and mw.col.decks.is_filtered(did)
        except Exception:  # noqa: BLE001 - no collection open: checked again when the button is pressed
            filtered = False
        if filtered:
            step_error.setText(f"{name} is a filtered deck: cards can't be moved into it. Choose another deck.")
            step_error.show()
            return
        dialog.accept()

    buttons.accepted.connect(save)
    buttons.rejected.connect(dialog.reject)
    _fit_on_screen(dialog, content, scroll)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        if keep.isChecked() != stay_signed_in():
            # Switching starts a fresh browser; switching off also deletes what was saved.
            _close_browser()
            if not keep.isChecked():
                _forget_saved_sign_in_soon()
        text = prompt.toPlainText().strip()
        _save_config(sidebar_ai=choice.currentData(), sidebar_show_when_reviewing=auto.isChecked(),
                     sidebar_keep_open=stay_open.isChecked(), sidebar_histology_mode=histology.isChecked(),
                     sidebar_stay_signed_in=keep.isChecked(),
                     step_deck=_typed_step_deck(step_choice.currentText()),
                     sidebar_prompt=text if text and text not in STANDARD_PROMPTS else "",
                     sidebar_projects={k: sidebar_sites.project_url(v, k) for k, v in typed.items() if v})
        apply_config()
        if choice.currentData() != chosen_before:
            prompt_sign_in(choice.currentData())


# ---------------------------------------------------------------- menu and hooks

# Laid out like AnkiTerminator's: not in the add-on's own AIConnector menu, but in a submenu of Anki's Tools menu,
# plus an "AI" link in Anki's top toolbar (after Sync) that opens the sidebar.
MENU_TITLE = "🤖 AI sidebar"
SHOW_LABEL = "Show AI sidebar"           # the submenu's on/off item (not just "AI sidebar", the submenu's own name)
SIGNPOST_LABEL = "🤖 AI sidebar settings..."  # in the AIConnector menu, where people look first
TOOLBAR_LABEL = "AI"
TOOLBAR_ID = "aic-sidebar-toolbar"
TOOLBAR_CMD = "aiconnector_sidebar_toolbar_clicked"
TOOLBAR_INDEX = 5  # after Decks, Add, Browse, Stats and Sync
MENU_AI_ORDER = ("claude", "gemini", "chatgpt")  # the AI choices in Tools > 🤖 AI sidebar, in this order


def tools_menu() -> QMenu:
    """Tools > 🤖 AI sidebar, made the first time it's needed."""
    global _tools_menu
    if not isinstance(_tools_menu, QMenu):
        _tools_menu = QMenu(MENU_TITLE, mw)
        mw.form.menuTools.addMenu(_tools_menu)
    return _tools_menu


def add_menu_items(menu: Any = None) -> None:
    """The AI sidebar's entries, in Tools > 🤖 AI sidebar (or the menu given)."""
    if _menu_actions:
        return  # already added
    menu = menu if menu is not None else tools_menu()
    show_action = QAction(SHOW_LABEL, menu)
    show_action.setCheckable(True)
    show_action.toggled.connect(toggle)
    menu.addAction(show_action)
    send_action = QAction("Explain in AI sidebar", menu)
    _set_shortcut(send_action)
    send_action.triggered.connect(send_card)
    menu.addAction(send_action)
    settings_action = QAction("AI sidebar settings...", menu)
    settings_action.triggered.connect(show_settings)
    menu.addAction(settings_action)
    sign_out_action = QAction("Sign out of AI sidebar...", menu)
    sign_out_action.triggered.connect(lambda: sign_out(True))
    menu.addAction(sign_out_action)
    _menu_actions.update(show=show_action, send=send_action, settings=settings_action, sign_out=sign_out_action)
    # Which AI the sidebar uses, chosen right here (the same choice as in AI sidebar settings).
    menu.addSeparator()
    group = QActionGroup(menu)
    group.setExclusive(True)
    for key in MENU_AI_ORDER:
        action = QAction(f"Use {sidebar_sites.SITES[key]['name']}", menu)
        action.setCheckable(True)
        action.triggered.connect(lambda _checked=False, k=key: choose_ai(k))
        group.addAction(action)
        menu.addAction(action)
        _menu_actions[f"ai_{key}"] = action
    _sync_ai_menu()


def choose_ai(key: str) -> None:
    """Switch the sidebar to this AI (from the menu): saved like the settings window's choice."""
    if key not in sidebar_sites.SITES:
        return
    if key != chosen_site():
        _save_config(sidebar_ai=key)
    apply_config()
    prompt_sign_in(key)


def _sync_ai_menu() -> None:
    chosen = chosen_site()
    for key in sidebar_sites.SITES:
        action = _menu_actions.get(f"ai_{key}")
        if action is not None:
            action.setChecked(key == chosen)


def _toolbar_clicked() -> None:
    """The AI link in the top toolbar opens the panel, or closes it when it's open."""
    show(not (_dock is not None and _dock.isVisible()))
    if not _dock.isVisible():
        _focus_reviewer()


def _toolbar_link(links: list, toolbar: Any) -> None:
    """The "AI" link in Anki's top toolbar, like AnkiTerminator's: it opens the sidebar."""
    try:
        link = toolbar.create_link(TOOLBAR_CMD, TOOLBAR_LABEL, _toolbar_clicked,
                                   tip=f"Open the AI sidebar (Explain: {_shortcut()})", id=TOOLBAR_ID)
        links.insert(min(TOOLBAR_INDEX, len(links)), link)
    except Exception as e:  # noqa: BLE001 - never break Anki's toolbar
        print(f"AI Assistant Connector: could not add the AI link to the toolbar: {e}")


# The "Explain" button, put next to Edit in the review screen's bottom bar, and "To Step Deck" just right of it.
BUTTON_JS = """
<script>
(function () {
  if (document.getElementById("aic-search-card")) return;
  var b = document.createElement("button");
  b.id = "aic-search-card";
  b.textContent = "Explain";
  b.title = %(title)s;
  b.onclick = function () { pycmd(%(cmd)s); return false; };
  // "To Step Deck", just right of Explain: moves the card into the chosen deck. Its label follows the deck
  // ("To Pharm"); data-full / data-short hold the full and the short label.
  var s = document.createElement("button");
  s.id = "aic-step-deck";
  s.dataset.full = %(step_label)s;
  s.dataset.short = %(step_short)s;
  s.textContent = s.dataset.full;
  s.title = %(step_title)s;
  s.onclick = function () { pycmd(%(step_cmd)s); return false; };
  var edit = document.querySelector("button[onclick*=\\"pycmd('edit')\\"]");
  var cell = edit ? edit.parentNode : document.querySelector("td.stat");
  if (!cell) return;
  // The button sits in a zero-width wrapper and is positioned out of the flow, so it takes no room: Edit, the
  // answer buttons and More stay exactly where Anki puts them (the bar's three cells stay centred).
  var wrap = document.createElement("span");
  wrap.id = "aic-search-wrap";
  wrap.style.cssText = "display:inline-block;position:relative;width:0;height:0;vertical-align:top;white-space:nowrap";
  b.style.cssText = "position:absolute;left:4px;top:0";
  s.style.cssText = "position:absolute;left:4px;top:0";
  wrap.appendChild(b);
  wrap.appendChild(s);
  if (edit) cell.insertBefore(wrap, edit.nextSibling); else cell.appendChild(wrap);
  if (!edit) s.style.left = (8 + b.offsetWidth) + "px";
  // Below 584px Anki hides the bar's side cells (Edit, More, and this button with them): then a small copy shows
  // at the bottom left instead, so Explain stays reachable when the sidebar makes the review area narrow.
  var small = b.cloneNode(true);
  small.id = "aic-search-card-small";
  small.onclick = b.onclick;
  document.body.appendChild(small);
  var smallS = s.cloneNode(true);
  smallS.id = "aic-step-deck-small";
  smallS.textContent = s.dataset.short;
  smallS.style.cssText = "";
  smallS.onclick = s.onclick;
  document.body.appendChild(smallS);
  var css = document.createElement("style");
  css.textContent = "#aic-search-card-small{display:none;position:fixed;left:6px;bottom:6px;z-index:5}" +
                    "#aic-step-deck-small{display:none;position:fixed;left:80px;bottom:6px;z-index:5}" +
                    "@media(max-width:583px){#aic-search-card-small,#aic-step-deck-small{display:inline-block}}";
  document.head.appendChild(css);
  var placeStep = null;   // set below once the bar button can be placed
  // A new deck chosen in the settings: the buttons already on screen take its label and tooltip.
  window.aicStepLabel = function (full, short, title) {
    s.dataset.full = full; s.dataset.short = short; s.title = title; smallS.title = title;
    s.textContent = full; smallS.textContent = short;
    if (placeStep) placeStep(); else if (!edit) s.style.left = (8 + b.offsetWidth) + "px";
    placeSmall();
  };
  var placeSmall = function () {   // the small Step button sits just right of the small Explain
    var r = small.getBoundingClientRect();
    if (r.width) smallS.style.left = (r.right + 4) + "px";
  };
  placeSmall();
  window.addEventListener("resize", placeSmall);
  window.addEventListener("load", placeSmall);
  [300, 1000].forEach(function (t) { setTimeout(placeSmall, t); });
  // The side cells are narrow table cells with the answer buttons centred between them. A button added in the
  // flow widens the left cell, which pushes the answer buttons to the right. So take it out of the flow: it sits
  // just right of Edit, over the empty space, and takes no width from the cell.
  // The wrapper must not be positioned itself: then the button is placed relative to the cell, where Edit's offsets
  // are measured. (A positioned wrapper added Edit's offsets a second time: the button sat far right of Edit and
  // dropped below the bar, cut off.) Placed again whenever the layout can change: fonts loading, resizing.
  if (edit) {
    cell.style.position = "relative";
    wrap.style.position = "static";
    b.style.position = "absolute";
    b.style.margin = "0";        // Edit's offsets already include its margin; ours would shift the button again
    // Other add-ons (AnkiHub's "View on AnkiHub") add their own buttons beside Edit, in this cell or elsewhere in
    // the bar. Start just right of Edit, then step right past any other visible button that our button would cover.
    // Everything is measured each time it is placed, so it follows the window's width, the bar's fonts and whatever
    // other add-ons put there (they can be added after this script runs):
    //  - the gap is Anki's own spacing between buttons (Edit's margins), and past another add-on's button the gap
    //    that button keeps before it (AnkiHub's is wide), so the spacing looks even either way;
    //  - when the answer buttons leave too little room for "Explain", a short "AI" label is used; with no room even
    //    for that, the bar button is hidden rather than laid over Again or Show Answer (Explain stays in the More
    //    menu and on the shortcut).
    var FULL = b.textContent, SHORT = "AI";
    var px = function (v) { return parseFloat(v) || 0; };
    var place = function () {
      var cr = cell.getBoundingClientRect(), er = edit.getBoundingClientRect(), cs = getComputedStyle(edit);
      var gap = Math.min(24, Math.max(4, Math.round(px(cs.marginLeft) + px(cs.marginRight))));
      var row = [].filter.call(document.querySelectorAll("button, a.btn, input[type=button]"), function (el) {
        return el !== b && el !== small && el !== s && el !== smallS && el !== edit && el.offsetWidth > 0 &&
               getComputedStyle(el).visibility !== "hidden" &&
               Math.abs(el.getBoundingClientRect().top - er.top) < er.height;
      });
      var others = row.filter(function (el) {
        return !/ease|\\bans|flip|more/i.test((el.getAttribute("onclick") || "") + el.id);
      });
      b.textContent = FULL;
      b.style.minWidth = "";
      var fullW = b.getBoundingClientRect().width;
      var x = er.right + gap, prev = er.right;
      for (var n = 0; n < 8; n++) {
        var hit = null;
        for (var i = 0; i < others.length; i++) {
          var r = others[i].getBoundingClientRect();
          if (r.right > x && r.left < x + fullW && r.right + 4 > x) { hit = r; break; }
        }
        if (!hit) break;
        x = hit.right + Math.min(40, Math.max(4, Math.round(hit.left - prev)));
        prev = hit.right;
      }
      var limit = Infinity;   // the nearest button to the right in the same row (an answer button, More, ...)
      row.forEach(function (el) {
        var r = el.getBoundingClientRect();
        if (r.right > x && r.left < limit) limit = r.left;
      });
      var room = limit - gap - x;
      var short = fullW > room + 0.5;
      b.textContent = short ? SHORT : FULL;
      b.style.minWidth = short ? "0" : "";
      b.dataset.fit = JSON.stringify({gap: gap, x: x, limit: limit, room: room, full: fullW, w: b.offsetWidth});
      b.style.visibility = b.getBoundingClientRect().width <= room + 0.5 ? "visible" : "hidden";
      b.style.left = (x - cr.left) + "px";
      b.style.top = (er.top - cr.top) + "px";
      // To Step Deck goes right after Explain, with the same gap. Explain keeps its room first: when space runs
      // short, To Step Deck shortens to its short label ("Step"), then hides (its shortcut still works, and the small copy shows
      // at the bottom left once Anki hides the bar's side cells).
      var sx = b.getBoundingClientRect().right + gap;
      s.style.margin = "0";
      var SFULL = s.dataset.full, SSHORT = s.dataset.short;
      s.textContent = SFULL;
      s.style.minWidth = "";
      var sFull = s.getBoundingClientRect().width, sroom = limit - gap - sx;
      var sShort = sFull > sroom + 0.5;
      s.textContent = sShort ? SSHORT : SFULL;
      s.style.minWidth = sShort ? "0" : "";
      s.style.visibility = b.style.visibility === "visible" && s.getBoundingClientRect().width <= sroom + 0.5
        ? "visible" : "hidden";
      s.style.left = (sx - cr.left) + "px";
      s.style.top = b.style.top;
    };
    placeStep = place;
    place();
    // Our own label changes are mutations too: only changes elsewhere in the bar need it placed again.
    if (window.MutationObserver) new MutationObserver(function (recs) {
      if (recs.some(function (r) {
        return r.target !== b && !b.contains(r.target) && r.target !== s && !s.contains(r.target);
      })) place();
    }).observe(document.body, {childList: true, subtree: true, characterData: true});
    [300, 1000, 2500, 5000].forEach(function (t) { setTimeout(place, t); });
    window.addEventListener("resize", place);
    window.addEventListener("load", place);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(place);
  }
})();
</script>
"""


def _bottom_bar_button(web_content: Any, context: Any) -> None:
    from aqt.reviewer import ReviewerBottomBar

    if isinstance(context, ReviewerBottomBar):
        title = f"Ask the AI about this card ({_shortcut()})"
        full, short = step_labels()
        web_content.body += BUTTON_JS % {"title": json.dumps(title), "cmd": json.dumps(PYCMD),
                                         "step_title": json.dumps(_step_title()), "step_cmd": json.dumps(STEP_PYCMD),
                                         "step_label": json.dumps(full), "step_short": json.dumps(short)}


STEP_LABEL_MAX = 18   # longer deck names are cut, with "…", so the button stays a button
STEP_SHORT_MAX = 6


def step_labels() -> tuple[str, str]:
    """The button's full and short labels, after the chosen deck: "To Step Deck" / "Step" for the AnKing Step
    Deck, otherwise "To <deck>" / "<deck>" using the deck's own last part ("Med::Pharm" -> "To Pharm" / "Pharm")."""
    name = step_deck()
    if name == STEP_DECK:
        return "To Step Deck", "Step"
    last = name.split("::")[-1]
    cut = lambda text, most: text if len(text) <= most else text[:most - 1].rstrip() + "…"
    return f"To {cut(last, STEP_LABEL_MAX)}", cut(last, STEP_SHORT_MAX)


def _step_title() -> str:
    return f"Move this card to {step_deck()} ({_step_shortcut()})"


def _refresh_step_title() -> None:
    """After the deck is changed in the settings, the button already on screen takes the new label and tooltip."""
    web = getattr(getattr(getattr(mw, "reviewer", None), "bottom", None), "web", None)
    if web is None:
        return
    try:
        full, short = step_labels()
        web.eval(f"window.aicStepLabel && aicStepLabel({json.dumps(full)}, {json.dumps(short)}, "
                 f"{json.dumps(_step_title())})")
    except Exception:  # noqa: BLE001 - the bar is redrawn (with the new name) at the next review anyway
        pass


def _more_menu_item(reviewer: Any, menu: Any) -> None:
    """Explain in the reviewer's More menu too: the bar button is hidden when a narrow window leaves it no room."""
    # The shortcut is shown after a tab, not registered again: Tools > 🤖 AI sidebar already owns it.
    action = menu.addAction(f"Explain in AI sidebar\t{_shortcut()}")
    action.triggered.connect(lambda: send_card())


def _on_js_message(handled: tuple[bool, Any], message: str, context: Any) -> tuple[bool, Any]:
    """Only the Explain (or To Step Deck) button in the reviewer's bottom bar may start a search (or move a note). A card's own scripts can call
    pycmd() too, but from the reviewer itself, so they can't press it."""
    if message not in (PYCMD, STEP_PYCMD):
        return handled
    from aqt.reviewer import ReviewerBottomBar

    global _last_press, _last_step_press
    if message == STEP_PYCMD:
        if isinstance(context, ReviewerBottomBar) and time.monotonic() - _last_step_press >= PRESS_GAP_S:
            _last_step_press = time.monotonic()
            move_to_step_deck()
        return True, None
    if isinstance(context, ReviewerBottomBar) and time.monotonic() - _last_press >= PRESS_GAP_S:
        _last_press = time.monotonic()
        send_card()
    return True, None


def init_toolbar() -> None:
    """Called when the add-on loads, before Anki's main window (and its top toolbar) is drawn."""
    if _toolbar_link not in gui_hooks.top_toolbar_did_init_links._hooks:
        gui_hooks.top_toolbar_did_init_links.append(_toolbar_link)


def add_signpost() -> None:
    """One entry in the AIConnector menu that opens the AI sidebar settings, so people who look there first find the
    sidebar. Its full menu stays in Tools > 🤖 AI sidebar (the tooltip says so)."""
    menu = getattr(mw.form, "menuAIConnector", None)
    if menu is None or _menu_actions.get("signpost") is not None:
        return
    action = QAction(SIGNPOST_LABEL, menu)
    action.setToolTip("The Explain button and AI panel. Its full menu is in Tools > 🤖 AI sidebar.")
    action.triggered.connect(show_settings)
    menu.addSeparator()
    menu.addAction(action)
    _menu_actions["signpost"] = action


def init() -> None:
    """Tools > 🤖 AI sidebar, the Explain button and opening when reviewing. The toolbar's AI link is hooked in
    earlier (init_toolbar), when the add-on loads, so it's there the first time Anki draws the toolbar."""
    add_menu_items()
    add_signpost()
    _install_step_shortcut()
    gui_hooks.state_did_change.append(_on_state_change)
    gui_hooks.webview_will_set_content.append(_bottom_bar_button)
    if _more_menu_item not in gui_hooks.reviewer_will_show_context_menu._hooks:
        gui_hooks.reviewer_will_show_context_menu.append(_more_menu_item)
    gui_hooks.webview_did_receive_js_message.append(_on_js_message)
    gui_hooks.reviewer_did_show_question.append(_remember_front)
    for hook in (gui_hooks.reviewer_did_show_answer, gui_hooks.reviewer_did_answer_card):
        if _review_moved_on not in hook._hooks:
            hook.append(_review_moved_on)
