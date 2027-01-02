"""Test-only Anki add-on used by tests/test_real_anki.py: drives real Anki through the AI sidebar's "worth trying"
list with the practice deck (try-it/), clicking the real Explain button, and records what each search put into a
stand-in chat page (the tests run offline, so the real AI sites are replaced by that page). Never shipped.

DRIVER_MODE=size checks the bottom bar at a given window width (DRIVER_WIDTH) instead; DRIVER_MODE=spacing records
where Explain sits beside Edit at several widths, with and without another add-on's button."""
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
# Claude's stand-in also has a model menu (on Opus), so Explain's pick of Sonnet runs in real Anki.
CLAUDE_MODELS = """<div data-cds="ModelSelector" style="position:absolute;bottom:60px;left:10px">
<button type=button id=model aria-haspopup=menu aria-expanded=false style="width:160px;height:30px">Opus 5.6</button>
</div><div id=menus></div><script>
(() => { const b = document.getElementById('model'), menus = document.getElementById('menus');
  const close = () => { menus.innerHTML = ''; b.setAttribute('aria-expanded', 'false'); };
  b.addEventListener('click', () => { if (menus.firstChild) return close(); b.setAttribute('aria-expanded', 'true');
    const m = document.createElement('div'); m.setAttribute('role', 'menu');
    m.style.cssText = 'position:absolute;top:50px;left:10px;width:200px';
    for (const n of ['Opus 5.6', 'Sonnet 5.6', 'Haiku 5.5']) { const it = document.createElement('div');
      it.setAttribute('role', 'menuitem'); it.tabIndex = -1; it.style.height = '24px'; it.textContent = n;
      it.addEventListener('click', () => { b.textContent = n; close(); }); m.appendChild(it); }
    menus.appendChild(m); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') close(); }, true);
})();
</script>"""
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
        page = CHAT % {"name": m.sidebar_sites.SITES[key]["name"]}
        if key == "claude":
            page = page.replace("</body>", CLAUDE_MODELS + "</body>")
        self.view.setHtml(page, QUrl(URLS[key]))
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
    results.append({"step": "model after Explain", "label": (yield ("js", m._dock.view,
                                                             "document.getElementById('model').textContent"))})
    results.append({"step": "no alert ran in the chat page", "alerted": (yield ("js", m._dock.view, "window.alerted"))})

    # 6. Histology card (tagged "histology", a drawing of tissue), in Histology mode: the histology instructions and
    # the note about histology go with it
    m._save_config(sidebar_histology_mode=True)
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
    cover it, whether it is there from the start or added a moment later. At DRIVER_WIDTH if given (a narrow bar shows
    the short "AI" label instead of "Explain")."""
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
    # A button that is there but hidden (visibility: hidden, as Explain is when even "AI" doesn't fit) covers nothing.
    probe = ("(() => { const bs = [...document.querySelectorAll('button')].filter(e => e.offsetWidth > 0 && "
             "getComputedStyle(e).display !== 'none' && getComputedStyle(e).visibility !== 'hidden').map(e => { const r = e.getBoundingClientRect(); "
             "return {t: e.textContent.trim(), id: e.id, l: Math.round(r.left), r: Math.round(r.right), "
             "top: Math.round(r.top), b: Math.round(r.bottom)}; }); const hits = []; "
             "for (let i = 0; i < bs.length; i++) for (let j = i + 1; j < bs.length; j++) { "
             "const a = bs[i], c = bs[j]; if (a.l < c.r && c.l < a.r && a.top < c.b && c.top < a.b) "
             "hits.push([a.t, c.t]); } const ours = document.getElementById('aic-search-card'); "
             "return {buttons: bs, overlaps: hits, width: innerWidth, fit: ours && ours.dataset.fit, "
             "visibility: ours && getComputedStyle(ours).visibility}; })()")
    before = yield ("js", mw.reviewer.bottom.web, probe)
    results.append({"step": "no other add-on button", "result": before})
    # Late, the way an add-on that adds its button after the bar has loaded does.
    mw.reviewer.bottom.web.eval(
        "(() => { const edit = document.querySelector(\"button[onclick*='edit']\"); const e = document.createElement('button');"
        " e.textContent = 'View on AnkiHub'; e.style.marginLeft = '24px'; e.setAttribute('onclick', \"pycmd('ankihub')\"); "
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
                                 "if(!ed)return;var e=document.createElement('button');e.textContent='View on AnkiHub';e.style.marginLeft='24px';"
                                 "ed.parentNode.insertBefore(e,ed.nextSibling);})();</script>")
    gui_hooks.webview_will_set_content.append(add_early)
    mw.moveToState("overview"); yield ("sleep", 1); mw.moveToState("review")
    yield ("until", lambda: mw.state == "review" and mw.reviewer.card is not None, 15)
    yield ("sleep", 1.5)
    early = yield ("js", mw.reviewer.bottom.web, probe)
    results.append({"step": "AnkiHub button there from the start", "result": early})
    shot("overlap-early")
    finish()


SPACING_PROBE = ("(() => { const want = (e) => e.offsetWidth > 0 && getComputedStyle(e).display !== 'none' && getComputedStyle(e).visibility !== 'hidden'; "
                 "const bs = [...document.querySelectorAll('button')].filter(want).map(e => { const r = e.getBoundingClientRect(); "
                 "return {t: e.textContent.trim(), id: e.id, l: Math.round(r.left), r: Math.round(r.right), "
                 "top: Math.round(r.top), b: Math.round(r.bottom)}; }); return {width: innerWidth, buttons: bs, fit: (document.getElementById('aic-search-card')||{dataset:{}}).dataset.fit}; })()")


def spacing_check():
    """The gaps beside Explain in the review bar at several window widths, with no other add-on button, with one
    flush against Edit and with one that keeps a wide margin (as AnkiHub's does), added before or after the bar loads."""
    m = sb()
    patch_sites()
    from anki.collection import ImportAnkiPackageRequest, ImportAnkiPackageOptions
    mw.col.import_anki_package(ImportAnkiPackageRequest(package_path=DECK, options=ImportAnkiPackageOptions(with_scheduling=False)))
    mw.col.decks.select(mw.col.decks.id_for_name("AI sidebar - try it"))
    variant = {"v": ""}
    def add_early(web_content, context):
        from aqt.reviewer import ReviewerBottomBar
        if isinstance(context, ReviewerBottomBar) and variant["v"]:
            web_content.body += ("<script>(function(){var ed=document.querySelector(\"button[onclick*='edit']\");"
                                 "if(!ed)return;var e=document.createElement('button');e.textContent='View on AnkiHub';"
                                 "e.style.marginLeft='%s';ed.parentNode.insertBefore(e,ed.nextSibling);})();</script>"
                                 % variant["v"])
    gui_hooks.webview_will_set_content.append(add_early)
    for v in ("", "0px", "24px"):
        variant["v"] = v
        mw.moveToState("overview"); yield ("sleep", 1); mw.moveToState("review")
        yield ("until", lambda: mw.state == "review" and mw.reviewer.card is not None, 15)
        yield ("sleep", 1.5)
        for side in ("question", "answer"):
            if side == "answer":
                mw.resize(1200, 800); mw.reviewer._showAnswer(); yield ("sleep", 1.5)
            for w in (1400, 1000, 800, 700, 640, 600, 1200):
                mw.resize(w, 800)
                yield ("sleep", 1.2)
                res = yield ("js", mw.reviewer.bottom.web, SPACING_PROBE)
                results.append({"step": f"ankihub {v or 'none'} {side} at {w}", "result": res})
                mw.reviewer.bottom.web.grab().save(os.path.join(OUT, f"bar-{v or 'none'}-{side}-{w}.png"))
    finish()


def decks_scenario():
    from aqt.theme import Theme, theme_manager
    """The deck list's hover buttons in real Anki: real deck browser page, real hover, real clicks, real collection."""
    col = mw.col
    basic = col.models.by_name("Basic")
    def add(deck, text):
        n = col.new_note(basic); n["Front"] = text; n["Back"] = "b"; col.add_note(n, col.decks.id(deck))
    for d, t in (("Med::Pharm", "a"), ("Med::Pharm::Cardio", "b"), ("Med::Pharm::Cardio", "c"), ("Med::Other", "o"),
                 ("Pharm2", "s")):
        add(d, t)
    did = lambda name: col.decks.id_for_name(name)
    queues = lambda name: sorted(col.get_card(c).queue for c in col.find_cards(f'"deck:{name}"'))
    if os.environ.get("DRIVER_THEME") == "dark":
        mw.pm.set_theme(Theme.DARK)
        theme_manager.apply_style()
        yield ("sleep", 1)
    for name in ("Med", "Med::Pharm", "Med::Pharm::Cardio"):
        d = col.decks.get(did(name)); d["collapsed"] = False; col.decks.save(d)
    mw.moveToState("deckBrowser")
    yield ("until", lambda: mw.state == "deckBrowser", 10)
    mw.deckBrowser.refresh()
    yield ("sleep", 2.5)
    web = mw.deckBrowser.web
    PROBE = ("(() => { const bar = document.getElementById('aic-deck-tools'); const row = document.getElementById('%d');"
             " const t = row.closest('table').getBoundingClientRect(); const r = row.getBoundingClientRect();"
             " const b = bar ? bar.getBoundingClientRect() : null;"
             " return {bars: document.querySelectorAll('#aic-deck-tools').length, display: bar && getComputedStyle(bar).display,"
             " buttons: bar ? [...bar.querySelectorAll('button')].filter(x => getComputedStyle(x).display !== 'none').map(x => x.textContent + '|' + x.title) : [],"
             " outside: b ? b.left >= t.right : null, rowMid: r.top + r.height / 2, barMid: b ? b.top + b.height / 2 : null,"
             " barRight: b ? b.right : null, innerWidth: innerWidth, rows: document.querySelectorAll('tr.deck').length}; })()")
    HOVER = "(() => { document.getElementById('%d').dispatchEvent(new MouseEvent('mouseenter')); return 1; })()"
    CLICK = "(() => { document.querySelector('#aic-deck-tools button[data-action=%s]').click(); return 1; })()"
    pharm = did("Med::Pharm")
    results.append({"step": "rows", "rows": (yield ("js", web, "document.querySelectorAll('tr.deck').length"))})
    results.append({"step": "before hover", "probe": (yield ("js", web, PROBE % pharm))})
    yield ("js", web, HOVER % pharm); yield ("sleep", 0.3)
    results.append({"step": "hover", "probe": (yield ("js", web, PROBE % pharm))})
    shot("decks-hover-" + ("dark" if theme_manager.night_mode else "light"))
    results.append({"step": "theme", **(yield ("js", web, "(() => { const c = getComputedStyle(document.body).backgroundColor.match(/\\d+/g).map(Number);"
        " const b = [...document.querySelectorAll('#aic-deck-tools button')].find(x => getComputedStyle(x).display !== 'none'); const was = getComputedStyle(b).backgroundColor;"
        " return {bg: c, bg_luma: 0.299*c[0] + 0.587*c[1] + 0.114*c[2], btn_font_px: parseFloat(getComputedStyle(b).fontSize),"
        " bar: (() => { const r = document.getElementById('aic-deck-tools').getBoundingClientRect();"
        " return [r.left, r.top, r.width, r.height]; })()}; })()")), "night": bool(theme_manager.night_mode)})
    yield ("sleep", 0.3)
    t = results[-1]
    from aqt.qt import QPoint
    off = web.mapTo(mw, QPoint(0, 0))
    bg = t["bg"]
    for attempt in range(10):
        # Ask for a fresh frame each time: on macOS a headless grab can return the frame from before the hover was painted.
        web.update(); web.repaint(); mw.repaint()
        img = mw.grab().toImage(); x, y, w, h = [int(v) for v in t["bar"]]; x += off.x(); y += off.y()
        ratio = img.devicePixelRatio() or 1  # Retina screens (macOS): the grab has 2x the pixels
        x, y, w, h = [int(round(v * ratio)) for v in (x, y, w, h)]
        bgc = img.pixelColor(x + w + 20, y + h // 2)
        # Some platforms' headless grab returns the window without the web page's pixels; then colours can't be judged
        # from it. Detect that by the page background not matching what the page says it is.
        t["grab_shows_page"] = abs(bgc.red() - bg[0]) + abs(bgc.green() - bg[1]) + abs(bgc.blue() - bg[2]) <= 30
        t["grab_bg"] = [bgc.red(), bgc.green(), bgc.blue()]
        ink = 0
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                c = img.pixelColor(xx, yy)
                if abs(c.red() - bgc.red()) + abs(c.green() - bgc.green()) + abs(c.blue() - bgc.blue()) > 60:
                    ink += 1
        if ink > 40:
            break
        yield ("sleep", 0.5)
    t["ink_pixels"] = ink
    t["grab_attempts"] = attempt + 1
    t["grab_info"] = {"size": [img.width(), img.height()], "dpr": ratio, "bar_px": [x, y, w, h], "off": [off.x(), off.y()]}
    img.save(os.path.join(OUT, "grab-" + ("dark" if theme_manager.night_mode else "light") + ".png")); 
    # The bar asks Anki on each hover whether an AI is connected; Anki must really answer (here: none).
    yield ("js", web, "(() => { window.__aiAns = null; pycmd('aiconnector:deck:ai', (a) => { window.__aiAns = a; }); return 1; })()")
    yield ("sleep", 0.5)
    results.append({"step": "ai query", "answer": (yield ("js", web, "window.__aiAns"))})
    # Not connected to an AI here: the (hidden) sort button sends nothing and copies nothing if clicked anyway.
    from aqt.qt import QApplication
    QApplication.clipboard().setText("clipboard before")
    yield ("js", web, CLICK % "send"); yield ("sleep", 0.5)
    results.append({"step": "send", "clipboard": QApplication.clipboard().text()})
    yield ("js", web, CLICK % "suspend"); yield ("sleep", 1.5)
    results.append({"step": "suspend", "pharm_tree": queues("Med::Pharm"), "other": queues("Med::Other"),
                    "pharm2": queues("Pharm2")})
    # the page re-renders after the operation: the buttons must still be there exactly once and still work
    yield ("sleep", 1)
    yield ("js", web, HOVER % pharm); yield ("sleep", 0.3)
    results.append({"step": "after refresh", "probe": (yield ("js", web, PROBE % pharm))})
    yield ("js", web, CLICK % "unsuspend"); yield ("sleep", 1.5)
    results.append({"step": "unsuspend", "pharm_tree": queues("Med::Pharm")})
    # undo: suspend again, then Edit > Undo puts it back in one step
    yield ("js", web, HOVER % pharm); yield ("js", web, CLICK % "suspend"); yield ("sleep", 1.5)
    suspended = queues("Med::Pharm")
    mw.undo(); yield ("sleep", 1.5)
    results.append({"step": "undo", "suspended": suspended, "after_undo": queues("Med::Pharm")})
    # a different deck's row: the bar follows it, and clicking acts on that deck only
    other = did("Med::Other")
    yield ("js", web, HOVER % other); yield ("sleep", 0.3)
    results.append({"step": "other row", "probe": (yield ("js", web, PROBE % other))})
    yield ("js", web, CLICK % "suspend"); yield ("sleep", 1.5)
    results.append({"step": "suspend other", "other": queues("Med::Other"), "pharm": queues("Med::Pharm")})
    # the new-cards button: a review card (in its own subdeck, added only now so the steps above keep three new cards)
    # must stay untouched while the tree's new cards are suspended, then unsuspended by a second click; Undo reverts it
    n = col.new_note(basic); n["Front"] = "r"; n["Back"] = "b"; col.add_note(n, col.decks.id("Med::Pharm::Rev"))
    rev = n.cards()[0].id
    col.sched.set_due_date([rev], "5")
    mw.deckBrowser.refresh(); yield ("sleep", 1.5)
    def split():
        cards = [col.get_card(c) for c in col.find_cards('"deck:Med::Pharm"')]
        return {"new": sorted(c.queue for c in cards if c.type == 0), "review": [c.queue for c in cards if c.id == rev],
                "review_type": col.get_card(rev).type, "other": queues("Med::Other"), "pharm2": queues("Pharm2")}
    results.append({"step": "new before", **split()})
    yield ("js", web, HOVER % pharm); yield ("sleep", 0.3)
    yield ("js", web, CLICK % "new"); yield ("sleep", 1.5)
    results.append({"step": "new suspend", **split()})
    yield ("js", web, HOVER % pharm); yield ("sleep", 0.3)
    yield ("js", web, CLICK % "new"); yield ("sleep", 1.5)
    results.append({"step": "new unsuspend", **split()})
    yield ("js", web, HOVER % pharm); yield ("sleep", 0.3)
    yield ("js", web, CLICK % "new"); yield ("sleep", 1.5)
    suspended = split()
    mw.undo(); yield ("sleep", 1.5)
    results.append({"step": "new undo", "suspended": suspended, "after_undo": split()})
    # a row's normal behaviour still works (the click goes through to Anki's own handler, e.g. opening the deck)
    yield ("js", web, "(() => { document.querySelector('a.deck').click(); return 1; })()"); yield ("sleep", 1.5)
    results.append({"step": "deck click opens overview", "state": mw.state})
    mw.moveToState("deckBrowser"); yield ("sleep", 1.5)
    # a deck deleted behind the page's back: clicking must not crash
    yield ("js", web, HOVER % other)
    col.decks.remove([other])
    yield ("js", web, CLICK % "send"); yield ("sleep", 0.8)
    results.append({"step": "deleted deck", "alive": True})
    finish()


def failed_explain_check():
    """An Explain that stops with a message (here: a ChatGPT page that isn't the user's own chat) still gives the
    keyboard back to Anki, so the review keys (Space, 1-4, what a phone remote types) keep working."""
    from anki.collection import ImportAnkiPackageRequest, ImportAnkiPackageOptions
    from PyQt6.QtTest import QTest
    m = sb()
    patch_sites()
    URLS["chatgpt"] = "https://chatgpt.com/share/0193-someone-elses-chat"
    mw.col.import_anki_package(ImportAnkiPackageRequest(package_path=DECK, options=ImportAnkiPackageOptions(with_scheduling=False)))
    mw.col.decks.select(mw.col.decks.id_for_name("AI sidebar - try it"))
    mw.moveToState("overview"); yield ("sleep", 1)
    mw.moveToState("review")
    yield ("until", lambda: mw.state == "review" and mw.reviewer.card is not None, 15)
    yield ("sleep", 1.5)
    m.show(True)
    m._dock.site_key = None
    m._dock.open_site("chatgpt")
    yield ("until", lambda: m._dock.loaded, 10)
    # Like ChatGPT's own page, signed in or not: its message box has the page's focus, so keys that reach the page
    # are typed into it.
    yield ("js", m._dock.view, "(document.getElementById('prompt-textarea').focus(), 1)")
    yield ("sleep", 1)

    def state(tag):
        f = QApplication.focusWidget()
        results.append({"step": tag, "open": bool(m._dock and m._dock.isVisible()), "side": mw.reviewer.state,
                        "card": mw.reviewer.card.id if mw.reviewer.card else None,
                        "focus": "dock" if f is not None and m._in_dock(f) else "mw" if f is not None and f.window() is mw else str(f),
                        "status": m._dock.status.text(), "url": m._dock.view.url().toString()})

    mw.reviewer.bottom.web.eval("document.getElementById('aic-search-card').click()")
    yield ("until", lambda: m._dock.sender is not None, 10)
    yield ("until", lambda: m._dock.sender is None, 70)
    yield ("sleep", 1)
    state("after the failed Explain")
    QTest.keyClick(mw.windowHandle(), Qt.Key.Key_Space)   # the remote: show the answer
    yield ("sleep", 1.5)
    state("after Space")
    QTest.keyClick(mw.windowHandle(), Qt.Key.Key_3)       # the remote: Good
    yield ("sleep", 1.5)
    state("after 3")
    results.append({"step": "typed into the chat box", "text": (yield ("js", m._dock.view,
                    "document.getElementById('prompt-textarea').innerText"))})
    finish()


def start():
    mode = os.environ.get("DRIVER_MODE")
    run(failed_explain_check() if mode == "failed_explain" else decks_scenario() if mode == "decks" else overlap_check() if mode == "overlap" else spacing_check() if mode == "spacing" else narrow_check() if mode == "size" else scenario())


gui_hooks.profile_did_open.append(lambda: QTimer.singleShot(1500, start))
QTimer.singleShot(240000, finish)  # safety net
