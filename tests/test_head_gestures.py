"""Head gestures (head_gestures.py / head_gestures.html), with Anki's real Qt WebEngine and no screen:

- the Detector turning head positions into nods and turns (and not into double or accidental ones);
- the settings, and pressing the right reviewer button on the question and the answer;
- the bundled MediaPipe is the pinned, unchanged one, and ships in the release;
- end to end, offline (Chromium can reach nothing but the stand-in for Anki's web server): the camera window opens when reviewing, gets the camera (Chromium's fake camera, showing a face photo,
  tests/head_gestures_face.jpg, a NASA portrait in the public domain), MediaPipe really finds the face, and the
  window closes (camera off) when reviewing ends. A page from another address doesn't get the camera.

Needs `pip install aqt==<Anki version>` and, on Linux, libegl1. No internet. Run from the repo root."""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FACE = os.path.join(ROOT, "tests", "head_gestures_face.jpg")
import tempfile
CAMERA = os.path.join(tempfile.mkdtemp(), "camera.mjpeg")   # Chromium's fake camera plays .mjpeg files: one JPEG is one
with open(FACE, "rb") as src, open(CAMERA, "wb") as dst:  # frame, shown over and over
    dst.write(src.read())
if sys.platform.startswith("linux"):   # Windows and macOS runners have a screen
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
                                            + " --use-fake-device-for-media-stream"
                                            # no internet: every request but 127.0.0.1 goes to a proxy that isn't there
                                            + " --proxy-server=http://127.0.0.1:9"
                                            # MediaPipe needs WebGL; with no GPU here, Chromium's software one
                                            + " --use-gl=angle --use-angle=swiftshader --enable-unsafe-swiftshader"
                                            + f" --use-file-for-fake-video-capture={CAMERA}")
import http.server, importlib.util, json, plistlib, shutil, threading, time
import traceback, types

import socket
_real_connect = socket.socket.connect
def _offline_connect(sock, address):   # and nothing in Python reaches the internet either
    if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "localhost", "::1"):
        raise OSError(f"test is offline: {address}")
    return _real_connect(sock, address)
socket.socket.connect = _offline_connect

import aqt
from aqt.qt import QApplication, QCoreApplication, QMainWindow, QObject, Qt, QUrl, pyqtSignal
from aqt.qt import QWebEngineView  # noqa: F401 - must load before the QApplication exists

QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
app = QApplication.instance() or QApplication(["test"])

slot_errors = []
def _hook(kind, err, tb):
    slot_errors.append(f"{kind.__name__}: {err}"); traceback.print_exception(kind, err, tb)
sys.excepthook = _hook

ok = fail = 0
def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  ok   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {detail}")


def wait_until(cond, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


# ---------------------------------------------------------------- a stand-in Anki

class Invoker(QObject):
    call = pyqtSignal(object)
    def __init__(self):
        super().__init__(); self.call.connect(lambda f: f())

invoker = Invoker()
config = json.load(open(os.path.join(ROOT, "config.json")))
pressed = []
mw = QMainWindow()
mw.resize(1000, 700)
web_exports = {}
mw.addonManager = types.SimpleNamespace(getConfig=lambda k: json.loads(json.dumps(config)),
                                        writeConfig=lambda k, c: (config.clear(), config.update(c)),
                                        setWebExports=lambda k, p: web_exports.update({k: p}))
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f),
                                   run_in_background=lambda work, done: done(types.SimpleNamespace(result=work)))
mw.state = "deckBrowser"
def _show_answer():
    pressed.append("show_answer"); mw.reviewer.state = "answer"
mw.reviewer = types.SimpleNamespace(state="question", _showAnswer=_show_answer,
                                    _answerCard=lambda ease: pressed.append(ease),
                                    set_flag_on_current_card=lambda n: pressed.append(f"flag {n}"),
                                    toggle_mark_on_current_note=lambda: pressed.append("mark"),
                                    bury_current_card=lambda: pressed.append("bury"),
                                    replayAudio=lambda: pressed.append("replay"))
mw.undo = lambda: pressed.append("undo")
aqt.mw = mw
mw.show()

# The add-on folder, as installed: the page and the bundled MediaPipe.
addon = os.path.join(tempfile.mkdtemp(), "claude_anki_mcp")
os.makedirs(os.path.join(addon, "user_files"))
for name in ("head_gestures.html", "head_gestures_bundle"):
    copy = shutil.copytree if os.path.isdir(os.path.join(ROOT, name)) else shutil.copy   # no symlinks: Windows
    copy(os.path.join(ROOT, name), os.path.join(addon, name))
served = []

# Anki's web server, for the add-on's web exports (http://127.0.0.1:<port>/_addons/<folder>/...).
import aqt.mediasrv
class Handler(http.server.SimpleHTTPRequestHandler):
    def guess_type(self, path):   # the file types Anki's web server sends (not this computer's registry)
        return aqt.mediasrv._mime_for_path(path)
    def translate_path(self, path):
        prefix = "/_addons/claude_anki_mcp/"
        path = path.split("?")[0]
        served.append(path)
        return os.path.join(addon, path[len(prefix):]) if path.startswith(prefix) else "/nonexistent"
    def log_message(self, *a):
        pass
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
port = server.server_address[1]
mw.mediaServer = types.SimpleNamespace(getPort=lambda: port)

pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.head_gestures", os.path.join(ROOT, "head_gestures.py"))
hg = importlib.util.module_from_spec(spec); sys.modules[spec.name] = hg; spec.loader.exec_module(hg)
hg.HERE = addon
hg.tooltip = lambda *a, **k: None
warnings = []
hg.showWarning = lambda text, **k: warnings.append(text)


# ---------------------------------------------------------------- the Detector

def run(detector, poses, start=0.0, step=1 / 15):
    """Feed (yaw, pitch) poses at 15 a second; returns the gestures seen."""
    seen = []
    for i, (yaw, pitch) in enumerate(poses):
        g = detector.feed(yaw, pitch, start + i * step)
        if g:
            seen.append(g)
    return seen

def still(n=12, yaw=0.0, pitch=0.05):
    return [(yaw, pitch)] * n

def move(to, n=4, frm=(0.0, 0.05)):
    """A smooth move from one pose to another, there and back."""
    there = [(frm[0] + (to[0] - frm[0]) * k / n, frm[1] + (to[1] - frm[1]) * k / n) for k in range(1, n + 1)]
    return there + there[::-1][1:] + [frm] * 10

print("Detector")
d = hg.Detector()
check("nothing until straight ahead is known", run(d, still(hg.Detector.CALIBRATION_FRAMES - 1)) == [] and not d.calibrated)
d = hg.Detector()
T = d.turn_threshold
seq = still() + move((T * 1.6, 0.05)) + move((-T * 1.6, 0.05)) + move((0.0, 0.05 + T * 0.7 * 1.6)) \
      + move((0.0, 0.05 - T * 0.7 * 1.6))
check("turn right, turn left, nod down, nod up", run(d, seq) == ["right", "left", "down", "up"], run(hg.Detector(), seq))
check("a small movement isn't a gesture", run(hg.Detector(), still() + move((T * 0.8, 0.05)) * 3) == [])
check("a diagonal movement isn't a gesture", run(hg.Detector(), still() + move((T * 1.5, 0.05 + T * 0.7 * 1.5))) == [])
# Coming back fast from a nod and overshooting the other way is still one nod.
overshoot = still() + [(0, 0.05 + T * 0.7 * k) for k in (0.5, 1.2, 1.6, 0.8, 0.0, -1.3, -0.4)] + still(10)
check("coming back from a nod (even overshooting) is one nod", run(hg.Detector(), overshoot) == ["down"],
      run(hg.Detector(), overshoot))
check("holding the head turned gives one gesture", run(hg.Detector(), still() + [(T * 1.5, 0.05)] * 30) == ["right"])
d = hg.Detector()
run(d, still() + [(T * 1.5, 0.05)] * int(15 * (hg.Detector.REBASE_AFTER + 1)))
check("holding a new position for a while makes it straight ahead",
      d.calibrated and d.state == "ready" and abs(d.baseline[0] - T * 1.5) < 1e-9, (d.state, d.baseline))
d = hg.Detector()
check("slow drift (leaning, slouching) follows along without gestures",
      run(d, still() + [(k * T * 0.005, 0.05 + k * T * 0.0025) for k in range(400)]) == [])
check("ring size: seven ticks, each a bigger movement than the last; the middle one is the default",
      len(hg.SIZE_TICKS) == 7 and list(hg.SIZE_TICKS) == sorted(set(hg.SIZE_TICKS)) and hg.DEFAULT_SIZE == 4
      and hg.Detector().turn == hg.Detector().nod == 4)
small, medium, big = (0.095, 0.05), (0.14, 0.05), (0.2, 0.05)
check("a small turn counts only with a small ring (tick 2)",
      [bool(run(hg.Detector(k), still() + move(small))) for k in (6, 4, 2)] == [False, False, True])
check("a medium turn counts with the default ring or smaller",
      [bool(run(hg.Detector(k), still() + move(medium))) for k in (6, 4, 2)] == [False, True, True])
check("a big turn counts at every tick but the biggest",
      [bool(run(hg.Detector(k), still() + move(big))) for k in (6, 4, 2)] == [True, True, True]
      and not run(hg.Detector(7), still() + move((0.19, 0.05))))
nod_med = (0.0, 0.05 + 0.125 * 0.7 * 1.3)
check("turns and nods are set separately: a wide ring with a short one still counts a medium nod, not a medium turn",
      run(hg.Detector(7, 2), still() + move(medium) + move(nod_med)) == ["down"]
      and run(hg.Detector(2, 7), still() + move(medium) + move(nod_med)) == ["right"],
      (run(hg.Detector(7, 2), still() + move(medium) + move(nod_med)),
       run(hg.Detector(2, 7), still() + move(medium) + move(nod_med))))
check("unknown ring sizes mean the default", hg.Detector("x", 0).turn == 4 and hg.Detector(9, True).nod == 4
      and hg.Detector(3.0, 8).turn == 4)
d = hg.Detector(1, 7)
d.set_sizes(7, 1)
check("changing the sizes changes the thresholds", d.turn_threshold == hg.SIZE_TICKS[6]
      and d.nod_threshold == hg.SIZE_TICKS[0] * hg.Detector.PITCH_SCALE)
rx, ry = hg.ring_radii(4, 4)
check("the ring is drawn round at equal ticks, wider for a bigger turn tick, taller for a bigger nod tick",
      rx == ry and hg.ring_radii(5, 4)[0] > rx and hg.ring_radii(4, 5)[1] > ry and hg.ring_radii(5, 4)[1] == ry)
check("even the biggest ring fits inside the 4:3 camera picture",
      hg.ring_radii(7, 7)[0] < 50 and hg.ring_radii(7, 7)[1] < 50 * 3 / 4)

print("settings")
s = hg.settings(config)
check("off by default", s["enabled"] is False)
check("defaults: any gesture shows the answer; left Again, up Hard, down Good, right Easy",
      s["question"] == dict.fromkeys(hg.DIRECTIONS, "show_answer")
      and s["answer"] == {"left": "again", "up": "hard", "down": "good", "right": "easy"}, s)
check("config.json's defaults: the middle ring for turns and nods, no old Less / Regular / More setting",
      config.get("head_gestures_turn_size") == 4 and config.get("head_gestures_nod_size") == 4
      and "head_gestures_sensitivity" not in config and s["turn_size"] == s["nod_size"] == hg.DEFAULT_SIZE, s)
custom = hg.settings({"head_gestures_question": {"up": "again", "down": "key:Ctrl+Shift+H", "left": "flag_3",
                                                 "right": "none"},
                      "head_gestures_answer": {"up": "show_answer", "down": "bury_card", "left": "undo",
                                               "right": "key:F5"},
                      "head_gestures_turn_size": 6, "head_gestures_nod_size": 2})
check("fully customizable: any action (or shortcut) on any gesture, on either side",
      custom["question"] == {"up": "again", "down": "key:Ctrl+Shift+H", "left": "flag_3", "right": "none"}
      and custom["answer"] == {"up": "show_answer", "down": "bury_card", "left": "undo", "right": "key:F5"}
      and custom["turn_size"] == 6 and custom["nod_size"] == 2, custom)
bad = hg.settings({"head_gestures": "yes", "head_gestures_question": {"up": "rm -rf", "down": "key:", "left": 3},
                   "head_gestures_answer": [], "head_gestures_turn_size": 0, "head_gestures_nod_size": "7"})
check("unknown actions and settings fall back to the defaults",
      bad["enabled"] is False and bad["question"] == hg.DEFAULT_QUESTION and bad["answer"] == hg.DEFAULT_ANSWER
      and bad["turn_size"] == 4 and bad["nod_size"] == 4, bad)
old = [hg.settings({"head_gestures_sensitivity": k}) for k in ("less", "regular", "more")]
check("an old Less / Regular / More setting carries over as the same thresholds (both ways)",
      [(o["turn_size"], o["nod_size"]) for o in old] == [(6, 6), (4, 4), (2, 2)]
      and [hg.SIZE_TICKS[o["turn_size"] - 1] for o in old] == [0.17, 0.125, 0.08], old)
check("the ring follows the face unless turned off", s["follow_face"] is True
      and hg.settings({"head_gestures_follow_face": False})["follow_face"] is False
      and hg.settings({"head_gestures_follow_face": "no"})["follow_face"] is True)
check("a new ring size wins over an old setting",
      hg.settings({"head_gestures_sensitivity": "less", "head_gestures_turn_size": 3})["turn_size"] == 3)
check("every action has a name; shortcuts are named by their keys",
      hg.action_name("flag_1") == "Flag red" and hg.action_name("key:Ctrl+Shift+H") == "Press Ctrl+Shift+H")

print("Mac and Windows")
def fake_app(with_reason):
    app_dir = os.path.join(tempfile.mkdtemp(), "Anki.app")
    os.makedirs(os.path.join(app_dir, "Contents", "MacOS"))
    info = {"CFBundleExecutable": "launcher"}
    if with_reason:
        info["NSCameraUsageDescription"] = "Head gestures"
    with open(os.path.join(app_dir, "Contents", "Info.plist"), "wb") as f:
        plistlib.dump(info, f)
    return app_dir
no_reason, with_reason = fake_app(False), fake_app(True)
command = hg.mac_camera_command("darwin", {}, no_reason)
check("Mac, Anki started from the Dock (app doesn't say why it wants the camera): the Terminal command to start it",
      command == __import__("shlex").quote(os.path.join(no_reason, "Contents", "MacOS", "launcher")),
      command)
check("Mac, Anki started from Terminal: fine", hg.mac_camera_command("darwin", {"TERM_PROGRAM": "Apple_Terminal"},
                                                                   no_reason) is None)
check("Mac, an Anki that says why: fine", hg.mac_camera_command("darwin", {}, with_reason) is None)
check("Windows and Linux: fine", hg.mac_camera_command("win32", {}, no_reason) is None
      and hg.mac_camera_command("linux", {}, no_reason) is None)
check("the outermost .app is Anki's (not Qt's helper inside it)",
      hg._outer_app(os.path.join(no_reason, "Contents", "Frameworks", "QtWebEngineProcess.app", "Contents", "MacOS",
                                 "QtWebEngineProcess")) == no_reason)
check("camera refused, on a Mac: where to allow it",
      "System Settings > Privacy & Security > Camera" in hg.camera_hint("NotAllowedError", "darwin"))
check("camera refused, on Windows: where to allow it, desktop apps included",
      "Let desktop apps access your camera" in hg.camera_hint("NotAllowedError", "win32"))
check("camera busy, on Windows: other apps, then the privacy setting (Windows reports both the same way)",
      "Zoom" in hg.camera_hint("NotReadableError", "win32")
      and "desktop apps" in hg.camera_hint("NotReadableError", "win32"))
check("no camera", "No camera" in hg.camera_hint("NotFoundError", "win32"))
check("action for each side", hg.action_for("left", "answer", s) == "again"
      and hg.action_for("left", "question", s) == "show_answer" and hg.action_for("left", "transition", s) == "none")


# ---------------------------------------------------------------- the bundled MediaPipe

print("bundled MediaPipe")
check("the bundled files are MediaPipe's, unchanged (pinned hashes)", hg.bundle_ok(check_hashes=True))
check("the update script pins the same version",
      f'VERSION = "{hg.TASKS_VISION_VERSION}"' in open(os.path.join(ROOT, "scripts", "update_head_gestures_bundle.py")).read())
check("license notice included", "Apache License" in open(os.path.join(ROOT, "head_gestures_bundle", "NOTICE.txt")).read())
check("the page loads nothing from the internet",
      not __import__("re").search(r"https?://", open(os.path.join(ROOT, "head_gestures.html")).read()))
missing = tempfile.mkdtemp()
check("a missing file is noticed", not hg.bundle_ok(missing))


# ---------------------------------------------------------------- turning it on, in the stand-in Anki

print("in Anki")
from aqt.qt import QMenu
menu = QMenu("AIConnector", mw)
hg.init(menu)
check("the page and MediaPipe are served to the page, nothing else",
      web_exports.get("claude_anki_mcp") == hg.WEB_EXPORTS
      and all(__import__("re").fullmatch(hg.WEB_EXPORTS, f"head_gestures_bundle/{n}") for n in hg.BUNDLE)
      and __import__("re").fullmatch(hg.WEB_EXPORTS, "head_gestures.py") is None
      and __import__("re").fullmatch(hg.WEB_EXPORTS, "head_gestures_bundle/../user_files/token.txt") is None
      and __import__("re").fullmatch(hg.WEB_EXPORTS, "user_files/token.txt") is None, web_exports)
import mimetypes
check("WebAssembly is served as WebAssembly, whatever Windows' registry says",
      mimetypes.guess_type("x/vision_wasm_internal.wasm")[0] == "application/wasm")
check("menu: Head gestures (a tick) and its settings",
      [a.text() for a in menu.actions() if a.text()] == ["Head gestures", "Head gesture settings..."]
      and hg._toggle_action.isCheckable() and not hg._toggle_action.isChecked())

from aqt.qt import QDialog, QDialogButtonBox, QComboBox, QKeySequence, QTimer
def in_settings(do):
    def run_it():
        d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
        do(d)
    QTimer.singleShot(300, run_it)
    hg.show_settings()

def customize(d):
    up = d.findChild(QWidget, "question_up")
    up.box.setCurrentIndex(up.box.findData("key"))
    up.keys.setKeySequence(QKeySequence("Ctrl+Shift+J"))
    down = d.findChild(QWidget, "answer_down")
    down.box.setCurrentIndex(down.box.findData("flag_2"))
    turn, nod = d.findChild(QSlider, "turn_size"), d.findChild(QSlider, "nod_size")
    ring = d.findChild(QWidget, "ring")
    seen["combos"] = [b.objectName() for b in d.findChildren(QComboBox) if b.objectName()]
    seen["sliders"] = [(sl.minimum(), sl.maximum(), sl.value(), sl.tickInterval(), sl.tickPosition() !=
                        QSlider.TickPosition.NoTicks, sl.orientation()) for sl in (turn, nod)]
    seen["actions"] = [down.box.itemData(i) for i in range(down.box.count())]
    follow = d.findChild(QCheckBox, "follow_face")
    seen["follow"] = follow.isChecked()
    follow.setChecked(False)
    seen["ring_visible"] = ring.isVisible() and ring.width() >= 240
    # Layout at the dialog's natural size: a word-wrapped hint above the ring made Qt size the window too short, so the
    # ring was squeezed and drawn over the Turn slider.
    rg = ring.geometry().translated(ring.parentWidget().mapTo(d, ring.parentWidget().rect().topLeft()))
    tg = turn.geometry().translated(turn.parentWidget().mapTo(d, turn.parentWidget().rect().topLeft()))
    ng = nod.geometry().translated(nod.parentWidget().mapTo(d, nod.parentWidget().rect().topLeft()))
    seen["layout"] = {"ring": (rg.top(), rg.bottom() + 1, rg.left(), rg.right() + 1), "turn_top": tg.top(),
                      "nod_left": ng.left(), "ring_h": ring.height(), "ring_min_h": ring.minimumHeight(),
                      "dialog": (d.width(), d.height()), "hint": (d.sizeHint().width(), d.sizeHint().height())}
    hints = [lb for lb in ring.parentWidget().findChildren(QLabel) if lb.text() == getattr(hg, "SIZE_HINT", None)]
    seen["size_hint_label"] = [(lb.text(), lb.wordWrap()) for lb in hints]
    # Dragging the ring's right side out to the biggest tick: the turn slider follows, the nod one doesn't.
    c = ring.frame().center()
    rx, ry = ring.radii(4, 4)
    drag(ring, QPointF(c.x() + rx, c.y()), QPointF(c.x() + ring.radii(7, 7)[0] + 3, c.y()))
    seen["after_turn_drag"] = (turn.value(), nod.value(), ring.turn, ring.nod)
    # Dragging the ring's top in to the smallest tick: the nod slider follows.
    drag(ring, QPointF(c.x(), c.y() - ry), QPointF(c.x(), c.y() - ring.radii(1, 1)[1]))
    seen["after_nod_drag"] = (turn.value(), nod.value(), ring.turn, ring.nod)
    # A press away from the ring doesn't grab it.
    drag(ring, QPointF(c.x(), c.y()), QPointF(c.x() + 100, c.y() + 50))
    seen["after_miss"] = (ring.turn, ring.nod)
    # The sliders move the ring too.
    turn.setValue(6)
    nod.setValue(2)
    seen["after_sliders"] = (ring.turn, ring.nod)
    ring.grab()   # paints it, so a mistake in drawing shows up here
    d.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
from aqt.qt import QWidget, QSlider, QPointF, QMouseEvent, QEvent, QCheckBox, QLabel
def drag(widget, frm, to):
    def ev(kind, pos, buttons):
        return QMouseEvent(kind, pos, widget.mapToGlobal(pos), Qt.MouseButton.LeftButton, buttons,
                           Qt.KeyboardModifier.NoModifier)
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    QApplication.sendEvent(widget, ev(QEvent.Type.MouseButtonPress, frm, left))
    for k in range(1, 6):
        QApplication.sendEvent(widget, ev(QEvent.Type.MouseMove, frm + (to - frm) * (k / 5), left))
    QApplication.sendEvent(widget, ev(QEvent.Type.MouseButtonRelease, to, none))
seen = {}
config["head_gestures_sensitivity"] = "regular"   # an old setting: saving replaces it
in_settings(customize)
check("settings: no Less / More sensitive list any more", "sensitivity" not in seen.get("combos", []),
      seen.get("combos"))
check("settings: the ring, with a ticked turn slider (horizontal) and nod slider (vertical), 1-7, at the default",
      seen.get("ring_visible") and seen.get("sliders") == [(1, 7, 4, 1, True, Qt.Orientation.Horizontal),
                                                           (1, 7, 4, 1, True, Qt.Orientation.Vertical)],
      (seen.get("ring_visible"), seen.get("sliders")))
lay = seen.get("layout", {})
check("settings at natural size: the ring ends above the Turn slider (no overlap)",
      lay and lay["ring"][1] <= lay["turn_top"], lay)
check("settings at natural size: the ring gets at least its minimum height",
      lay and lay["ring_h"] >= lay["ring_min_h"] >= 180, lay)
check("settings at natural size: the Nod slider is right of the ring, not over it",
      lay and lay["nod_left"] >= lay["ring"][3], lay)
check("settings: the ring's explanation is SIZE_HINT, one line, not word-wrapped",
      seen.get("size_hint_label") == [(getattr(hg, "SIZE_HINT", "(missing)"), False)], seen.get("size_hint_label"))
check("README's head gestures step names the 'Keep the ring on my face' setting as the dialog does",
      "Keep the ring on my face" in __import__("re").sub(r"\s+", " ", open(os.path.join(ROOT, "README.md"),
                                                                            encoding="utf-8").read())
      and "Keep the ring on my face" in open(os.path.join(ROOT, "head_gestures.py"), encoding="utf-8").read())
check("dragging the ring's side sets how far a turn goes (snapping to the biggest tick), not the nod",
      seen.get("after_turn_drag") == (7, 4, 7, 4), seen.get("after_turn_drag"))
check("dragging the ring's top sets how far a nod goes (snapping to the smallest tick)",
      seen.get("after_nod_drag") == (7, 1, 7, 1), seen.get("after_nod_drag"))
check("a press inside the ring, away from its edge, doesn't change it", seen.get("after_miss") == (7, 1),
      seen.get("after_miss"))
check("the sliders resize the ring", seen.get("after_sliders") == (6, 2), seen.get("after_sliders"))
check("settings: 'Keep the ring on my face' is offered, on by default", seen.get("follow") is True, seen.get("follow"))
check("settings: every action, and a keyboard shortcut, offered for each gesture",
      seen.get("actions") == list(hg.ACTION_NAMES) + ["key"], seen.get("actions"))
check("settings saved: a shortcut on the question, Flag orange on the answer, a wide, short ring",
      config["head_gestures_question"]["up"] == "key:Ctrl+Shift+J" and config["head_gestures_answer"]["down"] == "flag_2"
      and config["head_gestures_turn_size"] == 6 and config["head_gestures_nod_size"] == 2
      and "head_gestures_sensitivity" not in config and config["head_gestures_follow_face"] is False,
      (config["head_gestures_question"], config["head_gestures_answer"], config.get("head_gestures_turn_size"),
       config.get("head_gestures_nod_size"), config.get("head_gestures_sensitivity")))
def restore(d):
    box = d.findChild(QDialogButtonBox)
    box.button(QDialogButtonBox.StandardButton.RestoreDefaults).click()
    box.button(QDialogButtonBox.StandardButton.Save).click()
in_settings(restore)
check("Restore defaults", config["head_gestures_question"] == hg.DEFAULT_QUESTION
      and config["head_gestures_answer"] == hg.DEFAULT_ANSWER and config["head_gestures_turn_size"] == 4
      and config["head_gestures_nod_size"] == 4 and config["head_gestures_follow_face"] is True)

mac_help = []
real_mac, real_help = hg.mac_camera_command, hg.show_mac_help
hg.mac_camera_command = lambda: "/Applications/Anki.app/Contents/MacOS/launcher"
hg.show_mac_help = mac_help.append
hg.toggle(True)
check("Mac app that can't use the camera: says how to start Anki from Terminal, stays off",
      mac_help == ["/Applications/Anki.app/Contents/MacOS/launcher"] and config["head_gestures"] is False
      and not hg._toggle_action.isChecked(), mac_help)
hg.mac_camera_command, hg.show_mac_help = real_mac, real_help

real_ok = hg.bundle_ok
hg.bundle_ok = lambda *a, **k: False
hg.toggle(True)
check("a copy without MediaPipe says to reinstall, and stays off",
      warnings and "Reinstall" in warnings[0] and config["head_gestures"] is False and not hg._toggle_action.isChecked())
hg.bundle_ok = real_ok
warnings.clear()
hg.toggle(True)
check("turning it on: no download, no questions", config["head_gestures"] is True and hg._toggle_action.isChecked()
      and not warnings, warnings)
check("no camera until reviewing", hg._window is None)

mw.state = "review"
hg._on_state_change("review", "overview")
win = hg._window
check("reviewing opens the camera window", win is not None and win.isVisible())
kinds = lambda: [m.get("kind") for m in win.messages]
def reached(kind, timeout):
    """The page got to this step (and didn't stop with an error on the way)."""
    wait_until(lambda: kind in kinds() or "error" in kinds(), timeout)
    return kind in kinds() and "error" not in kinds()
check("the page gets the camera", reached("camera", 30), win.messages[-3:])
check("MediaPipe loads (offline, from the add-on's folder)", reached("ready", 60), win.messages[-3:])
check("and finds the face in the camera picture", reached("pose", 30), win.messages[-3:])
check("everything the page loaded came from the add-on's folder, through Anki",
      set(served) <= {"/_addons/claude_anki_mcp/head_gestures.html"}
      | {f"/_addons/claude_anki_mcp/head_gestures_bundle/{n}" for n in hg.BUNDLE}
      and "/_addons/claude_anki_mcp/head_gestures_bundle/face_landmarker.task" in served, sorted(set(served)))
poses = [m for m in win.messages if m.get("kind") == "pose"]
check("a face looking straight ahead reads as straight ahead",
      poses and all(abs(p["yaw"]) < 0.1 and abs(p["pitch"]) < 0.15 for p in poses), poses[-3:])
check("still face: calibrated, no gestures",
      wait_until(lambda: win.detector.calibrated, 10) and win.gestures == [] and pressed == [], (win.gestures, pressed))

result = {}
win.view.page().runJavaScript(
    "(() => { const p = Array.from({length: 468}, () => ({x: .5, y: .5}));"
    " p[234] = {x: .4, y: .5}; p[454] = {x: .6, y: .5}; p[10] = {x: .5, y: .3}; p[152] = {x: .5, y: .7};"
    " p[1] = {x: .45, y: .55}; return hg.pose(p); })()", lambda r: result.update(r=r))
wait_until(lambda: result, 5)
r = result.get("r") or {}
check("page: nose toward the left of the camera picture = turned to your right; nose lower = looking down",
      r.get("yaw", 0) > 0.2 and r.get("pitch", 0) > 0.1, r)


def closed(window):
    try:
        return not window.isVisible()
    except RuntimeError:   # deleted on close, as it should be
        return True


def gesture(direction):
    """Send the page's messages for one head movement, as MediaPipe would."""
    base = win.detector.baseline
    dx, dy = {"right": (1.6, 0), "left": (-1.6, 0), "down": (0, 1.6), "up": (0, -1.6)}[direction]
    to = (base[0] + dx * win.detector.turn_threshold, base[1] + dy * win.detector.nod_threshold)
    for (yaw, pitch) in move(to, frm=base) + [base] * 8:
        win.on_message({"kind": "pose", "yaw": yaw, "pitch": pitch})
        time.sleep(1 / 15)
        app.processEvents()

# The test runs with no focused window; Anki's main window would be the active one.
hg.QApplication = types.SimpleNamespace(activeModalWidget=lambda: None, activeWindow=lambda: mw)
mw.reviewer.state = "question"
gesture("down")
check("on the question, a nod shows the answer", pressed == ["show_answer"], pressed)
mw.reviewer.state = "answer"
for direction in ("left", "up", "down", "right"):
    gesture(direction)
check("on the answer: left Again, up Hard, down Good, right Easy", pressed[1:] == [1, 2, 3, 4], pressed)
pressed.clear()
mw.state = "deckBrowser"
gesture("left")
check("nothing pressed outside the reviewer", pressed == [], pressed)
mw.state = "review"
hg.QApplication = types.SimpleNamespace(activeModalWidget=lambda: object(), activeWindow=lambda: mw)
gesture("left")
check("nothing pressed while a dialog is open", pressed == [], pressed)
hg.QApplication = types.SimpleNamespace(activeModalWidget=lambda: None, activeWindow=lambda: None)
gesture("left")
check("nothing pressed while you're in another app", pressed == [], pressed)
hg.QApplication = types.SimpleNamespace(activeModalWidget=lambda: None, activeWindow=lambda: mw)

config["head_gestures_answer"] = {"up": "none", "down": "undo", "left": "good", "right": "none"}
config["head_gestures_turn_size"], config["head_gestures_nod_size"] = 2, 6
hg.apply_config()
check("new settings apply to the open window", (win.detector.turn, win.detector.nod) == (2, 6)
      and win.detector.turn_threshold == hg.Detector(2).turn_threshold)
ring_size = {}
def _ring_size():
    win.view.page().runJavaScript(
        "(() => { const r = document.getElementById('ring'), w = document.getElementById('wrap');"
        " return [r.offsetWidth / w.offsetWidth, r.offsetHeight / w.offsetWidth, hg.rx, hg.ry]; })()",
        lambda r: ring_size.update(r=r))
    return wait_until(lambda: "r" in ring_size, 5) and ring_size.pop("r")
size = _ring_size() or [0, 0, 0, 0]
want = hg.ring_radii(2, 6)
check("the camera window draws the ring at the size set: narrow for turns, tall for nods",
      abs(size[0] - 2 * want[0] / 100) < 0.02 and abs(size[1] - 2 * want[1] / 100) < 0.02
      and abs(size[2] - want[0]) < 0.01 and abs(size[3] - want[1]) < 0.01 and size[1] > size[0], (size, want))
def _page(code):
    out = {}
    win.view.page().runJavaScript(code, lambda r: out.update(r=r))
    wait_until(lambda: "r" in out, 5)
    return out.get("r")
check("the ring finds the face in the camera picture (a real face, from MediaPipe)",
      _page("hg.placed === true"), _page("[hg.cx, hg.cy, hg.placed]"))
# Someone sitting to the side and high up: their face is at the left of the (unmirrored) camera picture.
spot = _page("(() => { hg.ring(hg.rx, hg.ry, true); for (let i = 0; i < 300; i++) hg.face(0.3, 0.45);"
             " const mid = (id) => { const b = document.getElementById(id).getBoundingClientRect(),"
             " w = document.getElementById('wrap').getBoundingClientRect();"
             " return (b.left + b.width / 2 - w.left) / w.width * 100; };"
             " hg.dot(0, 0); return [hg.cx, hg.cy, mid('ring'), mid('dot')]; })()") or [0, 0, 0, 0]
check("someone off to one side: the ring (and the dot with it) moves to their face, mirrored like the video",
      abs(spot[0] - 70) < 1 and abs(spot[1] - 45) < 1 and abs(spot[2] - 70) < 1.5 and abs(spot[3] - 70) < 1.5, spot)
one = _page("(() => { const x = hg.cx; hg.face(0.7, 0.45); return [x, hg.cx]; })()") or [0, 0]
check("it follows slowly: one frame (a quick turn) barely moves it", abs(one[1] - one[0]) < 3, one)
edge = _page("(() => { for (let i = 0; i < 300; i++) hg.face(0.0, 1.0); return [hg.cx, hg.cy, hg.rx, hg.ry]; })()")
check("at the very edge the ring stays inside the picture",
      edge and abs(edge[0] - (100 - edge[2])) < 0.5 and abs(edge[1] - (100 - edge[3] * 4 / 3)) < 0.5, edge)
off = _page("(() => { hg.ring(hg.rx, hg.ry, false); hg.face(0.3, 0.35); return [hg.cx, hg.cy]; })()")
check("turned off: the ring stays in the middle", off == [50, 50], off)
# The setting itself reaches the page: saved off, the open window's ring stops following and sits in the middle.
_page("(() => { hg.ring(hg.rx, hg.ry, true); for (let i = 0; i < 300; i++) hg.face(0.3, 0.45); return 1; })()")
config["head_gestures_follow_face"] = False
hg.apply_config()
wait_until(lambda: _page("hg.follow") is False, 5)
off = _page("(() => { hg.face(0.3, 0.35); return [hg.follow, hg.cx, hg.cy]; })()")
check("'Keep the ring on my face' saved off reaches the open window: the ring goes back to the middle and stays",
      off == [False, 50, 50], off)
config["head_gestures_follow_face"] = True
hg.apply_config()
wait_until(lambda: _page("hg.follow") is True, 5)
check("... and saved on again, it follows the face again", _page("hg.follow") is True)
gesture("left"); gesture("down"); gesture("up")
check("changed buttons: left Good, down Undo, up nothing", pressed == [3, "undo"], pressed)

pressed.clear()
fired = []
from aqt.qt import QShortcut
QShortcut(QKeySequence("Ctrl+Shift+H"), mw, activated=lambda: fired.append("Ctrl+Shift+H"))
config["head_gestures_question"] = {"up": "good", "down": "key:Ctrl+Shift+H", "left": "flag_1", "right": "mark_note"}
config["head_gestures_answer"] = {"up": "show_answer", "down": "bury_card", "left": "key:Ctrl+Alt+F12",
                                  "right": "replay_audio"}
hg.apply_config()
mw.reviewer.state = "question"
gesture("down"); gesture("left"); gesture("right")
check("on the question: a shortcut (pressed in Anki), Flag red, Mark note",
      fired == ["Ctrl+Shift+H"] and pressed == ["flag 1", "mark"], (fired, pressed))
pressed.clear()
gesture("up")
check("a rating on the question shows the answer, then rates", pressed == ["show_answer", 3], pressed)
pressed.clear()
mw.reviewer.state = "answer"
gesture("up"); gesture("left"); gesture("down"); gesture("right")
check("on the answer: Show answer does nothing, an unused shortcut does nothing, Bury card, Replay audio",
      pressed == ["bury", "replay"] and fired == ["Ctrl+Shift+H"], (pressed, fired))
check("the window shows what each gesture did",
      [g for g in win.gestures[-4:]] == [("up", "none"), ("left", "none"), ("down", "bury_card"),
                                         ("right", "replay_audio")], win.gestures[-4:])

win.on_message({"kind": "error", "where": "camera", "name": "NotAllowedError", "message": "Permission denied"})
check("camera refused: the window says what to do, for this computer",
      win.error == hg.camera_hint("NotAllowedError") and "camera" in win.error, win.error)
win.on_message({"kind": "error", "where": "tracker", "name": "TypeError",
                "message": "Cannot read properties of undefined (reading 'activeTexture')"})
check("no WebGL: says what to change", "Video driver" in (win.error or ""), win.error)

mw.state = "overview"
hg._on_state_change("overview", "review")
check("leaving the reviewer closes the window (camera off), head gestures stay on",
      wait_until(lambda: hg._window is None and closed(win), 5) and config["head_gestures"] is True)
mw.state = "review"
hg._on_state_change("review", "overview")
win = hg._window
check("reviewing again opens it again", win is not None and win.isVisible())
win.close()
check("closing the window turns head gestures off", hg._window is None and closed(win) and config["head_gestures"] is False
      and not hg._toggle_action.isChecked())


# ---------------------------------------------------------------- another page doesn't get the camera

print("camera only for the add-on's page")
from aqt.qt import QWebEngineView as View
class Spy(hg._Page):
    def javaScriptConsoleMessage(self, level, message, line, source):
        msgs.append(message)
other = View()
msgs = []
other.setPage(Spy(other, lambda m: None))
html = ("<script>navigator.mediaDevices.getUserMedia({video: true})"
        ".then(() => console.log('camera'), e => console.log('refused ' + e.name))</script>")
other.setHtml(html, QUrl(f"http://localhost:{port}/other.html"))  # localhost, not 127.0.0.1: another origin
wait_until(lambda: msgs, 10)
# (Qt reports a refused permission as AbortError.)
check("a page from another address is refused the camera", len(msgs) == 1 and msgs[0].startswith("refused"), msgs)
check("and its messages are ignored", not hg._same_origin(QUrl(f"http://localhost:{port}/x")))
other.close()

spec = importlib.util.spec_from_file_location("package", os.path.join(ROOT, "scripts", "package.py"))
package_py = importlib.util.module_from_spec(spec); spec.loader.exec_module(package_py)
check("the release includes head gestures and MediaPipe, so it works offline",
      {"head_gestures.py", "head_gestures.html", "head_gestures_bundle/NOTICE.txt"}
      | {f"head_gestures_bundle/{n}" for n in hg.BUNDLE} <= set(package_py.ADDON_FILES)
      and not any("user_files" in f or "tests/" in f for f in package_py.ADDON_FILES))
build_py = open(os.path.join(ROOT, "build.py")).read()
check("so does the build from inside Anki", "head_gestures_bundle" in build_py)

check("no errors inside Qt handlers", not slot_errors, slot_errors)
print(f"\n{ok} passed, {fail} failed")
server.shutdown()
sys.exit(1 if fail else 0)
