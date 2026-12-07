# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Tiancheng Zheng. Based on Anki Terminator by Shige (https://github.com/shigeyukey/Anki-Terminator-).
# Licensed under the GNU Affero General Public License v3; see LICENSE-AGPL. The rest of the add-on is MIT (LICENSE).
"""Checks that the AI sidebar still works on the real ChatGPT, Claude and Gemini pages, and finds a fix when it doesn't.

For each site it opens the page in Chromium (headed; under xvfb on Linux servers), runs the add-on's own
sidebar_paste.js, and does what "Explain" does, except that it never sends anything:

1. finds the message box with the selectors in sidebar_sites.json;
2. pastes text with a real Ctrl+V (Cmd+V on macOS), and checks it landed;
3. pastes a small image the same way, and checks the page shows an attachment (signed-in runs only);
4. checks the site's send button can be found (Enter is what the add-on presses first).

When a selector no longer matches but the box, attachment or send button can still be found another way, it writes
new selectors (with --write-fixes) and bumps the version. The daily workflow turns that into a pull request; once
merged, the fix reaches users in the next add-on release.

No account is ever signed in on GitHub, and no cookies or passwords are ever stored there. The daily workflow checks
what a signed-out visitor sees (ChatGPT and Gemini show their chat box signed out; Claude doesn't, so it shows as
"couldn't check"). To check signed in, run it on your own computer with your own browser profile, which never
leaves it; sign in by hand in the window that opens the first time:

    python scripts/watch_sidebar_sites.py --profile ~/.aiconnector-site-check --out report [--sites claude]

--profile is refused on CI servers.

Writes report/report.json, report/report.md and a screenshot of each message box area (never the whole page, so no
chat history ends up in the report).
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import struct
import sys
import time
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import sidebar_sites  # noqa: E402

PASTE_JS = open(os.path.join(ROOT, "sidebar_paste.js"), encoding="utf-8").read()
TEST_TEXT = "AIConnector site check - please ignore. Q: What does the mitral valve do?"
# The size of the add-on's panel (sidebar.SIDEBAR_START_WIDTH): chat sites lay themselves out differently in a
# narrow window, so the check looks at them the way the panel shows them.
VIEWPORT = {"width": 480, "height": 900}
BLOCKED = ("just a moment", "verify you are human", "unusual activity", "access denied", "are you a robot",
           "checking your browser")


def png(width: int = 48, height: int = 32) -> bytes:
    """A small solid PNG, made without any image library."""
    row = b"\x00" + bytes([40, 120, 200]) * width
    raw = row * height
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


PASTE_KEY = "Meta+V" if sys.platform == "darwin" else "Control+V"


def paste(page, text: str | None = None, image: bytes | None = None) -> None:
    """Put text or a PNG on the clipboard through the browser, then press the real paste key, like a person."""
    if text is not None:
        isolated(page, f"navigator.clipboard.writeText({json.dumps(text)}).then(() => 1)")
    else:
        isolated(page, f"""(async (bytes) => {{
            const blob = new Blob([new Uint8Array(bytes)], {{type: "image/png"}});
            await navigator.clipboard.write([new ClipboardItem({{"image/png": blob}})]);
            return 1;
        }})({json.dumps(list(image or b""))})""")
    time.sleep(0.3)
    page.keyboard.press(PASTE_KEY)


def isolated(page, expression: str):
    """Evaluate in a JavaScript world of our own, like the add-on does: the page's scripts can't see or replace
    our code there (e.g. by defining window.__aic first to grade its own homework)."""
    cdp = page.context.new_cdp_session(page)
    try:
        frame = cdp.send("Page.getFrameTree")["frameTree"]["frame"]["id"]
        ctx = cdp.send("Page.createIsolatedWorld", {"frameId": frame, "worldName": "aiconnector-check"})
        r = cdp.send("Runtime.evaluate", {"expression": expression, "contextId": ctx["executionContextId"],
                                          "returnByValue": True, "awaitPromise": True})
    finally:
        cdp.detach()
    if r.get("exceptionDetails"):
        raise RuntimeError(r["exceptionDetails"].get("text", "script error"))
    return r["result"].get("value")


def aic(page, call: str):
    return json.loads(isolated(page, PASTE_JS + "\n" + call))


def find_new(page, mode: str, inputs: list[str]):
    return isolated(page, f"({FIND_NEW_JS})({json.dumps([mode, inputs])})")


# Finds elements that appeared after a paste near the message box (an attachment), or a send button near it,
# and suggests a selector for each. Runs in the page.
FIND_NEW_JS = """
([mode, inputSelectors]) => {
  const box = (() => { for (const s of inputSelectors) { try { const e = document.querySelector(s); if (e) return e; }
                       catch (e) {} } return null; })() || document.activeElement;
  let area = box; for (let i = 0; i < 7 && area && area.parentElement; i++) area = area.parentElement;
  area = area || document.body;
  const sel = (el) => {
    const tag = el.tagName.toLowerCase();
    for (const a of ["data-testid", "data-test-id", "aria-label"]) {
      const v = el.getAttribute(a); if (v && v.length < 60) return `${tag}[${a}=${JSON.stringify(v)}]`;
    }
    const cls = [...el.classList].filter((c) => /^[a-zA-Z][\\w-]{2,}$/.test(c) && !/\\d{2,}|__|^css-|^sc-/.test(c));
    return cls.length ? `${tag}.${cls.slice(0, 2).map((c) => CSS.escape(c)).join(".")}` : null;
  };
  if (mode === "mark") { area.querySelectorAll("*").forEach((e) => e.setAttribute("data-aic-seen", "1")); return null; }
  if (mode === "new") {
    const fresh = [...area.querySelectorAll("*:not([data-aic-seen])")]
      .filter((e) => e !== box && !box.contains(e) && (e.tagName === "IMG" || e.querySelector("img")));
    for (const e of fresh) {
      let el = e;  // the outermost new element: the attachment's own box
      while (el.parentElement && !el.parentElement.hasAttribute("data-aic-seen")) el = el.parentElement;
      const s = sel(el) || sel(e); if (s) return s;
    }
    return null;
  }
  if (mode === "send") {
    // Only a button in the message box's own form (or the few elements around it), labelled as sending, and
    // never one that shares, copies, links or deletes: the add-on applies the same rule before clicking.
    let form = box.closest("form");
    if (!form) { form = box; for (let i = 0; i < 4 && form.parentElement; i++) form = form.parentElement; }
    const NOT_SEND = /share|link|copy|delete|remove|feedback|report|public|export|download|upload|attach/i;
    for (const b of form.querySelectorAll("button")) {
      const label = [b.getAttribute("aria-label"), b.getAttribute("data-testid"), b.getAttribute("title"),
                     b.textContent].join(" ");
      if (NOT_SEND.test(label)) continue;
      if (/^\\s*(send|submit)\\b/i.test(b.getAttribute("aria-label") || b.getAttribute("data-testid") || b.textContent || "")
          || b.type === "submit") return sel(b);
    }
    return null;
  }
}
"""


def check_site(context, key: str, site: dict, out_dir: str, signed_in: bool) -> dict:
    name = site["name"]
    result: dict = {"site": key, "name": name, "signed_in": signed_in, "status": "ok", "notes": [], "fix": {}}
    page = context.new_page()
    try:
        page.goto(site["url"], wait_until="domcontentloaded", timeout=60_000)
        origin = "https://" + sidebar_sites.host_of(page.url) if sidebar_sites.host_of(page.url) else None
        if origin:
            context.grant_permissions(["clipboard-read", "clipboard-write"], origin=origin)
        found = None
        for _ in range(30):  # the chat apps take a few seconds to draw their box
            time.sleep(1)
            if not sidebar_sites.is_chat_page(page.url, key):
                continue  # like the add-on: never run anything on a sign-in or other page
            found = aic(page, f"window.__aic.focus({json.dumps(site['input'])})")
            if found.get("found") and not found.get("guessed"):
                break
        title = (page.title() or "").lower()
        body = (page.inner_text("body", timeout=5000) or "")[:3000].lower()
        if not found or not found.get("found"):
            blocked = any(b in title or b in body for b in BLOCKED)
            result["status"] = "unchecked"
            result["notes"].append("The site showed a bot check, so nothing could be checked." if blocked else
                                   "No message box (this site needs signing in). Check it signed in on your own "
                                   "computer: scripts/watch_sidebar_sites.py --profile <folder>.")
            page.screenshot(path=os.path.join(out_dir, f"{key}.png"), clip={"x": 0, "y": 0, "width": VIEWPORT["width"],
                                                                             "height": 300})
            return result

        # 1. the message box
        if found.get("guessed"):
            suggestion = (found.get("box") or {}).get("suggested")
            if suggestion and aic(page, f"window.__aic.focus({json.dumps([suggestion])})").get("guessed") is False:
                result["fix"]["input"] = [suggestion] + [s for s in site["input"] if s != suggestion]
                result["status"] = "fixed"
                result["notes"].append(f"Message box selectors stopped matching; found it as `{suggestion}`.")
            else:
                result["status"] = "broken"
                result["notes"].append("Message box selectors stopped matching, and no stable selector was found. "
                                       "Candidates: " + json.dumps(aic(page, "window.__aic.candidates()"))[:1500])
        inputs = result["fix"].get("input", site["input"])

        # 2. text, by a real paste
        aic(page, f"window.__aic.focus({json.dumps(inputs)})")
        paste(page, text=TEST_TEXT)
        time.sleep(1)
        if aic(page, f"window.__aic.contains({json.dumps(inputs)}, {json.dumps(TEST_TEXT)})").get("contains"):
            result["notes"].append("Text paste works.")
        elif aic(page, f"window.__aic.insertText({json.dumps(inputs)}, {json.dumps(TEST_TEXT)})").get("contains"):
            result["notes"].append("A real paste didn't land, but the add-on's fallback (typing it in) works.")
        else:
            result["status"] = "broken"
            result["notes"].append("Text could not be put into the message box at all.")

        # 3. the send button (not clicked)
        clicked_check = isolated(page, "(sels => sels.some((s) => { try { return [...document.querySelectorAll(s)]"
                                 ".some((b) => b.getBoundingClientRect().width > 0); } catch (e) { return false; } }))"
                                 f"({json.dumps(site['submit'])})")
        if not clicked_check:
            guess = find_new(page, "send", inputs)
            if guess:
                result["fix"]["submit"] = [guess] + [s for s in site["submit"] if s != guess][:19]
                result["status"] = "fixed" if result["status"] == "ok" else result["status"]
                result["notes"].append(f"Send button selectors stopped matching; found it as `{guess}`.")
            else:
                result["notes"].append("Send button not found (Enter still sends; the button is only a fallback).")

        # 4. an image, by a real paste (only meaningful signed in: signed-out pages often refuse uploads)
        if result["signed_in"]:
            before = aic(page, f"window.__aic.attachments({json.dumps(site['attachments'])})")["count"]
            find_new(page, "mark", inputs)
            aic(page, f"window.__aic.focus({json.dumps(inputs)})")
            paste(page, image=png())
            after = before
            for _ in range(15):
                time.sleep(1)
                after = aic(page, f"window.__aic.attachments({json.dumps(site['attachments'])})")["count"]
                if after > before:
                    break
            if after > before:
                result["notes"].append("Image paste works.")
            else:
                guess = find_new(page, "new", inputs)
                if guess:
                    result["fix"]["attachments"] = [guess] + [s for s in site["attachments"] if s != guess][:19]
                    result["status"] = "fixed" if result["status"] == "ok" else result["status"]
                    result["notes"].append(f"Attachment selectors stopped matching; the image shows as `{guess}`.")
                else:
                    result["status"] = "broken"
                    result["notes"].append("Pasting an image showed no attachment.")
        else:
            result["notes"].append("Image paste not checked (needs signing in).")

        # A picture of the message box area only, then empty the box. Nothing is ever sent.
        try:
            area = page.locator(":focus").first
            box = area.bounding_box()
            if box:
                y = max(0, box["y"] - 200)
                page.screenshot(path=os.path.join(out_dir, f"{key}.png"),
                                clip={"x": 0, "y": y, "width": VIEWPORT["width"], "height": min(400, VIEWPORT["height"] - y)})
        except Exception:  # noqa: BLE001 - the picture is only a help
            pass
        page.keyboard.press("Meta+A" if sys.platform == "darwin" else "Control+A")
        page.keyboard.press("Delete")
    except Exception as e:  # noqa: BLE001
        result["status"] = "unchecked"
        result["notes"].append(f"The check itself failed: {type(e).__name__}: {str(e)[:300]}")
    finally:
        page.close()
    return result


def write_fixes(results: list[dict]) -> bool:
    fixes = {r["site"]: r["fix"] for r in results if r["fix"]}
    if not fixes:
        return False
    with open(sidebar_sites.BUNDLED, encoding="utf-8") as f:
        data = json.load(f)
    for key, fix in fixes.items():
        data["sites"][key].update(fix)
    data["version"] += 1
    data["updated"] = datetime.date.today().isoformat()
    sidebar_sites.validate(data)
    with open(sidebar_sites.BUNDLED, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=4) + "\n")
    return True


def report_md(results: list[dict]) -> str:
    icon = {"ok": "✅", "fixed": "🔧", "broken": "❌", "unchecked": "⚪"}
    lines = ["# AI sidebar site check", "", "| Site | Result | Signed in | Notes |", "|---|---|---|---|"]
    for r in results:
        notes = "<br>".join(n.replace("|", "\\|") for n in r["notes"])
        lines.append(f"| {r['name']} | {icon[r['status']]} {r['status']} | {'yes' if r['signed_in'] else 'no'} "
                     f"| {notes} |")
    lines += ["", "✅ works · 🔧 a site changed and new selectors were found (see the pull request) · ❌ broken, "
              "needs a person · ⚪ couldn't be checked"]
    return "\n".join(lines) + "\n"


def chromium(p, persistent_folder: str | None = None, **options):
    """Playwright's own Chromium; if it couldn't be installed on this system, the machine's Google Chrome instead
    (GitHub's runners have it). Returns (browser or None, context-or-None)."""
    for extra in ({}, {"channel": "chrome"}):
        try:
            if persistent_folder:
                return None, p.chromium.launch_persistent_context(persistent_folder, **options, **extra)
            return p.chromium.launch(**options, **extra), None
        except Exception as e:  # noqa: BLE001 - try the next browser, then give up
            if extra:
                raise
            print(f"Playwright's Chromium didn't start ({type(e).__name__}); trying Google Chrome.", flush=True)


def _addr(url: str) -> str:
    """An address without its query or fragment (they can hold one-time tokens)."""
    from urllib.parse import urlsplit
    try:
        u = urlsplit(url)
    except ValueError:
        return "?"
    return f"{u.scheme}://{u.netloc}{u.path}" if u.netloc else f"{u.scheme}:{u.path}"[:80]


def trace_sign_in(context, out_dir: str, url: str = "https://claude.ai/login") -> list:
    """Signed out, nothing typed: press each "Continue with ..." button on the login page and record where the page
    and any pop-up go (addresses without queries), and whether the pop-up closes itself. Lets the add-on's sign-in
    rules (sidebar_sites.SIGN_IN_HOSTS) be checked against what the site really does."""
    results = []
    context.set_default_timeout(15_000)
    context.on("dialog", lambda d: d.dismiss())
    print("Tracing sign-in at", url, flush=True)
    page = context.new_page()
    page.goto(url, wait_until="domcontentloaded", timeout=60_000)
    time.sleep(6)
    labels = page.evaluate("""() => [...document.querySelectorAll('button, a, [role=button]')]
        .map(b => (b.innerText || b.getAttribute('aria-label') || '').trim()).filter(t => t && t.length < 60)""")
    frames = [_addr(f.url) for f in page.frames]
    print("Login page buttons:", labels, "frames:", frames, flush=True)
    results.append({"page": _addr(page.url), "title": page.title(), "buttons": labels, "frames": frames})
    print("Buttons to press:", flush=True)
    wanted = [t for t in dict.fromkeys(labels) if re.search(r"continue with|sign in with|log in with|sso", t, re.I)
              and not re.search(r"email", t, re.I)]
    print("   ", wanted, flush=True)
    page.close()
    for label in wanted:
        page = context.new_page()
        events: list = []
        page.on("framenavigated", lambda f, p=page: f == p.main_frame and events.append(["page", _addr(f.url)]))

        def popup(pp):
            events.append(["popup opened", _addr(pp.url)])
            pp.on("framenavigated", lambda f: f == pp.main_frame and events.append(["popup", _addr(f.url)]))
            pp.on("close", lambda: events.append(["popup closed itself", ""]))
            pp.on("console", lambda m: m.type in ("error", "warning") and events.append(["popup console", m.text[:200]]))
        context.on("page", popup)
        print(f"Pressing {label!r}...", flush=True)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            time.sleep(5)
            events.clear()
            # the button may sit inside Google's own frame (its "Sign in with Google" button)
            target = page.get_by_text(label, exact=True).first
            if not target.count():
                for f in page.frames:
                    if f.get_by_text(label).count():
                        target = f.get_by_text(label).first
                        break
            target.click(timeout=10_000)
            time.sleep(12)
            for pp in context.pages:
                if pp is not page and not pp.is_closed():
                    events.append(["popup still open at", _addr(pp.url)])
                    pp.close(run_before_unload=False)
        except Exception as e:  # noqa: BLE001 - record and go on
            events.append(["error", f"{type(e).__name__}: {str(e)[:200]}"])
        context.remove_listener("page", popup)
        print(f"Sign-in button {label!r}:", flush=True)
        for e in events:
            print("   ", *e, flush=True)
        results.append({"button": label, "events": events})
        page.close(run_before_unload=False)
    with open(os.path.join(out_dir, "sign_in_trace.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="report")
    ap.add_argument("--sites", default=",".join(sidebar_sites.SITES))
    ap.add_argument("--write-fixes", action="store_true")
    ap.add_argument("--trace-sign-in", action="store_true",
                    help="signed out, record where Claude's sign-in buttons go (nothing is typed)")
    ap.add_argument("--profile", help="your own browser profile folder, for checking signed in (your computer only)")
    args = ap.parse_args()
    if args.profile and (os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS")):
        sys.exit("--profile is for your own computer only: never sign in to an account on a CI server.")
    os.makedirs(args.out, exist_ok=True)
    sites = sidebar_sites.load()["sites"]
    from playwright.sync_api import sync_playwright

    results = []
    launch = {"headless": False, "args": ["--disable-blink-features=AutomationControlled"]}
    with sync_playwright() as p:
        if args.profile:
            folder = os.path.abspath(os.path.expanduser(args.profile))
            os.makedirs(folder, mode=0o700, exist_ok=True)
            browser, context = chromium(p, folder, viewport=VIEWPORT, locale="en-US", **launch)
        else:
            browser, _ = chromium(p, **launch)
            context = browser.new_context(viewport=VIEWPORT, locale="en-US")
        if args.trace_sign_in:
            trace_sign_in(context, args.out)
        for key in [k.strip() for k in args.sites.split(",") if k.strip()]:
            print(f"Checking {key}...", flush=True)
            results.append(check_site(context, key, sites[key], args.out, signed_in=bool(args.profile)))
            print(f"  {results[-1]['status']}: {' '.join(results[-1]['notes'])}", flush=True)
        context.close()
        if browser:
            browser.close()
    changed = write_fixes(results) if args.write_fixes else False
    with open(os.path.join(args.out, "report.json"), "w", encoding="utf-8") as f:
        json.dump({"results": results, "fixes_written": changed}, f, indent=2)
    with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8") as f:
        f.write(report_md(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
