"""Daily check that the AI sidebar still works on the real ChatGPT, Claude and Gemini pages, and a fix when it doesn't.

For each site it opens the page in Chromium (headed, under xvfb), runs the add-on's own sidebar_paste.js, and does
what "Search card" does, except that it never sends anything:

1. finds the message box with the selectors in sidebar_sites.json;
2. pastes text with a real Ctrl+V from the system clipboard (xclip), and checks it landed;
3. pastes a small image the same way, and checks the page shows an attachment (signed-in checks only);
4. checks the site's send button can be found (Enter is what the add-on presses first).

When a selector no longer matches but the box, attachment or send button can still be found another way, it writes
new selectors into sidebar_sites.json (with --write-fixes) and bumps its version; the workflow then opens a pull
request. Once merged, every installed add-on picks the new selectors up (sidebar_sites.fetch_latest).

Being signed in: Claude needs it, and ChatGPT and Gemini show more (image uploads) when signed in. Put a site's
cookies, exported as JSON (e.g. with the Cookie-Editor browser extension), in the repository secret
SIDEBAR_COOKIES_CHATGPT, SIDEBAR_COOKIES_CLAUDE or SIDEBAR_COOKIES_GEMINI. Use a spare account: anyone who can
change this repository's workflows can use those cookies. Without them, the check covers what a signed-out visitor
sees, and says what it couldn't check.

    xvfb-run -a python scripts/watch_sidebar_sites.py --out report [--write-fixes] [--sites claude,gemini]

Writes report/report.json, report/report.md and a screenshot of each message box area (never the whole page, so no
chat history ends up in the report).
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import struct
import subprocess
import sys
import time
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import sidebar_sites  # noqa: E402

PASTE_JS = open(os.path.join(ROOT, "sidebar_paste.js"), encoding="utf-8").read()
TEST_TEXT = "AIConnector site check - please ignore. Q: What does the mitral valve do?"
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


def clipboard(data: bytes, mime: str) -> None:
    """Put data on the X clipboard, as copying in any app would. xclip keeps serving it in the background."""
    subprocess.run(["xclip", "-selection", "clipboard", "-t", mime, "-i"], input=data, check=True, timeout=10)
    time.sleep(0.3)


def cookies_for(key: str) -> list[dict]:
    raw = os.environ.get(f"SIDEBAR_COOKIES_{key.upper()}", "").strip()
    if not raw:
        return []
    out = []
    for c in json.loads(raw):
        same = str(c.get("sameSite", "Lax")).lower()
        cookie = {"name": c["name"], "value": c["value"], "domain": c["domain"], "path": c.get("path", "/"),
                  "secure": bool(c.get("secure", True)), "httpOnly": bool(c.get("httpOnly", False)),
                  "sameSite": {"strict": "Strict", "none": "None", "no_restriction": "None"}.get(same, "Lax")}
        expires = c.get("expirationDate", c.get("expires"))
        if isinstance(expires, (int, float)) and expires > 0:
            cookie["expires"] = float(expires)
        out.append(cookie)
    return out


def aic(page, call: str):
    return json.loads(page.evaluate(PASTE_JS + "\n" + call))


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
    for (const b of area.querySelectorAll("button")) {
      const label = (b.getAttribute("aria-label") || b.getAttribute("data-testid") || b.textContent || "").toLowerCase();
      if (/send|submit/.test(label)) return sel(b);
    }
    return null;
  }
}
"""


def check_site(browser, key: str, site: dict, out_dir: str) -> dict:
    name = site["name"]
    result: dict = {"site": key, "name": name, "signed_in": False, "status": "ok", "notes": [], "fix": {}}
    cookies = cookies_for(key)
    context = browser.new_context(viewport={"width": 1280, "height": 900}, locale="en-US")
    if cookies:
        context.add_cookies(cookies)
        result["signed_in"] = True
    page = context.new_page()
    try:
        page.goto(site["url"], wait_until="domcontentloaded", timeout=60_000)
        found = None
        for _ in range(30):  # the chat apps take a few seconds to draw their box
            time.sleep(1)
            found = aic(page, f"window.__aic.focus({json.dumps(site['input'])})")
            if found.get("found") and not found.get("guessed"):
                break
        title = (page.title() or "").lower()
        body = (page.inner_text("body", timeout=5000) or "")[:3000].lower()
        if not found or not found.get("found"):
            blocked = any(b in title or b in body for b in BLOCKED)
            result["status"] = "unchecked"
            result["notes"].append("The site showed a bot check, so nothing could be checked." if blocked else
                                   f"No message box on the page (signed out?). Add SIDEBAR_COOKIES_{key.upper()} "
                                   "to check it signed in.")
            page.screenshot(path=os.path.join(out_dir, f"{key}.png"), clip={"x": 0, "y": 0, "width": 1280,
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
        clipboard(TEST_TEXT.encode(), "text/plain")
        page.keyboard.press("Control+V")
        time.sleep(1)
        if aic(page, f"window.__aic.contains({json.dumps(inputs)}, {json.dumps(TEST_TEXT)})").get("contains"):
            result["notes"].append("Text paste works.")
        elif aic(page, f"window.__aic.insertText({json.dumps(inputs)}, {json.dumps(TEST_TEXT)})").get("contains"):
            result["notes"].append("A real paste didn't land, but the add-on's fallback (typing it in) works.")
        else:
            result["status"] = "broken"
            result["notes"].append("Text could not be put into the message box at all.")

        # 3. the send button (not clicked)
        clicked_check = page.evaluate(
            "(sels) => sels.some((s) => { try { return [...document.querySelectorAll(s)].some((b) => "
            "b.getBoundingClientRect().width > 0); } catch (e) { return false; } })", site["submit"])
        if not clicked_check:
            guess = page.evaluate(FIND_NEW_JS, ["send", inputs])
            if guess:
                result["fix"]["submit"] = [guess] + [s for s in site["submit"] if s != guess][:19]
                result["status"] = "fixed" if result["status"] == "ok" else result["status"]
                result["notes"].append(f"Send button selectors stopped matching; found it as `{guess}`.")
            else:
                result["notes"].append("Send button not found (Enter still sends; the button is only a fallback).")

        # 4. an image, by a real paste (only meaningful signed in: signed-out pages often refuse uploads)
        if result["signed_in"]:
            before = aic(page, f"window.__aic.attachments({json.dumps(site['attachments'])})")["count"]
            page.evaluate(FIND_NEW_JS, ["mark", inputs])
            aic(page, f"window.__aic.focus({json.dumps(inputs)})")
            clipboard(png(), "image/png")
            page.keyboard.press("Control+V")
            after = before
            for _ in range(15):
                time.sleep(1)
                after = aic(page, f"window.__aic.attachments({json.dumps(site['attachments'])})")["count"]
                if after > before:
                    break
            if after > before:
                result["notes"].append("Image paste works.")
            else:
                guess = page.evaluate(FIND_NEW_JS, ["new", inputs])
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
                                clip={"x": 0, "y": y, "width": 1280, "height": min(400, 900 - y)})
        except Exception:  # noqa: BLE001 - the picture is only a help
            pass
        page.keyboard.press("Control+A")
        page.keyboard.press("Delete")
    except Exception as e:  # noqa: BLE001
        result["status"] = "unchecked"
        result["notes"].append(f"The check itself failed: {type(e).__name__}: {str(e)[:300]}")
    finally:
        context.close()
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="report")
    ap.add_argument("--sites", default=",".join(sidebar_sites.SITES))
    ap.add_argument("--write-fixes", action="store_true")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    sites = sidebar_sites.load()["sites"]
    from playwright.sync_api import sync_playwright

    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, args=["--disable-blink-features=AutomationControlled"])
        for key in [k.strip() for k in args.sites.split(",") if k.strip()]:
            print(f"Checking {key}...", flush=True)
            results.append(check_site(browser, key, sites[key], args.out))
            print(f"  {results[-1]['status']}: {' '.join(results[-1]['notes'])}", flush=True)
        browser.close()
    changed = write_fixes(results) if args.write_fixes else False
    with open(os.path.join(args.out, "report.json"), "w", encoding="utf-8") as f:
        json.dump({"results": results, "fixes_written": changed}, f, indent=2)
    with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8") as f:
        f.write(report_md(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
