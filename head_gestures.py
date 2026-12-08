"""Head gestures: answer cards by moving your head in front of the computer's camera.

AIConnector > Head gestures turns it on. While you review, a small camera window opens; a nod down, a nod up, or a
turn to your left or right presses a reviewer button (Show answer, then Again / Hard / Good / Easy), as set in
AIConnector > Head gesture settings... The camera is only on while that window is open, which is only while reviewing.

Head tracking is Google's MediaPipe Face Landmarker (@mediapipe/tasks-vision), run in the window's web page
(head_gestures.html) on this computer; no picture leaves it. MediaPipe ships with the add-on, in
head_gestures_bundle/ (refreshed by scripts/update_head_gestures_bundle.py), so it works offline from the first use.
Anki's own web server hands the page and those files to the window, which makes the page a local secure origin
(needed for the camera); nothing is fetched from the internet.

The page reports where the head points (yaw, pitch); `Detector` here turns that into gestures. Kept free of Qt so
tests can drive it directly.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import plistlib
import shlex
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON_KEY = __name__.split(".")[0]
BUNDLE_DIR = "head_gestures_bundle"
TASKS_VISION_VERSION = "0.10.35"
# The files the page loads, unchanged from MediaPipe (see head_gestures_bundle/NOTICE.txt), and their SHA-256.
BUNDLE = {
    "vision_bundle.mjs": "55d7ab624fbb70dcc5adc4ae6d7ea9cfcb569139d3dbfbf2b1deafcb966bc0fe",
    "vision_wasm_internal.js": "e7fd9858e8e8f221d9b96eddc11f8e077f263e0b7bbd79d3cbe882b134274f8c",
    "vision_wasm_internal.wasm": "6a5c64584c2ab61c763b6e204afbdbc7ce1caf7f5216187322bca8df94f646bc",
    "face_landmarker.task": "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
}

DIRECTIONS = ("up", "down", "left", "right")
DIRECTION_NAMES = {"up": "Nod up", "down": "Nod down", "left": "Turn left", "right": "Turn right"}
# Everything a gesture can do. Any of them can go on any gesture, on the question or the answer; "key:<shortcut>"
# presses a keyboard shortcut instead, so anything with a shortcut (in Anki or another add-on) can go on a gesture too.
ACTION_NAMES = {
    "none": "Nothing",
    "show_answer": "Show answer",
    "again": "Again", "hard": "Hard", "good": "Good", "easy": "Easy",
    "undo": "Undo",
    "replay_audio": "Replay audio", "pause_audio": "Pause audio",
    "mark_note": "Mark note",
    "flag_1": "Flag red", "flag_2": "Flag orange", "flag_3": "Flag green", "flag_4": "Flag blue",
    "flag_5": "Flag pink", "flag_6": "Flag turquoise", "flag_7": "Flag purple",
    "bury_card": "Bury card", "bury_note": "Bury note",
    "suspend_card": "Suspend card", "suspend_note": "Suspend note",
    "edit_note": "Edit note", "card_info": "Card info",
}
KEY_PREFIX = "key:"
EASES = {"again": 1, "hard": 2, "good": 3, "easy": 4}
DEFAULT_QUESTION = {"up": "show_answer", "down": "show_answer", "left": "show_answer", "right": "show_answer"}
DEFAULT_ANSWER = {"up": "hard", "down": "good", "left": "again", "right": "easy"}
# How big a head movement counts, set separately for turns (the ring's width) and nods (its height) as one of these
# ticks, 1 (smallest ring: a small movement counts) to 7 (biggest: only a big one). Each tick is how far the nose moves
# sideways, as a share of the face's width, for a turn; a nod uses the same share of `Detector.PITCH_SCALE`.
SIZE_TICKS = (0.06, 0.08, 0.10, 0.125, 0.15, 0.17, 0.20)
DEFAULT_SIZE = 4
# The old Less / Regular / More setting, as ticks (same thresholds), so a saved choice carries over.
OLD_SENSITIVITIES = {"less": 6, "regular": 4, "more": 2}
# How big the ring is drawn: its radius, as a percent of the camera picture's width, per unit of a tick.
RING_SCALE = 175


def valid_size(size) -> bool:
    return isinstance(size, int) and not isinstance(size, bool) and 1 <= size <= len(SIZE_TICKS)


def ring_radii(turn: int, nod: int) -> tuple[float, float]:
    """The ring's horizontal and vertical radius, as a percent of the picture's width (the picture is 4:3)."""
    return SIZE_TICKS[turn - 1] * RING_SCALE, SIZE_TICKS[nod - 1] * RING_SCALE


def valid_action(action) -> bool:
    if action in ACTION_NAMES:
        return True
    return (isinstance(action, str) and action.startswith(KEY_PREFIX) and 0 < len(action) - len(KEY_PREFIX) <= 64
            and action.strip() == action)


def action_name(action: str) -> str:
    if action.startswith(KEY_PREFIX):
        return f"Press {action[len(KEY_PREFIX):]}"
    return ACTION_NAMES.get(action, action)


# ---------------------------------------------------------------- turning head positions into gestures

class Detector:
    """Feed it where the head points, many times a second; it returns "up"/"down"/"left"/"right" once per gesture.

    yaw: + when turned to your right; pitch: + when looking down. Both are the nose's offset from the middle of the
    face, as a share of the face's width/height, so moving the whole head around the picture doesn't count.

    The first frames set "straight ahead" (the baseline), which then follows slow drift while you're still. A gesture
    is the head going past the threshold mostly along one axis; then the head must come back near straight ahead (and
    stay a moment) before the next one, so coming back from a nod doesn't count as the opposite nod. Holding a new
    position for a few seconds makes that the new straight ahead.
    """

    CALIBRATION_FRAMES = 8
    PITCH_SCALE = 0.7      # the face is taller than it is wide, so a nod moves the nose less, as a share
    DOMINANCE = 1.3        # one axis must clearly lead; diagonal moves are ignored
    NEUTRAL = 0.45         # "back to straight ahead": under this share of the threshold
    COOLDOWN = 0.45        # seconds back at straight ahead before the next gesture can count
    REBASE_AFTER = 3.0     # seconds held away from straight ahead before that becomes the new straight ahead
    DRIFT = 0.03           # how fast the baseline follows a still head

    def __init__(self, turn: int = DEFAULT_SIZE, nod: int = DEFAULT_SIZE) -> None:
        self.set_sizes(turn, nod)
        self.reset()

    def set_sizes(self, turn, nod) -> None:
        """The ring's width (turns) and height (nods), each a tick 1-7 (anything else: the default)."""
        self.turn = turn if valid_size(turn) else DEFAULT_SIZE
        self.nod = nod if valid_size(nod) else DEFAULT_SIZE
        self.turn_threshold = SIZE_TICKS[self.turn - 1]
        self.nod_threshold = SIZE_TICKS[self.nod - 1] * self.PITCH_SCALE

    def reset(self) -> None:
        """Forget straight ahead; the next frames set it again (Recenter, or after the face was lost)."""
        self.baseline: tuple[float, float] | None = None
        self._calibration: list[tuple[float, float]] = []
        self.state = "ready"
        self._neutral_since = float("-inf")
        self._away_since = 0.0

    @property
    def calibrated(self) -> bool:
        return self.baseline is not None

    def position(self, yaw: float, pitch: float) -> tuple[float, float]:
        """Where the head points from straight ahead, as a share of the way to a gesture (1 = a gesture)."""
        if self.baseline is None:
            return 0.0, 0.0
        return ((yaw - self.baseline[0]) / self.turn_threshold,
                (pitch - self.baseline[1]) / self.nod_threshold)

    def feed(self, yaw: float, pitch: float, now: float) -> str | None:
        if self.baseline is None:
            self._calibration.append((yaw, pitch))
            if len(self._calibration) >= self.CALIBRATION_FRAMES:
                self.baseline = (statistics.median(p[0] for p in self._calibration),
                                 statistics.median(p[1] for p in self._calibration))
            return None
        x, y = self.position(yaw, pitch)
        size = max(abs(x), abs(y))
        if self.state == "returning":
            if size < self.NEUTRAL:
                self.state = "ready"
                self._neutral_since = now
            elif now - self._away_since > self.REBASE_AFTER:
                self.reset()
            return None
        if size < self.NEUTRAL:
            bx, by = self.baseline
            self.baseline = (bx + (yaw - bx) * self.DRIFT, by + (pitch - by) * self.DRIFT)
            return None
        if size < 1 or now - self._neutral_since < self.COOLDOWN:
            if size >= 1:   # moved away again too soon after the last one: wait for a proper return
                self.state, self._away_since = "returning", now
            return None
        if abs(x) >= abs(y) * self.DOMINANCE:
            direction = "right" if x > 0 else "left"
        elif abs(y) >= abs(x) * self.DOMINANCE:
            direction = "down" if y > 0 else "up"
        else:
            return None
        self.state, self._away_since = "returning", now
        return direction


# ---------------------------------------------------------------- settings

def settings(config: dict) -> dict:
    """The head gesture settings from the add-on config, with anything missing or unknown replaced by the default."""
    def mapping(value, default):
        value = value if isinstance(value, dict) else {}
        return {d: value[d] if valid_action(value.get(d)) else default[d] for d in DIRECTIONS}
    old = OLD_SENSITIVITIES.get(config.get("head_gestures_sensitivity"), DEFAULT_SIZE)

    def size(key):
        value = config.get(key)
        return value if valid_size(value) else old
    return {
        "enabled": config.get("head_gestures") is True,
        "question": mapping(config.get("head_gestures_question"), DEFAULT_QUESTION),
        "answer": mapping(config.get("head_gestures_answer"), DEFAULT_ANSWER),
        "turn_size": size("head_gestures_turn_size"),
        "nod_size": size("head_gestures_nod_size"),
        # Not everyone sits in the middle of the picture: the ring goes where the face is (on unless turned off).
        "follow_face": config.get("head_gestures_follow_face") is not False,
    }


def action_for(direction: str, reviewer_state: str, s: dict) -> str:
    side = {"question": "question", "answer": "answer"}.get(reviewer_state)
    return s[side].get(direction, "none") if side else "none"


# ---------------------------------------------------------------- the bundled MediaPipe

def bundle_ok(folder: str | None = None, check_hashes: bool = False) -> bool:
    """Whether MediaPipe's files are there (and, if asked, exactly the pinned ones)."""
    folder = folder or os.path.join(HERE, BUNDLE_DIR)
    for name, sha256 in BUNDLE.items():
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            return False
        if check_hashes:
            with open(path, "rb") as f:
                if hashlib.sha256(f.read()).hexdigest() != sha256:
                    return False
    return True


# ---------------------------------------------------------------- macOS: may Anki use the camera?

def _outer_app(path: str) -> str | None:
    """The outermost .app bundle a path is inside, if any."""
    parts = os.path.abspath(path).split(os.sep)
    for i, part in enumerate(parts):
        if part.endswith(".app"):
            return os.sep.join(parts[: i + 1]) or None
    return None


def mac_app_bundle() -> str | None:
    """Anki's .app on a Mac: around this Python, or around the process that started it (Anki's launcher)."""
    paths = [sys.executable]
    try:
        out = subprocess.run(["ps", "-o", "comm=", "-p", str(os.getppid())], capture_output=True, text=True,
                             timeout=5)
        paths.append(out.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    for path in paths:
        bundle = path and _outer_app(path)
        if bundle and os.path.isdir(bundle):
            return bundle
    return "/Applications/Anki.app" if os.path.isdir("/Applications/Anki.app") else None


def mac_camera_command(platform: str = sys.platform, environ=os.environ, bundle: str | None = None) -> str | None:
    """On a Mac, macOS only lets an app use the camera if the app says why (NSCameraUsageDescription). Anki's app
    doesn't, so started from the Dock or Finder it can't use the camera; started from Terminal, Terminal is the one
    asking, which works. Returns the Terminal command that starts Anki when that's needed, else None."""
    if platform != "darwin":
        return None
    bundle = bundle or mac_app_bundle()
    if not bundle:
        return None
    try:
        with open(os.path.join(bundle, "Contents", "Info.plist"), "rb") as f:
            info = plistlib.load(f)
    except (OSError, ValueError, plistlib.InvalidFileException):
        return None
    if info.get("NSCameraUsageDescription"):
        return None      # a later Anki may say why: then it just works
    if environ.get("TERM_PROGRAM") or environ.get("TERM"):
        return None      # started from Terminal (or iTerm)
    executable = info.get("CFBundleExecutable") or "anki"
    return shlex.quote(os.path.join(bundle, "Contents", "MacOS", executable))


def camera_hint(error_name: str, platform: str = sys.platform) -> str:
    """What to tell someone whose camera didn't start, for their computer."""
    privacy = {
        "darwin": "Allow Anki (or Terminal, if you started Anki from it) in System Settings > Privacy & Security > "
                  "Camera, then restart Anki.",
        "win32": "In Windows Settings > Privacy & security > Camera, turn on Camera access and \"Let desktop apps "
                 "access your camera\", then turn head gestures on again.",
    }.get(platform, "Check that your system lets apps use the camera, then turn head gestures on again.")
    if error_name in ("NotAllowedError", "SecurityError", "AbortError"):
        return "Your computer isn't letting Anki use the camera. " + privacy
    if error_name == "NotFoundError":
        return "No camera was found. Plug one in (or turn it on), then turn head gestures on again."
    if error_name in ("NotReadableError", "TrackStartError"):
        busy = "The camera is busy: close other apps that use it (Zoom, Teams, FaceTime…)."
        return busy + (" If that isn't it: " + privacy if platform == "win32" else "")
    return f"The camera didn't start ({error_name}). " + privacy


# ---------------------------------------------------------------- Anki: the camera window and the menu

try:
    from aqt import gui_hooks, mw
    from aqt.qt import (QAction, QApplication, QCheckBox, QColor, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                        QGridLayout, QGroupBox, QHBoxLayout, QKeySequence, QKeySequenceEdit, QLabel, QMessageBox,
                        QPainter, QPen, QPointF, QRectF, QShortcut, QSizePolicy, QSlider, QUrl, QVBoxLayout,
                        QWidget, Qt)
    from aqt.qt import QWebEnginePage, QWebEngineView
    from aqt.utils import showWarning, tooltip
except ImportError:  # the Detector above is tested without Anki
    mw = None

WEB_EXPORTS = r"(head_gestures\.html|head_gestures_bundle/[A-Za-z0-9_.]+)"
MENU_TITLE = "Head gestures"

_window = None
_toggle_action = None
_mac_told = False


def page_url() -> str:
    folder = os.path.basename(HERE)
    return f"http://127.0.0.1:{mw.mediaServer.getPort()}/_addons/{folder}/head_gestures.html"


def _config() -> dict:
    return mw.addonManager.getConfig(ADDON_KEY) or {}


def _same_origin(url: QUrl) -> bool:
    page = QUrl(page_url())
    return (url.scheme(), url.host(), url.port()) == (page.scheme(), page.host(), page.port())


if mw is not None:
    class _Page(QWebEnginePage):
        """The camera page: may use the camera (and only it), and talks to Python through console messages."""

        def __init__(self, parent, on_message):
            super().__init__(parent)
            self._on_message = on_message
            if hasattr(self, "permissionRequested"):  # Qt 6.8+
                self.permissionRequested.connect(self._permission)
            else:
                self.featurePermissionRequested.connect(self._feature_permission)

        def _permission(self, permission) -> None:
            camera = getattr(permission.PermissionType, "MediaVideoCapture", None)
            if permission.permissionType() == camera and _same_origin(permission.origin()):
                permission.grant()
            else:
                permission.deny()

        def _feature_permission(self, url, feature) -> None:
            ok = feature == QWebEnginePage.Feature.MediaVideoCapture and _same_origin(url)
            policy = QWebEnginePage.PermissionPolicy
            self.setFeaturePermission(url, feature, policy.PermissionGrantedByUser if ok
                                      else policy.PermissionDeniedByUser)

        def javaScriptConsoleMessage(self, level, message, line, source) -> None:  # noqa: N802 - Qt's name
            if message.startswith("headgestures:") and _same_origin(QUrl(source)):
                try:
                    self._on_message(json.loads(message[len("headgestures:"):]))
                except Exception as e:  # noqa: BLE001 - one bad frame mustn't stop the window
                    print(f"Head gestures: {e}")

    class CameraWindow(QWidget):
        """The little camera window shown while reviewing. Closing it turns head gestures off."""

        FACE_LOST_AFTER = 1.5

        def __init__(self) -> None:
            super().__init__(mw, Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
            self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setWindowTitle(MENU_TITLE)
            self.settings = settings(_config())
            self.detector = Detector(self.settings["turn_size"], self.settings["nod_size"])
            self.last_face = 0.0
            self.messages: list[dict] = []   # recent messages from the page (for tests and troubleshooting)
            self.gestures: list[tuple[str, str]] = []
            self.error: str | None = None
            self._closing_quietly = False
            self.view = QWebEngineView(self)
            self.view.setPage(_Page(self.view, self.on_message))
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(self.view)
            self.resize(260, 232)
            geo = mw.geometry()
            self.move(geo.right() - self.width() - 24, geo.bottom() - self.height() - 72)
            self.view.load(QUrl(page_url()))

        def js(self, code: str) -> None:
            self.view.page().runJavaScript(f"window.hg && {code}")

        def status(self, text: str) -> None:
            self.js(f"hg.status({json.dumps(text)})")

        def apply_settings(self) -> None:
            self.settings = settings(_config())
            self.detector.set_sizes(self.settings["turn_size"], self.settings["nod_size"])
            self.show_ring()

        def show_ring(self) -> None:
            """Draw the ring the size set: the dot reaching it is a gesture."""
            rx, ry = ring_radii(self.settings["turn_size"], self.settings["nod_size"])
            follow = "true" if self.settings["follow_face"] else "false"
            self.js(f"hg.ring({rx:.2f}, {ry:.2f}, {follow})")

        def on_message(self, msg: dict) -> None:
            self.messages = (self.messages + [msg])[-50:]
            kind = msg.get("kind")
            now = time.monotonic()
            if kind == "pose":
                if now - self.last_face > self.FACE_LOST_AFTER:
                    self.detector.reset()
                self.last_face = now
                self.on_pose(float(msg["yaw"]), float(msg["pitch"]), now)
            elif kind == "noface":
                self.js("hg.dot(null, null)")
                if now - self.last_face > self.FACE_LOST_AFTER:
                    self.status("Can't see your face")
            elif kind == "recenter":
                self.detector.reset()
                self.status("Look straight at the screen…")
            elif kind == "camera":
                self.show_ring()
                self.status("Loading head tracking…")
            elif kind == "ready":
                self.show_ring()
                self.status("Look straight at the screen…")
            elif kind == "error":
                self.on_error(msg)

        def on_pose(self, yaw: float, pitch: float, now: float) -> None:
            was = self.detector.calibrated
            direction = self.detector.feed(yaw, pitch, now)
            if self.detector.calibrated:
                x, y = self.detector.position(yaw, pitch)
                self.js(f"hg.dot({-x:.3f}, {y:.3f})")  # the video is mirrored, so is the dot
                if not was:
                    self.status("Ready: nod or turn your head")
            if direction:
                self.on_gesture(direction)

        def on_gesture(self, direction: str) -> None:
            state = getattr(mw.reviewer, "state", "")
            action = action_for(direction, state, self.settings)
            done = perform(action)
            self.gestures.append((direction, action if done else "none"))
            label = action_name(action) if done else DIRECTION_NAMES[direction]
            self.js(f"hg.flash({json.dumps(label)})")

        def on_error(self, msg: dict) -> None:
            if msg.get("where") == "camera":
                self.error = camera_hint(str(msg.get("name")))
            elif "activeTexture" in str(msg.get("message")) or "WebGL" in str(msg.get("message")):
                self.error = ("Head tracking needs graphics acceleration (WebGL). Try another video driver in "
                              "Tools > Preferences (Video driver), then restart Anki.")
            else:
                self.error = f"Head tracking didn't start: {msg.get('message')}"
            self.status(self.error)
            print(f"Head gestures: {self.error}")

        def close_quietly(self) -> None:
            """Close because reviewing ended (head gestures stay on)."""
            self._closing_quietly = True
            self.close()

        def closeEvent(self, event) -> None:  # noqa: N802 - Qt's name
            global _window
            self.view.setPage(None)  # stops the camera now
            if _window is self:
                _window = None
            if not self._closing_quietly:
                set_enabled(False)
            super().closeEvent(event)


def press_shortcut(keys: str) -> bool:
    """Do what a keyboard shortcut does in the main window (Anki's reviewer keys, menus, other add-ons)."""
    wanted = QKeySequence(keys)
    if wanted.isEmpty():
        return False
    for shortcut in mw.findChildren(QShortcut):
        if shortcut.isEnabled() and shortcut.key().matches(wanted) == QKeySequence.SequenceMatch.ExactMatch:
            shortcut.activated.emit()
            return True
    for action in mw.findChildren(QAction):
        if action.isEnabled() and any(k.matches(wanted) == QKeySequence.SequenceMatch.ExactMatch
                                      for k in action.shortcuts()):
            action.trigger()
            return True
    return False


_CARD_ACTIONS = {
    "replay_audio": lambda r: r.replayAudio(),
    "pause_audio": lambda r: r.on_pause_audio(),
    "mark_note": lambda r: r.toggle_mark_on_current_note(),
    "bury_card": lambda r: r.bury_current_card(),
    "bury_note": lambda r: r.bury_current_note(),
    "suspend_card": lambda r: r.suspend_current_card(),
    "suspend_note": lambda r: r.suspend_current_note(),
    "edit_note": lambda r: mw.onEditCurrent(),
    "card_info": lambda r: r.on_card_info(),
    **{f"flag_{n}": (lambda r, n=n: r.set_flag_on_current_card(n)) for n in range(1, 8)},
}


def perform(action: str) -> bool:
    """Do what a gesture is set to, if it makes sense right now. Returns whether it did anything."""
    if action == "none" or getattr(mw, "state", None) != "review":
        return False
    if QApplication.activeModalWidget() is not None or QApplication.activeWindow() is None:
        return False   # a dialog is open, or you're in another app: your head isn't talking to Anki
    reviewer = mw.reviewer
    if action == "undo":
        mw.undo()
        return True
    if reviewer.state not in ("question", "answer"):
        return False   # between cards
    if action.startswith(KEY_PREFIX):
        return press_shortcut(action[len(KEY_PREFIX):])
    if action == "show_answer":
        if reviewer.state != "question":
            return False
        reviewer._showAnswer()
    elif action in EASES:
        if reviewer.state == "question":   # a rating on the question: show the answer, then rate
            reviewer._showAnswer()
        if reviewer.state != "answer":
            return False
        reviewer._answerCard(EASES[action])
    elif action in _CARD_ACTIONS:
        _CARD_ACTIONS[action](reviewer)
    else:
        return False
    return True


def open_window() -> None:
    global _window
    if _window is None:
        _window = CameraWindow()
    _window.show()


def close_window() -> None:
    if _window is not None:
        _window.close_quietly()


def _update() -> None:
    """Open the camera window while reviewing with head gestures on; otherwise close it (the camera goes off)."""
    if _toggle_action is not None:
        _toggle_action.setChecked(settings(_config())["enabled"])
    global _mac_told
    if settings(_config())["enabled"] and getattr(mw, "state", None) == "review":
        if mac_camera_command():
            if not _mac_told:   # once per session; the menu item explains
                _mac_told = True
                tooltip("Head gestures: on this Mac, start Anki from Terminal to use the camera "
                        "(AIConnector > Head gestures says how).", period=6000)
            return
        open_window()
    else:
        close_window()


def set_enabled(on: bool) -> None:
    config = _config()
    config["head_gestures"] = bool(on)
    mw.addonManager.writeConfig(ADDON_KEY, config)
    _update()


def toggle(checked: bool | None = None) -> None:
    on = not settings(_config())["enabled"] if checked is None else bool(checked)
    if on and not bundle_ok():
        if _toggle_action is not None:
            _toggle_action.setChecked(False)
        showWarning("Head tracking is missing from this copy of the add-on (the head_gestures_bundle folder). "
                    "Reinstall the add-on to use head gestures.", title=MENU_TITLE)
        return
    command = mac_camera_command() if on else None
    if command:
        if _toggle_action is not None:
            _toggle_action.setChecked(settings(_config())["enabled"])
        show_mac_help(command)
        return
    set_enabled(on)
    if on and getattr(mw, "state", None) != "review":
        tooltip("Head gestures are on. The camera turns on when you review.")


def show_mac_help(command: str) -> None:
    """Anki's Mac app can't use the camera when started from the Dock or Finder: say how to start it from Terminal."""
    box = QMessageBox(mw)
    box.setWindowTitle(MENU_TITLE)
    box.setIcon(QMessageBox.Icon.Information)
    box.setText("On a Mac, Anki can only use the camera when it's started from Terminal.")
    box.setInformativeText("macOS only lets an app use the camera if the app says why, and Anki's app doesn't. "
                           "Started from Terminal, macOS asks you to let Terminal use the camera instead.\n\n"
                           "1. Quit Anki.\n2. Open Terminal and run the command below (Copy puts it on the "
                           "clipboard).\n3. Click OK when macOS asks about the camera, then turn on "
                           "AIConnector > Head gestures.\n\n" + command)
    copy = box.addButton("Copy command", QMessageBox.ButtonRole.ActionRole)
    box.addButton(QMessageBox.StandardButton.Close)
    copy.clicked.connect(lambda: QApplication.clipboard().setText(command))
    box.exec()


if mw is not None:
    class _GestureChoice(QWidget):
        """One gesture's setting: an action from the list, or "Keyboard shortcut..." and the shortcut."""

        def __init__(self, parent, action: str) -> None:
            super().__init__(parent)
            self.box = QComboBox(self)
            for key, name in ACTION_NAMES.items():
                self.box.addItem(name, key)
            self.box.addItem("Keyboard shortcut...", "key")
            self.keys = QKeySequenceEdit(self)
            self.keys.setToolTip("Click, then press the shortcut")
            layout = QHBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(self.box, 1)
            layout.addWidget(self.keys, 1)
            self.box.currentIndexChanged.connect(lambda _i: self.keys.setVisible(self.box.currentData() == "key"))
            self.set(action)

        def set(self, action: str) -> None:
            if action.startswith(KEY_PREFIX):
                self.keys.setKeySequence(QKeySequence(action[len(KEY_PREFIX):]))
                action = "key"
            else:
                self.keys.clear()
            self.box.setCurrentIndex(max(0, self.box.findData(action)))
            self.keys.setVisible(action == "key")

        def value(self) -> str:
            action = self.box.currentData()
            if action != "key":
                return action
            keys = self.keys.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
            return KEY_PREFIX + keys if keys else "none"

    class RingPicker(QWidget):
        """The camera window's ring, to set how big a movement counts: drag its side to change how far a turn must
        go, its top or bottom for a nod. It snaps to the same ticks as the sliders beside it, and the camera window
        draws the ring at exactly this size."""

        ASPECT = 3 / 4
        GRAB = 14          # pixels: how near the ring a press grabs it

        def __init__(self, parent, turn: int, nod: int, on_change=None) -> None:
            super().__init__(parent)
            self.turn, self.nod = turn, nod
            self.on_change = on_change
            self._dragging: str | None = None
            self.setMinimumSize(240, 180)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            self.setMouseTracking(True)
            self.setToolTip("Drag the ring's side to set how far you turn, its top or bottom to set how far you nod. "
                            "Smaller ring: a small movement counts. Bigger ring: you have to move further.")

        def set_sizes(self, turn: int, nod: int) -> None:
            if (turn, nod) != (self.turn, self.nod):
                self.turn, self.nod = turn, nod
                self.update()
                if self.on_change:
                    self.on_change(turn, nod)

        def frame(self) -> QRectF:
            """The 4:3 picture, centred in the widget."""
            w = min(self.width(), self.height() / self.ASPECT)
            h = w * self.ASPECT
            return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

        def radii(self, turn: int, nod: int) -> tuple[float, float]:
            rx, ry = ring_radii(turn, nod)
            w = self.frame().width()
            return rx * w / 100, ry * w / 100     # both radii are a percent of the picture's width

        def paintEvent(self, event) -> None:  # noqa: N802 - Qt's name
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            f = self.frame()
            c = f.center()
            p.fillRect(f, QColor("#000"))
            # a face, roughly, so it reads as the camera window
            p.setPen(QPen(QColor(255, 255, 255, 40), 2))
            p.drawEllipse(c, f.width() * 0.16, f.height() * 0.3)
            # the ticks: where the ring's side (turns) and top/bottom (nods) can go
            for i in range(1, len(SIZE_TICKS) + 1):
                tx, ty = self.radii(i, i)
                for sign in (-1, 1):
                    p.setPen(QPen(QColor("#4caf50") if i == self.turn else QColor(255, 255, 255, 110), 2))
                    p.drawLine(QPointF(c.x() + sign * tx, c.y() - 5), QPointF(c.x() + sign * tx, c.y() + 5))
                    p.setPen(QPen(QColor("#4caf50") if i == self.nod else QColor(255, 255, 255, 110), 2))
                    p.drawLine(QPointF(c.x() - 5, c.y() + sign * ty), QPointF(c.x() + 5, c.y() + sign * ty))
            rx, ry = self.radii(self.turn, self.nod)
            pen = QPen(QColor(255, 255, 255, 200), 2, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawEllipse(c, rx, ry)
            # handles on the ring, where it can be dragged
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#4caf50"))
            for x, y in ((rx, 0), (-rx, 0), (0, ry), (0, -ry)):
                p.drawEllipse(QPointF(c.x() + x, c.y() + y), 5, 5)
            p.setPen(QColor(255, 255, 255, 170))
            p.drawText(f.adjusted(6, 4, -6, -4), Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft,
                       "Drag the ring")
            p.end()

        def _axis_at(self, pos) -> str | None:
            """Which part of the ring a point is on: its side ("turn"), its top or bottom ("nod"), or neither."""
            c = self.frame().center()
            rx, ry = self.radii(self.turn, self.nod)
            dx, dy = pos.x() - c.x(), pos.y() - c.y()
            side = abs(abs(dx) - rx) if abs(dy) < ry * 0.6 else float("inf")
            top = abs(abs(dy) - ry) if abs(dx) < rx * 0.6 else float("inf")
            best = min(side, top)
            if best > self.GRAB:
                return None
            return "turn" if side <= top else "nod"

        def _nearest_tick(self, distance: float, axis: str) -> int:
            def gap(i):
                tx, ty = self.radii(i, i)
                return abs((tx if axis == "turn" else ty) - distance)
            return min(range(1, len(SIZE_TICKS) + 1), key=gap)

        def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt's name
            self._dragging = self._axis_at(event.position())

        def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt's name
            pos = event.position()
            if not self._dragging:
                axis = self._axis_at(pos)
                self.setCursor(Qt.CursorShape.SizeHorCursor if axis == "turn" else Qt.CursorShape.SizeVerCursor
                               if axis == "nod" else Qt.CursorShape.ArrowCursor)
                return
            c = self.frame().center()
            if self._dragging == "turn":
                self.set_sizes(self._nearest_tick(abs(pos.x() - c.x()), "turn"), self.nod)
            else:
                self.set_sizes(self.turn, self._nearest_tick(abs(pos.y() - c.y()), "nod"))

        def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt's name
            self._dragging = None

    def _size_slider(parent, orientation, value: int, name: str, tip: str):
        slider = QSlider(orientation, parent)
        slider.setObjectName(name)
        slider.setRange(1, len(SIZE_TICKS))
        slider.setSingleStep(1)
        slider.setPageStep(1)
        slider.setTickInterval(1)
        slider.setTickPosition(QSlider.TickPosition.TicksBelow if orientation == Qt.Orientation.Horizontal
                               else QSlider.TickPosition.TicksRight)
        slider.setValue(value)
        slider.setToolTip(tip)
        return slider


def show_settings() -> None:
    s = settings(_config())
    d = QDialog(mw)
    d.setWindowTitle("Head gesture settings")
    layout = QVBoxLayout(d)
    layout.addWidget(QLabel("While reviewing, each nod or turn of your head does what you choose here. Left and "
                            "right are your left and right."))
    choices: dict[tuple[str, str], _GestureChoice] = {}
    for side, title in (("question", "On the question"), ("answer", "On the answer")):
        group = QGroupBox(title, d)
        form = QFormLayout(group)
        for direction in DIRECTIONS:
            choice = _GestureChoice(group, s[side][direction])
            choice.setObjectName(f"{side}_{direction}")
            form.addRow(DIRECTION_NAMES[direction], choice)
            choices[(side, direction)] = choice
        layout.addWidget(group)
    size_group = QGroupBox("How big a movement counts", d)
    grid = QGridLayout(size_group)
    grid.addWidget(QLabel("A gesture counts when the dot in the camera window reaches this ring. Make it narrower or "
                          "wider for turns and shorter or taller for nods: drag the ring, or use the sliders. A "
                          "smaller ring counts small movements; a bigger one needs you to move further."), 0, 0, 1, 2)
    grid.itemAtPosition(0, 0).widget().setWordWrap(True)
    turn = _size_slider(size_group, Qt.Orientation.Horizontal, s["turn_size"], "turn_size",
                        "How far you turn left or right: the ring's width")
    nod = _size_slider(size_group, Qt.Orientation.Vertical, s["nod_size"], "nod_size",
                       "How far you nod up or down: the ring's height")
    ring = RingPicker(size_group, s["turn_size"], s["nod_size"])
    ring.setObjectName("ring")
    ring.on_change = lambda t, n: (turn.setValue(t), nod.setValue(n))
    turn.valueChanged.connect(lambda v: ring.set_sizes(v, ring.nod))
    nod.valueChanged.connect(lambda v: ring.set_sizes(ring.turn, v))
    grid.addWidget(ring, 1, 0)
    nod_box = QVBoxLayout()
    nod_box.addWidget(QLabel("Nod"), 0, Qt.AlignmentFlag.AlignHCenter)
    nod_box.addWidget(nod, 1, Qt.AlignmentFlag.AlignHCenter)
    grid.addLayout(nod_box, 1, 1)
    turn_box = QHBoxLayout()
    turn_box.addWidget(QLabel("Turn"))
    turn_box.addWidget(turn, 1)
    grid.addLayout(turn_box, 2, 0)
    follow = QCheckBox("Keep the ring on my face, wherever I sit in the picture", size_group)
    follow.setObjectName("follow_face")
    follow.setChecked(s["follow_face"])
    follow.setToolTip("On: the camera window's ring moves, slowly, to where your face is, so you don't have to sit "
                      "in the middle of the picture. Off: the ring stays in the middle.")
    grid.addWidget(follow, 3, 0, 1, 2)
    layout.addWidget(size_group)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
                               | QDialogButtonBox.StandardButton.RestoreDefaults, d)
    buttons.accepted.connect(d.accept)
    buttons.rejected.connect(d.reject)

    def restore() -> None:
        for (side, direction), choice in choices.items():
            choice.set((DEFAULT_QUESTION if side == "question" else DEFAULT_ANSWER)[direction])
        turn.setValue(DEFAULT_SIZE)
        nod.setValue(DEFAULT_SIZE)
        follow.setChecked(True)
    buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(restore)
    layout.addWidget(buttons)
    if d.exec() != QDialog.DialogCode.Accepted:
        return
    config = _config()
    for side in ("question", "answer"):
        config[f"head_gestures_{side}"] = {dn: choices[(side, dn)].value() for dn in DIRECTIONS}
    config["head_gestures_turn_size"] = turn.value()
    config["head_gestures_nod_size"] = nod.value()
    config["head_gestures_follow_face"] = follow.isChecked()
    config.pop("head_gestures_sensitivity", None)
    mw.addonManager.writeConfig(ADDON_KEY, config)
    apply_config()


def apply_config() -> None:
    if _window is not None:
        _window.apply_settings()
    _update()


def _on_state_change(new_state: str, old_state: str) -> None:
    _update()


def add_menu_items(menu) -> None:
    global _toggle_action
    menu.addSeparator()
    _toggle_action = QAction(MENU_TITLE, menu)
    _toggle_action.setCheckable(True)
    _toggle_action.setChecked(settings(_config())["enabled"])
    _toggle_action.setToolTip("Answer cards by nodding or turning your head in front of the camera")
    _toggle_action.triggered.connect(toggle)
    menu.addAction(_toggle_action)
    settings_action = QAction("Head gesture settings...", menu)
    settings_action.triggered.connect(show_settings)
    menu.addAction(settings_action)


def init(menu) -> None:
    # Anki's web server asks Python for a file's type; on Windows that can come from the registry, which may not
    # know .wasm. The page's WebAssembly needs the right type, so say it here, for every computer.
    mimetypes.add_type("application/wasm", ".wasm")
    mw.addonManager.setWebExports(ADDON_KEY, WEB_EXPORTS)
    add_menu_items(menu)
    gui_hooks.state_did_change.append(_on_state_change)
