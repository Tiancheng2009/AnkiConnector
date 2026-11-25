"""The install-step pictures can still be made: scripts/make_install_screenshots.py runs real Anki with the packaged
add-on, finds every menu item, button and box the install steps point at, and writes each annotated picture.
Fails when a menu item or button the instructions name was renamed or moved (then update the instructions and
MARKS / scripts/screenshot_driver/ together).

Needs `pip install anki==<Anki version> aqt==<Anki version> pillow` and, on Linux, libegl1 libxkbcommon0 libnss3.
Run from the repo root."""
import os, subprocess, sys, tempfile

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import make_install_screenshots as shots  # noqa: E402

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
check("the add-on wasn't left built in dist/", had_dist or not os.path.exists(os.path.join(ROOT, "dist")))
check("nothing was written into the repository's docs/ by the test",
      not subprocess.run(["git", "status", "--porcelain", "docs"], capture_output=True, text=True, cwd=ROOT).stdout)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
