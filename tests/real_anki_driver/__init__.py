"""Test-only Anki add-on used by tests/test_real_anki.py: drives real Anki through the AI sidebar's "worth trying"
list with the practice deck (try-it/), clicking the real Explain button, and records what each search put into a
stand-in chat page (the tests run offline, so the real AI sites are replaced by that page). Never shipped.

DRIVER_MODE=size checks the bottom bar at a given window width (DRIVER_WIDTH) instead."""
import json, os, time, traceback
from aqt import gui_hooks, mw
from aqt.qt import QTimer, QUrl, QApplication, Qt

OUT = os.environ["DRIVER_OUT"]
DECK = os.environ["DRIVER_DECK"]
results = []
log = lambda *a: print("DRIVER:", *a, flush=True)

CHAT = """<!doctype html><html><body style="margin:0;height:900px;font-family:sans-serif">
<div style="padding:8px;background:#eee">Stand-in %(name)s chat page</div><div id=log style="padding:8px"></div>
<div id=uploads></div>
<form style="position:absolute;bottom:10px;left:10px;right:10px">
<div id=prompt-textarea class=ProseMirror contenteditable=true data-testid=chat-input aria-label="Message"
 style="min-height:60px;border:1px solid #888;padding:6px"></div>
<button type=button aria-label="Send message" data-testid=send-button>Send</button></form>
<script>
window.sent = []; window.uploading = 0; window.alerted = [];
window.alert = (m) => window.alerted.push(String(m));
const box = document.getElementById('prompt-textarea');
box.addEventListener('paste', (e) => {
  const files = [...e.clipboardData.files];
  if (files.length) { e.preventDefault();
    for (const f of files) { window.uploading++; setTimeout(() => { const d = document.createElement('div');
      d.setAttribute('data-testid','attachment'); d.textContent = '[attached ' + f.type + ']';
      document.getElementById('uploads').appendChild(d); window.uploading--; }, 800); }
    return; }
  e.preventDefault();
  for (const line of e.clipboardData.getData('text/plain').split('\\n')) {
    const p = document.createElement('p'); p.textContent = line; box.appendChild(p); }
});
function send() {
  if (window.uploading || !box.innerText.trim()) return;
  const files = document.querySelectorAll('[data-testid=attachment]').length;
  window.sent.push({text: box.innerText, files});
  const m = document.createElement('pre'); m.textContent = 'YOU: ' + box.innerText + (files ? '  (+' + files + ' image)' : '');
  document.getElementById('log').appendChild(m);
  box.innerHTML = ''; document.getElementById('uploads').innerHTML = '';
}
box.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } });
document.querySelector('[data-testid=send-button]').addEventListener('click', send);
</script></body></html>"""
URLS = {"chatgpt": "https://chatgpt.com/", "claude": "https://claude.ai/new", "gemini": "https://gemini.google.com/app"}


def sb():
    import importlib
    return importlib.import_module("claude_anki_mcp.sidebar")


def patch_sites():
    m = sb()
    def fake_open(self, key):
        if key == self.site_key:
            return
        self.site_key = key
        self.setWindowTitle(m.sidebar_sites.SITES[key]["name"])
        self.view.setHtml(CHAT % {"name": m.sidebar_sites.SITES[key]["name"]}, QUrl(URLS[key]))
    m.SidebarDock.open_site = fake_open


def page_js(view, code, box):
    view.page().runJavaScript(f"JSON.stringify({code})", lambda r: box.update(v=json.loads(r) if r else None))


# ------------------------------------------------------------- a tiny step runner (generators that yield waits)
def run(gen):
    def step(value=None):
        try:
            kind, *args = gen.send(value)
        except StopIteration:
            return
        except Exception:
            results.append({"step": "CRASH", "error": traceback.format_exc()})
            finish()
            return
        if kind == "sleep":
            QTimer.singleShot(int(args[0] * 1000), step)
        elif kind == "until":
            cond, timeout = args
            end = time.time() + timeout
            def poll():
                ok = False
                try:
                    ok = cond()
                except Exception:
                    pass
                if ok or time.time() > end:
                    step(ok)
                else:
                    QTimer.singleShot(100, poll)
            poll()
        elif kind == "js":
            view, code = args
            box = {}
            page_js(view, code, box)
            def wait():
                if "v" in box:
                    step(box["v"])
                else:
                    QTimer.singleShot(50, wait)
            wait()
    step()


def shot(name):
    path = os.path.join(OUT, name + ".png")
    mw.grab().save(path)
    return path


def next_card():
    if mw.reviewer.state != "answer":
        mw.reviewer._showAnswer()
    QTimer.singleShot(1200, lambda: mw.reviewer._answerCard(3))


def finish():
    json.dump(results, open(os.path.join(OUT, "results.json"), "w"), indent=1)
    log("done")
    QTimer.singleShot(500, mw.close)


def scenario():
    from anki.collection import ImportAnkiPackageRequest, ImportAnkiPackageOptions
    m = sb()
    patch_sites()
    # Where the sidebar lives in Anki, like AnkiTerminator: Tools > 🤖 AI sidebar and an AI link in the top toolbar,
    # not the AIConnector menu.
    subs = [a.menu() for a in mw.form.menuTools.actions() if a.menu() is not None]
    ours = [sm for sm in subs if sm.title() == "🤖 AI sidebar"]
    main = getattr(mw.form, "menuAIConnector", None)
    link = yield ("js", mw.toolbar.web, "(() => { const a = document.getElementById('aic-sidebar-toolbar');"
                  " return a ? {text: a.textContent, title: a.title} : null })()")
    results.append({"step": "where it lives",
                    "tools_submenu": [a.text() for a in ours[0].actions()] if ours else None,
                    "in_aiconnector_menu": [a.text() for a in main.actions() if "sidebar" in a.text().lower()]
                    if main is not None else None,
                    "toolbar_link": link})
    if link:
        mw.toolbar.web.eval("document.getElementById('aic-sidebar-toolbar').click()")
        yield ("until", lambda: m._dock is not None and m._dock.isVisible(), 10)
        results.append({"step": "toolbar link opens it", "open": m._dock is not None and m._dock.isVisible()})
        m.show(False)
    mw.col.import_anki_package(ImportAnkiPackageRequest(package_path=DECK, options=ImportAnkiPackageOptions(with_scheduling=False)))
    did = mw.col.decks.id_for_name("AI sidebar - try it")
    mw.col.decks.select(did)
    mw.moveToState("overview")
    yield ("sleep", 1)
    mw.moveToState("review")
    yield ("until", lambda: mw.state == "review" and mw.reviewer.card is not None, 15)
    yield ("sleep", 1.5)

    button = yield ("js", mw.reviewer.bottom.web, "(() => { const b = document.getElementById('aic-search-card');"
                    " const e = b && b.parentNode.previousElementSibling; return b ? {text: b.textContent, nextToEdit: !!e && /edit/i.test(e.getAttribute('onclick') || ''), "
                    "rect: (() => { const r = b.getBoundingClientRect(), q = e ? e.getBoundingClientRect() : null; "
                    "return q ? {dTop: Math.round(r.top - q.top), gap: Math.round(r.left - q.right), "
                    "inside: r.bottom <= window.innerHeight + 0.5} : null })()} : null })()")
    results.append({"step": "button in the bottom bar", "result": button})
    shot("00-review-before-search")

    def press_button():
        mw.reviewer.bottom.web.eval("document.getElementById('aic-search-card').click()")

    def search(name, how=press_button):
        before_sent = {}
        how()
        yield ("until", lambda: m._dock is not None and m._dock.sender is not None, 10)
        yield ("until", lambda: m._dock.sender is None, 70)
        yield ("sleep", 0.8)
        sent = yield ("js", m._dock.view, "window.sent")
        results.append({"step": name, "card_front_field": mw.reviewer.card.note().fields[0][:90],
                        "side": mw.reviewer.state, "status": m._dock.status.text(),
                        "last_sent": (sent or [None])[-1], "sent_count": len(sent or []),
                        "clipboard_after": QApplication.clipboard().text()[:60]})
        shot(f"{len(results):02d}-{name.split(':')[0].replace(' ', '-')}")

    QApplication.clipboard().setText("my own clipboard text")

    # 1. Plain card, question side, via the bottom bar button
    yield from search("1 plain card: button")
    # 1b. Same card, answer showing: only the front should be sent
    mw.reviewer._showAnswer()
    yield ("sleep", 2.5)
    yield from search("1b plain card: answer showing")
    next_card()
    yield ("sleep", 3.5)

    # 2. Picture card
    yield from search("2 picture card")
    next_card()
    yield ("sleep", 3.5)

    # 3. Cloze, question then answer side (the cloze back doesn't repeat the front under <hr id=answer>)
    yield from search("3 cloze: question")
    mw.reviewer._showAnswer()
    yield ("sleep", 2.5)
    yield from search("3b cloze: answer showing")
    next_card()
    yield ("sleep", 3.5)

    # 4. Hidden text card, after typing a draft into the chat box first
    yield ("js", m._dock.view, "(document.getElementById('prompt-textarea').innerHTML = '<p>my half-written question</p>', 1)")
    yield from search("4a draft in the box")
    yield ("js", m._dock.view, "(document.getElementById('prompt-textarea').innerHTML = '', 1)")
    yield ("sleep", 2.2)
    yield from search("4b hidden-text card")
    next_card()
    yield ("sleep", 3.5)

    # 5. Code-looking card, after switching to Claude with Tools > 🤖 AI sidebar > Use Claude, using the keyboard
    # shortcut
    use_claude = [a for a in ours[0].actions() if a.text() == "Use Claude"] if ours else []
    if use_claude:
        use_claude[0].trigger()  # what clicking it in the menu does
    yield ("until", lambda: m._dock.loaded and m._dock.site_key == "claude", 10)
    yield ("sleep", 1)
    results.append({"step": "switched AI", "title": m._dock.windowTitle(), "url": m._dock.view.url().toString(),
                    "saved": (mw.addonManager.getConfig("claude_anki_mcp") or {}).get("sidebar_ai"),
                    "ticked": [a.text() for a in ours[0].actions() if a.isChecked()] if ours else None})
    def shortcut():
        act = m._menu_actions["send"]
        results.append({"step": "shortcut", "keys": act.shortcut().toString()})
        act.trigger()  # what the shortcut does; Qt maps the key press to this action
    yield from search("5 code-looking card: shortcut, Claude", shortcut)
    results.append({"step": "no alert ran in the chat page", "alerted": (yield ("js", m._dock.view, "window.alerted"))})

    # 6. Histology card (tagged "histology", a drawing of tissue): the note about histology goes with it
    next_card()
    yield ("sleep", 3.5)
    yield from search("6 histology card")

    # 7. Sign out
    folder = os.path.join(os.path.dirname(m.__file__), "user_files", "sidebar_browser")
    existed = os.path.isdir(folder)
    m.sign_out(False)
    yield ("until", lambda: not os.path.exists(folder), 20)  # sign out keeps trying for up to 30 s on a slow machine
    results.append({"step": "sign out", "folder_existed": existed, "folder_gone": not os.path.exists(folder),
                    "sidebar_closed": m._dock is None, "menu_tick": m._menu_actions["show"].isChecked()})
    finish()


def narrow_check():
    m = sb()
    w = int(os.environ.get("DRIVER_WIDTH", "0"))
    if w:
        mw.resize(w, 800)
    patch_sites()
    from anki.collection import ImportAnkiPackageRequest, ImportAnkiPackageOptions
    mw.col.import_anki_package(ImportAnkiPackageRequest(package_path=DECK, options=ImportAnkiPackageOptions(with_scheduling=False)))
    mw.col.decks.select(mw.col.decks.id_for_name("AI sidebar - try it"))
    mw.moveToState("overview"); yield ("sleep", 1); mw.moveToState("review")
    yield ("until", lambda: mw.state == "review" and mw.reviewer.card is not None, 15)
    yield ("sleep", 1.5)
    m.show(True)
    yield ("until", lambda: m._dock.loaded, 10)
    yield ("sleep", 1.5)
    vis = yield ("js", mw.reviewer.bottom.web, "(() => { const v = (id) => { const e = document.getElementById(id);"
                 " return !!e && getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().width > 0; };"
                 " return {width: innerWidth, full: v('aic-search-card'), small: v('aic-search-card-small')}; })()")
    results.append({"step": "with the sidebar open", "window": mw.width(), "dock": m._dock.width(), "bottom_bar": vis})
    shot(f"size-{mw.width()}")
    which = "aic-search-card" if vis and vis.get("full") else "aic-search-card-small"
    mw.reviewer.bottom.web.eval(f"document.getElementById('{which}').click()")
    yield ("until", lambda: m._dock.sender is not None, 10)
    yield ("until", lambda: m._dock.sender is None, 60)
    yield ("sleep", 0.8)
    sent = yield ("js", m._dock.view, "window.sent")
    results.append({"step": f"clicked {which}", "sent": sent})
    shot(f"size-{mw.width()}-after")
    finish()


def overlap_check():
    """Another add-on (AnkiHub's "View on AnkiHub") puts a button beside Edit in the bottom bar: Explain must not
    cover it, whether it is there from the start or added a moment later."""
    m = sb()
    patch_sites()
    from anki.collection import ImportAnkiPackageRequest, ImportAnkiPackageOptions
    mw.col.import_anki_package(ImportAnkiPackageRequest(package_path=DECK, options=ImportAnkiPackageOptions(with_scheduling=False)))
    mw.col.decks.select(mw.col.decks.id_for_name("AI sidebar - try it"))
    mw.moveToState("overview"); yield ("sleep", 1); mw.moveToState("review")
    yield ("until", lambda: mw.state == "review" and mw.reviewer.card is not None, 15)
    yield ("sleep", 1.5)
    probe = ("(() => { const bs = [...document.querySelectorAll('button')].filter(e => e.offsetWidth > 0 && "
             "getComputedStyle(e).display !== 'none').map(e => { const r = e.getBoundingClientRect(); "
             "return {t: e.textContent.trim(), l: Math.round(r.left), r: Math.round(r.right), "
             "top: Math.round(r.top), b: Math.round(r.bottom)}; }); const hits = []; "
             "for (let i = 0; i < bs.length; i++) for (let j = i + 1; j < bs.length; j++) { "
             "const a = bs[i], c = bs[j]; if (a.l < c.r && c.l < a.r && a.top < c.b && c.top < a.b) "
             "hits.push([a.t, c.t]); } return {buttons: bs, overlaps: hits}; })()")
    before = yield ("js", mw.reviewer.bottom.web, probe)
    results.append({"step": "no other add-on button", "result": before})
    # Late, the way an add-on that adds its button after the bar has loaded does.
    mw.reviewer.bottom.web.eval(
        "(() => { const edit = document.querySelector(\"button[onclick*='edit']\"); const e = document.createElement('button');"
        " e.textContent = 'View on AnkiHub'; e.setAttribute('onclick', \"pycmd('ankihub')\"); "
        "edit.parentNode.insertBefore(e, edit.nextSibling); })()")
    yield ("sleep", 1)
    after = yield ("js", mw.reviewer.bottom.web, probe)
    results.append({"step": "AnkiHub button added later", "result": after})
    shot("overlap-late")
    # Already there when the bar is first built: reload the bottom bar with the button in its HTML.
    def add_early(web_content, context):
        from aqt.reviewer import ReviewerBottomBar
        if isinstance(context, ReviewerBottomBar):
            web_content.body += ("<script>(function(){var ed=document.querySelector(\"button[onclick*='edit']\");"
                                 "if(!ed)return;var e=document.createElement('button');e.textContent='View on AnkiHub';"
                                 "ed.parentNode.insertBefore(e,ed.nextSibling);})();</script>")
    gui_hooks.webview_will_set_content.append(add_early)
    mw.moveToState("overview"); yield ("sleep", 1); mw.moveToState("review")
    yield ("until", lambda: mw.state == "review" and mw.reviewer.card is not None, 15)
    yield ("sleep", 1.5)
    early = yield ("js", mw.reviewer.bottom.web, probe)
    results.append({"step": "AnkiHub button there from the start", "result": early})
    shot("overlap-early")
    finish()


def start():
    mode = os.environ.get("DRIVER_MODE")
    run(narrow_check() if mode == "size" else overlap_check() if mode == "overlap" else scenario())


gui_hooks.profile_did_open.append(lambda: QTimer.singleShot(1500, start))
QTimer.singleShot(240000, finish)  # safety net
