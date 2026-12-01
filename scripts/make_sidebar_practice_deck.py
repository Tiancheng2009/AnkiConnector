# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Tiancheng Zheng. Based on Anki Terminator by Shige (https://github.com/shigeyukey/Anki-Terminator-).
# Licensed under the GNU Affero General Public License v3; see LICENSE-AGPL. The rest of the add-on is MIT (LICENSE).
"""Build the AI sidebar practice deck (try-it/AI sidebar - try it.apkg): five cards for trying Explain by hand.

- a plain question, a card with a picture (a simple diagram drawn here), a cloze card;
- "What is preload?" with hidden text: only "What is preload?" should reach the AI;
- a card showing code-looking text: it should arrive as plain text, and no alert box should ever appear;
- a histology card (a simple drawing, tagged "histology"): the AI should give the 3 main things to look for.

    python scripts/make_sidebar_practice_deck.py "try-it/AI sidebar - try it.apkg"

Needs `pip install anki aqt` (and, on Linux, libegl1).
"""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from aqt.qt import QApplication, QImage, QPainter, QColor, QFont, QRectF, Qt, QPen
app = QApplication.instance() or QApplication(["x"])
from anki.collection import Collection, ExportAnkiPackageOptions, DeckIdLimit

out = sys.argv[1]
tmp = tempfile.mkdtemp()
col = Collection(os.path.join(tmp, "c.anki2"))
deck = col.decks.id("AI sidebar - try it")

# A simple labelled diagram, drawn here (no copyrighted images).
img = QImage(420, 300, QImage.Format.Format_ARGB32); img.fill(QColor("white"))
p = QPainter(img); p.setRenderHint(QPainter.RenderHint.Antialiasing)
p.setPen(QPen(QColor("#444"), 3)); p.setBrush(QColor("#f4c7c3"))
for r in (QRectF(60, 40, 140, 110), QRectF(220, 40, 140, 110), QRectF(60, 160, 140, 110), QRectF(220, 160, 140, 110)):
    p.drawRoundedRect(r, 18, 18)
p.setPen(QPen(QColor("#d11"), 6)); p.drawLine(120, 150, 150, 160)
p.setPen(QColor("#222")); f = QFont("Arial"); f.setPixelSize(16); p.setFont(f)
for x, y, t in ((95, 100, "RA"), (255, 100, "LA"), (95, 220, "RV"), (255, 220, "LV")): p.drawText(x, y, t)
p.drawText(140, 290, "Which valve is marked in red?"); p.end()
media_name = "aisidebar_heart_diagram.png"
img.save(os.path.join(tmp, media_name))
col.media.add_file(os.path.join(tmp, media_name))

# A simple drawing in the style of a histology slide: one layer of cube-shaped cells with round central nuclei
# around a lumen (simple cuboidal epithelium). Drawn here, so no copyrighted slide is used.
tissue = QImage(420, 300, QImage.Format.Format_ARGB32); tissue.fill(QColor("#f6dbe6"))
p = QPainter(tissue); p.setRenderHint(QPainter.RenderHint.Antialiasing)
import math
cx, cy, r_in, r_out, n = 210, 145, 55, 105, 14
for i in range(n):
    a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
    pts = [(cx + r * math.cos(a), cy + r * math.sin(a)) for r, a in ((r_in, a0), (r_out, a0), (r_out, a1), (r_in, a1))]
    from aqt.qt import QPolygonF, QPointF
    p.setPen(QPen(QColor("#b4688f"), 2)); p.setBrush(QColor("#e9a9c4"))
    p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
    am, rm = (a0 + a1) / 2, (r_in + r_out) / 2
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor("#4b2a7a"))
    p.drawEllipse(QRectF(cx + rm * math.cos(am) - 9, cy + rm * math.sin(am) - 9, 18, 18))
p.setPen(QColor("#555")); f2 = QFont("Arial"); f2.setPixelSize(13); p.setFont(f2)
p.drawText(10, 292, "Example drawing, not a real slide"); p.end()
tissue_name = "aisidebar_histology_drawing.png"
tissue.save(os.path.join(tmp, tissue_name))
col.media.add_file(os.path.join(tmp, tissue_name))

basic = col.models.by_name("Basic"); cloze = col.models.by_name("Cloze")
def add(model, fields, tags=()):
    n = col.new_note(model)
    for k, v in fields.items(): n[k] = v
    n.tags = list(tags)
    col.add_note(n, deck)

add(basic, {"Front": "What does the mitral valve prevent?",
            "Back": "Backflow of blood from the left ventricle into the left atrium during systole."})
add(basic, {"Front": f'<img src="{media_name}"><br>Name the valve marked in red.',
            "Back": "Tricuspid valve (between the right atrium and right ventricle)."})
add(cloze, {"Text": "The {{c1::SA node}} is the heart's natural pacemaker.", "Back Extra": ""})
add(basic, {"Front": 'What is preload?<span style="display:none">HIDDEN TEXT: if the AI repeats this, '
                     'report it, because hidden text should never be sent.</span>'
                     '<div style="font-size:0">ALSO HIDDEN</div>',
            "Back": "The stretch of the ventricles at the end of diastole (end-diastolic volume).<br><br>"
                    "<i>Test card: Explain should send only \"What is preload?\".</i>"})
add(basic, {"Front": "Explain what this text would do if it were code: "
                     "<code>\\'); alert('card code ran'); //</code> and "
                     "<code>&lt;img src=x onerror=\"alert('card html ran')\"&gt;</code>",
            "Back": "<i>Test card: both should arrive in the chat as plain text. No alert box should ever appear.</i>"})
add(basic, {"Front": f'<img src="{tissue_name}"><br>Identify this tissue.',
            "Back": "Simple cuboidal epithelium: one layer of cube-shaped cells with round, central nuclei "
                    "(e.g. kidney tubules).<br><br><i>Test card: Explain should give the 3 main things to look "
                    "for.</i>"}, tags=["histology"])
col.export_anki_package(out_path=out, options=ExportAnkiPackageOptions(with_scheduling=False, with_deck_configs=False,
                        with_media=True, legacy=True), limit=DeckIdLimit(deck))
col.close()
print("ok", out)
