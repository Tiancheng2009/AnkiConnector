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
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
                                            + " --use-fake-device-for-media-stream"
                                            # no internet: every request but 127.0.0.1 goes to a proxy that isn't there
                                            + " --proxy-server=http://127.0.0.1:9"
                                            # MediaPipe needs WebGL; with no GPU here, Chromium's software one
                                            + " --use-gl=angle --use-angle=swiftshader --enable-unsafe-swiftshader"
                                            + f" --use-file-for-fake-video-capture={CAMERA}")
import http.server, importlib.util, json, threading, time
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
                                        writeConfig=lambda k, c: config.update(c),
                                        setWebExports=lambda k, p: web_exports.update({k: p}))
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f),
                                   run_in_background=lambda work, done: done(types.SimpleNamespace(result=work)))
mw.state = "deckBrowser"
mw.reviewer = types.SimpleNamespace(state="question", _showAnswer=lambda: pressed.append("show_answer"),
                                    _answerCard=lambda ease: pressed.append(ease))
mw.undo = lambda: pressed.append("undo")
aqt.mw = mw
mw.show()

# The add-on folder, as installed: the page and the bundled MediaPipe.
addon = os.path.join(tempfile.mkdtemp(), "claude_anki_mcp")
os.makedirs(os.path.join(addon, "user_files"))
for name in ("head_gestures.html", "head_gestures_bundle"):
    os.symlink(os.path.join(ROOT, name), os.path.join(addon, name))
served = []

# Anki's web server, for the add-on's web exports (http://127.0.0.1:<port>/_addons/<folder>/...).
class Handler(http.server.SimpleHTTPRequestHandler):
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
d = hg.Detector(5)
check("nothing until straight ahead is known", run(d, still(hg.Detector.CALIBRATION_FRAMES - 1)) == [] and not d.calibrated)
d = hg.Detector(5)
T = d.threshold
seq = still() + move((T * 1.6, 0.05)) + move((-T * 1.6, 0.05)) + move((0.0, 0.05 + T * 0.7 * 1.6)) \
      + move((0.0, 0.05 - T * 0.7 * 1.6))
check("turn right, turn left, nod down, nod up", run(d, seq) == ["right", "left", "down", "up"], run(hg.Detector(5), seq))
check("a small movement isn't a gesture", run(hg.Detector(5), still() + move((T * 0.8, 0.05)) * 3) == [])
check("a diagonal movement isn't a gesture", run(hg.Detector(5), still() + move((T * 1.5, 0.05 + T * 0.7 * 1.5))) == [])
# Coming back fast from a nod and overshooting the other way is still one nod.
overshoot = still() + [(0, 0.05 + T * 0.7 * k) for k in (0.5, 1.2, 1.6, 0.8, 0.0, -1.3, -0.4)] + still(10)
check("coming back from a nod (even overshooting) is one nod", run(hg.Detector(5), overshoot) == ["down"],
      run(hg.Detector(5), overshoot))
check("holding the head turned gives one gesture", run(hg.Detector(5), still() + [(T * 1.5, 0.05)] * 30) == ["right"])
d = hg.Detector(5)
run(d, still() + [(T * 1.5, 0.05)] * int(15 * (hg.Detector.REBASE_AFTER + 1)))
check("holding a new position for a while makes it straight ahead",
      d.calibrated and d.state == "ready" and abs(d.baseline[0] - T * 1.5) < 1e-9, (d.state, d.baseline))
d = hg.Detector(5)
check("slow drift (leaning, slouching) follows along without gestures",
      run(d, still() + [(k * T * 0.005, 0.05 + k * T * 0.0025) for k in range(400)]) == [])
check("sensitivity: 10 counts smaller moves than 1",
      hg.Detector(10).threshold < hg.Detector(5).threshold < hg.Detector(1).threshold)
check("a small turn counts at high sensitivity only",
      run(hg.Detector(10), still() + move((0.08, 0.05))) == ["right"] and run(hg.Detector(1), still() + move((0.08, 0.05))) == [])
check("bad sensitivity values fall back", hg.Detector("x").sensitivity == 5 and hg.Detector(99).sensitivity == 10)

print("settings")
s = hg.settings(config)
check("off by default", s["enabled"] is False)
check("defaults: any gesture shows the answer; left Again, up Hard, down Good, right Easy",
      s["question"] == dict.fromkeys(hg.DIRECTIONS, "show_answer")
      and s["answer"] == {"left": "again", "up": "hard", "down": "good", "right": "easy"}, s)
bad = hg.settings({"head_gestures": "yes", "head_gestures_question": {"up": "again", "down": "rm -rf"},
                   "head_gestures_answer": [], "head_gestures_sensitivity": True})
check("unknown or misplaced actions fall back to the defaults",
      bad["enabled"] is False and bad["question"]["up"] == "show_answer" and bad["question"]["down"] == "show_answer"
      and bad["answer"] == hg.DEFAULT_ANSWER and bad["sensitivity"] == 5, bad)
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
check("menu: Head gestures (a tick) and its settings",
      [a.text() for a in menu.actions() if a.text()] == ["Head gestures", "Head gesture settings..."]
      and hg._toggle_action.isCheckable() and not hg._toggle_action.isChecked())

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
check("the page gets the camera", wait_until(lambda: "camera" in kinds() or "error" in kinds(), 30), win.messages[-3:])
check("MediaPipe loads (offline, from the add-on's folder)",
      wait_until(lambda: "ready" in kinds() or "error" in kinds(), 60), win.messages[-3:])
check("and finds the face in the camera picture", wait_until(lambda: "pose" in kinds() or "error" in kinds(), 30),
      win.messages[-3:])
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
    T = win.detector.threshold
    dx, dy = {"right": (1.6, 0), "left": (-1.6, 0), "down": (0, 1.6), "up": (0, -1.6)}[direction]
    to = (base[0] + dx * T, base[1] + dy * T * hg.Detector.PITCH_SCALE)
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
config["head_gestures_sensitivity"] = 9
hg.apply_config()
check("new settings apply to the open window", win.detector.threshold == hg.Detector(9).threshold)
gesture("left"); gesture("down"); gesture("up")
check("changed buttons: left Good, down Undo, up nothing", pressed == [3, "undo"], pressed)

win.on_message({"kind": "error", "where": "camera", "name": "NotAllowedError", "message": "Permission denied"})
check("camera refused: says where to allow it", "privacy settings" in (win.error or ""), win.error)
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
