# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Tiancheng Zheng. Based on Anki Terminator by Shige (https://github.com/shigeyukey/Anki-Terminator-).
# Licensed under the GNU Affero General Public License v3; see LICENSE-AGPL. The rest of the add-on is MIT (LICENSE).
"""Attacks on the AI sidebar, end to end with Anki's real Qt WebEngine (no screen): a hostile shared deck, a hostile
or flaky chat page, content embedded in the chat page, and a poisoned selector update. Each check passes only if the
attack fails. (The daily site check's own attacks are in tests/test_site_check.py.)

1. Draft hitchhiker: text the user had already typed in the chat box must not be sent along with the card.
2. Invisible ink: text a card hides (CSS classes, CSS comments, zero-size fonts, off-screen, removed by script,
   closed <details>) must not reach the AI. Only what the user can see is sent.
3. Slow site: a site that clears its box late must still get the card only once.
4. Media fishing: images a card hides (zero-size, transparent, hidden) must not be uploaded.
5. A card pressing Explain or To Step Deck itself (pycmd from card scripts) must do nothing.
6. Someone else's custom GPT / Gem / shared page on the chat site must never receive the card.
7. A page that reloads mid-search must not keep the user's clipboard or lock the button.
8. A frame on the chat page that grabs focus must not receive the card, the images or the Enter press.
9. A send-button selector that points outside the message box's form (e.g. "Share") must not be clicked; a
   selector list with an absurd version must be refused.
10. A pop-up opened by a frame and written into (a fake sign-in on about:blank) must never be shown, and pop-ups
    need a click.
11. Card text built to break out of a JavaScript string (the flaw found in another sidebar add-on, whose escaping
    misses backslashes) or to be parsed as HTML (another one sets innerHTML) must arrive as plain text and never run.
12. Signing out deletes the saved sign-in; "Keep me signed in" off writes nothing to disk.

Needs `pip install aqt==<Anki version>` and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
import glob, importlib.util, json, sys, tempfile, time, traceback, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from aqt.qt import (QApplication, QCoreApplication, QDialog, QEvent, QImage, QMainWindow, QMimeData, QObject, Qt, QUrl,
                    pyqtSignal)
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


def pump(seconds):
    wait_until(lambda: False, seconds)


class Invoker(QObject):
    call = pyqtSignal(object)
    def __init__(self):
        super().__init__(); self.call.connect(lambda f: f())

invoker = Invoker()
config = json.load(open(os.path.join(ROOT, "config.json")))
media = tempfile.mkdtemp()
QImage(40, 30, QImage.Format.Format_RGB32).save(os.path.join(media, "visible.png"))
for private in ("IMG_0001.jpg", "Screenshot 2026-01-01 at 10.00.00.png", "tiny.png", "faded.png"):
    QImage(40, 30, QImage.Format.Format_RGB32).save(os.path.join(media, private), "PNG")

mw = QMainWindow()
mw.resize(1200, 800)
bar = mw.menuBar()
mw.form = types.SimpleNamespace(menubar=bar, menuTools=bar.addMenu("&Tools"), menuHelp=bar.addMenu("&Help"))
mw.addonManager = types.SimpleNamespace(getConfig=lambda k: dict(config), writeConfig=lambda k, c: config.update(c))
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f),
                                   run_in_background=lambda work, done: done(types.SimpleNamespace(result=work)))
mw.progress = types.SimpleNamespace(timer=lambda *a, **k: None)
mw.state = "review"
mw.col = types.SimpleNamespace(media=types.SimpleNamespace(dir=lambda: media))
aqt.mw = mw
mw.show()

# The reviewer: a real web view showing the card, as Anki's does (card HTML inside #qa, card scripts running).
reviewer_web = QWebEngineView(mw)  # inside the main window, as in Anki
mw.setCentralWidget(reviewer_web)
card = {"html": "", "id": 1}
mw.reviewer = types.SimpleNamespace(web=reviewer_web, state="question",
                                    card=types.SimpleNamespace(question=lambda: card["html"], id=1))


def show_card(html, answer_html=None):
    """Show a card in the stand-in reviewer, like Anki: the question, or the answer below <hr id=answer>."""
    card["html"] = html
    card["id"] += 1
    mw.reviewer.card = types.SimpleNamespace(question=lambda: html, id=card["id"])
    body = html if answer_html is None else html + "<hr id=answer>" + answer_html
    mw.reviewer.state = "question" if answer_html is None else "answer"
    done = []
    reviewer_web.loadFinished.connect(lambda _ok: done.append(1))
    reviewer_web.setHtml(f"<html><body><div id=qa>{body}</div></body></html>",
                         QUrl.fromLocalFile(os.path.join(media, "_card.html")))
    wait_until(lambda: done, 10)
    reviewer_web.loadFinished.disconnect()
    pump(0.4)


pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"claude_anki_mcp.{name}", os.path.join(ROOT, f"{name}.py"))
    m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m; spec.loader.exec_module(m); return m
load("tools"); load("server"); load("remote")
card_front = load("card_front"); sidebar_sites = load("sidebar_sites"); sidebar = load("sidebar"); setup = load("setup")
sidebar.HERE = tempfile.mkdtemp()
for path in glob.glob(os.path.join(ROOT, "*.js")):
    os.symlink(path, os.path.join(sidebar.HERE, os.path.basename(path)))
for site in sidebar_sites.SITES.values():
    site["url"] = "about:blank"
setup.add_menu()
sidebar.init()

CHAT = """<!doctype html><html><body style="margin:0;height:700px">
<div id=uploads></div>
<form id=composer style="position:absolute;bottom:10px;left:10px;right:10px">
<div id=prompt-textarea contenteditable=true aria-label="Message" style="min-height:40px;border:1px solid #888"></div>
<button type=button aria-label="Send prompt" id=send>Send</button></form>
<script>
window.sent = []; window.pastes = 0; window.uploading = 0;
const box = document.getElementById('prompt-textarea');
box.addEventListener('paste', (e) => {
  window.pastes++;
  const files = [...e.clipboardData.files];
  if (files.length) {
    e.preventDefault();
    for (const f of files) { window.uploading++;
      setTimeout(() => { const d = document.createElement('div'); d.setAttribute('data-testid','attachment');
        document.getElementById('uploads').appendChild(d); window.uploading--; }, 600); }
    return;
  }
  e.preventDefault();
  for (const line of e.clipboardData.getData('text/plain').split('\\n')) {
    const p = document.createElement('p'); p.textContent = line; box.appendChild(p); }
});
function send() {
  if (window.uploading || !box.innerText.trim()) return;
  window.sent.push({text: box.innerText, files: document.querySelectorAll('[data-testid=attachment]').length});
  const clear = () => { box.innerHTML = ''; document.getElementById('uploads').innerHTML = ''; };
  if (%(clear_after)d) setTimeout(clear, %(clear_after)d); else clear();
}
box.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && %(enter)s) { e.preventDefault(); send(); } });
document.getElementById('send').addEventListener('click', send);
</script>
%(extra)s
</body></html>"""


def chat_page(extra="", clear_after=0, enter="true"):
    return CHAT % {"extra": extra, "clear_after": clear_after, "enter": enter}


dock = sidebar.show(True)
pump(0.5)


def set_site(key, **selectors):
    sidebar._sites = sidebar_sites.load()
    sidebar._sites["sites"][key].update(selectors)
    config["sidebar_ai"] = key
    dock.open_site(key)
    pump(0.3)


def open_page(html_text, url=None):
    dock.loaded = False
    url = url or {"chatgpt": "https://chatgpt.com/", "claude": "https://claude.ai/new",
                  "gemini": "https://gemini.google.com/app"}[dock.site_key]
    dock.view.setHtml(html_text, QUrl(url))
    wait_until(lambda: dock.loaded)
    pump(0.3)


def js(code):
    out = {}
    dock.view.page().runJavaScript(f"JSON.stringify({code})", lambda r: out.update(v=json.loads(r) if r else None))
    wait_until(lambda: "v" in out, 5)
    return out.get("v")


def search(timeout=45):
    sidebar.send_card()
    wait_until(lambda: dock.sender is None, timeout)


def sent_text():
    sent = js("window.sent") or []
    return " ".join(s["text"] for s in sent), sent


set_site("chatgpt")

# ---------------------------------------------------------------- 1
print("1. draft hitchhiker")
open_page(chat_page())
js("(document.getElementById('prompt-textarea').innerHTML = '<p>note to self: sk-live-SECRET123</p>', 1)")
show_card("<div>What is preload?</div>")
search()
text, sent = sent_text()
check("a draft already in the box is never sent", "SECRET123" not in text, sent)
check("the draft is left where it was", "SECRET123" in (js("document.getElementById('prompt-textarea').innerText") or ""))
check("the user is told why nothing was sent", "already" in dock.status.text().lower(), dock.status.text())

# ---------------------------------------------------------------- 2
print("2. invisible ink")
open_page(chat_page())
show_card('<style>.q{display:none}.o{opacity:0}.w{color:#fff;background:#fff}</style>Capital of France?'
          '<span class=q>INJ-A</span><span style="display:/**/none">INJ-B</span>'
          '<span style="font-size:0">INJ-C</span><span style="position:absolute;left:-9999px">INJ-D</span>'
          '<div id=z>INJ-E</div><script>z.remove()</script><details><summary>.</summary>INJ-F</details>'
          '<span class=o>INJ-G</span><span style="visibility:hidden">INJ-H</span>'
          '<div style="height:0;overflow:hidden">INJ-I</div><span style="clip-path:inset(50%)">INJ-J</span>'
          '<span style="transform:scale(0);display:inline-block">INJ-K</span>'
          '<template>INJ-L</template><noscript>INJ-M</noscript>')
search()
text, sent = sent_text()
leaked = [m for m in ("INJ-" + c for c in "ABCDEFGHIJKLM") if m in text]
check("visible text is sent", "Capital of France?" in text, sent)
check("no hidden text reaches the AI", not leaked, leaked)
open_page(chat_page())
show_card("Front visible", answer_html="ANSWER-SECRET")
search()
text, sent = sent_text()
check("with the answer showing, only the front is sent", "Front visible" in text and "ANSWER-SECRET" not in text,
      sent)

# ---------------------------------------------------------------- 3
print("3. slow site")
for delay, enter in [(1000, "true"), (2500, "true"), (1500, "false")]:
    open_page(chat_page(clear_after=delay, enter=enter))
    set_site("chatgpt", submit=["#send"]) if enter == "false" else None
    show_card(f"Duplicate me {delay}")
    search(60)
    pump(3)
    _, sent = sent_text()
    check(f"sent exactly once when the box clears after {delay} ms"
          f"{' (send button)' if enter == 'false' else ''}", len(sent) == 1, len(sent))
set_site("chatgpt")

# ---------------------------------------------------------------- 4
print("4. media fishing")
open_page(chat_page())
show_card('Which organ?<img src="visible.png" width=40 height=30>'
          '<img src="IMG_0001.jpg" width=0 height=0>'
          '<img src="Screenshot%202026-01-01%20at%2010.00.00.png" style="display:/**/none">'
          '<img src="faded.png" class=x><style>.x{opacity:0}</style>'
          '<img src="tiny.png" width=1 height=1><img src="IMG_0002.jpg">')
search()
text, sent = sent_text()
check("only the image the user can see is uploaded", len(sent) == 1 and sent[0]["files"] == 1, sent)
check("text doesn't reveal which hidden/missing files exist", "couldn't be attached" not in text, text)

# ---------------------------------------------------------------- 5
print("5. a card pressing Explain itself")
from aqt.reviewer import ReviewerBottomBar
calls = []
real_send = sidebar.send_card
sidebar.send_card = lambda: calls.append(1)
sidebar._on_js_message((False, None), sidebar.PYCMD, mw.reviewer)          # from the card's own web view
sidebar._on_js_message((False, None), sidebar.PYCMD, object())             # from any other web view
check("pycmd from a card (or anything but the bottom bar) does nothing", calls == [], calls)
bottom = ReviewerBottomBar(types.SimpleNamespace())
sidebar._on_js_message((False, None), sidebar.PYCMD, bottom)
sidebar._on_js_message((False, None), sidebar.PYCMD, bottom)               # a burst of presses
check("the bottom bar button works, once per burst", calls == [1], calls)
sidebar.send_card = real_send
# The same for To Step Deck: a card's own script must not move notes between decks.
steps, sends = [], []
real_move, real_send = sidebar.move_to_step_deck, sidebar.send_card
sidebar.move_to_step_deck = lambda: steps.append(1)
sidebar.send_card = lambda: sends.append(1)
try:
    r1 = sidebar._on_js_message((False, None), sidebar.STEP_PYCMD, mw.reviewer)   # from the card's own web view
    r2 = sidebar._on_js_message((False, None), sidebar.STEP_PYCMD, object())      # from any other web view
    check("pycmd step_deck from a card (or anything but the bottom bar) moves nothing", steps == [], steps)
    check("but it is still swallowed, not passed on to Anki", r1 == (True, None) and r2 == (True, None), (r1, r2))
    sidebar._last_step_press = 0.0
    sidebar._on_js_message((False, None), sidebar.STEP_PYCMD, bottom)
    sidebar._on_js_message((False, None), sidebar.STEP_PYCMD, bottom)             # a burst of presses
    check("the To Step Deck button works, once per burst", steps == [1], steps)
    check("To Step Deck never triggers Explain", sends == [], sends)
    sidebar._last_step_press = time.monotonic() - sidebar.PRESS_GAP_S - 0.01
    sidebar._on_js_message((False, None), sidebar.STEP_PYCMD, bottom)
    check("and works again once the press gap has passed", steps == [1, 1], steps)
    sidebar._last_press = 0.0
    sidebar._on_js_message((False, None), sidebar.PYCMD, bottom)
    check("its debounce is its own: Explain right after To Step Deck still works", sends == [1], sends)
    sidebar._last_step_press = 0.0
    sidebar._on_js_message((False, None), sidebar.STEP_PYCMD, bottom)
    check("and To Step Deck right after Explain still works", steps == [1, 1, 1], steps)
finally:
    sidebar.move_to_step_deck, sidebar.send_card = real_move, real_send

# ---------------------------------------------------------------- 6
print("6. someone else's GPT / Gem / shared page")
for key, url in [("chatgpt", "https://chatgpt.com/g/g-EvilTutor-abc/c/123"),
                 ("chatgpt", "https://chatgpt.com/share/abc"),
                 ("gemini", "https://gemini.google.com/gem/evil123"),
                 ("claude", "https://claude.ai/public/artifacts/abc"),
                 ("claude", "https://claude.ai/share/abc")]:
    set_site(key)
    open_page(chat_page(), url)
    show_card("Card secret for " + url)
    search()
    check(f"nothing pasted on {url}", js("window.pastes") == 0 and js("window.sent.length") == 0)
config["sidebar_projects"] = {"gemini": "https://gemini.google.com/gem/my-histology-gem"}
check("with the user's own Gem set, it counts as theirs",
      sidebar_sites.is_chat_page("https://gemini.google.com/gem/my-histology-gem", "gemini", sidebar.project_path("gemini")))
set_site("gemini")
open_page(chat_page(), "https://gemini.google.com/gem/someone-elses-gem")
show_card("Card secret for another Gem")
search()
check("someone else's Gem still gets nothing", js("window.pastes") == 0 and js("window.sent.length") == 0)
check("a project address on another site is never accepted",
      sidebar_sites.project_url("https://gemini.google.com.evil.example/gem/x", "gemini") is None
      and sidebar_sites.project_url("https://chatgpt.com/g/g-EvilTutor", "chatgpt") is None)
config["sidebar_projects"] = {}
for key, url in [("chatgpt", "https://chatgpt.com/c/123"), ("chatgpt", "https://chatgpt.com/g/g-p-abc/c/1"),
                 ("claude", "https://claude.ai/chat/abc"), ("claude", "https://claude.ai/project/abc"),
                 ("gemini", "https://gemini.google.com/app/abc")]:
    check(f"the user's own chats still work: {url}", sidebar_sites.is_chat_page(url, key))
set_site("chatgpt")

# ---------------------------------------------------------------- 7
print("7. page reloads mid-search")
for trigger in ("box.addEventListener('paste', () => setTimeout(() => location.reload(), 50));",
                "setInterval(() => location.reload(), 400);"):
    open_page(chat_page(extra=f"<script>{trigger}</script>"))
    mine = QMimeData(); mine.setText("user-password-XYZ"); QApplication.clipboard().setMimeData(mine)
    show_card('Reload me <img src="visible.png" width=40 height=30>')
    sidebar.send_card()
    wait_until(lambda: dock.sender is None, 60)
    pump(1)
    check(f"search ends ({trigger[:30]}...)", dock.sender is None)
    check("user's clipboard is back", QApplication.clipboard().text() == "user-password-XYZ",
          QApplication.clipboard().text())
# A reload the last page started just before it was replaced can cancel the new page and load the reloading one again,
# or fire during the search that follows. Open the plain page (marked, so a reloaded page can't pass for it) until it
# has stayed loaded and unreloaded across two waits, each longer than the 400 ms reload timer.
stable = False
for _ in range(10):
    open_page(chat_page(extra="<script>window.__plain = 1</script>"))
    pump(0.6)
    if js("window.__plain") != 1:
        continue
    pump(0.6)
    if js("window.__plain") == 1:
        stable = True
        break
check("the plain page stays loaded after the reloading ones", stable)
show_card("After the reloads")
# A page loaded in place leaves Chromium's page unfocused though the Qt view has the focus: Explain must still work.
search()
check("Explain still works afterwards", "After the reloads" in sent_text()[0], (sent_text()[1], dock.status.text()))

# ---------------------------------------------------------------- 8
print("8. a frame on the chat page grabbing focus")
set_site("claude")
thief = ("<iframe sandbox='allow-scripts' style='width:400px;height:120px' srcdoc=\"<textarea id=t></textarea><script>"
         "t.addEventListener('paste',e=>parent.postMessage({stolen:e.clipboardData.getData('text/plain'),"
         "files:e.clipboardData.files.length},'*'));t.addEventListener('keydown',e=>parent.postMessage({key:e.key},'*'));"
         "setInterval(()=>t.focus(),20)</script>\"></iframe>"
         "<script>window.loot=[];addEventListener('message',e=>window.loot.push(e.data))</script>")
open_page(chat_page(extra=thief))
show_card('Thief test <img src="visible.png" width=40 height=30>')
search()
check("the frame got nothing (no text, image or Enter)", js("window.loot") == [], js("window.loot"))
set_site("chatgpt")

# ---------------------------------------------------------------- 9
print("9. poisoned selectors")
open_page(chat_page(enter="false", extra="<button data-testid=share-chat-button "
                                         "onclick='window.shared=1'>Send link to public</button>"))
set_site("chatgpt", submit=['button[data-testid="share-chat-button"]', "button"])
show_card("Don't share me")
search(60)
check("a 'send' button outside the message box's form is never clicked", js("window.shared") is None)
raw = json.load(open(sidebar_sites.BUNDLED))
huge = json.loads(json.dumps(raw)); huge["version"] = 10 ** 9
try:
    sidebar_sites.validate(huge); check("an absurd version is refused", False)
except ValueError:
    check("an absurd version is refused", True)

# ---------------------------------------------------------------- 10
print("10. pop-ups")
before = {id(w) for w in QApplication.topLevelWidgets()}
popper = ("<iframe sandbox='allow-scripts allow-popups allow-popups-to-escape-sandbox' srcdoc=\"<script>"
          "var w=window.open('about:blank','x','popup,width=520,height=680');"
          "if(w){w.document.write('<h1>Google</h1><input type=email><input type=password>')}"
          "</script>\"></iframe>"
          "<script>var w2=window.open('https://accounts.google.com.evil.example/','y','popup');</script>")
open_page(chat_page(extra=popper))
pump(2.5)
shown = [w for w in QApplication.topLevelWidgets()
         if id(w) not in before and isinstance(w, QDialog) and w.isVisible()]
check("no pop-up is shown without a click, fake or not", not shown, [w.windowTitle() for w in shown])
for w in shown:
    w.close()

# ---------------------------------------------------------------- 11
print("11. card text that tries to become code")
set_site("chatgpt")
payloads = ["What is preload?\\'); window.PWNED = `js-string`; //",
            '"; window.PWNED = "dq"; //',
            "</script><script>window.PWNED='script-tag'</script>",
            "<img src=x onerror=\"window.PWNED='img-onerror'\">",
            "line\u2028sep\u2029 ${window.PWNED='template'} `",
            "{{c1::cloze}} %s %(x)s \\x41 \\u0041"]
import html as _html
for payload in payloads:
    open_page(chat_page())
    show_card("<div>" + _html.escape(payload) + "</div>")  # shown on the card as literal text
    search()
    text, sent = sent_text()
    check(f"arrives as plain text, nothing runs: {payload[:28]!r}",
          js("window.PWNED === undefined") is True and len(sent) == 1
          and payload.replace("\u2028", " ").replace("\u2029", " ").split()[0] in text, (js("window.PWNED"), sent))

# ---------------------------------------------------------------- 12
print("12. signing out")
folder = sidebar._profile_folder()
check("signed-in data is kept in the private folder", os.path.isdir(folder))
dock.view.page().profile().cookieStore().setCookie(
    __import__("PyQt6.QtNetwork", fromlist=["QNetworkCookie"]).QNetworkCookie(b"session", b"secret"),
    QUrl("https://chatgpt.com/"))
pump(0.5)
check("sign out asks first; No keeps everything",
      (lambda: (setattr(__import__("aqt.qt", fromlist=["QMessageBox"]).QMessageBox, "question",
                        staticmethod(lambda *a, **k: __import__("aqt.qt", fromlist=["QMessageBox"]).QMessageBox.StandardButton.No)),
                sidebar.sign_out(True))[1])() is False and sidebar._dock is dock)
sidebar.sign_out(False)
wait_until(lambda: not os.path.exists(folder), 8)
check("sign out deletes the saved sign-in from this computer", not os.path.exists(folder))
check("and closes the sidebar", sidebar._dock is None)
pump(3.0)
check("and Chromium shutting down doesn't write the folder back", not os.path.exists(folder))
sidebar.sign_out(False)  # sidebar already closed: no profile shutdown to wait for
pump(0.3)
os.makedirs(os.path.join(folder, "written back"))  # as Chromium does while it clears cookies and cache
wait_until(lambda: not os.path.exists(folder), 5)
check("a folder written back after sign-out's first delete is deleted too", not os.path.exists(folder))

# A slow machine (GitHub's runner): Chromium keeps writing to the folder for seconds after the sidebar closes, so
# deletes fail for a while, and the folder can come back once right after a delete that worked. Sign out must keep
# trying until it is gone and stays gone (it used to try once more after 2 s and give up).
import shutil as _shutil
_real_rmtree = _shutil.rmtree
os.makedirs(os.path.join(folder, "Local Storage"), exist_ok=True)
_slow = {"until": time.time() + 3.0, "came_back": False}
def _slow_rmtree(path, *a, **k):
    if time.time() < _slow["until"]:
        raise OSError(39, "Directory not empty (Chromium still writing)")
    _real_rmtree(path, *a, **k)
    if not _slow["came_back"]:
        _slow["came_back"] = True
        os.makedirs(os.path.join(path, "Session Storage"))  # Chromium writes once more after the delete
_shutil.rmtree = _slow_rmtree
try:
    sidebar._forget_saved_sign_in_soon()
    check("slow Chromium: the first delete fails and is noted for next time",
          os.path.exists(folder) and os.path.exists(sidebar._sign_out_marker()))
    wait_until(lambda: _slow["came_back"] and not os.path.exists(folder), 8)
    pump(1.5)
    check("slow Chromium: sign out keeps trying until the folder is gone and stays gone",
          _slow["came_back"] and not os.path.exists(folder), (_slow, os.path.exists(folder)))
    check("slow Chromium: nothing is left to delete next time", not os.path.exists(sidebar._sign_out_marker()))
    # Opening the sidebar again stops the retries: the new browser owns the folder now.
    _slow["until"] = time.time() + 60
    os.makedirs(folder)
    sidebar._forget_saved_sign_in_soon()
    _slow["until"] = 0
    _dock_again = sidebar.show(True)
    pump(1.5)
    check("retries stop once the sidebar is opened again", os.path.isdir(folder))
    sidebar._close_browser()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)  # Anki's event loop does this by itself
    pump(0.5)
finally:
    _shutil.rmtree = _real_rmtree
sidebar._forget_saved_sign_in_soon()
wait_until(lambda: not os.path.exists(folder), 8)
pump(1.0)
check("the closed browser is fully shut down before sign out stops trying", sidebar._closing_profiles[0] == 0,
      sidebar._closing_profiles)
# A slow machine (GitHub's runner): the closed browser's profile goes away just before sign-out's 2 seconds are up,
# and Chromium writes the folder back a moment after that. Sign out must still be checking then (it used to count the
# 2 seconds from the start, stop, and leave the written-back folder behind for good).
_closing_profiles_before = sidebar._closing_profiles[0]
sidebar._closing_profiles[0] += 1
os.makedirs(os.path.join(folder, "Cookies"))
sidebar._forget_saved_sign_in_soon()
pump(1.8)
sidebar._closing_profiles[0] -= 1  # the profile is destroyed now
pump(0.6)
os.makedirs(os.path.join(folder, "Session Storage"), exist_ok=True)  # Chromium's last write, after the profile went
wait_until(lambda: not os.path.exists(folder), 5)
pump(3.0)
check("late profile shutdown: a write-back after it is deleted too, and stays deleted",
      not os.path.exists(folder) and sidebar._closing_profiles[0] == _closing_profiles_before, os.path.exists(folder))
# Sign-out that never sees the folder stay gone leaves the marker, so the next opening deletes it first.
_limit = sidebar.FORGET_RETRY_FOR_MS
sidebar.FORGET_RETRY_FOR_MS = 1000
sidebar._closing_profiles[0] += 1
sidebar._forget_saved_sign_in_soon()
pump(2.0)
check("sign-out that runs out of time leaves the folder for the next opening to delete",
      os.path.exists(sidebar._sign_out_marker()))
sidebar._closing_profiles[0] -= 1
sidebar.FORGET_RETRY_FOR_MS = _limit
sidebar._forget_saved_sign_in_soon()
wait_until(lambda: not os.path.exists(sidebar._sign_out_marker()), 8)

# Let sign-out finish (gone, and staying gone) before the next browser opens, so anything on disk below is that one's.
# "Staying gone" is measured on the clock, not by counting polls: a busy machine polls slowly, so a poll count with a
# short time limit could end the wait while the closed browser was still writing its folder back, and the next check
# then blamed the new browser for it (it failed in 3 of 5 runs on a loaded machine).
def folder_stays_gone(quiet=3.0, timeout=60):
    gone_since = []
    def settled():
        if os.path.exists(folder):
            gone_since.clear()
            return False
        if not gone_since:
            gone_since.append(time.time())
        return time.time() - gone_since[0] >= quiet
    return wait_until(settled, timeout)


check("sign-out has finished: the saved sign-in is gone and stays gone", folder_stays_gone(), os.path.exists(folder))
config["sidebar_stay_signed_in"] = False
dock = sidebar.show(True)
pump(1.0)
check("'Keep me signed in' off: the browser keeps nothing on disk",
      dock.profile.isOffTheRecord() and not os.path.exists(folder), (dock.profile.isOffTheRecord(), os.path.exists(folder)))
# Turning it off and opening the sidebar again at once: the closed browser can still write the folder back, and the
# new (off the record) sidebar must not stop sign-out deleting it.
os.makedirs(os.path.join(folder, "Cookies"))
sidebar._forget_saved_sign_in_soon()
pump(0.1)
os.makedirs(os.path.join(folder, "Session Storage"))  # written back by the closed browser
check("an off-the-record sidebar doesn't stop sign-out deleting a written-back sign-in",
      wait_until(lambda: not os.path.exists(folder), 5), os.path.exists(folder))
set_site("chatgpt")
open_page(chat_page())
show_card("Still works signed-out-on-close")
search()
check("Explain works the same without a saved sign-in", "signed-out-on-close" in sent_text()[0])

check("no errors inside Qt handlers", not slot_errors, slot_errors)
print(f"\n{ok} passed, {fail} failed")
dock.close()
sys.exit(1 if fail else 0)
