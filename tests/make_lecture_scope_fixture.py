import io, random, sys
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
def font(sz):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"):
        try: return ImageFont.truetype(p, sz)
        except OSError: pass
    return ImageFont.load_default(size=sz)
def diagram():
    im = Image.new("RGB", (900, 500), "white"); d = ImageDraw.Draw(im)
    d.rectangle([40, 60, 380, 200], outline="black", width=4); d.text((60, 110), "Proximal tubule", font=font(34), fill="black")
    d.rectangle([500, 60, 860, 200], outline="black", width=4); d.text((520, 110), "Loop of Henle", font=font(34), fill="black")
    d.line([380, 130, 500, 130], fill="black", width=4)
    d.text((60, 300), "Furosemide blocks NKCC2 in the thick ascending limb", font=font(28), fill="black")
    return im
def table_jpeg():
    im = Image.new("RGB", (800, 300), "white"); d = ImageDraw.Draw(im)
    rows = [("Drug", "Adverse effect"), ("Thiazides", "Hypercalcemia"), ("Spironolactone", "Gynecomastia")]
    for i, (a, b) in enumerate(rows):
        d.text((30, 30 + i * 80), a, font=font(36), fill="black"); d.text((420, 30 + i * 80), b, font=font(36), fill="black")
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=85); buf.seek(0); return Image.open(buf)
def logo():
    im = Image.new("RGB", (240, 120), (20, 60, 140)); d = ImageDraw.Draw(im); d.text((20, 35), "MedSchool", font=font(40), fill="white"); return im
def photo():
    random.seed(1); im = Image.new("RGB", (160, 110))
    im.putdata([(random.randint(90, 160), random.randint(40, 90), random.randint(30, 70)) for _ in range(160 * 110)]); return im
out = sys.argv[1]; c = canvas.Canvas(out, pagesize=landscape(letter)); W, H = landscape(letter)
slides = [("Renal Physiology Lecture 4", [], None),
          ("Diuretics", ["Loop diuretics inhibit the Na-K-2Cl cotransporter and cause", "hypokalemia and metabolic alkalosis.", "Thiazides act on the distal convoluted tubule."], "diagram"),
          ("Adverse effects", ["Know the classic adverse effect of each class."], "table"),
          ("History of diuretics", ["Not tested", "Mercurial diuretics were used in the 1920s."], "photo")]
for i, (title, bullets, pic) in enumerate(slides, 1):
    c.drawImage(ImageReader(logo()), W - 140, H - 70, 120, 60)
    c.setFont("Helvetica-Bold", 30); c.drawString(50, H - 70, title)
    y = H - 130
    for b in bullets:
        c.setFont("Helvetica", 18); c.drawString(70, y, ("• " if not b[0].islower() else "  ") + b); y -= 28
    if pic == "diagram": c.drawImage(ImageReader(diagram()), 80, 60, 450, 250)
    if pic == "table": c.drawImage(ImageReader(table_jpeg()), 80, 120, 400, 150)
    if pic == "photo": c.drawImage(ImageReader(photo()), 400, 80, 300, 200)
    c.setFont("Helvetica", 10); c.drawString(W - 40, 20, str(i))
    c.showPage()
c.save()
