"""Build the AI sidebar practice deck (try-it/AI sidebar - try it.apkg): five cards for trying Search card by hand.

- a plain question, a card with a picture (a simple diagram drawn here), a cloze card;
- "What is preload?" with hidden text: only "What is preload?" should reach the AI;
- a card showing code-looking text: it should arrive as plain text, and no alert box should ever appear.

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

basic = col.models.by_name("Basic"); cloze = col.models.by_name("Cloze")
def add(model, fields):
    n = col.new_note(model)
    for k, v in fields.items(): n[k] = v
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
                    "<i>Test card: Search card should send only \"What is preload?\".</i>"})
add(basic, {"Front": "Explain what this text would do if it were code: "
                     "<code>\\'); alert('card code ran'); //</code> and "
                     "<code>&lt;img src=x onerror=\"alert('card html ran')\"&gt;</code>",
            "Back": "<i>Test card: both should arrive in the chat as plain text. No alert box should ever appear.</i>"})
col.export_anki_package(out_path=out, options=ExportAnkiPackageOptions(with_scheduling=False, with_deck_configs=False,
                        with_media=True, legacy=True), limit=DeckIdLimit(deck))
col.close()
print("ok", out)
