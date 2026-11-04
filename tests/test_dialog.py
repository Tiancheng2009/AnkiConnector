"""Real-GUI test of the AIConnector menu and its Connection details... dialog, using Anki's own Qt package (aqt) without a screen.
Needs `pip install aqt==<Anki version>` (brings PyQt6) and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, sys, tempfile, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt  # the real Anki GUI package
from aqt.qt import (QAction, QApplication, QComboBox, QDialog, QLineEdit, QMainWindow, QMenu, QPlainTextEdit,
                    QPushButton, QTimer)

app = QApplication.instance() or QApplication(["test"])

# Errors inside button handlers are swallowed by Qt; record them so they fail the test.
slot_errors = []
sys.excepthook = lambda kind, err, tb: slot_errors.append(f"{kind.__name__}: {err}")


def _timer(delay, func, repeat, *args, **kwargs):  # the part of Anki's main window that tooltip() needs
    t = QTimer(app); t.setSingleShot(not repeat); t.timeout.connect(func); t.start(delay); return t


aqt.mw = types.SimpleNamespace(progress=types.SimpleNamespace(timer=_timer))
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"claude_anki_mcp.{name}", os.path.join(ROOT, f"{name}.py"))
    m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m; spec.loader.exec_module(m); return m
load("tools"); server = load("server"); setup = load("setup")
files = tempfile.mkdtemp()
server.user_files = lambda: files
server._port, server._token = 8767, "first-token-abc123"

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

def run_dialog(driver):
    """Open the real dialog; driver(dialog) runs once it is showing, then the dialog is closed."""
    def go():
        dialog = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
        try:
            driver(dialog)
        finally:
            dialog.accept()
    QTimer.singleShot(50, go)
    setup.show_connection_details()

def widgets(dialog):
    boxes = dialog.findChildren(QLineEdit)
    buttons = {b.text(): b for b in dialog.findChildren(QPushButton)}
    copies = [b for b in dialog.findChildren(QPushButton) if b.text() == "Copy"]
    return boxes, buttons, copies, dialog.findChild(QComboBox), dialog.findChild(QPlainTextEdit)

print("== AIConnector menu")
fake_mw = QMainWindow()                       # menu bar laid out like Anki's: ... Tools, Help
bar = fake_mw.menuBar()
fake_mw.form = types.SimpleNamespace(menubar=bar, menuTools=bar.addMenu("&Tools"), menuHelp=bar.addMenu("&Help"))
setup.mw = fake_mw
menu = setup.add_menu()
titles = [a.text() for a in bar.actions()]
check("AIConnector has its own menu, between Tools and Help", titles == ["&Tools", "AIConnector", "&Help"])
items = [("---" if a.isSeparator() else a.text()) for a in menu.actions()]
check("menu items in order", items == ["Connection details...", "---", "Connect Claude Code...", "Connect ChatGPT (Codex)..."])
check("Tools menu no longer has AI items", fake_mw.form.menuTools.actions() == [])
setup.add_menu()
check("adding it twice doesn't duplicate the menu", [a.text() for a in bar.actions()].count("AIConnector") == 1)
opened = {}
QTimer.singleShot(50, lambda: (opened.update(title=next(w for w in app.topLevelWidgets() if isinstance(w, QDialog)
                                                         and w.isVisible()).windowTitle()),
                               next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible()).accept()))
menu.actions()[0].trigger()
check("Connection details... opens the dialog", opened.get("title") == "AIConnector: Connection details")
setup.mw = None

print("== the dialog")
seen = {}
def basics(d):
    boxes, buttons, copies, combo, snippet = widgets(d)
    url, token = boxes
    seen["title"] = d.windowTitle()
    adv = next(b for b in d.findChildren(QPushButton) if b.text().startswith("Advanced"))
    seen["adv_closed"] = not token.isVisibleTo(d) and adv.text().endswith("▸")
    seen["simple_text"] = " ".join(l.text() for l in d.findChildren(aqt.qt.QLabel) if l.isVisibleTo(d))
    seen["simple_widgets_ok"] = url.isVisibleTo(d) and copies[0].isVisibleTo(d)
    adv.click()
    seen["adv_open"] = token.isVisibleTo(d) and snippet.isVisibleTo(d) and adv.text().endswith("▾")
    seen["adv_text"] = " ".join(l.text() for l in d.findChildren(aqt.qt.QLabel) if l.isVisibleTo(d))
    adv.click()
    seen["adv_reclosed"] = not token.isVisibleTo(d) and adv.text().endswith("▸")
    seen["url"], seen["url_ro"] = url.text(), url.isReadOnly()
    seen["token"], seen["hidden"] = token.text(), token.echoMode() == QLineEdit.EchoMode.Password
    seen["snip_hidden"] = "first-token-abc123" not in snippet.toPlainText()
    show_button = buttons["Show token"]
    show_button.click(); seen["shown"] = token.echoMode() == QLineEdit.EchoMode.Normal
    seen["snip_shown"] = "first-token-abc123" in snippet.toPlainText() and show_button.text() == "Hide token"
    show_button.click(); seen["rehidden"] = token.echoMode() == QLineEdit.EchoMode.Password
    seen["snip_rehidden"] = "first-token-abc123" not in snippet.toPlainText() and show_button.text() == "Show token"
    copies[0].click(); seen["copy_url"] = QApplication.clipboard().text()
    copies[1].click(); seen["copy_token"] = QApplication.clipboard().text()
    seen["apps"] = [combo.itemText(i) for i in range(combo.count())]
    seen["snips"] = {}
    for i in range(combo.count()):          # what Copy puts on the clipboard for each app
        combo.setCurrentIndex(i); copies[2].click(); seen["snips"][combo.currentText()] = QApplication.clipboard().text()
    seen["copy_snip"] = seen["snips"][combo.currentText()]
    seen["shown_snip"] = snippet.toPlainText()
    seen["snippet_ro"] = snippet.isReadOnly()
run_dialog(basics)
check("window title", seen["title"] == "AIConnector: Connection details")
check("simple view: plain explanation and the address", "only works on this computer" in seen["simple_text"] and seen["simple_widgets_ok"])
check("simple view points to the Connect items", "Connect Claude Code" in seen["simple_text"] and "Connect ChatGPT" in seen["simple_text"])
check("simple view never mentions the token", "token" not in seen["simple_text"].lower())
check("Advanced starts closed", seen["adv_closed"])
check("Advanced opens to show the token and setup", seen["adv_open"] and "Keep it private" in seen["adv_text"])
check("Advanced closes again", seen["adv_reclosed"])
check("URL shown, read-only", seen["url"] == "http://127.0.0.1:8767/mcp" and seen["url_ro"])
check("token shown hidden by default", seen["token"] == "first-token-abc123" and seen["hidden"])
check("Show token reveals it, and hides it again", seen["shown"] and seen["rehidden"])
check("setup text hides the token too, until Show token", seen["snip_hidden"] and seen["snip_shown"] and seen["snip_rehidden"])
check("Copy URL", seen["copy_url"] == "http://127.0.0.1:8767/mcp")
check("Copy token", seen["copy_token"] == "first-token-abc123")
check("three apps to choose from", seen["apps"] == ["Claude Code", "ChatGPT (Codex)", "Other MCP apps (JSON)"])
check("Copy setup copies the real URL and token for each app", all("127.0.0.1:8767/mcp" in s and "first-token-abc123" in s for s in seen["snips"].values()))
check("Copy setup copies the chosen app's text", seen["copy_snip"].startswith("{") and "mcpServers" in seen["copy_snip"])
check("the shown setup text stays hidden while copying", "first-token-abc123" not in seen["shown_snip"])
check("setup text is read-only", seen["snippet_ro"])

print("== new token")
def say(answer):
    return lambda *a, **k: answer
setup.askUser = say(False)
def decline(d):
    boxes, buttons, *_ = widgets(d)
    buttons["New token..."].click(); seen["after_no"] = boxes[1].text()
run_dialog(decline)
check("saying No keeps the token", seen["after_no"] == "first-token-abc123" and server.current_token() == "first-token-abc123")
setup.askUser = say(True)
def accept(d):
    boxes, buttons, copies, combo, snippet = widgets(d)
    combo.setCurrentIndex(0)
    buttons["Show token"].click()
    buttons["New token..."].click()
    seen["new_box"], seen["new_snip"] = boxes[1].text(), snippet.toPlainText()
run_dialog(accept)
new = server.current_token()
check("token replaced", new != "first-token-abc123" and seen["new_box"] == new)
check("setup text updated to the new token", new in seen["new_snip"] and "first-token-abc123" not in seen["new_snip"])
check("new token saved for the bridge", open(os.path.join(files, "token.txt")).read() == new)

print("== closing")
def close(d):
    _, buttons, *_ = widgets(d)
    buttons["Close"].click(); seen["closed"] = not d.isVisible()
run_dialog(close)
check("Close button closes the dialog", seen["closed"])
check("no errors inside the dialog", not slot_errors)
for e in slot_errors:
    print("   ", e)
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
