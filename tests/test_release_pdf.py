"""The release's instructions PDF: built from the same text as the release notes, linked from them, and attached.

Run from the repo root (needs `pip install reportlab`)."""
import importlib.util, os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


spec = importlib.util.spec_from_file_location("package", os.path.join(ROOT, "scripts", "package.py"))
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)

md = package.instructions_markdown("9.9.9")
check("instructions have the install steps", "ai_assistant_connector.ankiaddon" in md and "Connect to AI" in md)
check("instructions have the Claude and ChatGPT steps", "for Claude:" in md and "for ChatGPT:" in md)
check("instructions leave out the safety section", "Is it safe" not in md)
check("instructions carry the version in the title", md.startswith("## AI Assistant Connector 9.9.9: instructions"))
check("instructions have the AnKing steps", "Match your deck with AnKing" in md and "Revert last AnKing subdeck move" in md)
check("instructions leave out what's new", "What's new" not in md and "{changes}" not in md)
check("instructions don't mention the PDF itself", "PDF" not in md)

out = os.path.join(tempfile.mkdtemp(), "i.pdf")
package.render_pdf(md, out)
data = open(out, "rb").read()
check("render_pdf writes a PDF", data.startswith(b"%PDF-") and len(data) > 2000, f"{len(data)} bytes")

try:
    from pypdf import PdfReader
    reader = PdfReader(out)
    text = "".join(p.extract_text() for p in reader.pages)
    n_pics = len(reader.pages) and sum(len(list(p.images)) for p in reader.pages)
    check("PDF has the install pictures", n_pics >= len(package.PICTURE.findall(md)) > 0, f"{n_pics} images")
    check("PDF text has the steps", "Connect to AI" in text and "Allow" in text and "Is it safe" not in text)
    flat = " ".join(text.split())
    check("PDF numbering continues after a picture", re.search(r"\b7\. Anki asks", flat) is not None)
    check("PDF has no unsupported symbols", "\u2318" not in text and "\u25a0" not in text)
    check("PDF has no leftover markup", "**" not in text and "<details>" not in text and "<summary>" not in text)
except ImportError:
    print("SKIP reading the PDF text (pip install pypdf to check it)")

# the escaping: markup characters in the text must not break the PDF builder
package.render_pdf("## A & B <c>\n\n1. one **bold** `x < y`\n   wrapped line\n2. two\n\n- bullet\n", out)
check("odd characters render", open(out, "rb").read().startswith(b"%PDF-"))

# the whole script, as the release workflow runs it
version = package.check_version(None)
notes = os.path.join(tempfile.mkdtemp(), "notes.md")
run = subprocess.run([sys.executable, os.path.join(package.ROOT, "scripts", "package.py"), "--release-notes", notes, "--pdf"],
                     capture_output=True, text=True, cwd=ROOT)
pdf = os.path.join(package.DIST, package.PDF_NAME)
check("package.py --pdf builds the PDF", run.returncode == 0 and os.path.exists(pdf) and package.PDF_NAME in run.stdout,
      (run.stdout + run.stderr)[-400:])
notes_text = open(notes, encoding="utf-8").read() if os.path.exists(notes) else ""
check("release notes link the PDF with --pdf", package.PDF_NAME in notes_text)
run = subprocess.run([sys.executable, os.path.join(package.ROOT, "scripts", "package.py"), "--release-notes", notes],
                     capture_output=True, text=True, cwd=ROOT)
check("without --pdf the notes don't mention it", run.returncode == 0 and package.PDF_NAME not in open(notes, encoding="utf-8").read())

wf = open(os.path.join(ROOT, ".github", "workflows", "release.yml"), encoding="utf-8").read()
check("release workflow builds with --pdf", re.search(r"package\.py .*--pdf", wf) is not None)
check("release workflow uploads the PDF", f"dist/{package.PDF_NAME}" in wf)
check("release workflow installs reportlab", "reportlab" in wf)

# the quick start: short, no pictures, clickable contents
qs = package.quick_start_markdown("9.9.9")
qs_out = os.path.join(tempfile.mkdtemp(), "q.pdf")
package.render_pdf(qs, qs_out)
full_out = os.path.join(tempfile.mkdtemp(), "f.pdf")
package.render_pdf(md, full_out)
check("quick start has no pictures", not package.PICTURE.findall(qs))
check("quick start leaves out the safety section", "Is it safe" not in qs)
check("both PDFs are named in the notes line", package.PDF_NAME in package.PDF_LINE and package.QS_PDF_NAME in package.PDF_LINE)
check("full guide doesn't call itself a PDF", "PDF" not in md)
try:
    from pypdf import PdfReader
    for label, path, maxp in (("quick start", qs_out, 2), ("full guide", full_out, 40)):
        r = PdfReader(path)
        check(f"{label} is short enough", len(r.pages) <= maxp, f"{len(r.pages)} pages")
        check(f"{label} has bookmarks", len(r.outline) > 0)
        links = [a for p in r.pages for a in (p.get("/Annots") or []) if "/Dest" in a.get_object() or "/A" in a.get_object()]
        check(f"{label} has clickable contents links", len(links) >= 4, f"{len(links)} links")
except ImportError:
    print("SKIP reading the quick start (pip install pypdf)")
check("release workflow attaches both PDFs", package.QS_PDF_NAME in wf or "dist/*.pdf" in wf)
check("release refresh pins pictures to the commit", "--pictures-ref" in wf)

sys.exit(1 if fails else 0)
