"""Real-GUI test of the AIConnector menu and its "Connect to AI" window, using Anki's own Qt package
(aqt) without a screen. Needs `pip install aqt==<Anki version>` (brings PyQt6) and, on Linux, libegl1.
Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, sys, tempfile, threading, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt  # the real Anki GUI package
from aqt.qt import (QApplication, QCheckBox, QDialog, QLabel, QLineEdit, QMainWindow, QMessageBox, QObject,
                    QPushButton, Qt, QTimer, pyqtSignal)

app = QApplication.instance() or QApplication(["test"])

# Errors inside button handlers are swallowed by Qt; record them so they fail the test.
slot_errors = []
sys.excepthook = lambda kind, err, tb: slot_errors.append(f"{kind.__name__}: {err}")


class Invoker(QObject):  # what Anki's mw.taskman.run_on_main does: run on the GUI thread, from any thread
    call = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(lambda f: f())


invoker = Invoker()
config = {"remote_access": False, "relay_url": ""}


def _timer(delay, func, repeat, *args, **kwargs):
    t = QTimer(app); t.setSingleShot(not repeat); t.timeout.connect(func); t.start(delay); return t


mw = QMainWindow()
bar = mw.menuBar()
mw.form = types.SimpleNamespace(menubar=bar, menuTools=bar.addMenu("&Tools"), menuHelp=bar.addMenu("&Help"))
import json as _json
with open(os.path.join(ROOT, "config.json")) as _f:
    config_defaults = _json.load(_f)
writes = []
mw.addonManager = types.SimpleNamespace(getConfig=lambda k: dict(config),
                                        writeConfig=lambda k, c: (writes.append(dict(c)), config.update(c)),
                                        addonConfigDefaults=lambda k: dict(config_defaults))
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f))
mw.progress = types.SimpleNamespace(timer=_timer)
aqt.mw = mw

files = tempfile.mkdtemp()
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"claude_anki_mcp.{name}", os.path.join(ROOT, f"{name}.py"))
    m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m; spec.loader.exec_module(m); return m
load("tools"); server = load("server"); remote = load("remote"); setup = load("setup")
server.user_files = lambda: files


class FakeRelay:
    """Stands in for the relay's sign-up: hands out addresses."""
    def __init__(self):
        self.n = 0
    def post(self, url, **kw):
        if url.endswith("/api/register"):
            self.n += 1
            return types.SimpleNamespace(status_code=201, json=lambda: {
                "id": f"install{self.n:017d}", "secret": "s", "base": f"https://relay.example/u/install{self.n:017d}"})
        return types.SimpleNamespace(status_code=200, json=lambda: {})
    def get(self, url, **kw):
        time.sleep(0.05)
        return types.SimpleNamespace(status_code=204)


class FakeSocket:
    """Stands in for the WebSocket to the relay: connects, then sits idle until closed."""
    def __init__(self, url, headers):
        self.closed = False
    def recv(self, timeout):
        time.sleep(min(timeout or 0.05, 0.05))
        if self.closed:
            raise remote.Closed("closed")
        return None
    def send_text(self, text):
        pass
    def close(self):
        self.closed = True


fake = FakeRelay()
setup._http = lambda: fake
remote.RelayClient.connect = FakeSocket

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

def pump(seconds=0.3):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents(); time.sleep(0.01)

def with_window(driver):
    def go():
        d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
        try:
            driver(d)
        finally:
            d.accept()
    QTimer.singleShot(50, go)
    setup.show_connect_window()

def parts(d):
    labels = " ".join(l.text() for l in d.findChildren(QLabel) if l.isVisibleTo(d))
    buttons = {b.text(): b for b in d.findChildren(QPushButton)}
    return d.findChild(QCheckBox), d.findChild(QLineEdit), buttons, labels

print("== AIConnector menu")
setup.init()
menu = mw.form.menuAIConnector
check("AIConnector has its own menu, between Tools and Help", [a.text() for a in bar.actions()] == ["&Tools", "AIConnector", "&Help"])
visible = lambda: [a.text() for a in menu.actions() if a.isVisible() and not a.isSeparator()]
check("before turning on, Connection Status is already in the menu (so it can be found), with the AnKing items",
      visible() == ["Connect to AI...", "Connection Status", "Find matching AnKing cards...", "Revert last AnKing subdeck move...", "Filter AnKing subdeck by lectures..."])
_acts = [a for a in menu.actions() if a.isVisible()]
_i = next(i for i, a in enumerate(_acts) if a.text() == "Filter AnKing subdeck by lectures...")
check("Filter AnKing subdeck by lectures is its own group in the menu, after a separator",
      _acts[_i - 1].isSeparator() and _acts[_i - 2].text() == "Revert last AnKing subdeck move...")
check("the AI sidebar isn't in the AIConnector menu (it's under Tools, like AnkiTerminator)",
      not any("sidebar" in a.text().lower() for a in menu.actions()))
check("the menu doesn't end with a separator", not menu.actions()[-1].isSeparator())
check("nothing for developers in the menu", not any(w in a.text() for a in menu.actions() for w in ("Code", "Codex", "token", "details")))
setup.add_menu()
check("adding it twice doesn't duplicate the menu", [a.text() for a in bar.actions()].count("AIConnector") == 1)

print("== off by default")
seen = {}
def off_view(d):
    switch, address, buttons, labels = parts(d)
    seen.update(title=d.windowTitle(), checked=switch.isChecked(), switch_text=switch.text(), labels=labels,
                address_shown=address.isVisibleTo(d))
with_window(off_view)
check("window title", seen["title"] == "AIConnector: Connect to AI")
check("switch is off, with a plain label", not seen["checked"] and seen["switch_text"] == "Let my ChatGPT and Claude chats use Anki")
check("no address shown while off", not seen["address_shown"])
check("status says Off", "Off" in seen["labels"])
check("and says what ticking the box does", "Tick the box above to get your private address" in seen["labels"])
check("mentions the offline Claude desktop extension", "anki-plus.mcpb" in seen["labels"])
check("no developer words", not any(w in seen["labels"].lower() for w in ("token", "oauth", "mcp server", "json")))

print("== turning on without a relay")
def no_relay(d):
    switch, *_ = parts(d)
    switch.setChecked(True); pump()
    seen.update(after=switch.isChecked(), labels=parts(d)[3])
with_window(no_relay)
check("explains it isn't available and stays off", not seen["after"] and "isn't available" in seen["labels"] and not config["remote_access"])

print("== turning on")
config["relay_url"] = "https://relay.example"
def turn_on(d):
    switch, address, buttons, labels = parts(d)
    switch.setChecked(True)
    for _ in range(100):
        pump(0.05)
        if address.isVisibleTo(d) and "Connected since" in parts(d)[3]:
            break
    seen.update(address=address.text(), shown=address.isVisibleTo(d), labels=parts(d)[3])
    btn = buttons["Get a new address..."]
    title = next(l for l in d.findChildren(QLabel) if l.text() == "<b>Your address</b>")
    seen["new_beside"] = (btn.isVisibleTo(d) and abs(btn.mapTo(d, btn.rect().center()).y() - title.mapTo(d, title.rect().center()).y()) < 12
                          and btn.mapTo(d, btn.rect().topLeft()).x() > title.mapTo(d, title.rect().topRight()).x())
    seen["keys"] = (buttons["Copy"].isDefault(), buttons["Get a new address..."].autoDefault(),
                    buttons["Get a new address..."].isDefault(), d.focusWidget() is buttons["Copy"])
    buttons["Copy"].click(); seen["clip"] = QApplication.clipboard().text()
    buttons["More help ▸"].click(); pump(); seen["exact"] = parts(d)[3]
    seen["privacy_hidden"] = "passes through the AIConnector relay" not in parts(d)[3]
    buttons[setup.PRIVACY_TITLE + " ▸"].click(); pump(); seen["privacy"] = parts(d)[3]
    seen["steps_open"] = (d.findChild(QPushButton, "how_to_add").isChecked(),
                          d.findChild(QPushButton, "how_to_add").text() == setup.STEPS_TITLE + " ▾")
with_window(turn_on)
check("setting saved as on", config["remote_access"] is True)
check("after turning on, Connection Status is still in the menu", visible() == ["Connect to AI...", "Connection Status", "Find matching AnKing cards...", "Revert last AnKing subdeck move...", "Filter AnKing subdeck by lectures..."])
check("your own address appears", seen["shown"] and seen["address"] == "https://relay.example/u/install00000000000000001/mcp")
import re as _re
check("status says it's connected, with the exact local time",
      _re.search(r"Connected since \w{3}, \w{3} \d{1,2}, \d{4} at \d{1,2}:\d{2}:\d{2} [AP]M\.", seen["labels"]) is not None)
check("Get a new address sits on the 'Your address' line", seen["new_beside"])
check("separate, plain steps for Claude and for ChatGPT", "For Claude:" in seen["labels"] and "For ChatGPT:" in seen["labels"]
      and "Add custom connector" in seen["labels"] and "Allow" in seen["labels"])
check("extra help starts hidden", "Developer mode" not in seen["labels"])
check("More help reveals the extra details for each app", "Developer mode" in seen["exact"] and "click Connect" in seen["exact"])
check("with no app connected yet, the steps to add the address are unfolded", seen["steps_open"] == (True, True))
check("the privacy note is folded under its own heading, and clicking it shows the note",
      seen["privacy_hidden"] and "passes through the AIConnector relay" in seen["privacy"])
check("More help for Claude names the same menu as the steps (Customize > Connectors, not Settings)",
      "Customize &gt; Connectors" in seen["exact"] and "Settings &gt; Connectors" not in seen["exact"])
check("Copy copies the address", seen["clip"] == seen["address"])
check("Enter copies the address and Copy has the focus; Enter can never press Get a new address",
      seen["keys"] == (True, False, False, True))
check("no apps yet", "None yet." in seen["labels"])

print("== approving an app in Anki")
title, text = setup.approval_text("ChatGPT", "chatgpt.com", True)
check("known app: plain question naming it", title == "Allow ChatGPT to use your Anki?" and "chatgpt.com" in text)
title, text = setup.approval_text("Totally ChatGPT", "evil.example", False)
check("unknown app: clear warning with its real address", "NOT ChatGPT or Claude" in text and "evil.example" in text)
def click(label):
    def go():
        box = next(w for w in app.topLevelWidgets() if isinstance(w, QMessageBox) and w.isVisible())
        seen["box"] = (box.windowTitle(), box.defaultButton().text())
        seen["countdown"] = box.informativeText()
        seen["on_top"] = bool(box.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        next(b for b in box.buttons() if b.text() == label).click()
    QTimer.singleShot(50, go)
def ask_in_background(*args):
    """Like the add-on does: the sign-in request asks from a background thread while Anki's window keeps running."""
    out = {}
    t = threading.Thread(target=lambda: out.update(answer=setup.ask_approval(*args)), daemon=True)
    t.start()
    return t, out
def wait_for(t, seconds=5):
    end = time.time() + seconds
    while t.is_alive() and time.time() < end:
        app.processEvents(); time.sleep(0.01)
    return not t.is_alive()
def ask(*args):
    t, out = ask_in_background(*args)
    wait_for(t)
    return out.get("answer")
click("Allow")
check("clicking Allow allows", ask("ChatGPT", "chatgpt.com", True) is True)
check("Deny is the default button", seen["box"] == ("Allow ChatGPT to use your Anki?", "Deny"))
check("the prompt stays on top of the browser the person is looking at", seen["on_top"])
check("the prompt says it answers Deny by itself, with a countdown", _re.fullmatch(r"No answer means Deny, automatically in [12]:\d\d\.", seen["countdown"]) is not None)
check("countdown text", setup.countdown_text(120) == "No answer means Deny, automatically in 2:00."
      and setup.countdown_text(59.2) == "No answer means Deny, automatically in 1:00."
      and setup.countdown_text(-3) == "No answer means Deny, automatically in 0:00.")
click("Deny")
check("clicking Deny denies", ask("ChatGPT", "chatgpt.com", True) is False)
prompts = lambda: [w for w in app.topLevelWidgets() if isinstance(w, QMessageBox) and w.isVisible()]
t1, out1 = ask_in_background("Claude", "claude.ai", True)          # first try: the prompt goes unnoticed
for _ in range(50):
    app.processEvents(); time.sleep(0.01)
check("first sign-in attempt shows a prompt", len(prompts()) == 1)
t2, out2 = ask_in_background("Claude", "claude.ai", True)          # the person clicks Connect again in Claude
first_done = wait_for(t1, 2)
check("trying again replaces the old prompt instead of queueing behind it",
      first_done and out1.get("answer") is False and len(prompts()) == 1)
click("Allow")
check("and Allow on the new prompt connects the attempt the person is waiting on", wait_for(t2) and out2.get("answer") is True)
check("no prompts left over", prompts() == [])
saved_wait = remote.APPROVAL_WAIT
remote.APPROVAL_WAIT = 0.3
t1, out1 = ask_in_background("Claude", "claude.ai", True)
wait_for(t1, 2)
for _ in range(20):                            # the prompt is closed on Anki's main thread right after
    app.processEvents(); time.sleep(0.01)
check("no answer in time counts as Deny, and its prompt closes", out1.get("answer") is False and prompts() == [])
remote.APPROVAL_WAIT = 0.2
saved = mw.taskman.run_on_main
mw.taskman.run_on_main = lambda f: None        # nobody at the computer: the prompt never gets an answer
check("no answer at all counts as Deny", ask("ChatGPT", "chatgpt.com", True) is False)
mw.taskman.run_on_main = saved
remote.APPROVAL_WAIT = saved_wait

print("== connected apps")
state = remote.load_state()
state["clients"] = {"c1": {"label": "ChatGPT", "host": "chatgpt.com", "known": True, "redirect_uris": [],
                           "created": 1, "approved_at": 1793750000}}
state["tokens"] = {"h": {"client_id": "c1", "kind": "refresh", "expires": int(time.time()) + 3600}}
remote.save_state(state)
setup.askUser = None
import aqt.utils
aqt.utils.askUser = lambda *a, **k: True
def apps_view(d):
    seen["labels"] = parts(d)[3]
    how = d.findChild(QPushButton, "how_to_add")
    seen["steps_folded"] = (not how.isChecked(), "For Claude:" not in seen["labels"])
    how.click(); pump(); seen["steps_reopened"] = "For Claude:" in parts(d)[3]
    parts(d)[2]["Remove"].click(); pump()
    seen["after"] = parts(d)[3]
with_window(apps_view)
check("connected app listed with its exact time", "ChatGPT" in seen["labels"] and _re.search(r"since \w{3}, \w{3} \d{1,2}, \d{4} at \d{1,2}:\d{2}:\d{2} [AP]M", seen["labels"]) is not None)
check("once an app is connected the steps fold away under their heading", seen["steps_folded"] == (True, True))
check("clicking the heading shows the steps again", seen["steps_reopened"])
check("Remove takes it away", "None yet." in seen["after"] and remote.connected_apps() == [])

print("== steps heading across refreshes")
def add_app():
    st = remote.load_state()
    st["clients"] = {"c2": {"label": "Claude", "host": "claude.ai", "known": True, "redirect_uris": [],
                            "created": 1, "approved_at": 1793750000}}
    st["tokens"] = {"h2": {"client_id": "c2", "kind": "refresh", "expires": int(time.time()) + 3600}}
    remote.save_state(st)
def steps_shown(d):
    how = d.findChild(QPushButton, "how_to_add")
    return how.isChecked(), "For Claude:" in parts(d)[3]
def follows_apps(d):
    seen["auto_before"] = steps_shown(d)
    add_app(); setup._refresh_dialog(); pump()
    seen["auto_after"] = steps_shown(d)
    remote.remove_app("c2"); setup._refresh_dialog(); pump()
with_window(follows_apps)
check("no click: the steps are open with no app, and fold by themselves once an app connects",
      seen["auto_before"] == (True, True) and seen["auto_after"] == (False, False))
def keeps_click(d):
    d.findChild(QPushButton, "how_to_add").click(); pump()
    seen["clicked_shut"] = steps_shown(d)
    add_app(); setup._refresh_dialog(); pump()
    seen["shut_after_app"] = steps_shown(d)
    remote.remove_app("c2"); setup._refresh_dialog(); pump()
    seen["shut_after_remove"] = steps_shown(d)
    d.findChild(QPushButton, "how_to_add").click(); pump()
    add_app(); setup._refresh_dialog(); pump()
    seen["open_after_app"] = steps_shown(d)
    remote.remove_app("c2"); setup._refresh_dialog(); pump()
with_window(keeps_click)
check("folding the steps by hand sticks when an app connects and when it's removed",
      seen["clicked_shut"] == (False, False) and seen["shut_after_app"] == (False, False)
      and seen["shut_after_remove"] == (False, False))
check("opening the steps by hand sticks when an app connects", seen["open_after_app"] == (True, True))

print("== window fits what's open")
def room(d):
    screen = d.screen()
    return screen.availableGeometry().height() - 60 if screen is not None else 10_000
def fits(d):
    lay = d.layout(); lay.activate()
    want = lay.totalHeightForWidth(d.width()) if lay.hasHeightForWidth() else d.sizeHint().height()
    return d.height() >= min(want, room(d)), d.height(), want, room(d)
def all_open(d):
    buttons = parts(d)[2]
    seen["fit_steps"] = fits(d)
    buttons["More help ▸"].click(); pump()
    buttons[setup.PRIVACY_TITLE + " ▸"].click(); pump()
    seen["fit_all"] = fits(d)
    seen["all_shown"] = all(t in parts(d)[3] for t in ("For Claude:", "Developer mode", "passes through the AIConnector relay"))
    setup._refresh_dialog(); pump()
    seen["fit_refresh"] = fits(d)
    add_app(); setup._refresh_dialog(); pump()
    d.findChild(QPushButton, "how_to_add").click(); pump()
    seen["fit_app"] = fits(d)
    seen["within_screen"] = d.height() <= room(d) or room(d) < 120
    remote.remove_app("c2"); setup._refresh_dialog(); pump()
with_window(all_open)
check("with the steps open the whole window fits (no clipped text)", seen["fit_steps"][0])
for k in ("fit_steps", "fit_all", "fit_refresh", "fit_app"):
    seen[k][0] or print(f"    {k}: height {seen[k][1]}, content {seen[k][2]}, screen room {seen[k][3]}")
check("with every section open (steps, More help, privacy) the window grows to fit them", seen["all_shown"] and seen["fit_all"][0])
check("a refresh keeps every open section in view", seen["fit_refresh"][0])
check("with an app listed and every section open it still fits, and never outgrows the screen",
      seen["fit_app"][0] and seen["within_screen"])

print("== new address")
def new_address(d):
    before = parts(d)[1].text()
    parts(d)[2]["Get a new address..."].click()
    for _ in range(100):
        pump(0.05)
        if parts(d)[1].text() not in ("", before):
            break
    seen.update(before=before, after=parts(d)[1].text())
with_window(new_address)
check("gets a different address", seen["after"].endswith("/mcp") and seen["after"] != seen["before"])

print("== turning off")
def turn_off(d):
    switch, address, buttons, labels = parts(d)
    switch.setChecked(False); pump()
    seen.update(saved=config["remote_access"], shown=address.isVisibleTo(d), labels=parts(d)[3])
with_window(turn_off)
check("setting saved as off, address hidden, status Off", seen["saved"] is False and not seen["shown"] and "Off" in seen["labels"])
check("background connection stopped", setup._client.status == "off")
check("after turning off, Connection Status stays in the menu", visible() == ["Connect to AI...", "Connection Status", "Find matching AnKing cards...", "Revert last AnKing subdeck move...", "Filter AnKing subdeck by lectures..."])

print("== Connection Status")
diag = sys.modules["claude_anki_mcp.diagnostics"]
calls = {"n": 0}
def fake_env():
    calls["n"] += 1
    class H:
        def get(self, url, **kw):
            raise type("ConnectionError", (Exception,), {})("no route")
        post = get
    return diag.Env(config=lambda: {"remote_access": True, "relay_url": "https://relay.example"},
                    collection_open=lambda: True,
                    call_mcp=lambda m: {"result": {"tools": [{}] * 5}} if m["method"] == "tools/list" else
                    {"result": {"content": [{"text": '{"cards": 3}'}], "isError": False}},
                    remote=remote, client=lambda: None, restart_client=lambda: None, http=H(),
                    local_url=lambda: "http://127.0.0.1:9/mcp", local_token=lambda: "secret-token", version="0.1.0",
                    sleep=lambda s: None)
setup._diagnostics_env = fake_env
def check_view(d):
    for _ in range(100):
        pump(0.05)
        head = d.findChildren(QLabel)[0].text()
        if not head.startswith("Checking"):
            break
    texts = " ".join(l.text() for l in d.findChildren(QLabel))
    seen.update(title=d.windowTitle(), head=head, texts=texts)
    buttons = {b.text(): b for b in d.findChildren(QPushButton)}
    buttons["Copy report"].click(); seen["report"] = QApplication.clipboard().text()
    buttons["Check again"].click()
    for _ in range(100):
        pump(0.05)
        if not d.findChildren(QLabel)[0].text().startswith("Checking"):
            break
    seen["reruns"] = calls["n"]
QTimer.singleShot(50, lambda: None)
with_window_check = lambda drv: (QTimer.singleShot(50, lambda: (lambda d: (drv(d), d.accept()))(
    next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible()))), setup.show_check_window())
with_window_check(check_view)
check("window title", seen["title"] == "AIConnector: Connection Status")
check("runs straight away with no input, and finishes", seen["head"].startswith("Found") and calls["n"] >= 1)
check("shows each result with what to do", "The internet can reach the relay" in seen["texts"] and "What to do:" in seen["texts"])
check("Copy report copies a plain report without secrets", seen["report"].startswith("AIConnector check") and "secret-token" not in seen["report"])
check("Check again runs it again", seen["reruns"] == 2)

print("== asking before deleting cards or changing note types")
tools_mod = sys.modules["claude_anki_mcp.tools"]
check("the add-on hooks the prompt up at startup", tools_mod.ask_change is setup.ask_change)
title, text = setup.change_text("Claude", "delete 4 notes (4 cards)", "From: Biology::Cells", True)
check("prompt names the app and the change, and says it can be undone",
      title == "Allow Claude to make this change?" and text.startswith("Claude wants to delete 4 notes (4 cards).")
      and "Biology::Cells" in text and "Edit > Undo" in text)
check("prompt says when something can't be undone", "can't be undone" in setup.change_text("Claude", "x", "", False)[1])
def press(label):
    def go():
        box = next(w for w in app.topLevelWidgets() if isinstance(w, QMessageBox) and w.isVisible())
        seen["change_box"] = (box.windowTitle(), box.defaultButton().text(), box.escapeButton().text())
        seen["change_countdown"] = box.informativeText()
        next(b for b in box.buttons() if b.text() == label).click()
    QTimer.singleShot(50, go)
press("Allow")
check("clicking Allow allows", setup.ask_change("Claude", "delete 1 note (1 card)", "", True) is True)
check("Deny is the default button, and Escape means Deny",
      seen["change_box"] == ("Allow Claude to make this change?", "Deny", "Deny"))
check("the change prompt counts down too", seen["change_countdown"].startswith("No answer means Deny, automatically in "))
press("Deny")
check("clicking Deny denies", setup.ask_change("Claude", "delete 1 note (1 card)", "", True) is False)
tools_mod.ASK_TIMEOUT = 0.3
started = time.time()
check("no answer in time counts as Deny", setup.ask_change("ChatGPT", "delete 1 deck", "", True) is False
      and time.time() - started < 5)
tools_mod.ASK_TIMEOUT = 120
def label_shown(ask):
    """How Qt shows the prompt's text: (its format, the text)."""
    def look():
        box = next(w for w in app.topLevelWidgets() if isinstance(w, QMessageBox) and w.isVisible())
        label = box.findChild(QLabel, "qt_msgbox_label")
        seen["label"] = (label.textFormat(), label.text())
        next(b for b in box.buttons() if b.text() == "Deny").click()
    QTimer.singleShot(50, look)
    ask()
    return seen["label"]
shown = label_shown(lambda: setup.ask_change("Claude", 'delete the note type "Cards <b>new</b>" and all 3 notes that use it', "Line 2", True))
check("a note type name with HTML in it is shown as it is, on its own lines (Qt read the whole question as HTML)",
      Qt.mightBeRichText(shown[1]) and shown[0] == Qt.TextFormat.PlainText and "<b>new</b>" in shown[1])
shown = label_shown(lambda: ask("<h1>Claude</h1>", "evil.example", False))
check("so is the name an unknown app gives itself", shown[0] == Qt.TextFormat.PlainText and "<h1>Claude</h1>" in shown[1])

print("== replacing a retired relay address")
OLD_RELAY = "https://aiconnector-relay.tiancheng2009.workers.dev"
check("config.json's relay_url is not a retired one",
      config_defaults["relay_url"] and config_defaults["relay_url"].rstrip("/") not in setup.RETIRED_RELAY_URLS)
check("the old tiancheng2009 relay is listed as retired", OLD_RELAY in setup.RETIRED_RELAY_URLS)
kept = dict(config)
for label, saved in (("old address", OLD_RELAY), ("old address with a trailing slash", OLD_RELAY + "/"),
                     ("old address with spaces", "  " + OLD_RELAY + " ")):
    config["relay_url"] = saved; writes.clear()
    check(f"{label}: replaced with config.json's default", setup.replace_retired_relay_url() is True
          and config["relay_url"] == config_defaults["relay_url"] and len(writes) == 1)
    check(f"{label}: other saved settings kept", config["remote_access"] == kept["remote_access"])
for label, saved in (("current default", config_defaults["relay_url"]), ("custom relay", "https://my-relay.example"),
                     ("empty", ""), ("missing", None)):
    config["relay_url"] = saved; writes.clear()
    check(f"{label}: left alone, nothing written",
          setup.replace_retired_relay_url() is False and config["relay_url"] == saved and not writes)
real_defaults = config_defaults
for label, default in (("default is itself retired", {"relay_url": OLD_RELAY}), ("default missing", {})):
    config_defaults = default; config["relay_url"] = OLD_RELAY; writes.clear()
    check(f"{label}: does nothing", setup.replace_retired_relay_url() is False
          and config["relay_url"] == OLD_RELAY and not writes)
config_defaults = real_defaults
config["relay_url"] = OLD_RELAY; writes.clear()
_saved_start = setup.start_remote
_order = []
setup.start_remote = lambda: _order.append(config["relay_url"])
setup.init()
setup.start_remote = _saved_start
check("startup replaces it before starting remote access", _order == [config_defaults["relay_url"]])
config.clear(); config.update(kept)

check("no errors inside the window", not slot_errors)
for e in slot_errors:
    print("   ", e)
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
