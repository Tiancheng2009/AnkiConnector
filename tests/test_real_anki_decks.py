"""The deck list's hover buttons (sort into subdecks with the AI, unsuspend all, suspend all, toggle new cards) in real Anki: Anki's own main window and deck
browser page, the add-on installed from the release package (scripts/package.py), real hover and clicks on the page,
a real collection, Edit > Undo. A test-only add-on (tests/real_anki_driver/, DRIVER_MODE=decks) does the clicking and
records what happened. Offline. Needs `pip install aqt==<Anki version>` and, on Linux, libegl1, libnss3, libxkbfile1.
Run from the repo root."""
import glob, json, os, shutil, subprocess, sys, tempfile, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _deck_buttons():
    """The deck list buttons' (action, symbol, tooltip), read from the add-on's own deck_actions.BUTTONS."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("_deck_actions_for_test", os.path.join(ROOT, "deck_actions.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.BUTTONS
ok = fail = 0
def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  ok   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {str(detail)[:600]}")

work = tempfile.mkdtemp()
out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "package.py")], capture_output=True, text=True, cwd=ROOT)
package = os.path.join(ROOT, "dist", "ai_assistant_connector.ankiaddon")
check("release package builds", out.returncode == 0 and os.path.exists(package), out.stderr[-400:])
with zipfile.ZipFile(package) as z:
    check("release package contains deck_actions.py", "deck_actions.py" in z.namelist())
dist = os.path.join(work, "dist"); shutil.copytree(os.path.join(ROOT, "dist"), dist)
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
pm.set_update_check(False); pm.set_check_for_addon_updates(False)
pm.setLang("en_US")
from aqt.theme import Theme
pm.set_theme(Theme.DARK if sys.argv[2] == "dark" else Theme.LIGHT)
if "Tester" not in pm.profiles(): pm.create("Tester")
pm.save()
"""
THEMES = ('light', 'dark')
for THEME in THEMES:
    # Anki is started a second time, in a fresh folder, only if the first one recorded nothing at all: on 2026-12-06
    # macOS Anki quit during startup ("Context lost" from the GPU) before the driver began, while the same suite passed
    # on that runner an hour earlier. A run that recorded anything is judged as it is, so a real failure isn't retried away.
    for attempt in (1, 2):
        base, outdir = os.path.join(work, f"base-{THEME}-{attempt}"), os.path.join(work, f"out-{THEME}-{attempt}")
        os.makedirs(os.path.join(base, "addons21", "claude_anki_mcp")); os.makedirs(outdir)
        with zipfile.ZipFile(package) as z:
            z.extractall(os.path.join(base, "addons21", "claude_anki_mcp"))
        shutil.copytree(os.path.join(ROOT, "tests", "real_anki_driver"), os.path.join(base, "addons21", "zz_driver"))
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", DRIVER_OUT=outdir, DRIVER_DECK="", DRIVER_MODE="decks", DRIVER_WIDTH="0", DRIVER_THEME=THEME)
        env.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
        subprocess.run([sys.executable, "-c", PREP, base, THEME], env=env, capture_output=True, timeout=120)
        try:
            r = subprocess.run([sys.executable, "-c", "import aqt, sys; sys.argv = ['anki', '-b', sys.argv[1], '-p', 'Tester']; "
                                "aqt.run()", base], env=env, capture_output=True, text=True, timeout=300)
            log = r.stdout + r.stderr
        except subprocess.TimeoutExpired as e:
            log = f"timed out: {e}"
        try:
            raw = json.load(open(os.path.join(outdir, "results.json")))
        except (OSError, ValueError):
            raw = []
            print(log[-3000:])
        if raw or attempt == 2:
            break
        print(f"[{THEME}] Anki recorded nothing (it quit before the scenario finished): starting it once more, fresh")
    S = {r["step"]: r for r in raw}
    check(f"[{THEME}] Anki ran the whole scenario", "deleted deck" in S and "CRASH" not in S, (S.get("CRASH"), log[-1500:]))
    check("the add-on loaded without errors", "Traceback" not in log and "could not" not in log.lower(), log[-1500:])

    print(f"the hover buttons ({THEME} theme)")
    check("the deck list has rows", S["rows"]["rows"] >= 4, S["rows"])
    b4 = S["before hover"]["probe"]
    check("one hidden button bar before hover", b4["bars"] == 1 and b4["display"] == "none", b4)
    h = S["hover"]["probe"]
    check("hovering a row shows it", h["display"] == "flex", h)
    check("not connected to an AI: unsuspend, suspend and new-cards buttons, in that order (no sort button, no copy button)",
          [x.split("|")[1] for x in h["buttons"]] == [tip for _action, _symbol, tip in _deck_buttons()], h)
    check("outside the deck table's border and inside the window", h["outside"] is True and h["barRight"] <= h["innerWidth"], h)
    check("level with the hovered row", abs(h["rowMid"] - h["barMid"]) <= 4, h)

    def stale_mac(th):
        """macOS's headless grab keeps handing back the frame from before the hover was painted (the page background is
        there, the hovered bar never is, even after 10 fresh-frame tries) while the page itself reports the bar shown,
        in place and at 15px. Nothing else can be judged from that image there, so the pixel check is skipped on macOS
        only, and says so."""
        if sys.platform == "darwin" and th["grab_attempts"] >= 10 and th["ink_pixels"] == 0:
            print("  note macOS's headless screen grab never showed the hovered buttons; their colours were not judged "
                  "from a screenshot (shown, size and position were checked in the page)")
            return True
        return False

    check(f"Anki is really in {THEME} mode", S["theme"]["night"] == (THEME == "dark"), S["theme"])
    check("the page background is " + THEME, (S["theme"]["bg_luma"] < 100) == (THEME == "dark"), S["theme"])
    check("the symbols are drawn in the bar (pixels differ from the page background) and sized to read",
          (S["theme"]["ink_pixels"] > 40 or not S["theme"]["grab_shows_page"] or stale_mac(S["theme"])) and S["theme"]["btn_font_px"] >= 14,
          S["theme"])
    if not S["theme"]["grab_shows_page"]:
        print("  note this platform's headless screen grab doesn't include the web page's pixels, so the symbols'"
                  " colours were not judged from a screenshot (their size and position were checked in the page)")
    print("the actions")
    check("Anki answers the bar's 'is an AI connected?' question (here: no AI)", S["ai query"]["answer"] == "",
          S["ai query"])
    check("the sort button, clicked while not connected, copies nothing", S["send"]["clipboard"] == "clipboard before", S["send"])
    s = S["suspend"]
    check("suspend: the deck and its subdeck are suspended", s["pharm_tree"] == [-1, -1, -1], s)
    check("and nothing else is (other deck, similarly named deck)", s["other"] == [0] and s["pharm2"] == [0], s)
    ar = S["after refresh"]["probe"]
    check("after Anki redraws the list there is still exactly one bar, shown on hover", ar["bars"] == 1 and ar["display"] == "flex", ar)
    check("unsuspend: all cards are back", S["unsuspend"]["pharm_tree"] == [0, 0, 0], S["unsuspend"])
    u = S["undo"]
    check("Edit > Undo reverses a suspend in one step", u["suspended"] == [-1, -1, -1] and u["after_undo"] == [0, 0, 0], u)
    check("the bar moves to another row", abs(S["other row"]["probe"]["rowMid"] - S["other row"]["probe"]["barMid"]) <= 4,
          S["other row"])
    so = S["suspend other"]
    check("a click acts on the hovered row's deck only", so["other"] == [-1] and so["pharm"] == [0, 0, 0], so)
    nb, ns, nu, nd = S["new before"], S["new suspend"], S["new unsuspend"], S["new undo"]
    check("setup: Med::Pharm has 3 new cards and 1 review card", nb["new"] == [0, 0, 0] and nb["review"] == [2]
          and nb["review_type"] == 2, nb)
    check("new-cards button: suspends the tree's new cards", ns["new"] == [-1, -1, -1], ns)
    check("and leaves the review card and other decks alone", ns["review"] == [2] and ns["other"] == [-1]
          and ns["pharm2"] == [0], ns)
    check("a second click unsuspends the new cards", nu["new"] == [0, 0, 0] and nu["review"] == [2], nu)
    check("Edit > Undo reverses the new-cards suspend in one step", nd["suspended"]["new"] == [-1, -1, -1]
          and nd["after_undo"]["new"] == [0, 0, 0] and nd["after_undo"]["review"] == [2], nd)
    check("clicking the deck's name still opens it", S["deck click opens overview"]["state"] == "overview",
          S["deck click opens overview"])
    check("clicking a button for a deck deleted meanwhile does not crash", S["deleted deck"]["alive"] and "Traceback" not in log, log[-1500:])


if os.environ.get("SHOTS_DIR"):  # CI uploads these so a platform's screenshots can be looked at
    os.makedirs(os.environ["SHOTS_DIR"], exist_ok=True)
    for t_ in THEMES:
        for f_ in glob.glob(os.path.join(work, "out-" + t_, "*.png")):
            shutil.copy(f_, os.path.join(os.environ["SHOTS_DIR"], os.path.basename(f_)))
if os.environ.get("KEEP_WORK"): print("kept", work)
else: shutil.rmtree(work, ignore_errors=True)
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
