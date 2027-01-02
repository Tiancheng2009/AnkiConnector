"""The AI sidebar in real Anki, end to end: Anki's own main window, reviewer, bottom bar, card rendering, media and
hooks, with the add-on installed from the release package (scripts/package.py) and the practice deck
(try-it/AI sidebar - try it.apkg) imported. A small test-only add-on (tests/real_anki_driver/) clicks through what a
person would try and records what reached the chat. The AI sites are replaced by a stand-in chat page, so this runs
offline.

Checked: the button next to Edit; a plain card; the front only while the answer shows (Basic and Cloze); a picture;
a cloze; a draft in the box is never sent; hidden text never sent; code-looking text arrives as text and runs
nothing; switching to Claude from the Tools menu; the keyboard shortcut; the user's clipboard put back; signing out; and at a narrow
window (where Anki hides the bottom bar's side buttons) the small Explain button; and after an Explain that
stops with a message, the review keys still reach Anki.

Needs `pip install aqt==<Anki version>` and, on Linux, libegl1, libnss3 and libxkbfile1. Run from the repo root."""
import glob, json, os, shutil, subprocess, sys, tempfile, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECK = os.path.join(ROOT, "try-it", "AI sidebar - try it.apkg")
ok = fail = 0
def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  ok   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {str(detail)[:600]}")


work = tempfile.mkdtemp()
dist = os.path.join(work, "dist")
out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "package.py")], capture_output=True, text=True,
                     cwd=ROOT)
package = os.path.join(ROOT, "dist", "ai_assistant_connector.ankiaddon")
check("release package builds", out.returncode == 0 and os.path.exists(package), out.stderr[-400:])
shutil.copytree(os.path.join(ROOT, "dist"), dist)
shutil.rmtree(os.path.join(ROOT, "dist"), ignore_errors=True)
package = os.path.join(dist, "ai_assistant_connector.ankiaddon")

PREP = r"""
import sys
from pathlib import Path
from aqt.qt import QApplication
app = QApplication(["x"])
import anki.lang; anki.lang.set_lang("en_US")
from aqt.profiles import ProfileManager
pm = ProfileManager(Path(sys.argv[1])); pm.setupMeta()
pm.meta["firstRun"] = False
# No update checks: when a newer Anki is out, Anki's "new version available" box takes the focus from the sidebar
# and every Explain stops with "Something else on the page took the focus". The test stays offline and repeatable.
pm.set_update_check(False)
pm.set_check_for_addon_updates(False)
pm.setLang("en_US")
if "Tester" not in pm.profiles(): pm.create("Tester")
"""


def run_anki(mode, width=0):
    """A fresh Anki folder with the packaged add-on and the driver, run until the driver closes Anki."""
    base = os.path.join(work, f"base-{mode}-{width}")
    outdir = os.path.join(work, f"out-{mode}-{width}")
    os.makedirs(os.path.join(base, "addons21", "claude_anki_mcp")); os.makedirs(outdir)
    with zipfile.ZipFile(package) as z:
        z.extractall(os.path.join(base, "addons21", "claude_anki_mcp"))
    shutil.copytree(os.path.join(ROOT, "tests", "real_anki_driver"), os.path.join(base, "addons21", "zz_driver"))
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", DRIVER_OUT=outdir, DRIVER_DECK=DECK, DRIVER_MODE=mode,
               DRIVER_WIDTH=str(width))
    env.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
    subprocess.run([sys.executable, "-c", PREP, base], env=env, capture_output=True, timeout=120)
    try:
        r = subprocess.run([sys.executable, "-c", "import aqt, sys; sys.argv = ['anki', '-b', sys.argv[1], '-p', "
                            "'Tester']; aqt.run()", base], env=env, capture_output=True, text=True, timeout=300)
        log = r.stdout + r.stderr
    except subprocess.TimeoutExpired as e:
        log = f"timed out: {e}"
    try:
        results = json.load(open(os.path.join(outdir, "results.json")))
    except (OSError, ValueError):
        results = []
    if not results:
        print(log[-3000:])
    return {r["step"]: r for r in results}, results, log


print("the worth-trying list, in real Anki")
steps, raw, log = run_anki("scenario")
check("Anki ran the whole list", "sign out" in steps and "CRASH" not in steps, (steps.get("CRASH"), log[-1500:]))
import ast, re
_src = open(os.path.join(ROOT, "sidebar.py"), encoding="utf-8").read()
DEFAULT_PROMPT = ast.literal_eval(re.search(r"^DEFAULT_PROMPT = (\(.*?\n\))", _src, re.S | re.M).group(1))
def flat(text):
    """The stand-in chat page shows each pasted line as its own paragraph: compare text without blank lines."""
    return re.sub(r"\n+", "\n", text or "").strip()
DEFAULT_PROMPT = flat(DEFAULT_PROMPT)
HISTOLOGY_PROMPT = flat(ast.literal_eval(re.search(r"^HISTOLOGY_PROMPT = (\(.*?\n\))", _src, re.S | re.M).group(1)))
PROMPT = DEFAULT_PROMPT + "\nThe card I'm reviewing:\n"
def sent(name):
    r = dict((steps.get(name) or {}).get("last_sent") or {})
    if "text" in r:
        r["text"] = flat(r["text"])
    return r
where = steps.get("where it lives") or {}
check("in real Anki: Tools > 🤖 AI sidebar has the sidebar's entries",
      [t for t in where.get("tools_submenu") or [] if t] == [
          "Show AI sidebar", "Explain in AI sidebar", "AI sidebar settings...", "Sign out of AI sidebar...",
          "Use Claude", "Use Gemini", "Use ChatGPT"], where)
check("the AIConnector menu has one signpost to the AI sidebar settings, nothing more",
      where.get("in_aiconnector_menu") == ["🤖 AI sidebar settings..."], where)
check("an AI link is in Anki's top toolbar", (where.get("toolbar_link") or {}).get("text") == "AI", where)
check("clicking it opens the sidebar", (steps.get("toolbar link opens it") or {}).get("open") is True)
check("Explain is in the bottom bar, right after Edit",
      {k: v for k, v in ((steps.get("button in the bottom bar") or {}).get("result") or {}).items() if k != "rect"}
      == {"text": "Explain", "nextToEdit": True})
_rect = ((steps.get("button in the bottom bar") or {}).get("result") or {}).get("rect") or {}
check("and it lines up with Edit: same height, just to its right (Anki's own button spacing), not cut off by the window",
      _rect.get("dTop") == 0 and 4 <= (_rect.get("gap") or -1) <= 24 and _rect.get("inside") is True, _rect)
check("plain card sent", sent("1 plain card: button").get("text") == PROMPT + "What does the mitral valve prevent?")
check("answer showing: only the front is sent (Basic)",
      sent("1b plain card: answer showing").get("text") == PROMPT + "What does the mitral valve prevent?")
check("picture card: text and the picture", sent("2 picture card") ==
      {"text": PROMPT + "[image 1]\nName the valve marked in red.\n(Image 1 is attached.)", "files": 1}, sent("2 picture card"))
check("cloze: the blank, not the answer",
      sent("3 cloze: question").get("text") == PROMPT + "The [...] is the heart's natural pacemaker.")
check("answer showing: only the front is sent (Cloze, whose back doesn't repeat the front)",
      sent("3b cloze: answer showing").get("text") == PROMPT + "The [...] is the heart's natural pacemaker.",
      sent("3b cloze: answer showing"))
draft = steps.get("4a draft in the box") or {}
check("a draft in the box is never sent, and the user is told",
      "already has text" in draft.get("status", "") and draft.get("sent_count") == 5, draft)
check("hidden text never sent", sent("4b hidden-text card").get("text") == PROMPT + "What is preload?",
      sent("4b hidden-text card"))
switched = steps.get("switched AI") or {}
check("Tools > 🤖 AI sidebar > Use Claude switches the sidebar to Claude, saves it and ticks it",
      switched.get("title") == "Claude" and "claude.ai" in switched.get("url", "")
      and switched.get("saved") == "claude"
      and [t for t in switched.get("ticked") or [] if t.startswith("Use ")] == ["Use Claude"], switched)
check("the shortcut is Ctrl+Shift+K", (steps.get("shortcut") or {}).get("keys") == "Ctrl+Shift+K")
code = sent("5 code-looking card: shortcut, Claude").get("text", "")
check("code-looking text arrives as plain text",
      "\\'); alert('card code ran'); //" in code and "<img src=x onerror=\"alert('card html ran')\">" in code, code)
check("on Claude, Explain picked Sonnet in the chat's model menu before sending",
      (steps.get("model after Explain") or {}).get("label") == "Sonnet 5.6", steps.get("model after Explain"))
check("nothing ran in the chat page", (steps.get("no alert ran in the chat page") or {}).get("alerted") == [])
check("the user's clipboard is back after every search",
      all(r.get("clipboard_after") == "my own clipboard text" for r in raw if "clipboard_after" in r))
check("no step shows an error", not [r for r in raw if r.get("status") and r["step"] != "4a draft in the box"],
      [(r["step"], r.get("status")) for r in raw if r.get("status")])
histo = sent("6 histology card")
check("histology card in Histology mode: the picture, with a note that it's histology, under the histology instructions",
      histo.get("files") == 1 and histo.get("text", "").startswith(HISTOLOGY_PROMPT)
      and "This card is from my histology studies." in histo.get("text", "")
      and histo.get("text", "").endswith("Identify this tissue.\n(Image 1 is attached.)"), histo)
so = steps.get("sign out") or {}
check("sign out deletes the saved sign-in and closes the sidebar",
      so.get("folder_existed") and so.get("folder_gone") and so.get("sidebar_closed") and so.get("menu_tick") is False, so)

for width, which in ((667, "small"), (1280, "full")):
    print(f"bottom bar with the sidebar open, window {width}px wide")
    steps, raw, log = run_anki("size", width)
    bar = (steps.get("with the sidebar open") or {}).get("bottom_bar") or {}
    check(f"{'the small' if which == 'small' else 'the full'} Explain button shows", bar.get(which) is True
          and bar.get("small" if which == "full" else "full") is False, steps)
    clicked = next((r for r in raw if r["step"].startswith("clicked")), {})
    check("and sends the card", (clicked.get("sent") or [{}])[-1].get("text", "").endswith("mitral valve prevent?"),
          clicked)
    if which == "full":
        check("the sidebar leaves the review area wide enough for Anki's full bottom bar",
              (steps.get("with the sidebar open") or {}).get("dock") == 480 and bar.get("width", 0) >= 584, steps)

# At a fixed window width each: on GitHub's runner Anki's default window was narrow enough (2026-12-06) that, beside
# AnkiHub's button, Explain rightly shortened to "AI", and checks that looked for the word "Explain" failed. Our button
# is found by its id, whichever label it shows.
# 640px with AnkiHub's button leaves room for "AI" but not "Explain". With the fonts on GitHub's runner (DejaVu Sans)
# the full label would have touched Show Answer, and Explain stepped right past Show Answer as if it were another
# add-on's button, then hid for lack of room: the answer-button test in the page read /\x08ans/ (a Python "\b"),
# so it never matched Show Answer.
for width, label in ((1280, "Explain"), (640, "AI")):
    print(f"\nanother add-on's button beside Edit (AnkiHub's View on AnkiHub), window {width}px wide, in real Anki")
    steps_o, raw_o, log_o = run_anki("overlap", width)
    for name in ("no other add-on button", "AnkiHub button added later", "AnkiHub button there from the start"):
        res = (steps_o.get(name) or {}).get("result") or {}
        buttons = [dict(b, t="Explain" if b.get("id") == "aic-search-card" else b["t"]) for b in res.get("buttons", [])]
        texts = [b["t"] for b in buttons]
        ours = next((b for b in res.get("buttons", []) if b.get("id") == "aic-search-card"), {})
        check(f"Explain is in the bar and covers nothing: {name}", "Explain" in texts and not res.get("overlaps"),
              (res, log_o[-800:]))
        if "AnkiHub" in name:
            check(f"it reads {label!r}: {name}", ours.get("t") == label, res)
            check(f"Explain sits right of View on AnkiHub: {name}", "View on AnkiHub" in texts and "Explain" in texts
                  and texts.index("Explain") > texts.index("View on AnkiHub"), res)
            bs = {b["t"]: b for b in buttons}
            if {"Edit", "View on AnkiHub", "Explain"} <= set(bs):
                g1 = bs["View on AnkiHub"]["l"] - bs["Edit"]["r"]
                g2 = bs["Explain"]["l"] - bs["View on AnkiHub"]["r"]
                check(f"even spacing Edit / View on AnkiHub / Explain ({g1}px vs {g2}px): {name}", abs(g1 - g2) <= 2, res)
            else:
                check(f"Edit, View on AnkiHub and Explain all in the bar: {name}", False, res)
        else:
            check(f"the full Explain label with nothing beside it: {width}px", ours.get("t") == "Explain", res)

print("\nspacing beside Explain as the window narrows (question and answer side; no other add-on button, one flush"
      " against Edit, one with a wide margin like AnkiHub's), in real Anki")
steps_s, raw_s, log_s = run_anki("spacing")
check("the spacing run covered every width", len([r for r in raw_s if "result" in r]) == 42, (len(raw_s), log_s[-800:]))
def _row(res):
    """The visible buttons in Edit's row, left to right ("Explain" is ours, under either label)."""
    bs = res.get("buttons", [])
    edit = next((b for b in bs if b["t"] == "Edit"), None)
    if not edit:
        return None, []
    return edit, sorted([b for b in bs if b["id"] != "aic-search-card-small" and abs(b["top"] - edit["top"]) < 10],
                        key=lambda b: b["l"])
answer_gap = None
for r in raw_s:
    if " answer at " in r["step"]:
        _, row = _row(r["result"])
        eases = [b for b in row if b["t"].startswith(("Again", "Hard"))]
        if len(eases) == 2:
            answer_gap = eases[1]["l"] - eases[0]["r"]
            break
check("Anki's own spacing between answer buttons was measured", answer_gap, raw_s[:1])
covered, uneven, missing, wrong_side = [], [], [], []
for r in raw_s:
    if "result" not in r:
        continue
    name, res = r["step"], r["result"]
    width = int(name.rsplit(" ", 1)[1])
    edit, row = _row(res)
    ours = next((b for b in row if b["id"] == "aic-search-card"), None)
    if not ours:
        if width >= 1000:
            missing.append(name)
        continue
    if width >= 1000 and ours["t"] != "Explain":
        missing.append(name)
    i = row.index(ours)
    if i + 1 < len(row) and row[i + 1]["l"] - ours["r"] < 4:
        covered.append((name, row[i + 1]["t"][:12], ours["r"], row[i + 1]["l"]))
    if i == 0 or row[i - 1]["t"] not in ("Edit", "View on AnkiHub"):
        wrong_side.append((name, row[i - 1]["t"][:12] if i else None))
        continue
    gap = ours["l"] - row[i - 1]["r"]
    want = (row[i - 1]["l"] - row[i - 2]["r"]) if row[i - 1]["t"] == "View on AnkiHub" else answer_gap
    if abs(gap - want) > 2:
        uneven.append((name, gap, want))
check("Explain never covers or touches the next button (Again, Show Answer, More) at any width", not covered, covered)
check("Explain stays right after Edit (or the other add-on's button), never past the answer buttons", not wrong_side,
      wrong_side)
check("even spacing: Anki's own gap after Edit, and past another add-on's button the gap that button keeps", not uneven,
      uneven)
check("the full Explain button shows in windows 1000px and wider", not missing, missing)
check("when room runs short it shortens to AI before hiding", any(
    b["t"] == "AI" for r in raw_s if "result" in r for b in r["result"].get("buttons", [])), "never shortened")

print("an Explain that stops with a message gives the keyboard back to Anki (Space, 1-4, a phone remote)")
fsteps, fraw, flog = run_anki("failed_explain")
after_fail = fsteps.get("after the failed Explain") or {}
check("the Explain on someone else's ChatGPT page stops with its message",
      "isn't one of your own ChatGPT chats" in after_fail.get("status", ""), (after_fail, flog[-800:]))
check("and the keyboard is back on the review screen, not in the chat page", after_fail.get("focus") == "mw", after_fail)
check("Space (as a remote sends it) still shows the answer",
      (fsteps.get("after Space") or {}).get("side") == "answer", fsteps.get("after Space"))
check("3 (as a remote sends it) still answers Good and moves to the next card",
      (fsteps.get("after 3") or {}).get("card") not in (None, after_fail.get("card")), fsteps.get("after 3"))
check("nothing the remote sent was typed into the chat box",
      (fsteps.get("typed into the chat box") or {}).get("text", "x").strip() == "", fsteps.get("typed into the chat box"))
check("the message stays in view to read", (fsteps.get("after 3") or {}).get("open") is True)

shutil.rmtree(work, ignore_errors=True)
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
