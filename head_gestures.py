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
import os
import statistics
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
ACTION_NAMES = {"none": "Nothing", "show_answer": "Show answer", "again": "Again", "hard": "Hard", "good": "Good",
                "easy": "Easy", "undo": "Undo"}
QUESTION_ACTIONS = ("none", "show_answer", "undo")
ANSWER_ACTIONS = ("none", "again", "hard", "good", "easy", "undo")
EASES = {"again": 1, "hard": 2, "good": 3, "easy": 4}
DEFAULT_QUESTION = {"up": "show_answer", "down": "show_answer", "left": "show_answer", "right": "show_answer"}
DEFAULT_ANSWER = {"up": "hard", "down": "good", "left": "again", "right": "easy"}
DEFAULT_SENSITIVITY = 5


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

    def __init__(self, sensitivity: int = DEFAULT_SENSITIVITY) -> None:
        self.set_sensitivity(sensitivity)
        self.reset()

    def set_sensitivity(self, sensitivity) -> None:
        try:
            s = int(sensitivity)
        except (TypeError, ValueError):
            s = DEFAULT_SENSITIVITY
        self.sensitivity = min(10, max(1, s))
        self.threshold = 0.20 - 0.015 * self.sensitivity   # 1: 0.185 (a big turn) … 10: 0.05 (a slight one)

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
        return ((yaw - self.baseline[0]) / self.threshold,
                (pitch - self.baseline[1]) / (self.threshold * self.PITCH_SCALE))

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
    def mapping(value, default, allowed):
        value = value if isinstance(value, dict) else {}
        return {d: value.get(d) if value.get(d) in allowed else default[d] for d in DIRECTIONS}
    sensitivity = config.get("head_gestures_sensitivity", DEFAULT_SENSITIVITY)
    if not isinstance(sensitivity, int) or isinstance(sensitivity, bool):
        sensitivity = DEFAULT_SENSITIVITY
    return {
        "enabled": config.get("head_gestures") is True,
        "question": mapping(config.get("head_gestures_question"), DEFAULT_QUESTION, QUESTION_ACTIONS),
        "answer": mapping(config.get("head_gestures_answer"), DEFAULT_ANSWER, ANSWER_ACTIONS),
        "sensitivity": min(10, max(1, sensitivity)),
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


# ---------------------------------------------------------------- Anki: the camera window and the menu

try:
    from aqt import gui_hooks, mw
    from aqt.qt import (QAction, QApplication, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QSlider,
                        QUrl, QVBoxLayout, QWidget, Qt, QGroupBox)
    from aqt.qt import QWebEnginePage, QWebEngineView
    from aqt.utils import showWarning, tooltip
except ImportError:  # the Detector above is tested without Anki
    mw = None

WEB_EXPORTS = r"(head_gestures\.html|head_gestures_bundle/[A-Za-z0-9_.]+)"
MENU_TITLE = "Head gestures"
CAMERA_HINTS = {
    "NotAllowedError": "Anki isn't allowed to use the camera. Allow it in your computer's privacy settings "
                       "(macOS: System Settings > Privacy & Security > Camera), then turn head gestures on again.",
    "NotFoundError": "No camera was found.",
    "NotReadableError": "The camera is busy; another app may be using it.",
}

_window = None
_toggle_action = None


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
            self.detector = Detector(self.settings["sensitivity"])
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
            self.detector.set_sensitivity(self.settings["sensitivity"])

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
                self.status("Loading head tracking…")
            elif kind == "ready":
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
            label = ACTION_NAMES[action] if done else DIRECTION_NAMES[direction]
            self.js(f"hg.flash({json.dumps(label)})")

        def on_error(self, msg: dict) -> None:
            if msg.get("where") == "camera":
                self.error = CAMERA_HINTS.get(msg.get("name"), f"The camera didn't start: {msg.get('message')}")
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


def perform(action: str) -> bool:
    """Press the reviewer button for an action, if it makes sense right now. Returns whether it did anything."""
    if action == "none" or getattr(mw, "state", None) != "review":
        return False
    if QApplication.activeModalWidget() is not None or QApplication.activeWindow() is None:
        return False   # a dialog is open, or you're in another app: your head isn't talking to Anki
    reviewer = mw.reviewer
    if action == "show_answer" and reviewer.state == "question":
        reviewer._showAnswer()
    elif action in EASES and reviewer.state == "answer":
        reviewer._answerCard(EASES[action])
    elif action == "undo":
        mw.undo()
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
    if settings(_config())["enabled"] and getattr(mw, "state", None) == "review":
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
    set_enabled(on)
    if on and getattr(mw, "state", None) != "review":
        tooltip("Head gestures are on. The camera turns on when you review.")


def show_settings() -> None:
    s = settings(_config())
    d = QDialog(mw)
    d.setWindowTitle("Head gesture settings")
    layout = QVBoxLayout(d)
    layout.addWidget(QLabel("While reviewing, a nod or a turn of your head presses a button. Left and right are "
                            "your left and right."))
    boxes: dict[tuple[str, str], QComboBox] = {}
    for side, title, allowed in (("question", "On the question", QUESTION_ACTIONS),
                                 ("answer", "On the answer", ANSWER_ACTIONS)):
        group = QGroupBox(title, d)
        form = QFormLayout(group)
        for direction in DIRECTIONS:
            box = QComboBox(group)
            for action in allowed:
                box.addItem(ACTION_NAMES[action], action)
            box.setCurrentIndex(allowed.index(s[side][direction]))
            box.setObjectName(f"{side}_{direction}")
            form.addRow(DIRECTION_NAMES[direction], box)
            boxes[(side, direction)] = box
        layout.addWidget(group)
    slider = QSlider(Qt.Orientation.Horizontal, d)
    slider.setObjectName("sensitivity")
    slider.setRange(1, 10)
    slider.setValue(s["sensitivity"])
    form = QFormLayout()
    form.addRow("Sensitivity (small moves count →)", slider)
    layout.addLayout(form)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, d)
    buttons.accepted.connect(d.accept)
    buttons.rejected.connect(d.reject)
    layout.addWidget(buttons)
    if d.exec() != QDialog.DialogCode.Accepted:
        return
    config = _config()
    for side in ("question", "answer"):
        config[f"head_gestures_{side}"] = {dn: boxes[(side, dn)].currentData() for dn in DIRECTIONS}
    config["head_gestures_sensitivity"] = slider.value()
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
    mw.addonManager.setWebExports(ADDON_KEY, WEB_EXPORTS)
    add_menu_items(menu)
    gui_hooks.state_did_change.append(_on_state_change)
