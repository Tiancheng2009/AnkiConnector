"""The install-step pictures can still be made: scripts/make_install_screenshots.py runs real Anki with the packaged
add-on, finds every menu item, button and box the install steps point at, and writes each annotated picture.
Fails when a menu item or button the instructions name was renamed or moved (then update the instructions and
MARKS / scripts/screenshot_driver/ together).

Also checks that the instructions use every picture the script makes (the README, and the release text in
scripts/package.py with the picture links pinned to the version's tag), and that both have the same step-by-step
"Match your deck with AnKing" part, which uses sample data only (scripts/screenshot_driver/).

Needs `pip install anki==<Anki version> aqt==<Anki version> pillow numpy` and, on Linux, libegl1 libxkbcommon0
libnss3. Run from the repo root."""
import os, subprocess, sys, tempfile

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import make_install_screenshots as shots  # noqa: E402
import package  # noqa: E402

ok = fail = 0
def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  ok   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {str(detail)[:1500]}")


out = tempfile.mkdtemp()
had_dist = os.path.exists(os.path.join(ROOT, "dist"))
r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "make_install_screenshots.py"), "--out", out],
                   capture_output=True, text=True, timeout=600, cwd=ROOT)
check("the screenshot script finishes", r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:])
expected = list(shots.MARKS) + [card[0] for card in shots.PATH_CARDS]
for name in expected:
    path = os.path.join(out, name + ".png")
    try:
        w, h = Image.open(path).size
    except OSError as e:
        check(f"{name}.png made", False, e)
        continue
    check(f"{name}.png made, at a readable size ({w}x{h})", w >= 900 and h >= 250, (w, h))

print("== the instructions use the pictures")
readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
notes = package.RELEASE_NOTES.format(version="9.9.9")
for name in expected:
    check(f"README shows {name}", f"(docs/install/{name}.png)" in readme)
    check(f"the release text shows {name}, pinned to the version's tag",
          f"(https://github.com/Tiancheng2009/AnkiConnector/raw/v9.9.9/docs/install/{name}.png)" in notes)
for name, text in (("README", readme), ("release text", notes)):
    check(f"{name} has the AnKing part", "## Match your deck with AnKing" in text)
    check(f"{name} says the AnKing pictures are made-up samples", "made-up sample cards" in text)
    check(f"{name} says Enter means No on the Move question", "Pressing Enter means **No**" in text)
    check(f"{name} says matched text is sent to a service that doesn't keep it", "doesn't keep it" in text)


def anking_part(text, stop):
    return text.split("## Match your deck with AnKing", 1)[1].split(stop, 1)[0]


mine = anking_part(readme, "More about it, for the curious").replace("docs/install/", "<PIC>/")
theirs = notes.split("## Match your deck with AnKing", 1)[1].replace("https://github.com/Tiancheng2009/AnkiConnector/raw/v9.9.9/docs/install/", "<PIC>/")
check("the README and the release text have the same AnKing steps, word for word", mine.strip() == theirs.strip())
check("every AnKing picture the script makes is in those steps",
      all(f"<PIC>/{n}.png" in mine for n in expected if n.startswith("anking-")))
for name, part in (("README", mine), ("release text", theirs)):
    low = part.lower()
    check(f"{name}'s AnKing steps mention no tick box and no unticking (matches are clicked to select)",
          "tick" not in low and "untick" not in low)
    check(f"{name}'s AnKing steps say nothing starts selected and a clicked match turns green",
          "Nothing is selected at the start" in part and "it turns green" in part)
    flat = " ".join(part.split())
    # Move to subdeck moves only the selected AnKing cards; it suspends only your cards whose selected match is in the
    # subdeck afterwards (anking_finder.matched_after_move with selected=), leaves your other cards as they are (no
    # longer un-pausing them all) and never pauses an AnKing card (anking_card_ids).
    check(f"{name}'s AnKing steps say only the selected AnKing cards move",
          "moves the AnKing cards you selected" in flat and "moves the matching AnKing cards" not in flat)
    check(f"{name}'s AnKing steps say which of your cards are suspended, that the others are left as they are, and "
          "that AnKing cards are never paused",
          "whose AnKing match you selected is now in that subdeck" in flat
          and "Your other cards are left exactly as they are" in flat and "AnKing cards are never paused" in flat
          and "All your other cards in the deck are un-paused" not in flat and "AnKing doesn't cover" not in flat)
how = readme.split("## How AnKing matching works", 1)[-1].split("\n## ", 1)[0] if "## How AnKing matching works" in readme else ""
check("the README's \"How AnKing matching works\" section exists, is linked, and mentions no tick boxes",
      bool(how) and "(#how-anking-matching-works)" in readme and "tick" not in how.lower()
      and "## Find matching AnKing cards" not in readme)
# It must describe the same Move as the steps (anking_finder.plan_suspend): only clicked cards change.
flat_how = " ".join(how.split())
check("the README's \"How AnKing matching works\" says Move changes only the cards you clicked",
      "whose selected match is in that subdeck afterwards" in flat_how
      and "Every other card keeps its state" in flat_how and "never suspended" in flat_how
      and "your other cards are **unsuspended**" not in flat_how)
marks = {m[0]: m for m in shots.MARKS["anking-4-move"]}
check("the anking-4-move picture marks the picked matches first, then Move to subdeck",
      [m[0] for m in shots.MARKS["anking-4-move"]] == ["pick", "move"]
      and marks["pick"][1] == "1" and marks["move"][1] == "2" and "green" in marks["pick"][2])
driver = open(os.path.join(ROOT, "scripts", "screenshot_driver", "__init__.py"), encoding="utf-8").read()
check("the screenshot driver gives the anking-4-move picture a pick rectangle",
      '"anking-4-move"' in driver and '"pick":' in driver.split('"anking-4-move"', 1)[1].split("\n", 1)[0])
check("the screenshot driver uses made-up sample cards only",
      "SAMPLE = [" in open(os.path.join(ROOT, "scripts", "screenshot_driver", "__init__.py"), encoding="utf-8").read())
check("the add-on wasn't left built in dist/", had_dist or not os.path.exists(os.path.join(ROOT, "dist")))
setup_src = open(os.path.join(ROOT, "setup.py"), encoding="utf-8").read()
for name, text in (("README", readme), ("release text", notes), ("Connect to AI window", setup_src)):
    check(f"{name}: doesn't say ChatGPT needs a paid plan (it doesn't)", "paid ChatGPT" not in text and "needs a paid plan" not in text)
check("nothing was written into the repository's docs/ by the test",
      not subprocess.run(["git", "status", "--porcelain", "docs"], capture_output=True, text=True, cwd=ROOT).stdout)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
