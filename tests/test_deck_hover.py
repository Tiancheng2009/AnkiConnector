"""Deck list hover buttons (deck_actions.py) stay reachable under a real mouse, in Chromium driven by Playwright.

Regression for "I hover a row, go for a row's button, and it disappears before I can click it": the bar sat 6px
outside the table (a gap to cross), hid 150ms after the pointer left, and jumped to any neighbouring row a slightly
curved path toward the buttons cut across. Here a real pointer moves along curved and diagonal paths, and each click
must reach the right button for the right deck (pycmd gets action:deckid). Also checks the bar touches the table and
spans the row, the hide grace, that the bar still follows a row the pointer settles on, and the strip beside the table.

Loads deck_actions.py without Anki. Needs `pip install playwright` and a Chromium for it (`python -m playwright
install chromium`, or PLAYWRIGHT_CHROMIUM=<binary>). Skips if Playwright isn't installed, except on GitHub Actions,
where that is a failure. Run from the repo root: python tests/test_deck_hover.py"""
import importlib.util, json, os, sys, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    if os.environ.get("GITHUB_ACTIONS"):
        print("FAIL Playwright isn't installed (the deck hover regression tests can't run)\n0 passed, 1 failed")
        sys.exit(1)
    print("SKIP: Playwright isn't installed\n0 passed, 0 failed")
    sys.exit(0)

ok = fail = 0
MODE = ""  # which run the check belongs to: with the AI connected (send button shown) or not


def check(label, cond, detail=""):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + MODE + label + ("" if cond or not detail else f"  ({detail})"))

# deck_actions.py imports aqt only inside its hook functions, so the script can be built without Anki.
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.deck_actions", os.path.join(ROOT, "deck_actions.py"))
da = importlib.util.module_from_spec(spec); sys.modules[spec.name] = da; spec.loader.exec_module(da)

ROWS = "".join(f"<tr class='deck' id='{i}'><td style='padding:4px'>Deck {i}</td><td>12</td></tr>" for i in range(1, 8))
HTML = (f"<!doctype html><html><body><center><table id=t cellspacing=0 style='width:400px'>{ROWS}</table></center>"
        f"{da.deck_js()}</body></html>")
REST = (10, 390)  # far from the table and the bar: nothing hovered


def launch(p):
    exe = os.environ.get("PLAYWRIGHT_CHROMIUM") or (
        "/opt/pw-browsers/chromium" if os.path.exists("/opt/pw-browsers/chromium") else None)
    if exe:
        return p.chromium.launch(executable_path=exe, args=["--no-sandbox"])
    try:
        return p.chromium.launch(args=["--no-sandbox"])
    except Exception as e:  # Playwright's Chromium didn't install: the runner's Google Chrome
        print(f"Playwright's Chromium failed ({str(e).splitlines()[0]}); trying Google Chrome")
        return p.chromium.launch(channel="chrome", args=["--no-sandbox"])


with sync_playwright() as p:
    browser = launch(p)
    for AI in ("Claude", ""):  # with the AI connected: three buttons (send first); without: two
        MODE = "[AI connected] " if AI else "[no AI] "
        page = browser.new_page(viewport={"width": 800, "height": 400})
        page.set_content(HTML)
        # Anki's side: the bar asks on every hover whether an AI is connected (AI_QUERY); a click sends action:deckid.
        page.evaluate("ai => { window.pycmd = (m, cb) => { if (m === %s) { window.__asked = (window.__asked || 0) + 1; if (cb) cb(ai); return; } window.__m = m; }; }"
                      % json.dumps(da.AI_QUERY), AI)
        shown_buttons = [b for b in da.buttons() if AI or b[0] != da.SEND]
        mouse = page.mouse
        row = lambda i: page.locator(f"tr[id='{i}']").bounding_box()
        button = lambda n: (page.locator("#aic-deck-tools button:visible").nth(n).bounding_box()   # hidden bar: a dead spot
                            or {"x": 0, "y": 0, "width": 0, "height": 0})
        bar_box = lambda: page.evaluate("(() => { const r = document.getElementById('aic-deck-tools')"
                                        ".getBoundingClientRect(); return {x: r.left, y: r.top, h: r.height}; })()")
        shown = lambda: page.evaluate("getComputedStyle(document.getElementById('aic-deck-tools')).display") == "flex"
        want = lambda n, deck: f"aiconnector:deck:{shown_buttons[n][0]}:{deck}"

        def reset(ms=600):
            mouse.move(*REST); page.wait_for_timeout(ms)

        def click(x, y):
            page.evaluate("window.__m = null"); mouse.click(x, y); return page.evaluate("window.__m")

        # Geometry: the bar touches the table edge and spans the hovered row's full height (nothing to cross).
        reset()
        r = row(3); mouse.move(r["x"] + 50, r["y"] + r["height"] / 2); page.wait_for_timeout(50)
        t = page.locator("#t").bounding_box(); b = bar_box()
        check("bar shown on hover", shown())
        check("bar starts at the table's right edge (no gap)", abs(b["x"] - (t["x"] + t["width"])) < 1, b)
        check("bar spans the row's full height", abs(b["y"] - r["y"]) < 1 and abs(b["h"] - r["height"]) < 1, (b, r))
        first = button(0)
        check("buttons still sit visibly apart from the table", first["x"] > t["x"] + t["width"] + 2, first)

        # Hide grace: leaving for empty space keeps the bar a moment (it was 150ms), then hides it.
        mouse.move(*REST); page.wait_for_timeout(250)
        check("bar still there 250ms after the pointer leaves", shown())
        page.wait_for_timeout(500)
        check("bar hides once the pointer has left for good", not shown())

        # Curved paths from row 3 to each button, bulging one row height into the row above or below on the way.
        for n in range(len(shown_buttons)):
            for dy in (-1, 1):
                reset(300)
                r = row(3); sx, sy = r["x"] + r["width"] * 0.5, r["y"] + r["height"] / 2
                mouse.move(sx, sy); page.wait_for_timeout(50)
                bt = button(n); bx, by = bt["x"] + bt["width"] / 2, bt["y"] + bt["height"] / 2
                for k in range(1, 26):
                    f = k / 25
                    mouse.move(sx + (bx - sx) * f, sy + (by - sy) * f + dy * r["height"] * 4 * f * (1 - f))
                    page.wait_for_timeout(8)
                got = click(bx, by)
                check(f"curved path to button {n} ({'over row 2' if dy < 0 else 'over row 4'}) clicks row 3's button",
                      got == want(n, 3), got)

        # Diagonal from row 3 straight to row 5's buttons (crosses row 4 heading right).
        for n in range(len(shown_buttons)):
            reset(300)
            r5 = row(5); mouse.move(r5["x"] + 5, r5["y"] + 3); page.wait_for_timeout(30)
            bt = button(n); tx, ty = bt["x"] + bt["width"] / 2, r5["y"] + r5["height"] / 2
            reset()
            r3 = row(3); sx, sy = r3["x"] + r3["width"] * 0.4, r3["y"] + r3["height"] / 2
            mouse.move(sx, sy); page.wait_for_timeout(50)
            for k in range(1, 26):
                f = k / 25; mouse.move(sx + (tx - sx) * f, sy + (ty - sy) * f); page.wait_for_timeout(8)
            page.wait_for_timeout(30)
            got = click(tx, ty)
            check(f"diagonal from row 3 to row 5's button {n} clicks row 5's button", got == want(n, 5), got)

        # Browsing down the list still moves the bar at once (no delay when not heading for the bar).
        reset()
        for i in (5, 6):
            r = row(i); mouse.move(r["x"] + 50, r["y"] + r["height"] / 2); page.wait_for_timeout(30)
        b = bar_box(); r6 = row(6)
        check("moving down the list moves the bar to the row reached, at once", shown() and abs(b["y"] - r6["y"]) < 1, b)
        page.wait_for_timeout(300)
        last = len(shown_buttons) - 1
        bt = button(last); got = click(bt["x"] + 5, bt["y"] + 5)
        check("... and its button acts on that row", got == want(last, 6), got)

        # A row cut across while heading for the bar: the bar waits; if the pointer stops on that row, the bar follows.
        reset()
        r3 = row(3); r4 = row(4)
        mouse.move(r3["x"] + 100, r3["y"] + r3["height"] / 2); page.wait_for_timeout(50)
        mouse.move(r4["x"] + 130, r4["y"] + r4["height"] / 2, steps=4)  # down-right, mostly right, onto row 4
        b = bar_box()
        check("entering a row while heading right toward the bar keeps the bar on the first row", abs(b["y"] - r3["y"]) < 1, b)
        page.wait_for_timeout(600)
        b = bar_box()
        check("the pointer settling on that row moves the bar there", shown() and abs(b["y"] - r4["y"]) < 1, b)
        bt = button(0); got = click(bt["x"] + bt["width"] / 2, bt["y"] + bt["height"] / 2)
        check("... and its button acts on the row the pointer settled on", got == want(0, 4), got)

        # The same row, but the pointer then moves left (not toward the bar): the bar follows at once.
        reset()
        r3 = row(3); r4 = row(4)
        mouse.move(r3["x"] + 100, r3["y"] + r3["height"] / 2); page.wait_for_timeout(50)
        mouse.move(r4["x"] + 130, r4["y"] + r4["height"] / 2, steps=4)
        mouse.move(r4["x"] + 110, r4["y"] + r4["height"] / 2, steps=2); page.wait_for_timeout(30)
        b = bar_box()
        check("moving left on the new row moves the bar there without waiting", abs(b["y"] - r4["y"]) < 1, b)

        # The strip beside the table (where the bar goes): the bar follows the row the pointer is level with.
        reset()
        r2 = row(2); r6 = row(6); t = page.locator("#t").bounding_box()
        mouse.move(r2["x"] + 50, r2["y"] + r2["height"] / 2); page.wait_for_timeout(50)
        strip_x = t["x"] + t["width"] + 20
        mouse.move(strip_x, r2["y"] + r2["height"] / 2, steps=3)
        mouse.move(strip_x, r6["y"] + r6["height"] / 2, steps=8); page.wait_for_timeout(30)
        b = bar_box()
        check("in the strip beside the table the bar follows the row the pointer is level with",
              shown() and abs(b["y"] - r6["y"]) < 1, b)
        bt = button(1); got = click(bt["x"] + bt["width"] / 2, bt["y"] + bt["height"] / 2)
        check("... and its button acts on that row", got == want(1, 6), got)

        # Leaving the bar up and to the right sweeps through the strip beside rows 5..3 without touching the bar or a
        # row: the bar must still hide afterwards (it must not stay stuck beside a row nobody is pointing at).
        mouse.move(t["x"] + t["width"] + 250, r2["y"] + r2["height"] / 2, steps=3); page.wait_for_timeout(700)
        check("leaving through the strip beside other rows, the bar still hides", not shown())

        # Leaving a row and coming back before the bar hides still asks Anki again whether the AI is connected, so the
        # send button follows the connection (the bar used to skip that when it was still showing for that row).
        reset()
        r3 = row(3); mouse.move(r3["x"] + 50, r3["y"] + r3["height"] / 2); page.wait_for_timeout(50)
        before = page.evaluate("window.__asked")
        mouse.move(r3["x"] - 30, r3["y"] + r3["height"] / 2); page.wait_for_timeout(100)
        check("... and the bar is still there just after leaving", shown())
        mouse.move(r3["x"] + 50, r3["y"] + r3["height"] / 2); page.wait_for_timeout(50)
        check("coming back to the same row before the bar hides asks Anki about the AI again",
              page.evaluate("window.__asked") == before + 1, (before, page.evaluate("window.__asked")))
    browser.close()

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
