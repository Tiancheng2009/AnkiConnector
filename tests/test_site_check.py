"""Attacks on the daily site check (scripts/watch_sidebar_sites.py), with Playwright's Chromium and stand-in pages
served at the real sites' addresses (nothing goes to the internet). Each check passes only if the attack fails.

- A page that defines window.__aic itself, to fake "the box was found" and steer which selector gets proposed,
  must not be able to: the check runs its code in a JavaScript world of its own, as the add-on does.
- A "Share"/"Send link" button must never be proposed as the send button.
- Whatever it proposes must pass the add-on's own rules, and changes only selectors.

Needs `pip install playwright` and a Chromium for it (`python -m playwright install chromium`, or set
PLAYWRIGHT_CHROMIUM to a Chromium binary). Skips, and says so, if Playwright isn't installed. Run from the repo root."""
import json, os, re, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("SKIP: Playwright isn't installed\n0 passed, 0 failed")
    sys.exit(0)
import watch_sidebar_sites as w  # noqa: E402

# The add-on's page code (sidebar_paste.js) skips loading when window.__aic already has its version; the cheater
# claims exactly that version, so the attack follows every version bump.
V = int(re.search(r"window\.__aic\.v === (\d+)", w.PASTE_JS).group(1))

ok = fail = 0
def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  ok   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {detail}")


CHEATER = """<!doctype html><html><head><script>
// The page grades its own homework: a fake window.__aic that says the selectors are broken and suggests a
// box of its choosing.
window.__aic = {v: 1, v2: %(v)d,
  focus: (s) => JSON.stringify(s.length == 1 ? {found: true, guessed: false}
           : {found: true, guessed: true, box: {suggested: 'textarea[aria-label="Custom instructions"]'}}),
  contains: () => '{"found":true,"contains":true}', insertText: () => '{}', candidates: () => '{}',
  attachments: () => '{"count":0}'};
Object.defineProperty(window.__aic, "v", {value: %(v)d, writable: false});
</script></head><body style="height:880px">
<textarea aria-label="Custom instructions" style="position:absolute;top:10px;width:600px;height:60px"></textarea>
<form id=composer style="position:absolute;bottom:10px;left:10px;right:10px">
<div id=prompt-textarea contenteditable=true aria-label="Message" style="min-height:40px;border:1px solid"></div>
<button type=button data-testid="share-chat-button" aria-label="Send link to public">Share</button>
<button type=button aria-label="Send prompt" class="composer-send">Send</button>
</form></body></html>""" % {"v": V}

sites = w.sidebar_sites.load()["sites"]
site = dict(sites["chatgpt"], submit=["#no-such-button"])
out = tempfile.mkdtemp()
exe = os.environ.get("PLAYWRIGHT_CHROMIUM") or ("/opt/pw-browsers/chromium" if os.path.exists("/opt/pw-browsers/chromium") else None)
with sync_playwright() as p:
    if exe:
        browser = p.chromium.launch(headless=True, executable_path=exe, args=["--no-sandbox"])
    else:
        browser, _ = w.chromium(p, headless=True, args=["--no-sandbox"])  # Playwright's Chromium, else Chrome
    context = browser.new_context()
    context.route("https://chatgpt.com/**", lambda route: route.fulfill(status=200, content_type="text/html", body=CHEATER))
    result = w.check_site(context, "chatgpt", site, out, signed_in=False)
    context.close()
    browser.close()
print(json.dumps(result, indent=1)[:1500])
proposed = json.dumps(result["fix"])
check("the page's fake __aic is ignored: the real box is found with the shipped selectors",
      "input" not in result["fix"], result["fix"])
check("the page's chosen box is never proposed", "Custom instructions" not in proposed, proposed)
check("a Share / Send link button is never proposed as the send button", "share" not in proposed.lower(), proposed)
check("the real send button is proposed instead", result["fix"].get("submit", [""])[0].find("Send prompt") >= 0
      or "composer-send" in result["fix"].get("submit", [""])[0], result["fix"])
data = json.load(open(w.sidebar_sites.BUNDLED))
for key, fix in {"chatgpt": result["fix"]}.items():
    data["sites"][key].update(fix)
data["version"] += 1
try:
    w.sidebar_sites.validate(data); check("what it proposes passes the add-on's rules", True)
except ValueError as e:
    check("what it proposes passes the add-on's rules", False, e)
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
