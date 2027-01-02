# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Tiancheng Zheng. Based on Anki Terminator by Shige (https://github.com/shigeyukey/Anki-Terminator-).
# Licensed under the GNU Affero General Public License v3; see LICENSE-AGPL. The rest of the add-on is MIT (LICENSE).
"""The AI sidebar, end to end with Anki's real Qt WebEngine (no screen): the "Explain" button in the reviewer's
bottom bar, reading the front of the card, pasting text and images into a chat box, sending it, and putting the
user's clipboard back. The chat sites are stand-in pages that behave like ChatGPT/Claude/Gemini (a box that handles
paste itself, Enter to send, images that take a moment to upload), so this runs offline; the real sites are checked
daily by .github/workflows/watch-sidebar-sites.yml.

Needs `pip install aqt==<Anki version>` and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
import importlib.util, json, re, sys, tempfile, time, traceback, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from aqt.qt import (QApplication, QComboBox, QCheckBox, QCoreApplication, QDialog, QImage, QLineEdit, QMainWindow,
                    QMimeData, QObject, Qt, QTimer, QToolButton, QUrl, QWidget, pyqtSignal)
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


# ---------------------------------------------------------------- a stand-in Anki main window

class Invoker(QObject):
    call = pyqtSignal(object)
    def __init__(self):
        super().__init__(); self.call.connect(lambda f: f())

invoker = Invoker()
config = json.load(open(os.path.join(ROOT, "config.json")))
media = tempfile.mkdtemp()
QImage(40, 30, QImage.Format.Format_RGB32).save(os.path.join(media, "heart diagram.png"))
QImage(20, 20, QImage.Format.Format_RGB32).save(os.path.join(media, "second.jpg"))

mw = QMainWindow()
mw.resize(1200, 800)
bar = mw.menuBar()
mw.form = types.SimpleNamespace(menubar=bar, menuTools=bar.addMenu("&Tools"), menuHelp=bar.addMenu("&Help"))
mw.addonManager = types.SimpleNamespace(getConfig=lambda k: dict(config), writeConfig=lambda k, c: config.update(c))
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f),
                                   run_in_background=lambda work, done: done(types.SimpleNamespace(result=work)))
mw.progress = types.SimpleNamespace(timer=lambda *a, **k: None)
mw.state = "deckBrowser"
mw.state = "review"
# The reviewer: a real web view inside the main window showing the card, as Anki's does.
from aqt.qt import QWebEngineView as _View
reviewer_web = _View(mw)
mw.setCentralWidget(reviewer_web)
mw.reviewer = types.SimpleNamespace(web=reviewer_web, state="question", card=types.SimpleNamespace(id=0))


def show_card(html):
    """Show a card's front in the stand-in reviewer, like Anki (inside #qa, from the media folder)."""
    mw.reviewer.card = types.SimpleNamespace(id=mw.reviewer.card.id + 1)
    mw.reviewer.state = "question"
    done = []
    reviewer_web.loadFinished.connect(lambda _ok: done.append(1))
    reviewer_web.setHtml(f"<html><body><div id=qa>{html}</div></body></html>",
                         QUrl.fromLocalFile(os.path.join(media, "_card.html")))
    wait_until(lambda: done, 10)
    reviewer_web.loadFinished.disconnect()
    pump(0.4)
mw.col = types.SimpleNamespace(media=types.SimpleNamespace(dir=lambda: media))
aqt.mw = mw
mw.show()

pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"claude_anki_mcp.{name}", os.path.join(ROOT, f"{name}.py"))
    m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m; spec.loader.exec_module(m); return m
load("tools"); load("server"); load("remote")
card_front = load("card_front"); sidebar_sites = load("sidebar_sites"); sidebar = load("sidebar"); setup = load("setup")
sidebar.HERE = tempfile.mkdtemp()  # user_files (the browser profile) go here, not into the repo
for name in ("sidebar_paste.js", "card_visible.js"):
    os.symlink(os.path.join(ROOT, name), os.path.join(sidebar.HERE, name))
for site in sidebar_sites.SITES.values():
    site["url"] = "about:blank"


# ---------------------------------------------------------------- reading the front of a card

print("front of the card")
html = ("<style>.card{color:red}</style><script>var x=1;</script><div class=card>What does the "
        "<b>mitral</b>&nbsp;valve do?<br>Look at <img src=\"heart%20diagram.png\"> and "
        "<img src='second.jpg?x=1'><img src=\"https://example.com/web.png\"><img src=\"../../etc/passwd\">"
        "[anki:play:q:0]<a class=hint href=#>Show Hint</a><div class=hint style=\"display: none\">secret hint</div>"
        "<span class=cloze>[...]</span> stops backflow<input id=typeans></div>")
show_card(html)
front = {}
sidebar.read_front(lambda f, why: front.update(f=f, why=why))
wait_until(lambda: front, 10)
text, files = front["f"] or ("", [])
check("text kept, styles/scripts/sound/hidden hint left out",
      text.startswith("What does the mitral valve do?") and "color:red" not in text and "var x" not in text
      and "anki:play" not in text and "secret hint" not in text, repr(text))
check("cloze shows as [...]", "[...] stops backflow" in text, repr(text))
check("local images attached, in order, escaped names decoded",
      [os.path.basename(f) for f in files] == ["heart diagram.png", "second.jpg"], files)
check("images numbered to match the attached files", "[image 1]" in text and "[image 2]" in text
      and "[image 3]" not in text, repr(text))
check("nothing outside the media folder", all(os.path.dirname(f) == os.path.realpath(media) for f in files))
check("files outside the media folder, or not files, are never attached",
      card_front.resolve("[image 1] [image 2]", ["../../etc/passwd", "https://x/y.png"], media) == ("[image] [image]", []))
check("message: instructions, then the card", card_front.message("Explain:", "Q", 0) == "Explain:\n\nThe card I'm reviewing:\nQ")
check("message: a note about the card goes between them",
      card_front.message("Explain:", "Q", 0, "This card is from my histology studies.")
      == "Explain:\n\nThis card is from my histology studies.\n\nThe card I'm reviewing:\nQ")
check("histology spotted from the deck or tags",
      card_front.context_note("Med::Histology::Epithelia", []) and card_front.context_note("Pharm", ["histo_slide"])
      and card_front.context_note("Path", ["micrograph"]))
check("no note for other cards", card_front.context_note("Cardio::Valves", ["anatomy", "high_yield"]) == "")
check("image-only card still has text", "image" in card_front.message("", "", 1))
check("one attached image is named after the card, so the AI knows it's there",
      card_front.message("Explain:", "Q\n[image 1]", 1).endswith("[image 1]\n\n(Image 1 is attached.)"))
check("several images: the note says how many and that they're in order",
      card_front.message("Explain:", "[image 1] [image 2]", 2).endswith("(Images 1 to 2 are attached, in that order.)"))
check("no images: no note about them", "attached" not in card_front.message("Explain:", "Q", 0))
check("an image-only card already says the image is attached: no second note",
      "Image 1 is attached" not in card_front.message("Explain:", "", 1))


# ---------------------------------------------------------------- Explain with the answer showing
# Bug: AnKing's cloze back has no <hr id=answer>, so the answer side doesn't repeat the front. _remember_front only
# kept the front while the sidebar dock existed, so Explain pressed with the sidebar closed until the answer showed
# failed with "Couldn't read this card. Press Explain while the question is showing."

print("Explain with the answer showing")


def show_answer(html):
    """Flip the stand-in reviewer to the answer side of the same card (inside #qa, as Anki does)."""
    mw.reviewer.state = "answer"
    done = []
    reviewer_web.loadFinished.connect(lambda _ok: done.append(1))
    reviewer_web.setHtml(f"<html><body><div id=qa>{html}</div></body></html>",
                         QUrl.fromLocalFile(os.path.join(media, "_card.html")))
    wait_until(lambda: done, 10)
    reviewer_web.loadFinished.disconnect()
    pump(0.4)


def explain_now():
    got = {}
    sidebar.read_front(lambda f, why: got.update(f=f, why=why))
    wait_until(lambda: got, 10)
    return got


check("the sidebar dock hasn't been made yet", sidebar._dock is None)
show_card("<div>The <span class=cloze>[...]</span> valve sits between the left atrium and ventricle</div>")
_card = mw.reviewer.card
sidebar._front_cache[-1] = {"text": "stale", "images": []}
sidebar._remember_front(_card)
check("remembering a new front drops other cards' fronts", -1 not in sidebar._front_cache)
wait_until(lambda: _card.id in sidebar._front_cache, 5)
check("the front is kept even while the sidebar is closed",
      "[...] valve sits between" in sidebar._front_cache.get(_card.id, {}).get("text", ""),
      repr(sidebar._front_cache))

# An AnKing-style cloze back: the whole card again with the cloze filled, no <hr id=answer>.
show_answer("<div>The <span class=cloze>mitral</span> valve sits between the left atrium and ventricle"
            "<div class=extra>Extra: prevents backflow</div></div>")
r = explain_now()
text = (r.get("f") or ("", []))[0]
check("answer showing, no answer line, front kept: Explain sends the kept front", r.get("why") == ""
      and "[...] valve sits between" in text and "mitral" not in text, repr(r))
check("... without the answer-side note", card_front.ANSWER_SIDE_NOTE not in text, repr(text))

sidebar._front_cache.clear()
r = explain_now()
text = (r.get("f") or ("", []))[0]
check("answer showing, no answer line, nothing kept: no error", r.get("f") is not None and r.get("why") == "", repr(r))
check("... sends what the answer side shows, marked as the answer side",
      text.startswith(card_front.ANSWER_SIDE_NOTE + "\n\n") and "mitral valve sits between" in text
      and "prevents backflow" in text, repr(text))
check("... and not the old 'Press Explain while the question is showing' failure",
      "Couldn't read" not in (r.get("why") or ""), repr(r))

# A normal back: the front, <hr id=answer>, then the answer. Only what's above the line counts.
show_answer("<div>Which valve stops backflow into the left atrium?</div><hr id=answer><div>The mitral valve</div>")
r = explain_now()
text = (r.get("f") or ("", []))[0]
check("answer showing with an answer line: only the text above the line",
      r.get("why") == "" and "Which valve stops backflow" in text and "The mitral valve" not in text, repr(r))
check("... without the answer-side note", card_front.ANSWER_SIDE_NOTE not in text, repr(text))
sidebar._front_cache.clear()
mw.reviewer.state = "question"


# ---------------------------------------------------------------- the site list

print("site list")
bundled = sidebar_sites.load()
check("shipped site list is valid, all three AIs", set(bundled["sites"]) == {"chatgpt", "claude", "gemini"})
raw = json.load(open(sidebar_sites.BUNDLED))
bad = json.loads(json.dumps(raw)); bad["sites"]["claude"]["url"] = "https://evil.example/"
check("a downloaded file can't change where the sidebar goes",
      sidebar_sites.validate(bad)["sites"]["claude"]["url"] == sidebar_sites.SITES["claude"]["url"] != bad["sites"]["claude"]["url"])
for desc, mutate in [("missing site", lambda d: d["sites"].pop("gemini")),
                     ("extra site", lambda d: d["sites"].__setitem__("x", d["sites"]["claude"])),
                     ("no selectors", lambda d: d["sites"]["chatgpt"].__setitem__("input", [])),
                     ("not text", lambda d: d["sites"]["chatgpt"].__setitem__("input", [5])),
                     ("no version", lambda d: d.pop("version"))]:
    d = json.loads(json.dumps(raw)); mutate(d)
    try:
        sidebar_sites.validate(d); check(f"rejects {desc}", False)
    except ValueError:
        check(f"rejects {desc}", True)

# The model menu's selectors (Claude's deck sort picks Haiku, else Sonnet): optional, but checked like the others when present.
check("the shipped Claude entry keeps its model menu selectors through validate",
      bundled["sites"]["claude"].get("model_button") == raw["sites"]["claude"]["model_button"]
      and bundled["sites"]["claude"].get("model_option") == raw["sites"]["claude"]["model_option"])
check("... and only the sites with a deck-sort model have them", all(
      "model_button" not in bundled["sites"][k] and "model_option" not in bundled["sites"][k]
      for k in bundled["sites"] if k not in sidebar_sites.DECK_MODEL))
d = json.loads(json.dumps(raw)); d["sites"]["claude"].pop("model_button"); d["sites"]["claude"].pop("model_option")
v = sidebar_sites.validate(d)["sites"]["claude"]
check("a file without them is still accepted (they're optional), and none are made up",
      "model_button" not in v and "model_option" not in v)
d = json.loads(json.dumps(raw)); d["sites"]["claude"]["model_button"] = ["  #m  "]
check("model selectors are trimmed like the others", sidebar_sites.validate(d)["sites"]["claude"]["model_button"] == ["#m"])
d = json.loads(json.dumps(raw)); d["sites"]["claude"]["model_secret"] = ["#x"]
check("a part that isn't one of the known ones is dropped", "model_secret" not in sidebar_sites.validate(d)["sites"]["claude"])
for part in sidebar_sites.MODEL_PARTS:
    for desc, value in [("empty", []), ("not a list", "#m"), ("not text", [5]), ("blank", ["  "]),
                        ("multi-line", ["a\nb"]), ("too long", ["x" * (sidebar_sites.MAX_SELECTOR_LEN + 1)]),
                        ("too many", ["#m"] * (sidebar_sites.MAX_SELECTORS + 1)), ("null", None)]:
        d = json.loads(json.dumps(raw)); d["sites"]["claude"][part] = value
        try:
            sidebar_sites.validate(d); check(f"rejects {part} {desc}", False)
        except ValueError as e:
            check(f"rejects {part} {desc}", f"claude.{part}" in str(e), str(e))


# ---------------------------------------------------------------- menu

print("menu (laid out like AnkiTerminator's: a Tools submenu and an AI link in the top toolbar)")
setup.add_menu()
sidebar.init_toolbar()
sidebar.init()
sidebar.init()  # twice: still one submenu, one set of entries
main_labels = [a.text() for a in mw.form.menuAIConnector.actions() if not a.isSeparator()]
check("the AIConnector menu has just one AI sidebar entry: a signpost that opens its settings",
      [t for t in main_labels if "sidebar" in t.lower()] == ["🤖 AI sidebar settings..."], main_labels)
_sign = sidebar._menu_actions.get("signpost")
check("the signpost says where the full menu is", _sign is not None and "Tools > 🤖 AI sidebar" in _sign.toolTip())
check("the AIConnector menu doesn't end with a separator", not mw.form.menuAIConnector.actions()[-1].isSeparator())
subs = [a.menu() for a in mw.form.menuTools.actions() if a.menu() is not None]
check("Tools has one submenu, 🤖 AI sidebar", [m.title() for m in subs] == ["🤖 AI sidebar"], [m.title() for m in subs])
labels = [a.text() for a in subs[0].actions() if not a.isSeparator()] if subs else []
check("it has the sidebar, Explain, settings, sign out, then which AI: Claude, Gemini, ChatGPT",
      labels == ["Show AI sidebar", "Explain in AI sidebar", "AI sidebar settings...", "Sign out of AI sidebar...",
                 "Use Claude", "Use Gemini", "Use ChatGPT"], labels)
ai_actions = {k: sidebar._menu_actions[f"ai_{k}"] for k in ("claude", "gemini", "chatgpt")}
check("the AI choices are a single choice, ticking the one in use",
      all(a.isCheckable() and a.actionGroup() is not None and a.actionGroup().isExclusive() for a in ai_actions.values())
      and [k for k, a in ai_actions.items() if a.isChecked()] == [sidebar.chosen_site()],
      {k: a.isChecked() for k, a in ai_actions.items()})
check("startup didn't open the sidebar or load a web page", sidebar._dock is None)
start_ai = config.get("sidebar_ai")
ai_actions["gemini"].trigger()
check("choosing an AI in the menu before the sidebar is open saves it without opening the sidebar",
      config["sidebar_ai"] == "gemini" and sidebar._dock is None and ai_actions["gemini"].isChecked())
config["sidebar_ai"] = "claude"; sidebar.apply_config()  # as after Tools > Add-ons > Config
check("a change made in the add-on's config moves the tick", ai_actions["claude"].isChecked()
      and not ai_actions["gemini"].isChecked())
sidebar.choose_ai("not-an-ai")
check("an unknown AI is ignored", config["sidebar_ai"] == "claude" and ai_actions["claude"].isChecked())
config["sidebar_ai"] = start_ai; sidebar.apply_config()
from aqt import gui_hooks
from aqt.toolbar import Toolbar
check("the toolbar link is hooked in once", gui_hooks.top_toolbar_did_init_links._hooks.count(sidebar._toolbar_link) == 1)
sidebar.init_toolbar()
check("hooking it in again doesn't add a second link",
      gui_hooks.top_toolbar_did_init_links._hooks.count(sidebar._toolbar_link) == 1)
fake_toolbar = types.SimpleNamespace(link_handlers={})
fake_toolbar.create_link = lambda *a, **k: Toolbar.create_link(fake_toolbar, *a, **k)
links = ["decks", "add", "browse", "stats", "sync"]
sidebar._toolbar_link(links, fake_toolbar)
check("an AI link goes in the top toolbar, after Sync", len(links) == 6 and links[:5] == ["decks", "add", "browse", "stats", "sync"]
      and 'id="aic-sidebar-toolbar"' in links[5] and ">AI</a>" in links[5], links)
check("its tooltip names the Explain shortcut", "Ctrl+Shift+K" in links[5], links[-1])
check("clicking it opens the sidebar",
      fake_toolbar.link_handlers.get(sidebar.TOOLBAR_CMD) is sidebar._toolbar_clicked)
send_action = next(a for a in subs[0].actions() if a.text() == "Explain in AI sidebar")
check("Explain has its shortcut", send_action.shortcut().toString() == "Ctrl+Shift+K")
check("To Step Deck has no menu item: it is only the button and its shortcut",
      not any("Step Deck" in a.text() for a in subs[0].actions()), [a.text() for a in subs[0].actions()])
check("its shortcut is Ctrl+Shift+Y, on the main window",
      sidebar._step_key is not None and sidebar._step_key.parent() is mw
      and sidebar._step_key.key().toString() == sidebar.DEFAULT_STEP_SHORTCUT == "Ctrl+Shift+Y",
      sidebar._step_key and sidebar._step_key.key().toString())
_moved_by_key = []
_orig_move = sidebar.move_to_step_deck
sidebar.move_to_step_deck = lambda: _moved_by_key.append(1)
try:
    sidebar._step_key.activated.emit()
finally:
    sidebar.move_to_step_deck = _orig_move
check("pressing it moves the card (reaches move_to_step_deck)", _moved_by_key == [1])
_keys_before = sidebar._step_key
sidebar.apply_config()
check("apply_config re-applies it without making a second shortcut", sidebar._step_key is _keys_before
      and len([q for q in mw.findChildren(type(_keys_before)) if q.key().toString() == "Ctrl+Shift+Y"]) == 1)


# ---------------------------------------------------------------- the Explain button in the bottom bar

# ---------------------------------------------------------------- "Explain always uses the same chat" stays out

# That feature (Explain posting into the last or a pinned chat; Tools > AI sidebar > Always use this chat for
# Explain) was removed on purpose and must never come back: fail if any piece of it reappears.
print("no same-chat feature")
_BANNED = ("Always use this chat", "go_to_pinned", "sidebar_pinned_chat", "sidebar_last_chat", "CHAT_ID_PATHS",
           "pinned_chat", "last_chat", "One chat for every card", "always uses the same chat")
for _f in ("sidebar.py", "sidebar_sites.py", "config.json", "config.md", "README.md", "CHANGELOG.md",
           "scripts/package.py", ".github/workflows/daily-tests.yml"):
    _text = open(os.path.join(ROOT, _f), encoding="utf-8").read()
    _hits = [b for b in _BANNED if b.lower() in _text.lower()]
    check(f"{_f} has nothing of the removed same-chat feature", not _hits, _hits)
check("the sidebar module has no pinned/last-chat code", not any(hasattr(sidebar, n) for n in
      ("go_to_pinned", "pinned_chat", "last_chat", "pin_chat")) and not hasattr(sidebar_sites, "chat_url"))


print("bottom bar button")
import anki.lang
anki.lang.set_lang("en_US")  # the bottom bar's button labels
from aqt.reviewer import Reviewer, ReviewerBottomBar
fake_reviewer = types.SimpleNamespace(card=types.SimpleNamespace(time_taken=lambda: 0))
bottom_html = Reviewer._bottomHTML(fake_reviewer)
content = types.SimpleNamespace(body=bottom_html)
sidebar._bottom_bar_button(content, ReviewerBottomBar(fake_reviewer))
other = types.SimpleNamespace(body="x")
sidebar._bottom_bar_button(other, object())
check("only the reviewer's bottom bar gets the button", other.body == "x")
# BUTTON_JS is a plain (non-raw) Python string: a JS "\b" written with one backslash became a backspace (\x08), so
# the answer-button exclusion never matched Show Answer and Explain hid itself beside AnkiHub's button.
import re as _re
_page_js = sidebar.BUTTON_JS % {"title": json.dumps("t"), "cmd": json.dumps(sidebar.PYCMD),
                                "step_title": json.dumps("s"), "step_cmd": json.dumps(sidebar.STEP_PYCMD),
                                "step_label": json.dumps("To Step Deck"), "step_short": json.dumps("Step")}
_ctrl = sorted({hex(ord(c)) for c in _page_js if ord(c) < 32 and c not in "\n\r\t"})
check("the button script the page receives has no control characters (a lost \\b becomes \\x08)", not _ctrl, _ctrl)
_m = _re.search(r"!/((?:[^/\\\n]|\\.)*)/i\.test\(", _page_js)
check("the button script has the answer-button regex", _m is not None)
if _m:
    _ans = _re.compile(_m.group(1), _re.I)
    check("the answer-button regex catches Show Answer and the ease buttons",
          bool(_ans.search("pycmd('ans');ansbut")) and bool(_ans.search("pycmd('ease1')")), _m.group(1))
    check("but not AnkiHub's or another add-on's button",
          not _ans.search("pycmd('ankihub')") and not _ans.search("pycmd('other_addon');myaddon-btn"), _m.group(1))
def bottom_layout(html):
    """Where Anki's own bottom-bar pieces sit (the left cell, the answer buttons, the right cell)."""
    view = QWebEngineView()
    view.resize(900, 200)
    view.setHtml("<html><body><script>function pycmd(c){}</script>" + html + "</body></html>")
    done = []
    view.loadFinished.connect(lambda ok: done.append(ok))
    wait_until(lambda: done)
    out = {}
    view.page().runJavaScript(
        "JSON.stringify([...document.querySelectorAll('td')].map(t => {var r=t.getBoundingClientRect();"
        " return [Math.round(r.left), Math.round(r.width)]}).concat([...document.querySelectorAll('button')]"
        ".filter(b => !b.id.startsWith('aic-')).map(b => {var r=b.getBoundingClientRect();"
        " return [Math.round(r.left), Math.round(r.width)]})))", lambda r: out.update(v=json.loads(r)))
    wait_until(lambda: out)
    return out["v"]
check("Explain doesn't move Edit, the answer buttons or More",
      bottom_layout(bottom_html) == bottom_layout(content.body), (bottom_layout(bottom_html), bottom_layout(content.body)))
bottom = QWebEngineView()
bottom.resize(900, 200)  # a normal-width bar (shown, so it is laid out): in a tiny one the button rightly shortens to "AI" or hides
bottom.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)  # laid out, but takes no focus from the tests below
bottom.show()
bottom.setHtml("<html><body><script>window.calls=[];function pycmd(c){calls.push(c)}</script>" + content.body
               + "</body></html>")
loaded = []
bottom.loadFinished.connect(lambda ok: loaded.append(ok))
wait_until(lambda: loaded)
result = {}
bottom.page().runJavaScript(
    "var b=document.getElementById('aic-search-card'); var e=b&&b.parentNode.previousElementSibling; b&&b.click();"
    "JSON.stringify({fit:b&&b.dataset.fit, iw:innerWidth, text:b&&b.textContent, afterEdit:!!e&&e.getAttribute('onclick').indexOf('edit')>=0,"
    " calls:window.calls})", lambda r: result.update(json.loads(r)))
wait_until(lambda: result)
check("button says Explain, right after Edit", result.get("text") == "Explain" and result.get("afterEdit"),
      result)
check("clicking it asks the add-on to search the card", result.get("calls") == [sidebar.PYCMD], result)
# Narrowing the window re-places it: it shortens to "AI", then hides, and never lies over Show Answer or More.
_FIT_JS = ("var b=document.getElementById('aic-search-card'), r=b.getBoundingClientRect();"
           "JSON.stringify({w:innerWidth, text:b.textContent, shown:getComputedStyle(b).visibility!=='hidden',"
           " l:r.left, r:r.right, others:[...document.querySelectorAll('button')].filter(e=>!e.id.startsWith('aic-')"
           " && e.offsetWidth>0 && !/edit/i.test(e.getAttribute('onclick')||'')).map(e=>{var q=e.getBoundingClientRect();"
           " return [q.left,q.right,q.top,q.bottom]}), top:r.top, bottom:r.bottom,"
           # To Step Deck, just right of Explain, and the small copies shown when Anki hides the side cells
           " s:(function(s){var q=s.getBoundingClientRect(); return {text:s.textContent,"
           "   shown:getComputedStyle(s).visibility!=='hidden' && q.width>0, l:q.left, r:q.right, t:q.top, b:q.bottom}})"
           "  (document.getElementById('aic-step-deck')),"
           " small:['aic-search-card-small','aic-step-deck-small'].map(id=>{var e=document.getElementById(id),"
           "   q=e.getBoundingClientRect(); return {text:e.textContent, shown:getComputedStyle(e).display!=='none',"
           "   l:q.left, r:q.right, t:q.top, b:q.bottom}})})")
def _fit_at(width):
    bottom.resize(width, 200)
    out = {}
    def poll():
        if out.get("w") == width:
            return True
        bottom.page().runJavaScript(_FIT_JS, lambda r: out.update(json.loads(r)))
        wait_until(lambda: "w" in out, 2)
        return out.get("w") == width
    wait_until(poll, 10)
    wait_until(lambda: False, 0.3)  # the resize handler has run
    out.clear()
    bottom.page().runJavaScript(_FIT_JS, lambda r: out.update(json.loads(r)))
    wait_until(lambda: out)
    return out
fits = {w: _fit_at(w) for w in (900, 600, 340, 220, 180, 160, 140, 120, 100, 80)}
labels = {w: (f["text"] if f["shown"] else None) for w, f in fits.items()}
check("full Explain label in a normal-width bar", labels[900] == "Explain" and labels[600] == "Explain", labels)
check("shortens to AI when room runs short, then hides, as the bar narrows",
      "AI" in labels.values() and None in labels.values()
      and [v for v in labels.values()] == sorted(labels.values(), key=lambda v: {"Explain": 0, "AI": 1, None: 2}[v]),
      labels)
_over = [(w, o) for w, f in fits.items() if f["shown"] for o in f["others"]
         if o[0] < f["r"] and o[1] > f["l"] and o[2] < f["bottom"] and o[3] > f["top"]]
check("shown or shortened, it never overlaps Show Answer or More", not _over, _over)
# To Step Deck sits just right of Explain: it gives way first (shortens to "Step", then hides) and never overlaps
# Explain, the answer buttons or More.
_slabels = {w: (f["s"]["text"] if f["s"]["shown"] else None) for w, f in fits.items()}
_rank = {"Explain": 0, "AI": 1, "To Step Deck": 0, "Step": 1, None: 2}
check("To Step Deck has its full label in a normal-width bar", _slabels[900] == "To Step Deck", _slabels)
check("To Step Deck shortens to Step, then hides, as the bar narrows",
      None in _slabels.values() and list(_slabels.values()) == sorted(_slabels.values(), key=lambda v: _rank[v]),
      _slabels)
check("To Step Deck gives way before Explain: shown only while Explain has its full label",
      all(_slabels[w] is None or labels[w] == "Explain" for w in fits), (labels, _slabels))
check("there's a width where Explain is still full but To Step Deck has shortened or hidden",
      any(labels[w] == "Explain" and _slabels[w] != "To Step Deck" for w in fits), (labels, _slabels))
_sover = []
for w, f in fits.items():
    sb = f["s"]
    if not sb["shown"]:
        continue
    for o in f["others"] + ([[f["l"], f["r"], f["top"], f["bottom"]]] if f["shown"] else []):
        if o[0] < sb["r"] and o[1] > sb["l"] and o[2] < sb["b"] and o[3] > sb["t"]:
            _sover.append((w, sb, o))
check("shown or shortened, To Step Deck never overlaps Explain, Show Answer or More", not _sover, _sover)
check("To Step Deck sits right of Explain, on the same row",
      all(f["s"]["l"] >= f["r"] and abs(f["s"]["t"] - f["top"]) < 1 for f in fits.values() if f["s"]["shown"]),
      {w: (f["r"], f["s"]) for w, f in fits.items()})
# Below 584px Anki hides the side cells: the small Explain and Step copies show at the bottom left, side by side.
_small = fits[340]["small"]
check("in a narrow bar the small Explain and Step copies show", _small[0]["shown"] and _small[1]["shown"]
      and _small[1]["text"] == "Step", _small)
check("the small Step sits right of the small Explain without overlapping it", _small[1]["l"] >= _small[0]["r"], _small)
check("in a wide bar the small copies stay hidden", not any(x["shown"] for x in fits[900]["small"]), fits[900]["small"])
# The label follows the chosen deck: the settings' Save relabels the button already on screen and re-places it.
_saved_sd = config.get("step_deck")
config["step_deck"] = "Med::Pharmacology and therapeutics"
_full, _short = sidebar.step_labels()
check("a long deck name: its last part, cut with …", (_full, _short) == ("To Pharmacology and…", "Pharm…"),
      (_full, _short))
bottom.page().runJavaScript(f"aicStepLabel({json.dumps(_full)}, {json.dumps(_short)}, 't2')")
pump(0.2)
_rel = {w: _fit_at(w) for w in (900, 600, 340, 220)}
check("relabelled: the bar button reads the new full label", _rel[900]["s"]["text"] == _full
      and _rel[900]["s"]["shown"], _rel[900]["s"])
check("relabelled: the small copy reads the new short label", _rel[340]["small"][1]["text"] == _short, _rel[340]["small"])
_rover = [(w, f["s"], o) for w, f in _rel.items() if f["s"]["shown"]
          for o in f["others"] + ([[f["l"], f["r"], f["top"], f["bottom"]]] if f["shown"] else [])
          if o[0] < f["s"]["r"] and o[1] > f["s"]["l"] and o[2] < f["s"]["b"] and o[3] > f["s"]["t"]]
check("relabelled: still never overlaps Explain, Show Answer or More", not _rover, _rover)
check("relabelled: it shortens to the new short label or hides when room runs short",
      all(f["s"]["text"] in (_full, _short) for f in _rel.values()), {w: f["s"]["text"] for w, f in _rel.items()})
config["step_deck"] = _saved_sd
bottom.page().runJavaScript(f"aicStepLabel('To Step Deck', 'Step', {json.dumps(sidebar._step_title())})")
pump(0.2)
bottom.resize(900, 200)
_clicks = {}
bottom.page().runJavaScript(
    "window.calls=[]; document.getElementById('aic-step-deck').click(); var a=calls.slice();"
    " window.calls=[]; document.getElementById('aic-step-deck-small').click();"
    " JSON.stringify({big:a, small:calls.slice(), title:document.getElementById('aic-step-deck').title})",
    lambda r: _clicks.update(json.loads(r)))
wait_until(lambda: _clicks)
check("clicking To Step Deck (or its small copy) asks the add-on to move the card",
      _clicks.get("big") == [sidebar.STEP_PYCMD] and _clicks.get("small") == [sidebar.STEP_PYCMD], _clicks)
check("its tooltip names the Step Deck and its shortcut",
      sidebar.STEP_DECK in _clicks.get("title", "") and sidebar._step_shortcut() in _clicks.get("title", ""), _clicks)
bottom.close()
# Explain is in the reviewer's More menu too, for when a narrow window leaves the bar no room for the button.
from aqt.qt import QMenu
more = QMenu()
sidebar._more_menu_item(None, more)
more_items = [a.text() for a in more.actions()]
check("the More-menu entry is hooked in once (init ran twice)",
      gui_hooks.reviewer_will_show_context_menu._hooks.count(sidebar._more_menu_item) == 1)
check("the More menu has only Explain in AI sidebar, with the shortcut shown (To Step Deck is button-only)",
      more_items == [f"Explain in AI sidebar\t{sidebar._shortcut()}"], more_items)
_sent_from_more = []
_orig_send = sidebar.send_card
sidebar.send_card = lambda: _sent_from_more.append(1)
try:
    more = QMenu(); sidebar._more_menu_item(None, more); more.actions()[0].trigger()
finally:
    sidebar.send_card = _orig_send
check("choosing it explains the card", _sent_from_more == [1])
handled = sidebar._on_js_message((False, None), "something else", None)
check("other bottom-bar commands are left to Anki", handled == (False, None))


# ---------------------------------------------------------------- stand-in chat pages

# A box like ChatGPT/Claude (ProseMirror): handles paste itself, Enter sends, images take a moment to upload and
# Enter does nothing until they're done.
CHAT = """<!doctype html><html><body style="margin:0;height:700px">
<div id=log></div><div id=uploads></div>
<form style="position:absolute;bottom:10px;left:10px;right:10px">
<div id=prompt-textarea contenteditable=true aria-label="Message" style="min-height:40px;border:1px solid #888"></div>
<button type=button aria-label="Send prompt" id=send>Send</button></form>
<script>
window.sent = []; window.pastes = 0; window.uploading = 0; window.enterWorks = %(enter)s;
const box = document.getElementById('%(boxid)s') || document.querySelector('[contenteditable]');
box.addEventListener('paste', (e) => {
  window.pastes++;
  const files = [...e.clipboardData.files];
  if (files.length) {
    e.preventDefault();
    for (const f of files) { window.uploading++;
      setTimeout(() => { const d = document.createElement('div'); d.setAttribute('data-testid','attachment');
        d.textContent = f.type; document.getElementById('uploads').appendChild(d); window.uploading--; }, 1500); }
    return;
  }
  if (%(handle_paste)s) {
    e.preventDefault();
    const t = e.clipboardData.getData('text/plain');
    for (const line of t.split('\\n')) { const p = document.createElement('p'); p.textContent = line; box.appendChild(p); }
  }
});
function send() {
  if (window.uploading || !box.innerText.trim()) return;
  window.sent.push({text: box.innerText, files: document.querySelectorAll('[data-testid=attachment]').length});
  box.innerHTML = ''; document.getElementById('uploads').innerHTML = '';
}
box.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && window.enterWorks) { e.preventDefault(); send(); } });
document.getElementById('send').addEventListener('click', send);
</script></body></html>"""


# A model menu like claude.ai's (checked 2026-12): the button sits in [data-cds="ModelSelector"] by the message box,
# its menu opens in a Base UI pop-up under #portal-root, a "More models" row opens a second list, Escape closes it.
# cfg.open says what opens it: "click" (Base UI), "pointerdown" (Radix), "keyboard" (Enter only), or "toggle"
# (mousedown opens and the click after it closes it again). cfg.hide: the button shows no name; cfg.narrow: no name
# below 700 px wide. cfg.confirm: a pick asks "Switch model?" first.
# cfg.stuck: a pick changes nothing. window.picked lists what was chosen, window.menuOpens how often it opened.
MODEL_MENU = """<div data-cds="ModelSelector" style="position:absolute;bottom:60px;left:10px">
<button type=button aria-haspopup="menu" aria-expanded="false" id=model style="width:160px;height:30px"></button></div>
<div id=portal-root></div>
<script>
(() => {
  const cfg = %(cfg)s, btn = document.getElementById('model'), portal = document.getElementById('portal-root');
  let current = %(model)s;
  window.picked = []; window.menuOpens = 0;
  const draw = () => { btn.textContent = (cfg.hide || (cfg.narrow && innerWidth < 700)) ? '' : current; };
  draw(); addEventListener('resize', draw);
  const isOpen = () => !!portal.querySelector('[role=menu]');
  const close = () => { portal.innerHTML = ''; btn.setAttribute('aria-expanded', 'false'); };
  function set(n) { window.picked.push(n); if (!cfg.stuck) current = n; draw(); }
  function list(names, left) {
    const wrap = document.createElement('div'); wrap.setAttribute('data-base-ui-portal', '');
    const m = document.createElement('div'); m.setAttribute('role', 'menu');
    m.style.cssText = 'position:absolute;top:50px;width:200px;left:' + left + 'px';
    for (const n of names) {
      const it = document.createElement('div'); it.setAttribute('role', 'menuitem'); it.tabIndex = -1;
      it.style.cssText = 'height:24px';
      const locked = (cfg.locked || []).includes(n);
      it.innerHTML = '<span>' + n + '</span><small>' + (locked ? ' Upgrade' : ' a model') + '</small>';
      if ((cfg.disabled || []).includes(n)) { it.setAttribute('aria-disabled', 'true'); it.setAttribute('data-disabled', ''); }
      it.addEventListener('click', () => {
        if (it.hasAttribute('data-disabled')) return;
        if (locked) { window.upsell = (window.upsell || 0) + 1; return; }
        if (n === 'More models') { if (!portal.querySelector('[data-sub]')) list(cfg.more || [], 220).setAttribute('data-sub', ''); return; }
        close();
        if (!cfg.confirm) return set(n);
        const d = document.createElement('div'); d.setAttribute('role', 'alertdialog'); d.setAttribute('data-cds', 'ConfirmationDialog');
        d.style.cssText = 'position:absolute;top:100px;left:50px;width:300px;height:100px';
        d.innerHTML = '<p>Switch model?</p><button id=no>Cancel</button> <button id=yes>Switch</button>';
        d.querySelector('#yes').addEventListener('click', () => { d.remove(); set(n); });
        d.querySelector('#no').addEventListener('click', () => d.remove());
        document.body.appendChild(d);
      });
      m.appendChild(it);
    }
    wrap.appendChild(m);
    setTimeout(() => portal.appendChild(wrap), 150);  // React draws it a moment later
    return wrap;
  }
  function open() { if (isOpen()) return close(); window.menuOpens++; btn.setAttribute('aria-expanded', 'true'); list(cfg.items, 10); }
  const how = cfg.open || 'click';
  btn.addEventListener('pointerdown', (e) => { if (how === 'pointerdown' && e.button === 0) open(); });
  btn.addEventListener('mousedown', (e) => { if (how === 'toggle') { open(); window.justOpened = true; } });
  btn.addEventListener('click', () => {
    if (how === 'click') open();
    if (how === 'toggle') { if (window.justOpened) { window.justOpened = false; setTimeout(close, 200); } else open(); }
  });
  btn.addEventListener('keydown', (e) => { if (how === 'keyboard' && e.key === 'Enter') open(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') close(); }, true);
})();
</script>"""


def chat_page(enter="true", boxid="prompt-textarea", handle_paste="true", model=None, **menu):
    page = CHAT % {"enter": enter, "boxid": boxid, "handle_paste": handle_paste}
    if model is None:
        return page
    cfg = {"items": ["Opus 5.6", "Sonnet 5.6", "Haiku 5.5", "More models"], "more": ["Opus 4.1", "Sonnet 4"], **menu}
    return page.replace("</body>", MODEL_MENU % {"model": json.dumps(model), "cfg": json.dumps(cfg)} + "</body>")


dock = sidebar.show(True)
pump(0.5)


def open_page(html_text, url=None):
    """Show a stand-in page as if it were at url (default: the chosen AI's chat page)."""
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


def search(timeout=40):
    sidebar.send_card()
    wait_until(lambda: dock.sender is None, timeout)


def set_site(key, **selectors):
    sidebar._sites = sidebar_sites.load()
    sidebar._sites["sites"][key].update(selectors)
    config["sidebar_ai"] = key
    dock.open_site(key)


print("explain: not reviewing")
mw.state = "deckBrowser"
set_site("chatgpt")
open_page(chat_page())
search()
check("asks to start reviewing first", "Start reviewing" in dock.status.text(), dock.status.text())
check("nothing pasted", js("window.pastes") == 0)

print("explain: text card, ChatGPT-like box")
mw.state = "review"
show_card("<div>What is the <b>Frank-Starling</b> law?</div>")
user_clip = QMimeData(); user_clip.setText("the user's own clipboard")
QApplication.clipboard().setMimeData(user_clip)
search()
sent = js("window.sent")
check("the card was sent once, with the prompt first",
      len(sent) == 1 and sent[0]["text"].startswith(sidebar.DEFAULT_PROMPT.splitlines()[0]) and card_front.CARD_LABEL in sent[0]["text"]
      and "Frank-Starling law?" in sent[0]["text"], sent)
check("box is empty afterwards", js("document.getElementById('prompt-textarea').innerText.trim()") == "")
check("no error shown", dock.status.styleSheet().find("#c0392b") < 0, dock.status.text())
pump(1.0)
check("user's clipboard put back", QApplication.clipboard().text() == "the user's own clipboard",
      QApplication.clipboard().text())

print("explain: afterwards the review screen keeps the keyboard, and the next key or click there closes the panel")
from aqt.qt import QEvent, QKeyEvent, QKeySequence, QMouseEvent, QPoint, QPointF, QShortcut
def focus_in_reviewer():
    f = QApplication.focusWidget()
    return f is not None and (f is reviewer_web or reviewer_web.isAncestorOf(f))
from PyQt6.QtTest import QTest
# Anki binds its review keys as shortcuts on the main window, so a real key press of one of them runs the shortcut
# and never arrives as a KeyPress. Do the same here, and press keys the way the OS does (through the window), so
# the shortcut path is tested, not just plain key presses. A phone remote sends these same keys.
review_keys = []
for _k in ("Space", "1", "2", "3", "4"):
    QShortcut(QKeySequence(_k), mw, activated=lambda k=_k: review_keys.append(k))
def press_key(key=Qt.Key.Key_Space, text=" ", mods=Qt.KeyboardModifier.NoModifier):
    w = QApplication.focusWidget()
    QTest.keyClick((w.window() if w else mw).windowHandle(), key, mods)
    app.processEvents()
def click(widget, pos=None):
    pos = QPointF(pos or QPoint(5, 5))
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        QApplication.sendEvent(widget, QMouseEvent(kind, pos, widget.mapToGlobal(pos), Qt.MouseButton.LeftButton,
                                                   Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
def view_target(view):
    return view.focusProxy() or view
mw.activateWindow(); pump(0.3)
check("after Explain the keyboard is back on the review screen", focus_in_reviewer(), QApplication.focusWidget())
check("the panel is still open to read the answer", dock.isVisible())
press_key(Qt.Key.Key_Shift, "")
pump(0.5)
check("a modifier key alone (start of the Explain shortcut) doesn't close the panel", dock.isVisible())
# A click in the panel's page (not in the chat box) gives the keyboard back to the review screen.
dock.view.setFocus(); pump(0.1)
js("(function(){document.activeElement && document.activeElement.blur(); return 1})()")
click(view_target(dock.view), QPoint(5, 5))
wait_until(focus_in_reviewer, 3)
check("clicking in the panel leaves the keyboard with the review screen", focus_in_reviewer(), QApplication.focusWidget())
check("clicking in the panel doesn't close it", dock.isVisible())
# A click into the chat box keeps the keyboard there, for a follow-up question.
dock.view.setFocus(); pump(0.1)
_r = js("(function(){var b=document.getElementById('prompt-textarea'); b.focus(); var r=b.getBoundingClientRect();"
       " return [Math.round(r.left+r.width/2), Math.round(r.top+r.height/2)]})()")
click(view_target(dock.view), QPoint(*_r))
pump(0.5)
check("clicking into the chat box keeps the keyboard there (follow-up questions)", not focus_in_reviewer()
      and dock.isVisible(), QApplication.focusWidget())
press_key(Qt.Key.Key_A, "a")
pump(0.5)
check("typing in the chat box doesn't close the panel", dock.isVisible())
js("(function(){var b=document.getElementById('prompt-textarea'); b.innerHTML=''; b.blur(); return 1})()")
reviewer_web.setFocus(); pump(0.2)
review_keys.clear()
press_key()
wait_until(lambda: not dock.isVisible(), 3)
check("the next key on the review screen closes the panel", not dock.isVisible())
check("and the review screen still has the keyboard", focus_in_reviewer(), QApplication.focusWidget())
check("Space still did its job (Anki's show-answer shortcut ran)", review_keys == ["Space"], review_keys)
# A phone remote types Space, 1, 2, 3, 4 into Anki: each is an Anki shortcut, so no plain key press ever arrives.
for _key, _name in ((Qt.Key.Key_1, "1"), (Qt.Key.Key_2, "2"), (Qt.Key.Key_3, "3"), (Qt.Key.Key_4, "4")):
    search(); mw.activateWindow(); reviewer_web.setFocus(); pump(0.2)
    review_keys.clear()
    press_key(_key, _name)
    wait_until(lambda: not dock.isVisible(), 3)
    check(f"answer key {_name} (as a remote sends it) closes the panel and still answers",
          not dock.isVisible() and review_keys == [_name], (dock.isVisible(), review_keys))
search()
check("Explain opens the panel again", dock.isVisible() and len(js("window.sent")) == 6, js("window.sent"))
click(view_target(reviewer_web))
wait_until(lambda: not dock.isVisible(), 3)
check("a click on the review screen closes the panel too", not dock.isVisible())
dock.show(); pump(0.3)
reviewer_web.setFocus(); press_key(); pump(0.6)
check("opened by hand (not by Explain), a key doesn't close it", dock.isVisible())
search()
sidebar._keeper.armed = True
dock.sender = "reading the card"   # as if that key was the Explain shortcut, starting a new Explain
reviewer_web.setFocus(); press_key(); pump(0.6)
check("a key that starts a new Explain doesn't close the panel", dock.isVisible())
dock.sender = None; sidebar._keeper.armed = False
config["sidebar_keep_open"] = True
search()
check("with Keep the sidebar open on, the keyboard still goes back to the review screen", focus_in_reviewer())
reviewer_web.setFocus(); press_key(); pump(0.6)
click(view_target(reviewer_web)); pump(0.6)
check("with Keep the sidebar open on, keys and clicks on the review screen leave it open", dock.isVisible())
config["sidebar_keep_open"] = "yes"
check("only a real true turns Keep the sidebar open on", sidebar.keep_open() is False)
config["sidebar_keep_open"] = False
# A click in the panel that selects text (to copy part of the answer) keeps the keyboard in the panel.
search()
dock.view.setFocus(); pump(0.1)
js("(function(){var p=document.createElement('p'); p.id='answer'; p.textContent='the answer to copy';"
   " document.body.appendChild(p); document.activeElement && document.activeElement.blur(); return 1})()")
click(view_target(dock.view), QPoint(5, 5))
# The page selects the text right after the click, as a drag-select would (before the panel looks, 50 ms on).
dock.view.page().runJavaScript("setTimeout(function(){var r=document.createRange();"
                               " r.selectNodeContents(document.getElementById('answer'));"
                               " var s=getSelection(); s.removeAllRanges(); s.addRange(r);}, 5)")
pump(0.6)
check("clicking to select text in the panel keeps the keyboard there (to copy it)", not focus_in_reviewer()
      and dock.isVisible(), QApplication.focusWidget())
js("(function(){getSelection().removeAllRanges(); var p=document.getElementById('answer'); p && p.remove();"
   " return 1})()")
# A key typed in another window (a dialog over Anki) doesn't close the panel.
from aqt.qt import QDialog as _Dialog
other = _Dialog(mw); other_box = QLineEdit(other); other.show(); other.activateWindow(); other_box.setFocus(); pump(0.2)
press_key(Qt.Key.Key_A, "a"); pump(0.6)
check("a key typed in another window doesn't close the panel", dock.isVisible(),
      (QApplication.focusWidget(), other.isActiveWindow()))
other.close(); other.deleteLater(); mw.activateWindow(); pump(0.2)
# Closing the panel by hand ends the watch: opened again by hand, a key doesn't close it.
check("still watching after Explain", sidebar._keeper.armed)
dock.hide(); pump(0.1)
check("closing the panel stops the watch", not sidebar._keeper.armed)
dock.show(); pump(0.2)
reviewer_web.setFocus(); press_key(); pump(0.6)
check("so a key after reopening it by hand leaves it open", dock.isVisible())
# The AI link in the top toolbar toggles the panel. Clicking the link puts the keyboard in Anki's top toolbar (a
# stand-in box here), so closing the panel must hand it to the review screen itself, not leave it in the toolbar.
from aqt.qt import QToolBar
_top_bar = QToolBar(mw); _toolbar_web = QLineEdit(_top_bar); _top_bar.addWidget(_toolbar_web); mw.addToolBar(_top_bar)
pump(0.1)
search()
check("armed after Explain, before the toolbar link", sidebar._keeper.armed and dock.isVisible())
_toolbar_web.setFocus(); pump(0.2)
check("(clicking the link: the top toolbar has the keyboard)", QApplication.focusWidget() is _toolbar_web,
      QApplication.focusWidget())
sidebar._toolbar_clicked(); pump(0.3)
check("the toolbar AI link closes the panel when it's open", not dock.isVisible())
check("and moves the keyboard from the top toolbar to the review screen", focus_in_reviewer(), QApplication.focusWidget())
check("and closing it that way stops the watch", not sidebar._keeper.armed)
_toolbar_web.setFocus(); pump(0.1)
sidebar._toolbar_clicked(); pump(0.3)
check("the toolbar AI link opens the panel when it's closed", dock.isVisible())
reviewer_web.setFocus(); press_key(); pump(0.6)
check("opened by the toolbar link (not by Explain), a key doesn't close it", dock.isVisible())
mw.state = "deckBrowser"
_toolbar_web.setFocus(); pump(0.1)
sidebar._toolbar_clicked(); pump(0.3)
check("away from the review screen the toolbar link still closes it", not dock.isVisible())
check("without pulling the keyboard to the (hidden) review screen", QApplication.focusWidget() is _toolbar_web,
      QApplication.focusWidget())
sidebar._toolbar_clicked(); pump(0.3)
check("and opens it again", dock.isVisible())
mw.state = "review"
mw.removeToolBar(_top_bar); _top_bar.deleteLater(); reviewer_web.setFocus(); pump(0.1)

print("explain: answering without a key or click (phone remote, another add-on, MCP) closes the panel too")
_moved_on = getattr(sidebar, "_review_moved_on", None)   # a FAIL, not a crash, without it
check("the answer being shown is watched",
      _moved_on is not None and _moved_on in gui_hooks.reviewer_did_show_answer._hooks)
check("a card being answered is watched",
      _moved_on is not None and _moved_on in gui_hooks.reviewer_did_answer_card._hooks)
_close_wait = sidebar.CLOSE_CHECK_MS / 1000 + 0.5
def _focus_in_dock():
    """As if the user had clicked into the panel: no key or click will reach the review screen."""
    dock.view.setFocus(); pump(0.1)
for _hook_name, _fire in [
        ("reviewer_did_answer_card", lambda: gui_hooks.reviewer_did_answer_card(mw.reviewer, mw.reviewer.card, 3)),
        ("reviewer_did_show_answer", lambda: gui_hooks.reviewer_did_show_answer(mw.reviewer.card))]:
    search()
    check(f"({_hook_name}) armed and open after Explain", sidebar._keeper.armed and dock.isVisible())
    _focus_in_dock()
    check(f"({_hook_name}) the keyboard is in the panel, not the review screen", not focus_in_reviewer(),
          QApplication.focusWidget())
    _fire()   # no key press, no click: Anki's reviewer was driven from code
    wait_until(lambda: not dock.isVisible(), _close_wait)
    check(f"{_hook_name} fired from code closes the panel within CLOSE_CHECK_MS", not dock.isVisible())
    check(f"... and stops the watch ({_hook_name})", not sidebar._keeper.armed)
    dock.show(); pump(0.2)
config["sidebar_keep_open"] = True
search()
_focus_in_dock()
gui_hooks.reviewer_did_answer_card(mw.reviewer, mw.reviewer.card, 3)
gui_hooks.reviewer_did_show_answer(mw.reviewer.card)
pump(_close_wait)
check("with Keep the sidebar open on, answering from code leaves it open", dock.isVisible())
config["sidebar_keep_open"] = False
sidebar._keeper.armed = False; sidebar._keeper.close_pending = False
dock.show(); pump(0.2)
check("(opened by hand: not watching)", not sidebar._keeper.armed and dock.isVisible())
gui_hooks.reviewer_did_answer_card(mw.reviewer, mw.reviewer.card, 3)
gui_hooks.reviewer_did_show_answer(mw.reviewer.card)
pump(_close_wait)
check("without an Explain, answering from code leaves an open panel alone", dock.isVisible())
search()
sidebar._keeper.armed = True
dock.sender = "reading the card"   # an Explain is in progress
gui_hooks.reviewer_did_answer_card(mw.reviewer, mw.reviewer.card, 3)
pump(_close_wait)
check("while an Explain is in progress, answering from code doesn't close the panel", dock.isVisible())
dock.sender = None; sidebar._keeper.armed = False; sidebar._keeper.close_pending = False
dock.show(); reviewer_web.setFocus(); pump(0.2)

print("explain: images wait for upload")
open_page(chat_page())
show_card('Name this: <img src="heart%20diagram.png"><img src="second.jpg">')
search()
sent = js("window.sent")
check("text and both images sent together after uploads finished",
      len(sent) == 1 and sent[0]["files"] == 2 and "Name this: [image 1] [image 2]" in sent[0]["text"], sent)

print("explain: page that leaves the paste to the browser")
open_page(chat_page(handle_paste="false"))
show_card("Plain box question")
search()
sent = js("window.sent")
check("native paste lands and is sent", len(sent) == 1 and "Plain box question" in sent[0]["text"], sent)

print("explain: Enter doesn't send, the send button does")
set_site("chatgpt", submit=["#send"])
open_page(chat_page(enter="false"))
show_card("Button-only site")
search(60)
sent = js("window.sent")
check("falls back to the site's send button", len(sent) == 1 and "Button-only site" in sent[0]["text"], sent)

print("explain: site changed, old selectors don't match")
set_site("claude", input=["#prompt-textarea", "div.old-class[contenteditable=true]"])
open_page(chat_page(boxid="nothing-here").replace("id=prompt-textarea", "id=brand-new-box"))
show_card("Renamed box question")
search()
sent = js("window.sent")
check("the likely message box is found anyway and the card sent",
      len(sent) == 1 and "Renamed box question" in sent[0]["text"], sent)
picked = {}
dock.run_js("window.__aic.candidates()", lambda r: picked.update(r))
wait_until(lambda: picked)
check("the site check can suggest a selector for it",
      (picked.get("guess") or {}).get("suggested") == "#brand-new-box", picked)

print("explain: not signed in (no chat box)")
set_site("gemini")
open_page("<html><body><h1>Welcome</h1></body></html>")
sidebar.FIND_TRIES = 3
search()
check("explains to sign in", "sign in" in dock.status.text().lower() and "Gemini" in dock.status.text(),
      dock.status.text())
check("a failed Explain doesn't start watching for the next key", not sidebar._keeper.armed)
check("and still gives the keyboard back to the review screen (it was in the page while looking for the box)",
      focus_in_reviewer(), QApplication.focusWidget())
review_keys.clear()
press_key(Qt.Key.Key_3, "3"); pump(0.3)
check("so 3 (as a remote sends it) still reaches Anki", review_keys == ["3"], review_keys)
reviewer_web.setFocus(); press_key(); pump(0.6)
check("so the panel stays open to show what went wrong", dock.isVisible())

print("explain: stops on a page that isn't the user's own chat, and gives the keyboard back to Anki")
# Someone else's shared chat on the chat site, its message box focused in the page (as ChatGPT's own page does):
# Explain focuses the page before it notices and stops, so without handing the keyboard back, Anki's review keys
# (Space, 1-4, what a phone remote types) would go into the chat page's box and Anki would do nothing.
set_site("chatgpt")
mw.activateWindow()
open_page(chat_page(), "https://chatgpt.com/share/abc")
dock.view.setFocus(); pump(0.1)
js("(document.getElementById('prompt-textarea').focus(), 1)")
reviewer_web.setFocus(); pump(0.1)
show_card("Someone else's chat question")
dock.say("")
search()
check("(the stand-in chat page is still at the shared-chat address)",
      dock.view.url().toString() == "https://chatgpt.com/share/abc", dock.view.url().toString())
check("the error is shown", "isn't one of your own ChatGPT chats" in dock.status.text()
      and dock.status.styleSheet().find("#c0392b") >= 0, (dock.status.text(), dock.status.styleSheet()))
check("nothing was put into or sent from the page", js("window.pastes") == 0 and js("window.sent") == [],
      (js("window.pastes"), js("window.sent")))
check("the keyboard is back on the review screen, not in the chat page", focus_in_reviewer(), QApplication.focusWidget())
review_keys.clear()
press_key(Qt.Key.Key_Space, " "); pump(0.3)
press_key(Qt.Key.Key_3, "3"); pump(0.3)
check("Space and 3 (as a remote sends them) reach Anki's review shortcuts", review_keys == ["Space", "3"], review_keys)
check("and nothing was typed into the chat page's box",
      js("document.getElementById('prompt-textarea').innerText.trim()") == "",
      js("document.getElementById('prompt-textarea').innerText"))
check("the panel stays open with the message in view", dock.isVisible() and dock.status.isVisible()
      and "isn't one of your own" in dock.status.text())
check("a failed Explain on someone else's page doesn't start watching for the next key", not sidebar._keeper.armed)


# ---------------------------------------------------------------- the deck list's 🗂️ sends the deck, panel closed

print("deck list: when Anki is connected to the sidebar's AI, 🗂️ sends the deck to it without opening the panel")
_setup_mod = sys.modules["claude_anki_mcp.setup"]; _remote_mod = sys.modules["claude_anki_mcp.remote"]
_saved_client, _saved_apps = _setup_mod._client, _remote_mod.connected_apps
_approved = [{"client_id": "c1", "name": "Claude", "since": 0}]
_remote_mod.connected_apps = lambda: list(_approved)
config["remote_access"] = True
_setup_mod._client = types.SimpleNamespace(status="online", connected_at=None, error="")
set_site("claude")
check("connected: remote access online and the sidebar's AI (Claude) approved", sidebar.connected_ai() == "Claude",
      sidebar.connected_ai())
set_site("chatgpt")
check("not connected when the sidebar's AI (ChatGPT) isn't one of the approved apps", sidebar.connected_ai() is None)
_approved.append({"client_id": "c2", "name": "ChatGPT", "since": 0})
check("connected once ChatGPT is approved too", sidebar.connected_ai() == "ChatGPT")
set_site("gemini")
check("never Gemini (it can't use connectors)", sidebar.connected_ai() is None)
set_site("claude")
_setup_mod._client.status = "connecting"
check("not connected while remote access is still connecting", sidebar.connected_ai() is None)
_setup_mod._client.status = "online"; config["remote_access"] = False
check("not connected with remote access off", sidebar.connected_ai() is None)
config["remote_access"] = True
check("the message is the deck's full name, then the request, word for word",
      sidebar.deck_message("Med::Pharm::Cardio") ==
      'Deck name: Med::Pharm::Cardio\n\nLook at the provided anki deck based on the name.\n\n'
      'Pull data from just the first 2 fields.\n\nOrganize conceptually into subdecks of around 15-25 cards and '
      'order the subdecks so that they conceptually build on each other. Only pull the text field and the text in '
      'the "extra" field.', sidebar.deck_message("Med::Pharm::Cardio"))

# The panel is closed, Anki has the keyboard on the deck list.
mw.state = "deckBrowser"
dock.hide(); pump(0.2)
open_page(chat_page(model="Opus 5.6"))
mw.activateWindow(); reviewer_web.setFocus(); pump(0.2)
_shown = []
dock.visibilityChanged.connect(lambda v: v and _shown.append(1))
def own_clipboard():
    m = QMimeData(); m.setText("the user's own clipboard"); QApplication.clipboard().setMimeData(m)
own_clipboard()
def quiet(text, timeout=40):
    res = {}
    sidebar.send_quietly(text, lambda sent, why: res.update(sent=sent, why=why))
    wait_until(lambda: res, timeout)
    pump(0.2)
    return res
res = quiet(sidebar.deck_message("Med::Pharm"))
sent = js("window.sent")
check("sent once, the deck's name first, then the request", res.get("sent") is True and len(sent) == 1
      and sent[0]["text"].startswith("Deck name: Med::Pharm") and "subdecks of around 15-25 cards" in sent[0]["text"]
      and '"extra" field.' in sent[0]["text"], (res, sent))
check("the panel never opened", not _shown and not dock.isVisible(), _shown)
check("the page went back into the (closed) panel afterwards", dock.holder is None
      and dock.view.parent() is dock.widget(), (dock.holder, dock.view.parent()))
check("the user's clipboard wasn't touched", QApplication.clipboard().text() == "the user's own clipboard",
      QApplication.clipboard().text())
check("Anki kept the keyboard", focus_in_reviewer() and mw.isActiveWindow(), QApplication.focusWidget())
check("nothing armed to close the panel at the next key", not sidebar._keeper.armed)
check("no status left in the panel for next time", dock.status.text() == "", dock.status.text())
dock.show(); pump(0.4)
check("opening the panel afterwards shows the chat with the answer (page in the panel, full size)",
      dock.view.isVisible() and (js("window.innerWidth") or 0) > 100 and len(js("window.sent")) == 1,
      (dock.view.isVisible(), js("window.innerWidth")))
dock.hide(); pump(0.2)
_shown.clear()

print("deck list: a draft in the box is never sent along")
open_page(chat_page(model="Opus 5.6"))
js("(document.getElementById('prompt-textarea').innerText = 'my own draft', 1)")
res = quiet(sidebar.deck_message("Med::Pharm"))
check("not sent, and says why", res.get("sent") is False and "already has text" in res.get("why", "")
      and js("window.sent") == [], res)
check("the draft is left as it was", js("document.getElementById('prompt-textarea').innerText.trim()") == "my own draft")
check("the page went back into the panel after a failure too", dock.holder is None and not dock.isVisible())

print("deck list: a site where Enter doesn't send uses the send button")
set_site("claude", submit=["#send"])
open_page(chat_page(enter="false", model="Opus 5.6"))
res = quiet(sidebar.deck_message("Med::Pharm"), 60)
sent = js("window.sent")
check("sent with the send button", res.get("sent") is True and len(sent) == 1 and "Deck name: Med::Pharm" in sent[0]["text"],
      (res, sent))

print("deck list: not signed in")
open_page("<html><body><h1>Welcome</h1></body></html>")
res = quiet(sidebar.deck_message("Med::Pharm"))
check("not sent, and says to sign in to Claude in the AI sidebar", res.get("sent") is False
      and "sign in to Claude in the AI sidebar" in res.get("why", ""), res)
check("the panel still didn't open", not dock.isVisible() and not _shown)

print("deck list: busy with an Explain")
dock.sender = "reading the card"
res = quiet("x", 2)
check("waits its turn: not sent, says the sidebar is busy", res == {"sent": False,
      "why": "the AI sidebar is busy with another message."}, res)
dock.sender = None

print("deck list: opening the panel while it's sending")
open_page(chat_page(model="Opus 5.6"))
res = {}
sidebar.send_quietly(sidebar.deck_message("Med::Pharm"), lambda sent, why: res.update(sent=sent, why=why))
pump(0.05)
dock.show()
wait_until(lambda: res, 40); pump(0.2)
check("still sent once", res.get("sent") is True and len(js("window.sent")) == 1, (res, js("window.sent")))
check("and the page is in the open panel", dock.isVisible() and dock.holder is None and dock.view.parent() is dock.widget()
      and dock.view.isVisible())
dock.hide(); pump(0.2)

print("deck list: on Claude it picks Haiku first (fewest tokens; free, where Opus isn't), and sends nothing on Opus")
dock.hide(); pump(0.2)
_report = sidebar.MODEL_REPORT
def model_run(**page):
    if os.path.exists(_report):
        os.remove(_report)
    open_page(chat_page(**page))
    res = quiet(sidebar.deck_message("Med::Pharm"))
    return res, js("window.sent"), js("window.picked")
res, sent, picked = model_run(model="Opus 5.6")
check("an Opus chat: Haiku is picked in the model menu (a Base UI pop-up, like claude.ai), then it's sent",
      res.get("sent") is True and len(sent) == 1 and picked == ["Haiku 5.5"] and res.get("why") == "Haiku", (res, picked))
check("... the menu is closed again and the panel stayed closed",
      js("document.querySelectorAll('[role=menu]').length") == 0 and not dock.isVisible())
check("... and the page went back to the panel's width afterwards", dock.holder is None)
res, sent, picked = model_run(model="Haiku 5.5")
check("already on Haiku: sent without touching the menu", res.get("sent") is True and len(sent) == 1
      and js("window.menuOpens") == 0 and picked == [], (res, picked))
res, sent, picked = model_run(model="Sonnet 5.6")
check("on Sonnet with Haiku offered: switches to Haiku", res.get("sent") is True and picked == ["Haiku 5.5"], (res, picked))
res, sent, picked = model_run(model="Opus 5.6", items=["Opus 5.6", "Sonnet 5.6", "More models"], more=["Opus 4.1", "Haiku 4.5"])
check("Haiku only under More models: found there before settling for Sonnet", res.get("sent") is True
      and picked == ["Haiku 4.5"], (res, picked))
res, sent, picked = model_run(model="Opus 5.6", items=["Opus 5.6", "Sonnet 5.6", "More models"], more=["Opus 4.1"])
check("no Haiku anywhere: Sonnet (also free) is picked, and the note says Sonnet", res.get("sent") is True
      and picked == ["Sonnet 5.6"] and res.get("why") == "Sonnet", (res, picked))
res, sent, picked = model_run(model="Opus 5.6", locked=["Haiku 5.5"], disabled=["Sonnet 5.6"], more=["Opus 4.1"])
check("Haiku asks to upgrade and Sonnet is greyed out: nothing sent, says why, no upgrade row pressed",
      res.get("sent") is False and sent == [] and picked == [] and not js("window.upsell")
      and "Haiku and Sonnet aren't in Claude's model menu" in res.get("why", ""), (res, picked))
check("... the menu is closed", js("document.querySelectorAll('[role=menu]').length") == 0)
_rep = open(_report, encoding="utf-8").read() if os.path.exists(_report) else ""
check("... and what the page showed is saved for a fix (the button and the menu's rows, not the chat)",
      "aren't in Claude's model menu" in _rep and "ModelSelector" in _rep and "Haiku 5.5" in _rep
      and "Deck name" not in _rep, _rep[:300])
res, sent, picked = model_run(model="Opus 5.6", stuck=True)
check("the page doesn't switch after the pick: nothing sent, says it stayed on Opus",
      res.get("sent") is False and sent == [] and "stayed on Opus 5.6" in res.get("why", ""), res)
check("... and the text never went into the box", js("document.getElementById('prompt-textarea').innerText.trim()") == "")
res, sent, picked = model_run()
check("no model menu on the page: nothing sent, says so, rather than going on an unknown model",
      res.get("sent") is False and sent == [] and "Couldn't find Claude's model menu to pick Haiku" in res.get("why", ""), res)
check("... with a report of the page's buttons for a fix", os.path.exists(_report) and '"buttons"' in open(_report).read())
check("the page went back into the closed panel after that too", dock.holder is None and not dock.isVisible())
for how in ("pointerdown", "keyboard", "toggle"):
    res, sent, picked = model_run(model="Opus 5.6", open=how)
    check(f"a menu that opens on {how} (the mouse press didn't do it): opened another way, Haiku picked, sent",
          res.get("sent") is True and picked == ["Haiku 5.5"], (how, res, picked))
res, sent, picked = model_run(model="Opus 5.6", narrow=True)
check("a button that hides the name in a narrow window: the page works wide while parked, so it's found",
      res.get("sent") is True and picked == ["Haiku 5.5"], (res, picked))
res, sent, picked = model_run(model="Opus 5.6", confirm=True)
check("a \"Switch model?\" question after the pick: confirmed, then sent on Haiku", res.get("sent") is True
      and picked == ["Haiku 5.5"] and js("document.querySelectorAll('[role=alertdialog]').length") == 0, (res, picked))
open_page(chat_page(model="Opus 5.6").replace('data-cds="ModelSelector"', 'data-x=1').replace('aria-haspopup="menu" aria-expanded="false" ', ''))
res = quiet(sidebar.deck_message("Med::Pharm"))
check("a plain button that only reads Opus (no menu) is never pressed, and nothing is sent", res.get("sent") is False
      and js("window.menuOpens") == 0 and js("window.sent") == [], res)
open_page(chat_page(model="Opus 5.6") + '<button aria-haspopup=menu style="position:absolute;bottom:100px;width:90px;height:20px" '
          'onpointerdown="window.wrong=1" onclick="window.wrong=1">Share chat</button>')
res = quiet(sidebar.deck_message("Med::Pharm"))
check("only the model button is pressed, never another menu button", res.get("sent") is True and not js("window.wrong"), res)
set_site("chatgpt"); _approved.append({"client_id": "c2", "name": "ChatGPT", "since": 0})
open_page(chat_page(model="GPT-5"))
res = quiet(sidebar.deck_message("Med::Pharm"))
check("ChatGPT: no model step (the setting is Claude's only), sent as before", res.get("sent") is True
      and js("window.menuOpens") == 0 and res.get("why") == "", res)
_approved.pop(); set_site("claude")
check("Claude's deck sort wants Haiku, then Sonnet; no other site has one",
      sidebar_sites.DECK_MODEL == {"claude": ("Haiku", "Sonnet")})
check("the shipped Claude selectors find the live page's model button", '[data-cds="ModelSelector"]'
      in sidebar.sites()["sites"]["claude"].get("model_button", []))
if os.path.exists(_report):
    os.remove(_report)

print("explain: on Claude it picks Sonnet first (quick, cheaper than Opus), and still sends if it can't")
check("Explain wants Sonnet on Claude; no other site has a model step",
      sidebar_sites.EXPLAIN_MODEL == {"claude": ("Sonnet",)} and config.get("sidebar_explain_model") == "Sonnet"
      and sidebar.explain_model("claude") == ("Sonnet",) and sidebar.explain_model("chatgpt") == ()
      and sidebar.explain_model("gemini") == ())
config["sidebar_explain_model"] = "Haiku"
check("sidebar_explain_model picks another", sidebar.explain_model("claude") == ("Haiku",))
config["sidebar_explain_model"] = ""
check("... and empty leaves the chat's model alone", sidebar.explain_model("claude") == ())
config["sidebar_explain_model"] = "<script>"
check("... and nonsense isn't used", sidebar.explain_model("claude") == ())
config.pop("sidebar_explain_model")
check("missing from the config: Sonnet", sidebar.explain_model("claude") == ("Sonnet",))
config["sidebar_explain_model"] = "Sonnet"
_saved_state = mw.state
mw.state = "review"
show_card("<div>What does the mitral valve prevent?</div>")
dock.show(); pump(0.3)
def explain_run(**page):
    if os.path.exists(_report):
        os.remove(_report)
    dock.explain_model_done = ""
    open_page(chat_page(**page))
    zooms = []
    _set = dock.view.setZoomFactor
    dock.view.setZoomFactor = lambda z: (zooms.append(z), _set(z))
    t0 = time.time()
    search()
    dock.view.setZoomFactor = _set
    return js("window.sent"), js("window.picked"), time.time() - t0, zooms
sent, picked, took, zooms = explain_run(model="Opus 5.6")
check("an Opus chat: Sonnet is picked, then the card is sent, once", len(sent) == 1 and picked == ["Sonnet 5.6"]
      and sent[0]["text"].startswith(sidebar.DEFAULT_PROMPT.splitlines()[0]), (sent, picked, dock.status.text()))
check("... nothing is said about the model when it worked", "model" not in dock.status.text(), dock.status.text())
check("... the menu is closed again", js("document.querySelectorAll('[role=menu]').length") == 0)
sent, picked, took, zooms = explain_run(model="Opus 5.6", narrow=True)
check("a button that hides the name in a narrow panel: the page is zoomed out to pick, then put back",
      len(sent) == 1 and picked == ["Sonnet 5.6"] and len(zooms) == 2 and zooms[0] < 1 and zooms[-1] == 1,
      (sent, picked, zooms))
check("... and the page is at its own zoom afterwards", dock.view.zoomFactor() == 1)
sent, picked, took, zooms = explain_run(model="Sonnet 5.6")
check("already on Sonnet: sent without touching the menu", len(sent) == 1 and js("window.menuOpens") == 0
      and picked == [], (sent, picked))
open_page(chat_page(model="Opus 5.6"))
search()
check("the next Explain in this session doesn't look at the model again (fast; your own pick is left alone)",
      len(js("window.sent")) == 1 and js("window.menuOpens") == 0 and js("window.picked") == [])
sent, picked, took, zooms = explain_run(model="Opus 5.6", locked=["Sonnet 5.6"], more=["Opus 4.1"])
check("Sonnet asks to upgrade: no upgrade row pressed, and the card still goes, on the chat's model",
      len(sent) == 1 and picked == [] and not js("window.upsell"), (sent, picked))
check("... the panel says why, as a note rather than an error",
      "Sonnet isn't in Claude's model menu" in dock.status.text() and "model the chat was on" in dock.status.text()
      and "c0392b" not in dock.status.styleSheet(), dock.status.text())
check("... what the page showed is saved for a fix", os.path.exists(_report))
sent, picked, took, zooms = explain_run()
check("no model menu on the page: the card still goes", len(sent) == 1 and "Couldn't find Claude's model menu"
      in dock.status.text(), dock.status.text())
sent, picked, took, zooms = explain_run(model="Opus 5.6", confirm=True)
check("a \"Switch model?\" question: confirmed, then the card goes on Sonnet", len(sent) == 1 and picked == ["Sonnet 5.6"]
      and js("document.querySelectorAll('[role=alertdialog]').length") == 0, (sent, picked))
config["sidebar_explain_model"] = ""
sent, picked, took, zooms = explain_run(model="Opus 5.6")
check("sidebar_explain_model empty: the chat's model is left alone", len(sent) == 1 and js("window.menuOpens") == 0)
config["sidebar_explain_model"] = "Sonnet"
set_site("chatgpt")
sent, picked, took, zooms = explain_run(model="GPT-5")
check("ChatGPT: no model step", len(sent) == 1 and js("window.menuOpens") == 0)
dock.explain_model_done = "claude"
set_site("claude")
check("switching AI forgets the pick: Claude gets its model picked again", dock.explain_model_done == "")
sent, picked, took, zooms = explain_run(narrow=True)
check("a pick that fails in a narrow panel still puts the zoom back and sends",
      len(sent) == 1 and dock.view.zoomFactor() == 1 and (not zooms or zooms[-1] == 1), (sent, zooms))
set_site("claude")
dock.explain_model_done = "claude"
open_page(chat_page(model="Opus 5.6"))
res = quiet(sidebar.deck_message("Med::Pharm"))
check("a deck sort (which leaves the chat on Haiku) makes the next Explain pick Sonnet again",
      res.get("sent") is True and dock.explain_model_done == "")
dock.hide(); pump(0.2)
mw.state = _saved_state

print("deck list: the 🗂️ button")
deck_actions = load("deck_actions")
from aqt.deckbrowser import DeckBrowser
import aqt.utils as _aqt_utils
_tips = []
_saved_tooltip = _aqt_utils.tooltip
_aqt_utils.tooltip = lambda msg, *a, **k: _tips.append(msg)
_saved_decks = getattr(mw.col, "decks", None)
mw.col.decks = types.SimpleNamespace(name_if_exists=lambda did: {7: "Med::<Pharm>"}.get(did))
browser = DeckBrowser.__new__(DeckBrowser)
ask = lambda: deck_actions._on_js_message((False, None), deck_actions.AI_QUERY, browser)
check("connected: the deck list's bar is told to show the 🗂️ button for Claude", ask() == (True, "Claude"), ask())
check("there's no copy-the-deck-name button any more", "Copy the full deck name" not in deck_actions.deck_js()
      and "copy" not in [b[0] for b in deck_actions.buttons()] and deck_actions.parse("aiconnector:deck:copy:7") is None)
open_page(chat_page(model="Opus 5.6"))
own_clipboard()
handled = deck_actions._on_js_message((False, None), "aiconnector:deck:send:7", browser)
wait_until(lambda: any("Sent" in t for t in _tips), 40); pump(0.2)
sent = js("window.sent")
check("clicking it sends the deck's full name to Claude", handled == (True, None) and len(sent) == 1
      and sent[0]["text"].startswith("Deck name: Med::<Pharm>"), (handled, sent))
check("... says so (deck name escaped in the note), and leaves the clipboard alone",
      any("Sent Med::&lt;Pharm&gt; to Claude (Haiku)" in t for t in _tips)
      and QApplication.clipboard().text() == "the user's own clipboard", (_tips, QApplication.clipboard().text()))
check("... without opening the panel", not dock.isVisible())
_tips.clear()
open_page("<html><body><h1>Welcome</h1></body></html>")
deck_actions._on_js_message((False, None), "aiconnector:deck:send:7", browser)
wait_until(lambda: any("wasn't sent" in t for t in _tips), 40)
check("when it can't be sent, the note says why, and nothing is copied",
      any("wasn't sent to Claude" in t and "sign in" in t for t in _tips)
      and QApplication.clipboard().text() == "the user's own clipboard", (_tips, QApplication.clipboard().text()))
_tips.clear()
check("... and a failure that isn't about the model doesn't point at the model report",
      not any("model_menu_report" in t for t in _tips), _tips)
_tips.clear()
open_page(chat_page(model="Opus 5.6", stuck=True))
deck_actions._on_js_message((False, None), "aiconnector:deck:send:7", browser)
wait_until(lambda: any("wasn't sent" in t for t in _tips), 60)
check("a model pick that fails: the note says why and where the page's report is",
      any("wasn't sent to Claude" in t and "stayed on Opus 5.6" in t
          and "user_files/model_menu_report.txt" in t for t in _tips)
      and js("window.sent") == [], _tips)
_tips.clear()
set_site("chatgpt"); _approved.append({"client_id": "c2", "name": "ChatGPT", "since": 0})
open_page(chat_page(model="GPT-5"))
deck_actions.send_deck("Med::<Pharm>", "ChatGPT")
wait_until(lambda: any("Sent" in t for t in _tips), 40); pump(0.2)
check("a site with no model step: the note names no model (no empty brackets)",
      any("Sent Med::&lt;Pharm&gt; to ChatGPT. Open" in t for t in _tips) and not any("()" in t for t in _tips), _tips)
_approved.pop(); set_site("claude")
_tips.clear()
if os.path.exists(_report):
    os.remove(_report)
_setup_mod._client.status = "error"
check("not connected: the bar is told there's no AI, so no 🗂️ button", ask() == (True, ""), ask())
set_site("chatgpt"); _approved[:] = [{"client_id": "c1", "name": "Claude", "since": 0}]; _setup_mod._client.status = "online"
check("connected, but to an AI other than the sidebar's: no 🗂️ button either", ask() == (True, ""), ask())
set_site("claude")
open_page(chat_page(model="Opus 5.6"))
_setup_mod._client.status = "error"
deck_actions._on_js_message((False, None), "aiconnector:deck:send:7", browser)
pump(0.5)
check("a click after the connection dropped (bar still showing) sends nothing and says so",
      js("window.sent") == [] and len(_tips) == 1 and "isn't connected" in _tips[0], (_tips, js("window.sent")))
set_site("claude"); _setup_mod._client.status = "online"; _tips.clear()
open_page(chat_page(model="Opus 5.6"))
_names = {7: "Med::Pharm (renamed)"}
mw.col.decks = types.SimpleNamespace(name_if_exists=lambda did: _names.get(did))
deck_actions._on_js_message((False, None), "aiconnector:deck:send:7", browser)
wait_until(lambda: any("Sent" in t for t in _tips), 40); pump(0.2)
check("the deck's name is looked up fresh at the click (renamed after the list was drawn: the new name goes)",
      (js("window.sent") or [{}])[0].get("text", "").startswith("Deck name: Med::Pharm (renamed)"), js("window.sent"))
_names.clear(); _tips.clear()
deck_actions._on_js_message((False, None), "aiconnector:deck:send:7", browser)
pump(0.3)
check("a deck deleted after the list was drawn: nothing sent, says so", _tips == ["That deck no longer exists."]
      and len(js("window.sent")) == 1, _tips)
mw.state = "review"

config["remote_access"] = False
_aqt_utils.tooltip = _saved_tooltip
if _saved_decks is None:
    del mw.col.decks
else:
    mw.col.decks = _saved_decks
_setup_mod._client, _remote_mod.connected_apps = _saved_client, _saved_apps
sidebar._sites = sidebar_sites.load()
mw.state = "review"
dock.show(); pump(0.2)


# ---------------------------------------------------------------- signing in safely

print("signing in: only the AI and its official sign-in pages, ever")
allowed = sidebar_sites.allowed_in_panel
for url, key, want in [
        ("https://chatgpt.com/c/123", "chatgpt", True), ("https://auth.openai.com/log-in", "chatgpt", True),
        ("https://accounts.google.com/signin", "chatgpt", True), ("https://appleid.apple.com/auth", "claude", True),
        ("https://claude.ai/login", "claude", True), ("https://accounts.google.de/x", "gemini", True),
        ("https://gemini.google.com/app", "gemini", True),
        ("http://accounts.google.com/signin", "gemini", False),          # not https
        ("https://sites.google.com/view/fake-login", "gemini", False),   # anyone can publish here
        ("https://docs.google.com/forms/d/x", "gemini", False),
        ("https://accounts.google.com.evil.example/", "gemini", False),  # look-alike
        ("https://claude.ai.evil.example/login", "claude", False),
        ("https://user:pw@claude.ai/", "claude", False),
        ("https://login.live.com/", "claude", False),                    # not one of Claude's sign-ins
        ("https://claude.ai/", "chatgpt", False),                        # another AI's site
        ("javascript:alert(1)", "claude", False), ("file:///etc/passwd", "claude", False)]:
    check(f"{'shows' if want else 'keeps out'} {url} ({key})", allowed(url, key) is want)
check("the chat page counts as the chat page", sidebar_sites.is_chat_page("https://claude.ai/new", "claude"))
check("a sign-in page doesn't", not sidebar_sites.is_chat_page("https://accounts.google.com/", "claude"))

print("signing in: a link to any other page opens in the user's own browser")
opened = []
from aqt.qt import QDesktopServices
QDesktopServices.openUrl = staticmethod(lambda url: opened.append(url.toString()) or True)
set_site("claude")
open_page(chat_page())
dock.view.page().runJavaScript("location.href = 'https://claude-login.example/phish'")
wait_until(lambda: opened, 5); pump(0.5)
check("look-alike page opened outside, not in the panel",
      opened == ["https://claude-login.example/phish"] and dock.on_chat_page(), (opened, dock.view.url().toString()))
dock.view.page().runJavaScript("window.open('https://example.com/popup-no-click', '_blank')")
pump(1.0)
check("a page can't open windows without a click", "https://example.com/popup-no-click" not in opened, opened)
open_page(chat_page() + "<a id=lnk target=_blank href='https://example.com/article' "
          "style='position:absolute;top:20px;left:20px;font-size:30px'>article</a>")
from PyQt6.QtTest import QTest
from aqt.qt import QPoint
QTest.mouseClick(dock.view.focusProxy(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(40, 35))
wait_until(lambda: "https://example.com/article" in opened, 5)
check("links the user clicks that open a new tab go to the user's browser",
      opened[-1:] == ["https://example.com/article"] and dock.on_chat_page(), opened)

print("signing in: the sign-in window works like a normal browser's (as in AnkiTerminator)")
check("the browser keeps its own name (passing as plain Chrome broke Google sign-in)",
      "QtWebEngine" in dock.profile.httpUserAgent(), dock.profile.httpUserAgent())
before = {id(w) for w in QApplication.topLevelWidgets()}
login = "https://claude.ai/login"
open_page("<button id=g onclick=\"window.open('https://accounts.google.com/gsi/select?code=secret','g',"
          "'popup,width=500,height=600')\" style='position:absolute;top:20px;left:20px;font-size:30px'>Google</button>",
          login)
QTest.mouseClick(dock.view.focusProxy(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(40, 35))
popups = lambda: [w for w in QApplication.topLevelWidgets()
                  if id(w) not in before and isinstance(w, QDialog) and w.isVisible()]
wait_until(popups, 10)
check("a Google sign-in window from a click opens", len(popups()) == 1, popups())
if popups():
    from aqt.qt import QWebEngineView as _View, QLabel as _Label
    win = popups()[0]
    wpage = win.findChild(_View).page()
    bar = lambda: " ".join(l.text() for l in win.findChildren(_Label) if l.isVisible())
    wait_until(lambda: "accounts.google.com" in bar(), 10)
    check("its address bar shows the sign-in page with a lock", "\U0001F512" in bar() and "accounts.google.com" in bar(),
          bar())
    opened.clear()
    wpage.runJavaScript("location.href = 'https://idp.example-university.edu/login'")
    wait_until(lambda: "Blocked" in bar(), 8); pump(0.5)
    check("a page not on the list is blocked, and the window stays open and names it",
          win.isVisible() and "idp.example-university.edu" in bar() and "Blocked" in bar(), bar())
    check("the sidebar names the blocked page too, so it can be added to the list",
          "idp.example-university.edu" in dock.status.text() and "list" in dock.status.text(), dock.status.text())
    check("a blocked page in the sign-in window doesn't open in the user's browser either", not opened, opened)
    # Qt may already report a blank address after the refused page (and then a navigation to about:blank changes
    # nothing), so go to an allowed page first: the blank page below is then always a real change of address.
    wpage.runJavaScript("location.href = 'https://accounts.google.com/gsi/select?code=secret'")
    wait_until(lambda: "accounts.google.com" in bar() and "Blocked" not in bar(), 8)
    wpage.runJavaScript("location.href = 'about:blank'")
    wait_until(lambda: "Blank page" in bar(), 8)
    check("a blank page keeps the window open, with a warning not to type there",
          win.isVisible() and "Don't type" in bar(), bar())
    wpage.windowCloseRequested.emit()  # what the page's window.close() sends
    wait_until(lambda: not popups(), 5)
    check("when the page closes its window, it closes", not popups())
    wait_until(lambda: "still isn't signed in" in dock.status.text(), 8)
    check("still not signed in a moment later: the sidebar says so, with the steps and no query",
          "still isn't signed in" in dock.status.text() and "Steps: https://accounts.google.com/gsi/select" in
          dock.status.text() and "secret" not in dock.status.text(), dock.status.text())
    open_page(chat_page())
    wait_until(lambda: not dock.status.isVisible(), 5)
    check("the note goes away once the chat page is reached", not dock.status.isVisible(), dock.status.text())

print("signing in: the real address is shown while signing in, hidden on the chat")
open_page("<html><body><form><input type=email><input type=password></form></body></html>",
          "https://accounts.google.com/signin")
check("sign-in page shows its address with a lock",
      dock.address.isVisible() and "accounts.google.com" in dock.address.text(), dock.address.text())
before_clip = QApplication.clipboard().text()
search()
check("Explain does nothing on a sign-in page", js("window.pastes === undefined") is True
      and "signing in" in dock.status.text().lower(), dock.status.text())
check("clipboard untouched", QApplication.clipboard().text() == before_clip)
got = {}
dock.view.page().runJavaScript(sidebar._paste_js() + "\nwindow.__aic.focus(['input'])",
                               lambda r: got.update(json.loads(r)))
wait_until(lambda: got)
check("the paste script itself refuses any page with a password box", got.get("found") is False, got)
open_page(chat_page())
check("address hidden again on the chat page", not dock.address.isVisible())

print("signing in: what pages in the panel can't do")
secret = QMimeData(); secret.setText("my-password-123")
QApplication.clipboard().setMimeData(secret)
res = {}
dock.view.page().runJavaScript("""
  navigator.clipboard.readText().then(t => window.__r = 'read:' + t, e => window.__r = 'denied');
  document.execCommand('paste') ? 'pasted' : 'no';""", lambda r: res.update(execPaste=r))
wait_until(lambda: "execPaste" in res, 5); pump(1.0)
check("can't read the clipboard", js("window.__r") == "denied", js("window.__r"))
check("can't paste by script", res.get("execPaste") == "no" and "my-password" not in str(js("document.body.innerText")))
perm = {}
dock.view.page().runJavaScript("navigator.mediaDevices && navigator.mediaDevices.getUserMedia({audio:true})"
                               ".then(() => window.__m = 'yes', () => window.__m = 'denied'); 1", lambda r: None)
pump(1.5)
check("can't use the microphone", js("window.__m") in ("denied", None), js("window.__m"))
folder = os.path.join(sidebar._user_files(), "sidebar_browser")
check("sign-in kept in a folder only this account can open", os.stat(folder).st_mode & 0o077 == 0,
      oct(os.stat(folder).st_mode))
check("own browser profile, apart from Anki's", dock.profile.storageName() == "AIConnectorSidebar"
      and not dock.profile.isOffTheRecord())


# ---------------------------------------------------------------- the shortcut

print("shortcut")
import re as _re
import aqt as _aqt_pkg
anki_dirs = [os.path.dirname(_aqt_pkg.__file__)]
anki_dirs += [os.path.join(p, "_aqt") for p in sys.path if os.path.isdir(os.path.join(p, "_aqt"))]
used = set()
for base in anki_dirs:
    for dirpath, _dirs, names in os.walk(base):
        for n in names:
            if n.endswith((".py", ".js")):
                text_ = open(os.path.join(dirpath, n), encoding="utf-8", errors="ignore").read()
                used |= {m.replace("Control", "Ctrl").lower() for m in
                         _re.findall(r"(?:Ctrl|Control)\+Shift\+[A-Za-z0-9]+", text_)}
check("Anki's shortcuts were found to compare against", "ctrl+shift+p" in used and "ctrl+shift+s" in used, used)
check(f"{sidebar.DEFAULT_SHORTCUT} isn't used anywhere in Anki", sidebar.DEFAULT_SHORTCUT.lower() not in used,
      sorted(used))
from aqt.qt import QAction
clash = QAction("Another add-on", mw); clash.setShortcut("Ctrl+Shift+K"); mw.addAction(clash)
sidebar.apply_config()
check("if another add-on already uses it, Explain leaves it alone",
      sidebar._menu_actions["send"].shortcut().isEmpty())
mw.removeAction(clash); clash.setParent(None)
sidebar.apply_config()
check("and takes it back once free", sidebar._menu_actions["send"].shortcut().toString() == "Ctrl+Shift+K")
check(f"To Step Deck's {sidebar.DEFAULT_STEP_SHORTCUT} isn't used anywhere in Anki",
      sidebar.DEFAULT_STEP_SHORTCUT.lower() not in used, sorted(used))
check("the two shortcuts differ", sidebar.DEFAULT_STEP_SHORTCUT != sidebar.DEFAULT_SHORTCUT)
check("config.json ships the To Step Deck shortcut", config.get("step_deck_shortcut") == sidebar.DEFAULT_STEP_SHORTCUT,
      config.get("step_deck_shortcut"))
clash = QAction("Another add-on", mw); clash.setShortcut("Ctrl+Shift+Y"); mw.addAction(clash)
sidebar.apply_config()
check("if another add-on already uses it, To Step Deck leaves it alone",
      sidebar._step_key.key().isEmpty())
check("and Explain keeps its own", sidebar._menu_actions["send"].shortcut().toString() == "Ctrl+Shift+K")
mw.removeAction(clash); clash.setParent(None)
sidebar.apply_config()
check("To Step Deck takes it back once free", sidebar._step_key.key().toString() == "Ctrl+Shift+Y")
from aqt.qt import QShortcut as _QShortcut, QKeySequence
_other_key = _QShortcut(QKeySequence("Ctrl+Shift+Y"), mw)
sidebar.apply_config()
check("another add-on's QShortcut on the same keys: To Step Deck leaves it alone", sidebar._step_key.key().isEmpty())
_other_key.setParent(None); _other_key.deleteLater(); del _other_key
pump(0.1)
sidebar.apply_config()
check("and takes it back once that one is gone", sidebar._step_key.key().toString() == "Ctrl+Shift+Y")
_saved_step_key = config.get("step_deck_shortcut")
config["step_deck_shortcut"] = "Ctrl+Alt+J"; sidebar.apply_config()
check("a shortcut set in the add-on's config is used", sidebar._step_key.key().toString() == "Ctrl+Alt+J")
config["step_deck_shortcut"] = ""; sidebar.apply_config()
check("an empty one falls back to the default",
      sidebar._step_key.key().toString() == sidebar.DEFAULT_STEP_SHORTCUT)
config["step_deck_shortcut"] = _saved_step_key; sidebar.apply_config()


# ---------------------------------------------------------------- To Step Deck, on a real collection

print("To Step Deck on a real Anki collection")
import concurrent.futures
import aqt.operations.card as _op_card
import aqt.utils as _aqt_utils
from anki.collection import Collection
_col_dir = tempfile.mkdtemp()
real_col = Collection(os.path.join(_col_dir, "collection.anki2"))
_two = real_col.models.by_name("Basic (and reversed card)")
def _note(deck_id, front):
    n = real_col.new_note(_two); n["Front"] = front; n["Back"] = "b"; real_col.add_note(n, deck_id); return n
home = real_col.decks.id("Home", create=True)
note1 = _note(home, "one")
check("the test note has two cards", len(note1.card_ids()) == 2, note1.card_ids())
check("with no AnKing Step Deck yet", real_col.decks.id_for_name(sidebar.STEP_DECK) is None)

# What Anki's CollectionOp needs from the main window, run synchronously; Anki's tooltips are recorded.
_tips = []
def _with_progress(op, on_done, parent=None, **_k):
    fut = concurrent.futures.Future()
    try:
        fut.set_result(op())
    except Exception as e:  # noqa: BLE001 - CollectionOp shows it
        fut.set_exception(e)
    on_done(fut)
_saved_mw = {k: getattr(mw, k, None) for k in ("col", "state", "reviewer", "taskman", "_increase_background_ops",
                                               "_decrease_background_ops", "update_undo_actions")}
_saved_tips = (_aqt_utils.tooltip, _op_card.tooltip)
_aqt_utils.tooltip = lambda msg, *a, **k: _tips.append(msg)
_op_card.tooltip = lambda msg, *a, **k: None
mw.col = real_col
mw.taskman = types.SimpleNamespace(run_on_main=_saved_mw["taskman"].run_on_main, with_progress=_with_progress,
                                   run_in_background=_saved_mw["taskman"].run_in_background)
mw._increase_background_ops = mw._decrease_background_ops = mw.update_undo_actions = lambda: None
def _review(note, card_index=0):
    mw.state = "review"
    mw.reviewer = types.SimpleNamespace(web=reviewer_web, state="question", card=real_col.get_card(note.card_ids()[card_index]))
def _decks(note):
    return [real_col.get_card(c).did for c in note.card_ids()]
try:
    # step_deck_cards: which of the given cards still need moving
    step_probe = real_col.decks.id("Probe step", create=True)
    sub = real_col.decks.id("Probe step::Sub", create=True)
    other = _note(home, "probe")
    c0, c1 = other.card_ids()
    check("step_deck_cards: cards elsewhere all need moving",
          sidebar.step_deck_cards(real_col, [c0, c1], step_probe) == [c0, c1])
    check("step_deck_cards: no cards, nothing to move", sidebar.step_deck_cards(real_col, [], step_probe) == [])
    real_col.set_deck([c0], sub)
    check("step_deck_cards: a card in a subdeck of the Step Deck stays",
          sidebar.step_deck_cards(real_col, [c0, c1], step_probe) == [c1])
    real_col.set_deck([c0, c1], step_probe)
    check("step_deck_cards: cards already in it stay", sidebar.step_deck_cards(real_col, [c0, c1], step_probe) == [])
    _fd = real_col.sched.get_or_create_filtered_deck(0)
    _fd.name = "Probe filtered"; _fd.config.search_terms[0].search = f"cid:{c0}"; _fd.config.search_terms[0].limit = 10
    filt = real_col.sched.add_or_update_filtered_deck(_fd).id
    _fc = real_col.get_card(c0)
    check("(the filtered deck took the card, keeping its home deck)", _fc.did == filt and _fc.odid == step_probe,
          (_fc.did, _fc.odid))
    check("step_deck_cards: a card pulled into a filtered deck counts by its home deck (Step Deck: stays)",
          sidebar.step_deck_cards(real_col, [c0, c1], step_probe) == [])
    check("step_deck_cards: ... and a home deck elsewhere still needs moving",
          sidebar.step_deck_cards(real_col, [c0, c1], home) == [c0, c1])
    real_col.sched.empty_filtered_deck(filt)

    # not reviewing: nothing moves
    _review(note1); mw.state = "deckBrowser"
    _tips.clear(); sidebar.move_to_step_deck()
    check("not reviewing: nothing is moved and a tooltip says why",
          _decks(note1) == [home, home] and real_col.decks.id_for_name(sidebar.STEP_DECK) is None
          and len(_tips) == 1 and "review" in _tips[0].lower(), _tips)
    mw.state = "review"; mw.reviewer.card = None
    _tips.clear(); sidebar.move_to_step_deck()
    check("no card on screen: nothing is moved", _decks(note1) == [home, home] and len(_tips) == 1, _tips)

    # the deck is missing: it is made, and only the card on screen moves (its sibling stays)
    _review(note1)
    _undo_before = real_col.undo_status()
    _tips.clear(); sidebar.move_to_step_deck()
    step_id = real_col.decks.id_for_name(sidebar.STEP_DECK)
    check("a missing AnKing Step Deck is made", step_id is not None and not real_col.decks.is_filtered(step_id))
    check("only the card on screen moves into it; the note's other card stays", _decks(note1) == [step_id, home],
          _decks(note1))
    check("the tooltip says it moved this card and made the deck",
          len(_tips) == 1 and "this card" in _tips[0] and "made the deck" in _tips[0] and "Undo" in _tips[0], _tips)
    _undo_after = real_col.undo_status()
    check("making the deck and moving the card is exactly one Edit > Undo step",
          _undo_after.last_step == _undo_before.last_step + 1
          and _undo_after.undo == f"Move to {sidebar.STEP_DECK}", (_undo_before, _undo_after))
    real_col.undo()
    check("undo puts the card back", _decks(note1) == [home, home], _decks(note1))
    check("and takes the deck it made away again", real_col.decks.id_for_name(sidebar.STEP_DECK) is None)
    real_col.decks.id(sidebar.STEP_DECK, create=True)
    step_id = real_col.decks.id_for_name(sidebar.STEP_DECK)

    # the deck exists: one Change Deck step, only the card on screen (here the note's second card)
    _review(note1, 1)
    _undo_before = real_col.undo_status()
    _tips.clear(); sidebar.move_to_step_deck()
    check("with the deck there, the card on screen moves into it, its sibling stays",
          _decks(note1) == [home, step_id] and len(_tips) == 1 and "made the deck" not in _tips[0], (_decks(note1), _tips))
    _undo_after = real_col.undo_status()
    check("as exactly one Edit > Undo step", _undo_after.last_step == _undo_before.last_step + 1
          and _undo_after.undo == "Change Deck", (_undo_before, _undo_after))
    _undo_before = real_col.undo_status()
    _tips.clear(); sidebar.move_to_step_deck()
    check("pressed again: nothing to move, a tooltip says it's already there",
          _decks(note1) == [home, step_id] and len(_tips) == 1 and "already" in _tips[0], _tips)
    check("and adds no undo step", real_col.undo_status().last_step == _undo_before.last_step)
    check("and no second Step Deck is made",
          [d.name for d in real_col.decks.all_names_and_ids()].count(sidebar.STEP_DECK) == 1)

    # a cloze note with three clozes: only the cloze on screen moves
    cloze = real_col.new_note(real_col.models.by_name("Cloze"))
    cloze["Text"] = "{{c1::Lithium}} treats {{c2::bipolar}} and causes {{c3::diabetes insipidus}}"
    real_col.add_note(cloze, home)
    _cids = sorted(cloze.card_ids(), key=lambda c: real_col.get_card(c).ord)
    check("(the cloze note has three cards)", len(_cids) == 3, _cids)
    mw.state = "review"
    mw.reviewer = types.SimpleNamespace(web=reviewer_web, state="question", card=real_col.get_card(_cids[1]))
    _tips.clear(); sidebar.move_to_step_deck()
    check("a cloze with several children: only the one on screen (c2) moves, c1 and c3 stay",
          [real_col.get_card(c).did for c in _cids] == [home, step_id, home],
          [real_col.get_card(c).did for c in _cids])

    # the card on screen already in a subdeck of it: stays there
    step_sub = real_col.decks.id(f"{sidebar.STEP_DECK}::Cardio", create=True)
    note2 = _note(home, "two"); a, b_ = note2.card_ids()
    real_col.set_deck([a], step_sub)
    _review(note2, 0)
    _tips.clear(); sidebar.move_to_step_deck()
    check("a card already in a subdeck of the Step Deck stays there (and its sibling isn't touched)",
          _decks(note2) == [step_sub, home] and len(_tips) == 1 and "already" in _tips[0], (_decks(note2), _tips))

    # a card in a filtered deck whose home is elsewhere: moved into the Step Deck (out of the filtered deck)
    note3 = _note(home, "three"); f0, f1 = note3.card_ids()
    _fd = real_col.sched.get_or_create_filtered_deck(0)
    _fd.name = "Cram"; _fd.config.search_terms[0].search = f"cid:{f0}"; _fd.config.search_terms[0].limit = 10
    cram = real_col.sched.add_or_update_filtered_deck(_fd).id
    _review(note3, 0)
    _tips.clear(); sidebar.move_to_step_deck()
    _f0 = real_col.get_card(f0)
    check("a card reviewed from a filtered deck moves out of it into the Step Deck; its sibling stays home",
          _f0.did == step_id and _f0.odid == 0 and (real_col.get_card(f1).odid or real_col.get_card(f1).did) == home,
          (_f0.did, _f0.odid, [(real_col.decks.name(d), real_col.get_card(c).odid) for c, d in zip(note3.card_ids(), _decks(note3))], step_id, home))

    # the Step Deck is a filtered deck: refused, nothing moves
    real_col.decks.rename(step_id, "Old step deck")
    _fd = real_col.sched.get_or_create_filtered_deck(0)
    _fd.name = sidebar.STEP_DECK; _fd.config.search_terms[0].search = "deck:nothing-here"
    real_col.sched.add_or_update_filtered_deck(_fd)
    note4 = _note(home, "four")
    _review(note4)
    _tips.clear(); sidebar.move_to_step_deck()
    check("a filtered AnKing Step Deck is refused: nothing moves, a tooltip says why",
          _decks(note4) == [home, home] and len(_tips) == 1 and "filtered" in _tips[0], _tips)

    # ------------------------------------------------ a deck of your own (step_deck in the config / settings)
    print("To Step Deck into a deck you choose")
    _saved_step_deck = config.get("step_deck")
    for raw, want in ((None, sidebar.STEP_DECK), ("", sidebar.STEP_DECK), ("   ", sidebar.STEP_DECK),
                      ("My Deck", "My Deck"), (" Med :: Pharm ", "Med::Pharm"), ("Med::", sidebar.STEP_DECK),
                      ("::", sidebar.STEP_DECK), (42, sidebar.STEP_DECK)):
        config["step_deck"] = raw
        check(f"step_deck {raw!r} -> {want!r}", sidebar.step_deck() == want, sidebar.step_deck())
    for raw, want in (("", ("To Step Deck", "Step")), ("AnKing Step Deck", ("To Step Deck", "Step")),
                      ("Pharm", ("To Pharm", "Pharm")), ("Med::Pharm", ("To Pharm", "Pharm")),
                      ("Renal", ("To Renal", "Renal")), ("Neuroanatomy", ("To Neuroanatomy", "Neuro…"))):
        config["step_deck"] = raw
        check(f"label for {raw!r}: {want}", sidebar.step_labels() == want, sidebar.step_labels())
    config["step_deck"] = "Med::Pharm"
    note5 = _note(home, "five")
    _review(note5, 1)
    _undo_before = real_col.undo_status()
    _tips.clear(); sidebar.move_to_step_deck()
    pharm = real_col.decks.id_for_name("Med::Pharm")
    check("a chosen deck that doesn't exist yet is made (a subdeck here)", pharm is not None
          and real_col.decks.id_for_name("Med") is not None, real_col.decks.all_names_and_ids())
    check("the card on screen moves into it, its sibling stays", _decks(note5) == [home, pharm], _decks(note5))
    check("the tooltip names the chosen deck", len(_tips) == 1 and "Med::Pharm" in _tips[0]
          and sidebar.STEP_DECK not in _tips[0], _tips)
    check("one Edit > Undo step, named after the chosen deck",
          real_col.undo_status().last_step == _undo_before.last_step + 1
          and real_col.undo_status().undo == "Move to Med::Pharm", real_col.undo_status())
    check("the button's tooltip names the chosen deck", "Med::Pharm" in sidebar._step_title()
          and sidebar._step_shortcut() in sidebar._step_title(), sidebar._step_title())
    _review(note5, 0)
    real_col.set_deck([note5.card_ids()[0]], real_col.decks.id("Med::Pharm::Renal", create=True))
    _tips.clear(); sidebar.move_to_step_deck()
    check("a card already in a subdeck of the chosen deck stays", len(_tips) == 1 and "already" in _tips[0], _tips)
    config["step_deck"] = "Old step deck"   # an existing deck
    note6 = _note(home, "six")
    _review(note6, 0)
    _tips.clear(); sidebar.move_to_step_deck()
    check("an existing deck chosen: the card moves into it", _decks(note6) == [step_id, home], _decks(note6))
    config["step_deck"] = ""
    note7 = _note(home, "seven")
    _review(note7, 0)
    _tips.clear(); sidebar.move_to_step_deck()
    check("back to empty: the AnKing Step Deck again (here a filtered one, so refused)",
          _decks(note7) == [home, home] and len(_tips) == 1 and sidebar.STEP_DECK in _tips[0]
          and "filtered" in _tips[0], _tips)

    # the settings window: pick or type the deck
    from aqt.qt import QDialogButtonBox as _QDBB, QLabel
    def _step_settings(act):
        out = {}
        def run():
            d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible()
                     and w.windowTitle() == "AI sidebar settings")
            try:
                act(d, d.findChildren(QComboBox)[-1], out)
            except Exception as e:  # noqa: BLE001
                out["error"] = repr(e)
            if d.isVisible():
                d.reject()
        QTimer.singleShot(300, run)
        sidebar.show_settings()
        return out
    def _save(d):
        d.findChild(_QDBB).button(_QDBB.StandardButton.Save).click(); app.processEvents()
    def _errors(d):
        return [l.text() for l in d.findChildren(QLabel) if l.isVisible() and l.styleSheet().startswith("color: #c0392b")]
    config["step_deck"] = ""
    def look(d, box, out):
        out["items"] = [box.itemText(i) for i in range(box.count())]
        out["current"] = box.currentText(); out["editable"] = box.isEditable()
        box.setCurrentText("Med:: :: x"); _save(d)
        out["bad_part"] = (d.isVisible(), _errors(d))
        box.setCurrentText(sidebar.STEP_DECK); _save(d)   # the filtered one in this collection
        out["filtered"] = (d.isVisible(), _errors(d))
        box.setCurrentText("  Med :: Cardio "); _save(d)
        out["saved"] = not d.isVisible()
    r = _step_settings(look)
    check("settings: the deck box shows the AnKing Step Deck first and is editable",
          r.get("items", [None])[0] == sidebar.STEP_DECK and r.get("current") == sidebar.STEP_DECK
          and r.get("editable") is True, r)
    check("settings: it lists your decks (not filtered ones)", "Home" in r.get("items", [])
          and "Med::Pharm" in r.get("items", []) and "Cram" not in r.get("items", []), r.get("items"))
    check("settings: a name with an empty part is refused, with a reason",
          r.get("bad_part", (False, []))[0] and any("deck name" in e for e in r["bad_part"][1]), r)
    check("settings: a filtered deck is refused, with a reason",
          r.get("filtered", (False, []))[0] and any("filtered" in e for e in r["filtered"][1]), r)
    check("settings: a typed deck is saved, tidied", r.get("saved") and config.get("step_deck") == "Med::Cardio",
          (r, config.get("step_deck")))
    check("and the button uses it", sidebar.step_deck() == "Med::Cardio")
    _evals = []
    _bottom_was = getattr(mw.reviewer, "bottom", None)
    mw.reviewer.bottom = types.SimpleNamespace(web=types.SimpleNamespace(eval=_evals.append))
    sidebar.apply_config()
    mw.reviewer.bottom = _bottom_was
    check("saving updates the tooltip of the button already on screen",
          len(_evals) == 1 and "aicStepLabel" in _evals[0] and json.dumps(sidebar._step_title()) in _evals[0], _evals)
    check("and its label: To Cardio / Cardio", '"To Cardio", "Cardio"' in (_evals or [""])[0], _evals)
    r = _step_settings(lambda d, box, out: (out.update(current=box.currentText()),
                                            box.setCurrentText(sidebar.STEP_DECK + " "),
                                            real_col.decks.rename(real_col.decks.id_for_name(sidebar.STEP_DECK),
                                                                  "Filtered gone"), _save(d)))
    check("settings: it opens on the saved deck", r.get("current") == "Med::Cardio", r)
    check("settings: choosing the AnKing Step Deck saves the default (empty)", config.get("step_deck") == ""
          and sidebar.step_deck() == sidebar.STEP_DECK, (r, config.get("step_deck")))
    config["step_deck"] = _saved_step_deck
finally:
    for k, v in _saved_mw.items():
        setattr(mw, k, v)
    _aqt_utils.tooltip, _op_card.tooltip = _saved_tips
    real_col.close()


# ---------------------------------------------------------------- settings window

print("settings")
from aqt.qt import QPlainTextEdit, QPushButton, QDialogButtonBox, QLabel
check("the standard instructions aim at Step 1: at most 3 most important things, each with a way to remember it",
      all(w in sidebar.DEFAULT_PROMPT for w in ("learn and remember", "USMLE Step 1", "at most 3 of the most important",
                                               "most important first", "quick way to remember it",
                                               "no background"))
      and "histolog" not in sidebar.DEFAULT_PROMPT.lower())
check("the histology instructions make the 3 things what to look for, and still aim at Step 1 and remembering",
      "histology" in sidebar.HISTOLOGY_PROMPT and "3 main things to look for" in sidebar.HISTOLOGY_PROMPT
      and all(w in sidebar.HISTOLOGY_PROMPT for w in ("USMLE Step 1", "at most 3 of the most important",
                                                     "quick way to remember it")))
check("neither asks for more than 3 things: no number above 3 in them",
      all(max(map(int, re.findall(r"\d+", t))) <= 3 for t in (sidebar.DEFAULT_PROMPT, sidebar.HISTOLOGY_PROMPT)))
check("both ask for the card's answer in one line first, then the things to remember",
      all("1. Give its answer in one line" in t and t.index("1. ") < t.index("2. ") < t.index("3. ")
          for t in (sidebar.DEFAULT_PROMPT, sidebar.HISTOLOGY_PROMPT)))
for _old in sorted(sidebar.OLD_DEFAULT_PROMPTS):   # every text an earlier version saved as standard
    config["sidebar_prompt"] = _old
    check(f"an earlier standard text is upgraded: {_old[:40]!r}", sidebar.prompt_text() == sidebar.DEFAULT_PROMPT)
config["sidebar_prompt"] = ""
check("the first Step 1 texts (plain and histology) are among them",
      sum(t.startswith("Help me learn and remember this Anki flashcard for USMLE Step 1.")
          for t in sidebar.OLD_DEFAULT_PROMPTS) == 2)
check("neither asks to put lecture PDFs first",
      not any("lecture" in t.lower() for t in (sidebar.DEFAULT_PROMPT, sidebar.HISTOLOGY_PROMPT)))
for _f in ("README.md", "config.md", "scripts/package.py"):   # the docs describe what Explain asks as it is now
    _text = open(os.path.join(ROOT, _f), encoding="utf-8").read()
    check(f"{_f} says Explain helps you learn and remember the card for Step 1, in at most 3 things",
          "learn and remember the card for" in _text and "at most 3 of the most important things" in _text
          and "quick way to remember it" in _text)
    check(f"{_f} no longer describes the old '3 big main points' instructions", "big main points" not in _text)
check("Histology mode is off by default", config.get("sidebar_histology_mode") is False
      and not sidebar.histology_mode() and sidebar.prompt_text() == sidebar.DEFAULT_PROMPT)
config["sidebar_histology_mode"] = True
check("with Histology mode on, Explain uses the histology instructions", sidebar.prompt_text() == sidebar.HISTOLOGY_PROMPT)
config["sidebar_prompt"] = sidebar.DEFAULT_PROMPT   # a standard text saved by hand follows the mode too
check("a saved standard text follows the mode", sidebar.prompt_text() == sidebar.HISTOLOGY_PROMPT)
config["sidebar_prompt"] = "Quiz me:"
check("instructions the user wrote are used in Histology mode", sidebar.prompt_text() == "Quiz me:")
config["sidebar_histology_mode"] = False
check("and with it off", sidebar.prompt_text() == "Quiz me:")
config["sidebar_prompt"] = ""
_histo_card = types.SimpleNamespace(odid=0, did=7, note=lambda: types.SimpleNamespace(tags=["histology"]))
_col_decks = getattr(mw.col, "decks", None)
mw.col.decks = types.SimpleNamespace(name=lambda did: "Med::Block 2")
check("Histology mode off: no histology note about the card", sidebar._card_context(_histo_card) == "")
config["sidebar_histology_mode"] = True
check("Histology mode on: a histology-tagged card gets the note",
      sidebar._card_context(_histo_card) == "This card is from my histology studies.")
config["sidebar_histology_mode"] = False
if _col_decks is None:
    del mw.col.decks
else:
    mw.col.decks = _col_decks
config["sidebar_prompt"] = "Help me understand this Anki flashcard:"
check("the old standard text is upgraded to the new one", sidebar.prompt_text() == sidebar.DEFAULT_PROMPT)
config["sidebar_histology_mode"] = True
check("and to the histology one in Histology mode", sidebar.prompt_text() == sidebar.HISTOLOGY_PROMPT)
config["sidebar_histology_mode"] = False
config["sidebar_prompt"] = ("Explain this Anki flashcard.\n"
    "- If it shows a histology image or diagram, give the 3 main things to look for to recognise it.\n"
    "- Use my lecture PDFs as the source if you have them (in this project or chat), and say which lecture. "
    "If they don't cover it, search the web and give at most 3 big main points.")
check("the previous standard text (lecture PDFs first) is upgraded too", sidebar.prompt_text() == sidebar.DEFAULT_PROMPT)
for _old in ("Explain this Anki flashcard.\n- Give at most 3 big main points.",
             "Explain this Anki flashcard.\n"
             "- If it shows a histology image or diagram, give the 3 main things to look for to recognise it.\n"
             "- Give at most 3 big main points."):
    config["sidebar_prompt"] = _old
    check("the last standard text (3 big main points) is upgraded to the Step 1 one", sidebar.prompt_text() == sidebar.DEFAULT_PROMPT)
    config["sidebar_histology_mode"] = True
    check("... and to the histology one in Histology mode", sidebar.prompt_text() == sidebar.HISTOLOGY_PROMPT)
    config["sidebar_histology_mode"] = False
config["sidebar_prompt"] = ""
seen = {}
def settings_dialog():
    return next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible()
                and w.windowTitle() == "AI sidebar settings")
def save_button(d):
    return d.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save)
def _group_of(w):
    from aqt.qt import QGroupBox
    while w is not None and not isinstance(w, QGroupBox):
        w = w.parentWidget()
    return w.title() if w is not None else None
def check_settings_layout(d):
    from aqt.qt import QGroupBox
    seen["groups"] = [g.title() for g in d.findChildren(QGroupBox)]
    labels = {l.text(): l for l in d.findChildren(QLabel)}
    boxes = {b.text(): b for b in d.findChildren(QCheckBox)}
    edits = [b for b in d.findChildren(QPlainTextEdit)]
    seen["in_group"] = {
        "AI to use": _group_of(labels.get("AI to use:")),
        "AI choice": _group_of(d.findChild(QComboBox)),
        "project": _group_of(d.findChild(QLineEdit)),
        "Open when I start reviewing": _group_of(boxes.get("Open when I start reviewing")),
        "Keep the sidebar open after Explain": _group_of(boxes.get("Keep the sidebar open after Explain")),
        "Stay signed in": _group_of(boxes.get("Stay signed in")),
        "Histology mode": _group_of(boxes.get("Histology mode")),
        "Instructions label": _group_of(labels.get("Instructions to the AI:")),
        "Reset to default": _group_of(next(b for b in d.findChildren(QPushButton) if b.text() == "Reset to default")),
        "instructions box": _group_of(next(b for b in edits if not b.isReadOnly())),
        "sent label": _group_of(labels.get("What Explain sends to the AI:")),
        "sent preview": _group_of(next(b for b in edits if b.isReadOnly())),
        "shortcut tip": _group_of(next((l for t, l in labels.items() if t.startswith("Explain: ")), None)),
        "Save/Cancel": _group_of(d.findChild(QDialogButtonBox)),
        "To Step Deck deck": _group_of(d.findChildren(QComboBox)[-1]),
    }
    reset = next(b for b in d.findChildren(QPushButton) if b.text() == "Reset to default")
    seen["reset_default"] = (reset.autoDefault(), reset.isDefault())
    seen["save_default"] = save_button(d).isDefault() or save_button(d).autoDefault()
    # The instructions and the preview are folded away under their heading until it is clicked.
    fold = d.findChild(QToolButton, "edit_instructions")
    panel = d.findChild(QWidget, "instructions_panel")
    seen["fold"] = (fold is not None and fold.text() == sidebar.INSTRUCTIONS_FOLD and panel.isHidden()
                    and panel.isAncestorOf(reset))
    fold.click(); app.processEvents()
    seen["fold_open"] = not panel.isHidden()
    # Reset sits on the same row as its label: both in one horizontal layout.
    lab = labels.get("Instructions to the AI:")
    seen["reset_row"] = lab is not None and abs(lab.geometry().center().y() - reset.geometry().center().y()) < 12 \
        and lab.parentWidget() is reset.parentWidget()
    # Order: Sidebar group above the What Explain asks group, tip and buttons below both.
    g = {x.title(): x for x in d.findChildren(QGroupBox)}
    tip = next((l for t, l in labels.items() if t.startswith("Explain: ")), None)
    if len(g) == 3 and tip is not None:
        from aqt.qt import QScrollArea
        sa = d.findChild(QScrollArea)
        inner = sa.widget() if sa is not None else d
        y = lambda w, to=d: w.mapTo(to, w.rect().topLeft()).y()
        # The groups scroll inside the window; the tip and Save/Cancel sit below the scroll area.
        seen["order"] = (y(g["Sidebar"], inner) < y(g["What Explain asks"], inner) < y(g["To Step Deck button"], inner)
                         and (sa is None or y(sa) + sa.height() <= y(tip)) and y(tip) < y(d.findChild(QDialogButtonBox)))
    # Save is reachable: the window fits on the screen and the button is inside it, not scrolled away.
    from aqt.qt import QScrollArea
    screen = d.screen().availableGeometry()
    frame = d.frameGeometry()
    sb = save_button(d)
    sp = sb.mapTo(d, sb.rect().bottomRight())
    seen["fits"] = (frame.height() <= screen.height() and d.height() >= 200, (frame.height(), screen.height()))
    seen["save_visible"] = (sb.isVisible() and 0 <= sp.y() <= d.height() and 0 <= sp.x() <= d.width()
                            and _group_of(sb) is None and not any(sa.isAncestorOf(sb) for sa in d.findChildren(QScrollArea)),
                            (sp.y(), d.height()))
    seen["scrolls"] = any(sa.isAncestorOf(g.get("Sidebar")) for sa in d.findChildren(QScrollArea)) if g else False
def fill_settings():
    d = settings_dialog()
    check_settings_layout(d)
    d.findChild(QComboBox).setCurrentIndex(1)  # Claude
    d.findChild(QCheckBox).setChecked(True)
    seen["keep_open_box"] = [b for b in d.findChildren(QCheckBox) if b.text().startswith("Keep the sidebar open")]
    seen["keep_open_was"] = [b.isChecked() for b in seen["keep_open_box"]]
    for b in seen["keep_open_box"]:
        b.setChecked(True)
    histo_box = [b for b in d.findChildren(QCheckBox) if b.text().startswith("Histology mode")]
    seen["histo_box_was"] = [b.isChecked() for b in histo_box]
    box = d.findChild(QPlainTextEdit)
    seen["prompt_before"] = box.toPlainText()
    for b in histo_box:
        b.setChecked(True)
    seen["prompt_histo"] = box.toPlainText()
    for b in histo_box:
        b.setChecked(False)
    seen["prompt_general"] = box.toPlainText()
    box.setPlainText("My own words")
    seen["fold_own"] = d.findChild(QToolButton, "edit_instructions").text()
    for b in histo_box:
        b.setChecked(True)
    seen["prompt_own"] = box.toPlainText()
    reset = next(b for b in d.findChildren(QPushButton) if b.text() == "Reset to default")
    reset.click()
    seen["prompt_reset"] = box.toPlainText()
    d.findChild(QLineEdit).setText("https://claude.ai.evil.example/project/abc")  # not Claude's own site
    save_button(d).click()
    app.processEvents()
    errors = [l.text() for l in d.findChildren(QLabel) if l.isVisible() and "isn't the address" in l.text()]
    seen["refused"] = d.isVisible() and bool(errors)
    d.findChild(QLineEdit).setText("https://claude.ai/project/0193-histology")
    d.findChild(QPlainTextEdit).setPlainText("Quiz me on this:")
    save_button(d).click()
QTimer.singleShot(300, fill_settings)
sidebar.show_settings()
check("settings has three groups: Sidebar, What Explain asks, To Step Deck button",
      sorted(seen.get("groups", [])) == ["Sidebar", "To Step Deck button", "What Explain asks"], seen.get("groups"))
_want_group = {"AI to use": "Sidebar", "AI choice": "Sidebar", "project": "Sidebar",
               "Open when I start reviewing": "Sidebar", "Keep the sidebar open after Explain": "Sidebar",
               "Stay signed in": "Sidebar", "Histology mode": "What Explain asks",
               "Instructions label": "What Explain asks", "Reset to default": "What Explain asks",
               "instructions box": "What Explain asks", "sent label": "What Explain asks",
               "sent preview": "What Explain asks", "To Step Deck deck": "To Step Deck button",
               "shortcut tip": None, "Save/Cancel": None}
for _what, _group in _want_group.items():
    check(f"settings: {_what} is " + (f"in the {_group} group" if _group else "below both groups"),
          seen.get("in_group", {}).get(_what, "missing") == _group, seen.get("in_group", {}).get(_what, "missing"))
check("the groups come in order, with the tip and Save/Cancel below them all", seen.get("order") is True, seen.get("order"))
check("the settings window is no taller than the screen", seen.get("fits", (False,))[0] is True, seen.get("fits"))
check("Save is inside the window, pinned below the groups (not scrolled off the bottom)",
      seen.get("save_visible", (False,))[0] is True, seen.get("save_visible"))
check("the groups scroll when the window is shorter than the settings", seen.get("scrolls") is True)
check("the instructions and what's sent are folded under 'Edit the instructions and see what's sent', closed at first",
      seen.get("fold") is True)
check("clicking that heading shows them", seen.get("fold_open") is True)
check("the heading says '(your own)' once the instructions aren't the built-in ones",
      seen.get("fold_own") == sidebar.INSTRUCTIONS_FOLD + " (your own)")
check("Reset to default is on the same row as the Instructions label", seen.get("reset_row") is True)
check("Reset to default is not an auto-default button, so Enter doesn't reset the instructions",
      seen.get("reset_default") == (False, False) and seen.get("save_default") is True,
      (seen.get("reset_default"), seen.get("save_default")))
check("a wrong project address is refused, with a reason", seen.get("refused") is True, seen)
check("the project address is saved for that AI",
      config["sidebar_projects"] == {"claude": "https://claude.ai/project/0193-histology"}, config["sidebar_projects"])
check("Explain opens the project with the lecture PDFs",
      dock.site_url == "https://claude.ai/project/0193-histology", getattr(dock, "site_url", None))
check("chats in that project count as the user's own",
      sidebar_sites.is_chat_page("https://claude.ai/project/0193-histology", "claude", sidebar.project_path("claude")))
check("settings has a Keep the sidebar open box, off by default", len(seen.get("keep_open_box", [])) == 1
      and seen.get("keep_open_was") == [False], seen.get("keep_open_was"))
check("ticking it saves sidebar_keep_open", config.get("sidebar_keep_open") is True)
check("settings has a Histology mode box, off by default", seen.get("histo_box_was") == [False], seen.get("histo_box_was"))
check("the instructions box shows the general instructions with it off", seen.get("prompt_before") == sidebar.DEFAULT_PROMPT)
check("ticking Histology mode swaps in the histology instructions, unticking swaps back",
      seen.get("prompt_histo") == sidebar.HISTOLOGY_PROMPT and seen.get("prompt_general") == sidebar.DEFAULT_PROMPT)
check("instructions the user wrote aren't replaced by ticking it", seen.get("prompt_own") == "My own words")
check("Use the standard instructions gives the histology ones in Histology mode",
      seen.get("prompt_reset") == sidebar.HISTOLOGY_PROMPT)
check("Histology mode is saved", config.get("sidebar_histology_mode") is True)
check("settings saved", config["sidebar_ai"] == "claude" and config["sidebar_show_when_reviewing"] is True
      and config["sidebar_prompt"] == "Quiz me on this:", {k: v for k, v in config.items() if "sidebar" in k})
check("sidebar switched to the chosen AI", dock.site_key == "claude" and dock.windowTitle() == "Claude",
      (dock.site_key, dock.windowTitle()))
check("the menu ticks the AI chosen in settings", ai_actions["claude"].isChecked()
      and not ai_actions["gemini"].isChecked() and not ai_actions["chatgpt"].isChecked())
ai_actions["gemini"].trigger()
check("choosing Gemini in the menu saves it and switches the sidebar", config["sidebar_ai"] == "gemini"
      and dock.site_key == "gemini" and dock.windowTitle() == "Gemini" and ai_actions["gemini"].isChecked()
      and not ai_actions["claude"].isChecked(), (config["sidebar_ai"], dock.site_key))
ai_actions["chatgpt"].trigger()
check("and ChatGPT", config["sidebar_ai"] == "chatgpt" and dock.site_key == "chatgpt"
      and dock.site_url == sidebar_sites.SITES["chatgpt"]["url"] and ai_actions["chatgpt"].isChecked())
ai_actions["claude"].trigger()
check("and back to Claude, opening its project again", config["sidebar_ai"] == "claude"
      and dock.site_url == "https://claude.ai/project/0193-histology" and ai_actions["claude"].isChecked())
check("the projects and other settings are left as they were",
      config["sidebar_projects"] == {"claude": "https://claude.ai/project/0193-histology"}
      and config["sidebar_prompt"] == "Quiz me on this:")
dock.hide()
sidebar._on_state_change("review", "overview")
check("opens on its own when reviewing, if asked to", dock.isVisible())
check("menu tick follows the sidebar", sidebar._menu_actions["show"].isChecked())
dock.hide()
fake_toolbar.link_handlers[sidebar.TOOLBAR_CMD]()
check("the toolbar's AI link opens the sidebar", dock.isVisible() and sidebar._menu_actions["show"].isChecked())
mw.state = "review"; mw.activateWindow(); dock.view.setFocus(); pump(0.2)
fake_toolbar.link_handlers[sidebar.TOOLBAR_CMD]()
pump(0.2)
check("clicking the toolbar's AI link again closes the sidebar", not dock.isVisible()
      and not sidebar._menu_actions["show"].isChecked())
check("and the review screen gets the keyboard back", focus_in_reviewer(), QApplication.focusWidget())
fake_toolbar.link_handlers[sidebar.TOOLBAR_CMD]()
check("and a third click opens it again", dock.isVisible())
check("the add-on never downloads its site list (fixes ship in releases)",
      not hasattr(sidebar_sites, "fetch_latest") and "urlopen" not in open(sidebar_sites.__file__).read()
      and "urlopen" not in open(sidebar.__file__).read())

# ---------------------------------------------------------------- settings: what Explain sends

# ---------------------------------------------------------------- settings: the folded instructions
print("settings: the instructions fold away")
from aqt.qt import QRect, QScrollArea as _QSA
_fold_saved = {k: config.get(k) for k in ("sidebar_prompt", "sidebar_histology_mode")}
_fit = sidebar._fit_on_screen
class _Screen900:
    """A 1440x900 laptop screen (the test platform's own screen is smaller)."""
    def availableGeometry(self):
        return QRect(0, 0, 1440, 900)
def _fit_900(d, content, scroll):
    d.screen = lambda: _Screen900()
    return _fit(d, content, scroll)
def _own_box(d):
    return next(b for b in d.findChildren(QPlainTextEdit) if not b.isReadOnly())
def _fold_parts(d):
    return d.findChild(QToolButton, "edit_instructions"), d.findChild(QWidget, "instructions_panel")
def _fold_run(act):
    out = {}
    def run():
        d = settings_dialog()
        try:
            act(d, out)
        except Exception as e:  # noqa: BLE001 - reported by the checks, and the window still closes
            out["error"] = repr(e)
        if d.isVisible():
            d.reject()
    QTimer.singleShot(300, run)
    sidebar.show_settings()
    return out
config["sidebar_prompt"] = "Quiz me on this:"; config["sidebar_histology_mode"] = False
sidebar._fit_on_screen = _fit_900
def look_fold(d, out):
    fold, panel = _fold_parts(d)
    app.processEvents()
    sa = d.findChild(_QSA)
    out["size"] = (d.height(), sa.verticalScrollBar().maximum())
    out["own_at_open"] = (fold.text(), panel.isHidden(), fold.arrowType())
    fold.click(); app.processEvents()
    out["opened"] = (panel.isHidden(), fold.arrowType())
    reset = next(b for b in d.findChildren(QPushButton) if b.text() == "Reset to default")
    reset.click()
    out["after_reset"] = fold.text()
    _own_box(d).setPlainText("Mine again")
    out["typed_again"] = fold.text()
    fold.click(); app.processEvents()
    out["closed"] = (panel.isHidden(), fold.arrowType())
try:
    seen3 = _fold_run(look_fold)
finally:
    sidebar._fit_on_screen = _fit
check("(fold) no error in the settings window", "error" not in seen3, seen3.get("error"))
check("(fold) with the instructions folded, the settings fit a 900px-high screen without a scroll bar",
      seen3.get("size", (9999, 1))[0] <= 900 - 60 and seen3.get("size", (0, 1))[1] == 0, seen3.get("size"))
check("(fold) saved instructions of your own: the heading says '(your own)' when the window opens, still folded",
      seen3.get("own_at_open") == (sidebar.INSTRUCTIONS_FOLD + " (your own)", True, Qt.ArrowType.RightArrow),
      seen3.get("own_at_open"))
check("(fold) opening it shows the panel and turns the arrow down",
      seen3.get("opened") == (False, Qt.ArrowType.DownArrow), seen3.get("opened"))
check("(fold) Reset to default drops '(your own)' from the heading", seen3.get("after_reset") == sidebar.INSTRUCTIONS_FOLD,
      seen3.get("after_reset"))
check("(fold) typing your own words again brings it back",
      seen3.get("typed_again") == sidebar.INSTRUCTIONS_FOLD + " (your own)", seen3.get("typed_again"))
check("(fold) clicking the heading again folds it away, arrow right",
      seen3.get("closed") == (True, Qt.ArrowType.RightArrow), seen3.get("closed"))

# Saving with the fold closed still saves the instructions and Histology mode.
def save_folded(d, out):
    fold, panel = _fold_parts(d)
    out["folded"] = panel.isHidden() and not fold.isChecked()
    next(b for b in d.findChildren(QCheckBox) if b.text().startswith("Histology mode")).setChecked(True)
    _own_box(d).setPlainText("Folded words")
    out["still_folded"] = panel.isHidden()
    save_button(d).click(); app.processEvents()
    out["closed"] = not d.isVisible()
seen4 = _fold_run(save_folded)
check("(fold) saving with the instructions folded closes the window", seen4.get("closed") is True
      and seen4.get("folded") is True and seen4.get("still_folded") is True, seen4)
check("(fold) and saves the instructions and Histology mode",
      config.get("sidebar_prompt") == "Folded words" and config.get("sidebar_histology_mode") is True,
      {k: config.get(k) for k in ("sidebar_prompt", "sidebar_histology_mode")})
def save_folded_untouched(d, out):
    next(b for b in d.findChildren(QCheckBox) if b.text().startswith("Histology mode")).setChecked(False)
    out["folded"] = _fold_parts(d)[1].isHidden()
    save_button(d).click(); app.processEvents()
seen5 = _fold_run(save_folded_untouched)
check("(fold) unticking Histology mode with it folded saves that and keeps your own words",
      seen5.get("folded") is True and config.get("sidebar_histology_mode") is False
      and config.get("sidebar_prompt") == "Folded words",
      (seen5, {k: config.get(k) for k in ("sidebar_prompt", "sidebar_histology_mode")}))
def look_tooltip(d, out):
    out["tip"] = next(b for b in d.findChildren(QCheckBox) if b.text() == "Stay signed in").toolTip()
seen6 = _fold_run(look_tooltip)
check("(fold) Stay signed in's tooltip says unticking it signs you out on save",
      "saving signs you out now" in seen6.get("tip", ""), seen6.get("tip"))
config.update(_fold_saved)

print("settings: what Explain sends to the AI")
from PyQt6.QtTest import QTest as _QTest
def instructions_box(d):
    return next(b for b in d.findChildren(QPlainTextEdit) if not b.isReadOnly())
def sent_boxes(d):
    return [b for b in d.findChildren(QPlainTextEdit) if b.isReadOnly()]
def sent_text(d):
    boxes = sent_boxes(d)
    return boxes[0].toPlainText() if len(boxes) == 1 else None
def with_settings(look):
    """Open the settings window, run look(dialog, out) inside it, then close it with Cancel (nothing saved)."""
    out = {}
    def run():
        d = settings_dialog()
        try:
            look(d, out)
        except Exception as e:  # noqa: BLE001 - reported by the checks, and the window still closes
            out["error"] = repr(e)
        finally:
            d.reject()
    QTimer.singleShot(300, run)
    sidebar.show_settings()
    return out
_saved = {k: config.get(k) for k in ("sidebar_prompt", "sidebar_histology_mode")}
_read_front = sidebar.read_front
_front_reads = []
def _counting_read_front(cb):
    _front_reads.append(1)
    return _read_front(cb)
sidebar.read_front = _counting_read_front
_col_decks = getattr(mw.col, "decks", None)
mw.col.decks = types.SimpleNamespace(name=lambda did: "Med::Block 2")
_note = "This card is from my histology studies."
_msg = card_front.message
SAMPLE = getattr(sidebar, "SAMPLE_CARD", None)
check("sidebar has a stand-in card for when you aren't reviewing", isinstance(SAMPLE, str) and bool(SAMPLE.strip()))
SAMPLE = SAMPLE or "(no SAMPLE_CARD)"

# Not reviewing: the add-on's instructions, then the stand-in card.
config["sidebar_prompt"] = ""; config["sidebar_histology_mode"] = False
mw.state = "deckBrowser"
def look_not_reviewing(d, out):
    out["boxes"] = len(sent_boxes(d))
    out["read_only"] = [b.isReadOnly() for b in sent_boxes(d)]
    out["label"] = any(l.text() == "What Explain sends to the AI:" for l in d.findChildren(QLabel))
    pump(0.5)  # nothing read from a card arrives later
    out["start"] = sent_text(d)
    box = instructions_box(d)
    box.setPlainText("Quiz me")
    out["set"] = sent_text(d)
    box.moveCursor(QTextCursor.MoveOperation.End)
    _QTest.keyClicks(box, " now")
    out["typed"] = (box.toPlainText(), sent_text(d))
    box.setPlainText("")
    out["empty"] = sent_text(d)
    box.setPlainText("My own words")
    reset = next(b for b in d.findChildren(QPushButton) if b.text() == "Reset to default")
    reset.click()
    out["reset"] = (box.toPlainText(), sent_text(d))
    histo = next(b for b in d.findChildren(QCheckBox) if b.text().startswith("Histology mode"))
    histo.setChecked(True)
    out["histo_on"] = (box.toPlainText(), sent_text(d))
    reset.click()
    out["histo_reset"] = (box.toPlainText(), sent_text(d))
    histo.setChecked(False)
    out["histo_off"] = (box.toPlainText(), sent_text(d))
from aqt.qt import QTextCursor
_front_reads.clear()
seen2 = with_settings(look_not_reviewing)
check("settings window opened and closed cleanly", "error" not in seen2, seen2.get("error"))
check("settings has one 'What Explain sends to the AI' box, read-only", seen2.get("boxes") == 1
      and seen2.get("read_only") == [True] and seen2.get("label") is True, seen2)
check("not reviewing: it shows the instructions, then 'The card I'm reviewing:', then the stand-in card",
      seen2.get("start") == sidebar.DEFAULT_PROMPT + "\n\nThe card I'm reviewing:\n" + SAMPLE, repr(seen2.get("start")))
check("... exactly what card_front.message makes of them", seen2.get("start") == _msg(sidebar.DEFAULT_PROMPT, SAMPLE, 0))
check("... and no card is read when not reviewing", _front_reads == [], _front_reads)
check("editing the instructions updates it at once", seen2.get("set") == _msg("Quiz me", SAMPLE, 0), seen2.get("set"))
check("typing in the instructions updates it as you type",
      seen2.get("typed") == ("Quiz me now", _msg("Quiz me now", SAMPLE, 0)), seen2.get("typed"))
check("empty instructions: just the card", seen2.get("empty") == _msg("", SAMPLE, 0) == SAMPLE, seen2.get("empty"))
check("Reset to default puts the default back in both boxes",
      seen2.get("reset") == (sidebar.DEFAULT_PROMPT, _msg(sidebar.DEFAULT_PROMPT, SAMPLE, 0)), seen2.get("reset"))
check("ticking Histology mode with the default text switches both to the histology instructions",
      seen2.get("histo_on") == (sidebar.HISTOLOGY_PROMPT, _msg(sidebar.HISTOLOGY_PROMPT, SAMPLE, 0)), seen2.get("histo_on"))
check("Reset to default in Histology mode keeps the histology instructions in both",
      seen2.get("histo_reset") == (sidebar.HISTOLOGY_PROMPT, _msg(sidebar.HISTOLOGY_PROMPT, SAMPLE, 0)))
check("unticking it switches both back", seen2.get("histo_off") == (sidebar.DEFAULT_PROMPT, _msg(sidebar.DEFAULT_PROMPT, SAMPLE, 0)),
      seen2.get("histo_off"))
check("Cancel saves nothing", config.get("sidebar_prompt") == "" and config.get("sidebar_histology_mode") is False)

# Histology override of _card_context (the settings window shows the note before Histology mode is saved).
_plain_card = types.SimpleNamespace(odid=0, did=7, note=lambda: types.SimpleNamespace(tags=["cardio"]))
config["sidebar_histology_mode"] = False
check("_card_context(histology=True) gives the note for a histology card even with the mode saved off",
      sidebar._card_context(_histo_card, True) == _note and sidebar._card_context(_histo_card) == "")
check("... but not for a card that isn't histology", sidebar._card_context(_plain_card, True) == "")
config["sidebar_histology_mode"] = True
check("_card_context(histology=False) gives nothing even with the mode saved on",
      sidebar._card_context(_histo_card, False) == "" and sidebar._card_context(_histo_card) == _note)

# Reviewing: the card you're on, exactly as Explain then sends it.
set_site("chatgpt")
open_page(chat_page())
mw.state = "review"
show_card("<div>Which <b>layer</b> of the&nbsp;epidermis is this?<br>Look: <img src=\"heart%20diagram.png\"></div>")
mw.reviewer.card = types.SimpleNamespace(id=mw.reviewer.card.id, odid=0, did=7,
                                         note=lambda: types.SimpleNamespace(tags=["histology"]))
config["sidebar_prompt"] = "Quiz me on this:"; config["sidebar_histology_mode"] = True
_real = {}
_read_front(lambda f, why: _real.update(f=f))
wait_until(lambda: _real, 10)
_real_text, _real_files = _real.get("f") or ("", [])
_want = _msg("Quiz me on this:", _real_text, len(_real_files), _note)
def look_reviewing(d, out):
    out["start"] = sent_text(d)
    wait_until(lambda: sent_text(d) != out["start"], 10)
    out["card"] = sent_text(d)
    histo = next(b for b in d.findChildren(QCheckBox) if b.text().startswith("Histology mode"))
    histo.setChecked(False)
    out["histo_off"] = sent_text(d)
    histo.setChecked(True)
    out["histo_on"] = sent_text(d)
_front_reads.clear()
seen3 = with_settings(look_reviewing)
check("reviewing: settings window opened and closed cleanly", "error" not in seen3, seen3.get("error"))
check("reviewing: the card's front is read once", _front_reads == [1], _front_reads)
check("reviewing: the box shows the real front of the card you're on (not the stand-in)",
      _real_text.startswith("Which layer of the epidermis is this?") and _real_text in (seen3.get("card") or "")
      and SAMPLE not in (seen3.get("card") or ""), (repr(_real_text), seen3.get("card")))
check("... with the instructions, the histology note and the card, exactly as card_front.message makes them",
      seen3.get("card") == _want, (seen3.get("card"), _want))
check("unticking Histology mode drops the note at once, ticking it brings it back",
      seen3.get("histo_off") == _msg("Quiz me on this:", _real_text, len(_real_files), "")
      and seen3.get("histo_on") == _want, seen3)
_front_reads.clear()
mw.activateWindow(); reviewer_web.setFocus(); pump(0.3)  # back in Anki after the settings window
search()
sent = js("window.sent")
_norm = lambda s: " ".join((s or "").split())
check("what the box showed is what Explain sends to the chat",
      len(sent) == 1 and _norm(sent[0]["text"]) == _norm(seen3.get("card")) and sent[0]["files"] == len(_real_files) == 1,
      (sent, seen3.get("card"), dock.status.text(), dock.isVisible(), dock.site_key, dock.view.url().toString()))

sidebar.read_front = _read_front
config.update(_saved)
if _col_decks is None:
    del mw.col.decks
else:
    mw.col.decks = _col_decks

# ---------------------------------------------------------------- choosing Claude asks to sign in right away
print("choosing Claude: the sidebar opens and asks to sign in right away")
_si_saved = {k: config.get(k) for k in ("sidebar_ai", "sidebar_projects")}
config["sidebar_projects"] = {}  # Claude's own new chat, not a project
LOGIN_PAGE = "<html><body><form><input type=email><button>Continue with email</button></form></body></html>"
_si_target = {"url": "https://claude.ai/login"}  # where a stand-in site sends the sidebar when it opens Claude
_si_opened = []
_si_set_url = dock.view.setUrl
def _stand_in_set_url(qurl):
    """The sidebar opening a site: show the stand-in page for where the site would send it, offline."""
    _si_opened.append(qurl.toString())
    url = _si_target["url"]
    dock.view.setHtml(LOGIN_PAGE if "/login" in url else chat_page(), QUrl(url))
dock.view.setUrl = _stand_in_set_url
def _away_from(key):
    """Start on another AI's chat page, with no note showing and the sidebar closed."""
    config["sidebar_ai"] = key; sidebar.apply_config()
    dock.open_site(key); open_page(chat_page())
    dock.say(""); dock.sign_in_note = dock.sign_in_prompt = False
    dock.hide(); pump(0.1)
def _choose(key, url):
    _si_target["url"] = url
    _si_opened.clear()
    dock.loaded = False
    sidebar.choose_ai(key)
    wait_until(lambda: dock.loaded and not dock.sign_in_prompt, 10)
    pump(0.3)
prompt_text = sidebar.sign_in_prompt_text("claude")
check("the sign-in prompt names Claude and why", "Sign in to Claude" in prompt_text and "Explain" in prompt_text,
      prompt_text)
check("only Claude asks to sign in right away", tuple(sidebar.SIGN_IN_RIGHT_AWAY) == ("claude",),
      sidebar.SIGN_IN_RIGHT_AWAY)

_away_from("gemini")
_choose("claude", "https://claude.ai/login")
check("Use Claude in the menu saves it and opens the sidebar on Claude",
      config["sidebar_ai"] == "claude" and dock.isVisible() and dock.site_key == "claude"
      and _si_opened == [sidebar_sites.SITES["claude"]["url"]] and ai_actions["claude"].isChecked(),
      (config["sidebar_ai"], dock.isVisible(), dock.site_key, _si_opened))
check("on Claude's sign-in page it asks, in red, to sign in now",
      dock.status.isVisible() and dock.status.text() == prompt_text and "#c0392b" in dock.status.styleSheet(),
      (dock.status.isVisible(), dock.status.text(), dock.status.styleSheet()))
check("the request is only made once", dock.sign_in_prompt is False and dock.sign_in_note is True)
open_page(LOGIN_PAGE, "https://claude.ai/login?step=code")
check("the note stays while still signing in", dock.status.isVisible() and dock.status.text() == prompt_text,
      dock.status.text())
open_page(chat_page(), "https://claude.ai/new")
wait_until(lambda: not dock.status.isVisible(), 5)
check("the note clears once Claude's chat page is reached", not dock.status.isVisible() and not dock.sign_in_note,
      (dock.status.isVisible(), dock.status.text()))

_away_from("chatgpt")
_choose("claude", "https://claude.ai/new")
check("already signed in (the chat page opens): the sidebar opens on Claude and says nothing",
      dock.isVisible() and dock.site_key == "claude" and not dock.status.isVisible() and not dock.sign_in_note
      and not dock.sign_in_prompt, (dock.isVisible(), dock.site_key, dock.status.text()))

# Already on Claude's sign-in page, with the sidebar closed: choosing Claude again opens it and asks straight away
# (the page is loaded already, so no new load comes to trigger the request).
_si_target["url"] = "https://claude.ai/login"
open_page(LOGIN_PAGE, "https://claude.ai/login")
dock.say(""); dock.sign_in_note = False; dock.hide(); pump(0.1)
_si_opened.clear()
sidebar.choose_ai("claude"); pump(0.3)
check("choosing Claude again while on its sign-in page opens the sidebar and asks at once",
      dock.isVisible() and not _si_opened and dock.status.isVisible() and dock.status.text() == prompt_text,
      (dock.isVisible(), _si_opened, dock.status.text()))
open_page(chat_page(), "https://claude.ai/new")
wait_until(lambda: not dock.status.isVisible(), 5)

for _other in ("gemini", "chatgpt"):
    _away_from("claude" if _other == "gemini" else "gemini")
    _si_target["url"] = "https://claude.ai/login"
    sidebar.choose_ai(_other); pump(0.5)
    check(f"choosing {sidebar_sites.SITES[_other]['name']} doesn't open the sidebar or ask to sign in",
          config["sidebar_ai"] == _other and not dock.isVisible() and not dock.status.isVisible()
          and not dock.sign_in_prompt and not dock.sign_in_note,
          (config["sidebar_ai"], dock.isVisible(), dock.status.text(), dock.sign_in_prompt))

print("choosing Claude in settings: asks to sign in only when the choice changed")
_si_prompted = []
_si_prompt = sidebar.prompt_sign_in
def _counting_prompt(key):
    _si_prompted.append(key)
    return _si_prompt(key)
sidebar.prompt_sign_in = _counting_prompt
def _save_choosing(key):
    def run():
        d = settings_dialog()
        try:
            d.findChild(QComboBox).setCurrentIndex(list(sidebar_sites.SITES).index(key))
        finally:
            save_button(d).click()
    QTimer.singleShot(300, run)
    sidebar.show_settings()
try:
    _away_from("gemini")
    _si_target["url"] = "https://claude.ai/login"
    dock.loaded = False
    _save_choosing("claude")
    wait_until(lambda: dock.loaded and not dock.sign_in_prompt, 10); pump(0.3)
    check("changing the AI to Claude in settings opens the sidebar and asks to sign in",
          _si_prompted == ["claude"] and config["sidebar_ai"] == "claude" and dock.isVisible()
          and dock.status.isVisible() and dock.status.text() == prompt_text,
          (_si_prompted, config["sidebar_ai"], dock.isVisible(), dock.status.text()))
    # Saving settings again with Claude left as it was: no new request, even on the sign-in page.
    dock.say(""); dock.sign_in_note = False; dock.hide(); pump(0.1)
    _si_prompted.clear()
    _save_choosing("claude"); pump(0.3)
    check("saving settings without changing the AI doesn't ask again",
          _si_prompted == [] and not dock.status.isVisible() and not dock.sign_in_prompt,
          (_si_prompted, dock.status.text()))
    _si_prompted.clear()
    _save_choosing("gemini"); pump(0.5)
    check("changing the AI to Gemini in settings doesn't ask to sign in",
          config["sidebar_ai"] == "gemini" and not dock.status.isVisible() and not dock.sign_in_prompt
          and not dock.sign_in_note, (config["sidebar_ai"], dock.status.text()))
finally:
    sidebar.prompt_sign_in = _si_prompt
    dock.view.setUrl = _si_set_url
    config.update(_si_saved); sidebar.apply_config()
    dock.say(""); dock.sign_in_note = dock.sign_in_prompt = False


# The README names the settings window's boxes exactly as the window labels them, and never says the add-on downloads
# its site list (sidebar_sites.json ships with it).
import re as _re_doc
readme_text = " ".join(open(os.path.join(ROOT, "README.md"), encoding="utf-8").read().split())
sidebar_src = open(os.path.join(ROOT, "sidebar.py"), encoding="utf-8").read()
boxes = _re_doc.findall(r'QCheckBox\("([^"]+)"', sidebar_src)
for label in ("Stay signed in", "Open when I start reviewing", "Keep the sidebar open after Explain", "Histology mode"):
    check(f"README names the settings box '{label}' as the window does", label in boxes and f"**{label}**" in readme_text)
check("README doesn't use the old 'Keep me signed in after closing Anki' label", "Keep me signed in" not in readme_text)
check("README doesn't say sidebar_sites fetches anything", "fetches newer copies" not in readme_text
      and "never downloaded" in readme_text)
check("no errors inside Qt handlers", not slot_errors, slot_errors)
print(f"\n{ok} passed, {fail} failed")
dock.close()
sys.exit(1 if fail else 0)
