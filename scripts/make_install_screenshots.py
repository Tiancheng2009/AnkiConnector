"""Make the pictures for the install steps (docs/install/*.png).

The Anki steps are real screenshots of the add-on in real Anki. Each one has a red box around what to click, an arrow
pointing at it and a numbered label, and everything else is slightly darkened. The steps that happen on the release
page, in Claude and in ChatGPT need a signed-in account, so they are drawn as simple "click path" cards instead.

    python scripts/make_install_screenshots.py            # writes docs/install/*.png
    python scripts/make_install_screenshots.py --out DIR  # somewhere else

Needs `pip install anki==26.9.3 aqt==26.9.3 pillow numpy` (the Anki version the tests use; numpy is for the AnKing
index the Find matching AnKing cards window loads) and, on Linux, libegl1 libxkbcommon0 libnss3, fonts-dejavu and
fonts-noto-color-emoji. Runs offline: scripts/screenshot_driver/ fakes the "turned on" state of Connect to AI (the
address is blurred) and uses SAMPLE data for the AnKing pictures: a made-up deck and a made-up AnKing deck, with canned
matching scores instead of the matching service.

Run it again whenever a menu, window or setup step changes, and with every version bump (the
release-instructions-updater agent does).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RED = (220, 30, 40)
SCALE = 2   # taken at twice the normal size, so the pictures stay sharp on any screen

PREP = r"""
import sys
from pathlib import Path
from aqt.qt import QApplication
app = QApplication(["x"])
import anki.lang; anki.lang.set_lang("en_US")
from aqt.profiles import ProfileManager
pm = ProfileManager(Path(sys.argv[1])); pm.setupMeta()
pm.meta["firstRun"] = False
pm.set_update_check(False)
pm.set_check_for_addon_updates(False)
pm.setLang("en_US")
if "User 1" not in pm.profiles(): pm.create("User 1")
"""


def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    for name in (["DejaVuSans-Bold.ttf", "Arial Bold.ttf"] if bold else ["DejaVuSans.ttf", "Arial.ttf"]):
        for folder in ["/usr/share/fonts/truetype/dejavu", "/Library/Fonts", "C:/Windows/Fonts", ""]:
            try:
                return ImageFont.truetype(os.path.join(folder, name) if folder else name, size)
            except OSError:
                continue
    return ImageFont.load_default(size)


# ------------------------------------------------------------------------------------------------ taking pictures
def take_screenshots(raw: str) -> dict:
    """Run real Anki with the packaged add-on and the screenshot driver; returns shots.json."""
    work = tempfile.mkdtemp()
    had_dist = os.path.exists(os.path.join(ROOT, "dist"))
    try:
        out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "package.py")], capture_output=True,
                             text=True, cwd=ROOT)
        if out.returncode:
            sys.exit("Building the add-on failed:\n" + out.stderr[-2000:])
        base = os.path.join(work, "base")
        addon = os.path.join(base, "addons21", "claude_anki_mcp")
        os.makedirs(addon)
        with zipfile.ZipFile(os.path.join(ROOT, "dist", "ai_assistant_connector.ankiaddon")) as z:
            z.extractall(addon)
        shutil.copytree(os.path.join(ROOT, "scripts", "screenshot_driver"), os.path.join(base, "addons21", "zz_shots"))
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", SHOTS_OUT=raw, QT_SCALE_FACTOR=str(SCALE))
        env.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
        subprocess.run([sys.executable, "-c", PREP, base], env=env, capture_output=True, timeout=120)
        try:
            r = subprocess.run([sys.executable, "-c", "import aqt, sys; sys.argv = ['anki', '-b', sys.argv[1], '-p', "
                                "'User 1']; aqt.run()", base], env=env, capture_output=True, text=True, timeout=240)
            log = r.stdout + r.stderr
        except subprocess.TimeoutExpired as e:
            log = f"Anki timed out. {e.stdout or ''}{e.stderr or ''}"
        try:
            shots = json.load(open(os.path.join(raw, "shots.json")))
        except (OSError, ValueError):
            sys.exit("Anki didn't finish the screenshots:\n" + str(log)[-4000:])
        if shots.get("errors"):
            sys.exit("Some screenshots failed:\n" + "\n".join(shots["errors"]))
        return shots
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if not had_dist:
            shutil.rmtree(os.path.join(ROOT, "dist"), ignore_errors=True)


# ------------------------------------------------------------------------------------------------ drawing on them
def arrow(draw: ImageDraw.ImageDraw, start, end, width: int = 12) -> None:
    (x1, y1), (x2, y2) = start, end
    angle = math.atan2(y2 - y1, x2 - x1)
    head = width * 3.2
    bx, by = x2 - head * math.cos(angle), y2 - head * math.sin(angle)
    draw.line([(x1, y1), (bx, by)], fill=RED, width=width)
    side = lambda turn: (bx + head * 0.6 * math.cos(angle + turn), by + head * 0.6 * math.sin(angle + turn))
    draw.polygon([(x2, y2), side(math.pi / 2), side(-math.pi / 2)], fill=RED)


BADGE_R = 28


def badge_width(draw: ImageDraw.ImageDraw, label: str) -> float:
    return BADGE_R * 2 + 26 + draw.textlength(label, font=font(32)) + 30


def badge(draw: ImageDraw.ImageDraw, left: float, cy: float, number: str, label: str) -> None:
    """A red numbered circle and the label, on a white rounded card with a red border; left is the card's left edge."""
    f = font(32)
    card = (left, cy - BADGE_R - 12, left + badge_width(draw, label), cy + BADGE_R + 12)
    draw.rounded_rectangle(card, radius=BADGE_R + 12, fill=(255, 255, 255), outline=RED, width=5)
    cx = left + 12 + BADGE_R
    draw.ellipse((cx - BADGE_R, cy - BADGE_R, cx + BADGE_R, cy + BADGE_R), fill=RED)
    draw.text((cx, cy), number, font=f, fill="white", anchor="mm")
    draw.text((cx + BADGE_R + 16, cy), label, font=f, fill=(20, 20, 20), anchor="lm")


def annotate(raw: str, out: str, name: str, shot: dict, marks: list[tuple]) -> None:
    """marks: (target, number, label[, where]). Darkens all but the targets and boxes each in red. Its label sits next
    to it, with a short arrow: above the picture for a menu-bar title (target "menu"), to the right of it for anything
    else, so no arrow runs across anything. `where` overrides that: ("at", x, y) puts the label's left edge at x and its
    middle at y (in the window's own units), over a part of the picture that isn't being pointed at (it is darkened
    anyway), with the arrow running to the box. The canvas grows to fit the labels."""
    s = shot.get("scale") or SCALE
    px = lambda rect, pad: (rect[0] * s - pad, rect[1] * s - pad, (rect[0] + rect[2]) * s + pad,
                            (rect[1] + rect[3]) * s + pad)
    img = Image.open(os.path.join(raw, name + ".png")).convert("RGB")
    for rect in shot.get("blur", []):
        b = tuple(int(v) for v in px(rect, -3))
        img.paste(img.crop(b).filter(ImageFilter.GaussianBlur(14)), b[:2])
        ImageDraw.Draw(img).text(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), "(your own address shows here)",
                                 font=font(24, False), fill=(50, 50, 50), anchor="mm")
    boxes = [px(shot["targets"][mark[0]], 8) for mark in marks]
    shade = Image.new("L", img.size, 95)
    sd = ImageDraw.Draw(shade)
    for b in boxes:
        sd.rounded_rectangle(b, radius=10, fill=0)
    img = Image.composite(Image.new("RGB", img.size, (0, 0, 0)), img, shade)

    # Where each label goes, in the picture's coordinates (it may be outside the picture).
    probe = ImageDraw.Draw(img)
    half = BADGE_R + 12
    placed = []      # (box, label left, label centre y, arrow start, arrow end)
    for mark, b in zip(marks, boxes):
        target, number, label = mark[:3]
        where = mark[3] if len(mark) > 3 else None
        w = badge_width(probe, label)
        cy = (b[1] + b[3]) / 2
        if where and where[0] == "at":
            left, ly = where[1] * s, where[2] * s
            clamp = lambda v, lo, hi: max(lo, min(hi, v))
            def vertical_x() -> float:
                """Where a straight arrow between the label and the box can go: as near the label's middle as the box
                allows (and the other way round if they don't overlap, then the arrow leans)."""
                lo, hi = max(left + 30, b[0] + 12), min(left + w - 30, b[2] - 12)
                if lo <= hi:
                    return clamp(left + w / 2, lo, hi)
                return clamp((b[0] + b[2]) / 2, left + 30, left + w - 30)
            if ly + half < b[1]:       # the label is above the box: arrow down
                ax = vertical_x()
                start, end = (ax, ly + half), (clamp(ax, b[0] + 12, b[2] - 12), b[1] - 4)
            elif ly - half > b[3]:     # below it: arrow up
                ax = vertical_x()
                start, end = (ax, ly - half), (clamp(ax, b[0] + 12, b[2] - 12), b[3] + 4)
            elif left >= b[2]:         # to its right: arrow left
                start, end = (left - 4, ly), (b[2] + 8, clamp(ly, b[1] + 12, b[3] - 12))
            else:                      # to its left: arrow right
                start, end = (left + w + 4, ly), (b[0] - 8, clamp(ly, b[1] + 12, b[3] - 12))
        elif target == "menu":     # a menu-bar title: label above the picture, arrow straight down
            left, ly = b[0] + 30, -half - 70
            start, end = (b[0] + 60, ly + half), (b[0] + 60, b[1] - 4)
        else:                      # label to the right, arrow pointing left at the box
            left, ly = b[2] + 110, cy
            start, end = (left - 4, ly), (b[2] + 8, cy)
        placed.append((b, left, ly, w, start, end, number, label))
    x0 = min([0] + [p[1] - 10 for p in placed])
    y0 = min([0] + [p[2] - half - 10 for p in placed])
    x1 = max([img.width] + [p[1] + p[3] + 10 for p in placed])
    y1 = max([img.height] + [p[2] + half + 10 for p in placed])
    margin = 40
    ox, oy = margin - x0, margin - y0
    canvas = Image.new("RGB", (int(x1 - x0 + 2 * margin), int(y1 - y0 + 2 * margin)), "white")
    canvas.paste(img, (int(ox), int(oy)))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((ox - 2, oy - 2, ox + img.width + 1, oy + img.height + 1), outline=(170, 170, 170), width=2)
    for b, left, ly, w, start, end, number, label in placed:
        draw.rounded_rectangle((b[0] + ox, b[1] + oy, b[2] + ox, b[3] + oy), radius=10, outline=RED, width=7)
    for b, left, ly, w, start, end, number, label in placed:
        arrow(draw, (start[0] + ox, start[1] + oy), (end[0] + ox, end[1] + oy))
        badge(draw, left + ox, ly + oy, number, label)
    canvas.save(os.path.join(out, name + ".png"), optimize=True)


# ------------------------------------------------------------------------------------------------ drawn path cards
def path_card(out: str, name: str, title: str, steps: list[str], note: str = "") -> None:
    """Big buttons, one per click, numbered and joined by arrows; the last one is highlighted in red."""
    f, small, head = font(34), font(26, False), font(32)
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    pad, gap, h, limit = 36, 96, 96, 1500
    widths = [probe.textlength(t, font=f) + 2 * pad for t in steps]
    rows: list[list[int]] = [[]]
    row_w = 0.0
    for i, w in enumerate(widths):            # wrap onto another row if it gets too wide
        if rows[-1] and row_w + gap + w > limit:
            rows.append([])
            row_w = 0.0
        row_w += (gap if rows[-1] else 0) + w
        rows[-1].append(i)
    widest = max(sum(widths[i] for i in r) + gap * (len(r) - 1) for r in rows)
    width = int(max(widest, probe.textlength(note, font=small), probe.textlength(title, font=head)) + 130)
    height = 110 + len(rows) * (h + 56) + (40 if note else 0)
    img = Image.new("RGB", (width, height), "white")
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((2, 2, width - 3, height - 3), radius=24, outline=(190, 190, 190), width=3)
    d.text((64, 56), title, font=head, fill=(30, 30, 30), anchor="lm")
    y = 116
    for row in rows:
        x = 64
        for n, i in enumerate(row):
            last = i == len(steps) - 1
            box = (x, y, x + widths[i], y + h)
            if n:
                arrow(d, (x - gap + 14, y + h / 2), (x - 14, y + h / 2), width=9)
            d.rounded_rectangle(box, radius=22, fill=(255, 235, 235) if last else (245, 245, 245),
                                outline=RED if last else (110, 110, 110), width=7 if last else 3)
            d.ellipse((x - 20, y - 20, x + 28, y + 28), fill=RED)
            d.text((x + 4, y + 4), str(i + 1), font=font(26), fill="white", anchor="mm")
            d.text(((box[0] + box[2]) / 2, y + h / 2), steps[i], font=f, fill=(20, 20, 20), anchor="mm")
            x = box[2] + gap
        y += h + 56
    if note:
        d.text((64, y + 4), note, font=small, fill=(70, 70, 70), anchor="lm")
    img.save(os.path.join(out, name + ".png"), optimize=True)


# The drawn cards: (file name, title, clicks in order, note under them).
PATH_CARDS = [
    ("0-download", "On the release page, scroll down to Assets and click:",
     ["Assets", "ai_assistant_connector.ankiaddon"], "Your browser saves it in your Downloads folder."),
    ("claude-1-settings", "In Claude (website, desktop app or phone app), click:",
     ["Your name (bottom left)", "Settings", "Connectors", "Add custom connector"], ""),
    ("claude-2-add", "Fill in the two boxes, then click Add:",
     ["Name:  Anki", "URL:  paste  (Ctrl+V,  or ⌘V on a Mac)", "Add"],
     "No sign-in page? Click Connect next to Anki in Settings > Connectors."),
    ("chatgpt-1-settings", "In ChatGPT, click:",
     ["Your name (bottom left)", "Settings", "Apps", "Create"],
     "No Create button? Settings > Apps > Advanced settings, turn on Developer mode."),
    ("chatgpt-2-create", "Fill it in, then click Create:",
     ["Name:  Anki", "URL:  paste  (Ctrl+V,  or ⌘V on a Mac)", "Authentication:  OAuth", "Create"], ""),
    ("chatgpt-3-chat", "In each chat where you want Anki:",
     ["+  (next to where you type)", "Anki  (turn it on)"], ""),
]

# What to point at in each Anki screenshot: (target, number, label).
MARKS = {
    "1-tools-addons": [("menu", "1", "Click Tools"), ("item", "2", "Click Add-ons")],
    "2-install-from-file": [("button", "3", "Click Install from file...")],
    "3-aiconnector-menu": [("menu", "1", "Click AIConnector"), ("item", "2", "Click Connect to AI...")],
    "4-turn-on": [("switch", "3", "Tick this box")],
    "5-copy-address": [("copy", "4", "Click Copy")],
    "6-allow-claude": [("allow", "!", "Click Allow")],
    "7-allow-chatgpt": [("allow", "!", "Click Allow")],
    "8-connection-status": [("menu", "1", "Click AIConnector"), ("item", "2", "Click Connection Status")],
    # Matching your deck with AnKing (sample data); label positions are in the window's own units.
    "anking-1-menu": [("menu", "1", "Click AIConnector"), ("item", "2", "Click Find matching AnKing cards...")],
    "anking-2-window": [("deck", "1", "Click here, pick YOUR deck", ("at", 175, 215)),
                        ("find", "2", "Then click Find matches", ("at", 180, 505))],
    "anking-3-results": [("match", "1", "Your card, and its AnKing match", ("at", 188, 400)),
                         ("score", "2", "Match chance: closer to 1 = surer", ("at", 573, 520))],
    "anking-4-move": [("pick", "1", "Click the matches to move: they turn green", ("at", 470, 420)),
                      ("move", "2", "Then click Move to subdeck", ("at", 330, 520))],
    "anking-5-confirm": [("yes", "!", "Click Yes (Enter means No)")],
    "anking-6-revert": [("menu", "1", "Click AIConnector"),
                        ("item", "2", "Click Revert last AnKing subdeck move...")],
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default=os.path.join(ROOT, "docs", "install"))
    args = parser.parse_args()
    os.makedirs(args.out, exist_ok=True)
    raw = tempfile.mkdtemp()
    try:
        shots = take_screenshots(raw)
        for name, marks in MARKS.items():
            if name not in shots:
                sys.exit(f"No screenshot {name} (got {sorted(shots)})")
            annotate(raw, args.out, name, shots[name], marks)
        for card in PATH_CARDS:
            path_card(args.out, *card)
    finally:
        shutil.rmtree(raw, ignore_errors=True)
    print("Wrote", len(MARKS) + len(PATH_CARDS), "pictures to", os.path.relpath(args.out, ROOT))


if __name__ == "__main__":
    main()
