"""Reading lecture PDFs on this computer (anking_pdf.py), the parts that need no browser:

- page_lines(): PDF.js text runs -> lines (joined on one baseline, split at line ends and baseline jumps, odd glyph
  codes cleaned, the biggest run's size)
- body_size(): the size most text is in, weighted by characters
- picture_text(): a picture's OCR text, without unsure OCR (low confidence), stray marks, or lines the page already has
- items_from_pages(): the Docling-shaped items anking_scope expects: title (page 1 only) / section_header with levels
  from font size, list items from bullets (including bullets drawn with a symbol font, which arrive as private-use
  codes), wrapped lines joined into sentences, page numbers as page_footer, logos (one picture on many pages) dropped,
  pictures placed where they sit on the page
- register_web_exports(): adds the reader's files to Anki's web server next to the add-on's other exports (head
  gestures') instead of replacing them, and tells Python the .mjs/.wasm types
- bundle_ok(): the bundled PDF.js / Tesseract files are there and unchanged (SHA-256), and missing/changed ones are caught
- pdf_read.html loads nothing but pdf_bundle/ files (no internet), and the release ships every one of them

The real reading, with Anki's Qt WebEngine, is tests/test_anking_pdf_e2e.py. Run from the repo root (no Anki needed)."""
import importlib.util
import mimetypes
import os
import re
import shutil
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.anking_pdf", os.path.join(ROOT, "anking_pdf.py"))
ap = importlib.util.module_from_spec(spec); sys.modules[spec.name] = ap; spec.loader.exec_module(ap)

ok = fail = 0


def check(label, cond, detail=""):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or detail == "" else f"  [{detail}]"))


H = 612.0   # a landscape letter slide's height (PDF points); y is from the bottom


def page(n, runs, pictures=(), height=H):
    return {"kind": "page", "page": n, "pages": 9, "height": height, "text": list(runs), "pictures": list(pictures)}


def line(text, y, size=18, x=50):
    return [text, x, y, size, 1]


def labels(items):
    return [(it["page"], it["label"], it["level"], it["text"]) for it in items]


print("== page_lines")
lines = ap.page_lines([["Loop ", 50, 400, 18, 0], ["diuretics", 95, 400, 18, 1], ["Thiazides", 50, 370, 18, 1]])
check("runs on one line join until the end of line", [l["text"] for l in lines] == ["Loop diuretics", "Thiazides"],
      lines)
lines = ap.page_lines([["Big", 50, 500, 30, 0], ["Small", 50, 400, 18, 0]])
check("a jump in baseline starts a new line, even without an end-of-line mark",
      [l["text"] for l in lines] == ["Big", "Small"], lines)
lines = ap.page_lines([["Na", 50, 400, 18, 0], ["+", 70, 405, 10, 0], [" pump", 80, 400, 18, 1]])
check("a superscript (small shift of baseline) stays on its line; the line's size is the biggest run's",
      [(l["text"], l["size"]) for l in lines] == [("Na+ pump", 18)], lines)
lines = ap.page_lines([["  ", 50, 300, 18, 1], ["", 50, 280, 0, 1], ["Real", 50, 260, 18, 1]])
check("blank runs make no lines", [l["text"] for l in lines] == ["Real"], lines)
lines = ap.page_lines([["Lithium  causes�   NDI", 50, 300, 18, 1]])
check("private-use glyph codes and repeated spaces are cleaned", [l["text"] for l in lines] == ["Lithium causes NDI"],
      lines)
check("negative sizes (flipped text) count by their size", ap.page_lines([["x y", 0, 0, -12, 1]])[0]["size"] == 12)
check("no runs -> no lines", ap.page_lines([]) == [])

print("== body_size")
check("the size most characters are in", ap.body_size([[{"text": "Title", "size": 30}],
                                                       [{"text": "a long body line of text", "size": 18},
                                                        {"text": "another body line", "size": 18.2}]]) == 18)
check("no text -> 0", ap.body_size([]) == 0 and ap.body_size([[]]) == 0)

print("== picture_text")
check("an unsure OCR (confidence under the minimum) is dropped: noise from a photo",
      ap.picture_text("Hgk Wqz lmn", ap.MIN_CONFIDENCE - 1) == "" and ap.MIN_CONFIDENCE == 45)
check("a sure OCR keeps its lines, joined with ' · '",
      ap.picture_text("Proximal tubule\n\nLoop of Henle\n", 90) == "Proximal tubule · Loop of Henle")
check("stray marks and symbol-only lines are dropped", ap.picture_text("|| — ~~\n%$#@\nNKCC2 blocker\n=/=", 90)
      == "NKCC2 blocker")
check("a line (3+ words) the page's own text already has is dropped (a label laid over the picture)",
      ap.picture_text("Loop diuretics inhibit NKCC2\nFurosemide", 90, "Loop diuretics inhibit NKCC2 in the TAL")
      == "Furosemide")
check("short lines (under 3 words) are kept even if the page has them", ap.picture_text("Loop diuretics", 90,
                                                                                         "Loop diuretics") == "Loop diuretics")
check("empty or missing OCR -> ''", ap.picture_text("", 95) == "" and ap.picture_text(None, None) == "")

print("== items_from_pages: headings, bullets, sentences, page numbers")
pages = [
    page(1, [line("Renal Physiology", 540, 30), line("Lecture 4: Diuretics", 490, 22),
             line("Dr Smith, Department of Medicine", 440), line("1", 20, 10, 750)]),
    page(2, [line("Diuretics", 540, 30), line("Loop diuretics", 490, 22),
             line("• Loop diuretics inhibit the Na-K-2Cl cotransporter and cause", 450),
             line("hypokalemia and metabolic alkalosis.", 425, x=70),
             line("▪ Thiazides act on the distal convoluted tubule.", 395),
             line(" Spironolactone blocks aldosterone", 365),
             line("Amiloride blocks ENaC", 335),
             line("1. First item", 305), line("b) Second item", 280), line("- Dash item", 255),
             line("Page 2", 20, 10, 700)]),
    page(3, [line("Body text that is wrapped over", 450), line("two lines, ending here.", 425),
             line("A new sentence starts here.", 400), line("Then another, after a full stop.", 375),
             line("continues in lower case", 350), line("Slide 3 of 9", 20, 10, 700)]),
    page(4, [line("A very long heading", 540, 30), line("wrapped over two lines", 505, 30), line("Body.", 400),
             line("3 / 12", 20, 10)]),
    page(5, [line(" ".join(["word"] * 20), 500, 30), line("Body text of the slide.", 400)]),
]
items = ap.items_from_pages(pages)
got = labels(items)
check("page 1: the biggest line is the title (level 0), the next size a level-2 section header, body text",
      got[:3] == [(1, "title", 0, "Renal Physiology"), (1, "section_header", 2, "Lecture 4: Diuretics"),
                  (1, "text", 0, "Dr Smith, Department of Medicine")], got[:3])
check("page numbers are page_footer items", [t for p, lab, _, t in got if lab == "page_footer"]
      == ["1", "Page 2", "Slide 3 of 9", "3 / 12"], got)
p2 = [g for g in got if g[0] == 2]
check("a title-sized line on a later page is a section header (level 1), never a title",
      p2[0] == (2, "section_header", 1, "Diuretics") and p2[1] == (2, "section_header", 2, "Loop diuretics")
      and not any(g[1] == "title" for g in got if g[0] != 1), p2[:2])
lists = [g[3] for g in p2 if g[1] == "list_item"]
check("bullets make list items without the bullet; a wrapped bullet line joins its item",
      lists[:2] == ["Loop diuretics inhibit the Na-K-2Cl cotransporter and cause hypokalemia and metabolic alkalosis.",
                    "Thiazides act on the distal convoluted tubule."], lists)
check("bullets drawn with a symbol font (private-use codes \\uf0b7, \\uf0a7) are list items of their own",
      lists[2:4] == ["Spironolactone blocks aldosterone", "Amiloride blocks ENaC"], lists)
check("numbered, lettered and dash bullets", lists[4:] == ["First item", "Second item", "Dash item"], lists)
p3 = [g[3] for g in got if g[0] == 3 and g[1] == "text"]
check("a sentence wrapped onto the next line is joined; a full stop then a capital starts a new item; "
      "a lower-case line after a full stop still continues",
      p3 == ["Body text that is wrapped over two lines, ending here.", "A new sentence starts here.",
             "Then another, after a full stop. continues in lower case"], p3)
p4 = [g for g in got if g[0] == 4]
check("a heading wrapped over two lines is one heading", p4[0] == (4, "section_header", 1,
                                                                    "A very long heading wrapped over two lines"), p4)
p5 = [g for g in got if g[0] == 5]
check("a long line in big type (over MAX_HEADING_WORDS words) isn't a heading",
      ap.MAX_HEADING_WORDS == 16 and p5 and p5[0][1] == "text" and p5[0][3].startswith("word word"), p5)
unjoined = labels(ap.items_from_pages([page(1, [line("Slide text without a full stop", 450),
                                                line("Next line in capitals", 425)])]))
check("a line after one with no full stop is joined to it, even with a capital (slides often skip full stops)",
      [g[3] for g in unjoined] == ["Slide text without a full stop Next line in capitals"], unjoined)
check("every item has page, label, level, text and nothing else",
      all(set(it) == {"page", "label", "level", "text"} for it in items))
check("pages come out in page order even if the messages came out of order",
      labels(ap.items_from_pages(list(reversed(pages)))) == got)
check("no pages -> no items", ap.items_from_pages([]) == [])
check("a page without height still works (taken from its text)",
      labels(ap.items_from_pages([dict(pages[2], height=0)])) == [g for g in got if g[0] == 3])

print("== items_from_pages: pictures")
LOGO = {"id": "240x120:logo", "text": "MedSchool\n", "confidence": 91, "box": [652, 10, 772, 70]}


def pic(pid, text, top, conf=92):
    return {"id": pid, "text": text, "confidence": conf, "box": [80, top, 500, top + 150]}


pages = [
    page(1, [line("Renal Physiology Lecture 4", 540, 30)], [LOGO]),
    page(2, [line("Diuretics", 540, 30), line("• Loop diuretics cause hypokalemia", 450),
             line("• Thiazides cause hypercalcemia", 150)],
         [LOGO, pic("diagram", "Proximal tubule\nLoop of Henle\n", 200)]),
    page(3, [line("Adverse effects", 540, 30)], [pic("table", "Drug Adverse effect\nThiazides Hypercalcemia", 250), LOGO]),
    page(4, [line("History", 540, 30), line("Not tested", 450)],
         [LOGO, pic("photo", "~ .. ,", 280, conf=20), pic("photo2", "", 300, conf=95)]),
]
items = ap.items_from_pages(pages)
got = labels(items)
check("a picture on every page (a logo) is dropped", not any("MedSchool" in g[3] for g in got), got)
p2 = [g[1:] for g in got if g[0] == 2]
check("a picture goes where it sits: between the bullet above it and the one below",
      p2 == [("section_header", 1, "Diuretics"), ("list_item", 0, "Loop diuretics cause hypokalemia"),
             ("picture", 0, "Proximal tubule · Loop of Henle"), ("list_item", 0, "Thiazides cause hypercalcemia")], p2)
check("a table pasted as a picture keeps its rows", (3, "picture", 0, "Drug Adverse effect · Thiazides Hypercalcemia")
      in got, got)
check("a photo with unsure or no OCR text gives no picture item", not any(g[0] == 4 and g[1] == "picture" for g in got))
few = ap.items_from_pages([page(1, [line("A", 540, 30)], [LOGO]), page(2, [line("B", 540, 30)], [LOGO])])
check("with fewer than REPEAT_PAGES pages, a repeated picture is kept (it can't be told from content)",
      sum(it["label"] == "picture" for it in few) == 2 and ap.REPEAT_PAGES == 3, labels(few))
ten = [page(n, [line(f"Slide {n} heading", 540, 30)], [pic("chart", "Renin angiotensin system", 200)] if n <= 3 else [])
       for n in range(1, 11)]
check("a picture on 3 of 10 pages (30%) is a logo", not any(it["label"] == "picture" for it in ap.items_from_pages(ten)))
eleven = ten + [page(11, [line("Slide 11 heading", 540, 30)])]
check("... on 3 of 11 pages (under 30%) it's content, kept on each page",
      sum(it["label"] == "picture" for it in ap.items_from_pages(eleven)) == 3)

print("== register_web_exports")
HG = r"(head_gestures\.html|head_gestures_bundle/[A-Za-z0-9_.]+)"


class Manager:
    def __init__(self, exports):
        self._webExports = dict(exports)

    def setWebExports(self, module, pattern):   # like Anki's: keyed by the add-on folder
        self._webExports[module.split(".")[0]] = pattern


old_mw = ap.mw
try:
    ap.mw = types.SimpleNamespace(addonManager=Manager({}))
    ap.register_web_exports()
    pat = ap.mw.addonManager._webExports.get(ap.ADDON_KEY)
    check("with nothing exported yet, the reader's pattern is set", pat == ap.WEB_EXPORTS, pat)
    ap.mw = types.SimpleNamespace(addonManager=Manager({ap.ADDON_KEY: HG, "other_addon": "x"}))
    ap.register_web_exports()
    pat = ap.mw.addonManager._webExports[ap.ADDON_KEY]
    check("with head gestures' pattern there, both are exported (combined, not replaced)",
          all(re.fullmatch(pat, p) for p in ("head_gestures.html", "head_gestures_bundle/vision_bundle.mjs",
                                             "pdf_read.html", "pdf_bundle/pdf.min.mjs", "pdf_bundle/eng.traineddata.gz",
                                             "pdf_bundle/tesseract-core-simd-lstm.wasm.js")), pat)
    check("... and still nothing else (config, user files, other folders, climbing out)",
          not any(re.fullmatch(pat, p) for p in ("config.json", "user_files/scope_cache/x.json", "anking_pdf.py",
                                                  "pdf_bundle/../config.json", "pdf_bundle/sub/x.js", "pdf_read.htm")),
          pat)
    check("another add-on's exports are left alone", ap.mw.addonManager._webExports["other_addon"] == "x")
    ap.register_web_exports()
    check("calling it again doesn't wrap the pattern again", ap.mw.addonManager._webExports[ap.ADDON_KEY] == pat)
    check("Python knows .mjs is JavaScript and .wasm is WebAssembly (the web server's types)",
          mimetypes.guess_type("x.mjs")[0] in ("text/javascript", "application/javascript")
          and mimetypes.guess_type("x.wasm")[0] == "application/wasm")
finally:
    ap.mw = old_mw

print("== bundle_ok and the bundle")
check("the bundled files are all there and unchanged (SHA-256)", ap.bundle_ok(check_hashes=True))
check("the bundle has PDF.js, Tesseract (SIMD and plain cores) and the English model",
      set(ap.BUNDLE) == {"pdf.min.mjs", "pdf.worker.min.mjs", "tesseract.min.js", "worker.min.js",
                         "tesseract-core-simd-lstm.wasm.js", "tesseract-core-lstm.wasm.js", "eng.traineddata.gz"}
      and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in ap.BUNDLE.values()))
with tempfile.TemporaryDirectory() as d:
    for name in ap.BUNDLE:
        shutil.copy(os.path.join(ROOT, "pdf_bundle", name), d)
    check("a copy of the bundle is fine", ap.bundle_ok(d, check_hashes=True))
    with open(os.path.join(d, "worker.min.js"), "ab") as f:
        f.write(b"\n// changed")
    check("a changed file is caught with check_hashes, not without (the quick check only looks for files)",
          not ap.bundle_ok(d, check_hashes=True) and ap.bundle_ok(d))
    os.remove(os.path.join(d, "eng.traineddata.gz"))
    check("a missing file is caught", not ap.bundle_ok(d))
notice = open(os.path.join(ROOT, "pdf_bundle", "NOTICE.txt")).read()
check("NOTICE.txt names each file's project, version and licence",
      ap.PDFJS_VERSION in notice and ap.TESSERACT_JS_VERSION in notice and "Apache" in notice
      and all(n in notice for n in ap.BUNDLE))

print("== pdf_read.html loads only pdf_bundle/ files")
html = open(os.path.join(ROOT, "pdf_read.html"), encoding="utf-8").read()
code = re.sub(r"<!--.*?-->", "", html, flags=re.S)
urls = re.findall(r"\b(?:https?:)?//[\w.-]+", code)
check("no http(s) or protocol-relative URL in the page", urls == [], urls)
srcs = re.findall(r"""(?:src=|import\s[^"']*from\s|workerSrc\s*=\s*|import\()\s*["']([^"']+)["']""", code)
check("every script it loads is in pdf_bundle/",
      srcs and all(re.fullmatch(r"(\./)?pdf_bundle/[A-Za-z0-9_.-]+", s) for s in srcs), srcs)
check("Tesseract's worker, cores and model come from pdf_bundle/ on this server, nothing cached elsewhere",
      'new URL("./pdf_bundle/", location.href)' in code and "workerPath: base" in code and "corePath: base" in code
      and "langPath: base" in code and 'cacheMethod: "none"' in code and "workerBlobURL: false" in code)
check("the page loads only bundled cores (the SIMD or the plain one)", "tesseract-core-simd-lstm.wasm.js" in code
      and "tesseract-core-lstm.wasm.js" in code and "relaxedsimd" not in code.lower())
check("PDF.js gets the PDF as data (no URL to fetch) and runs no eval",
      re.search(r"getDocument\(\{\s*data\b", code) and "isEvalSupported: false" in code)
check("messages to Python carry the aicpdf: prefix", f'"{ap.MESSAGE_PREFIX}"' in code)
check("pages with pictures are drawn with intent \"print\" (a hidden page gets no animation frames)",
      'intent: "print"' in code)

print("== the release")
pkg_src = open(os.path.join(ROOT, "scripts", "package.py")).read()
need = ["anking_pdf.py", "pdf_read.html", "pdf_bundle/NOTICE.txt"] + [f"pdf_bundle/{n}" for n in ap.BUNDLE]
check("the release ships the reader, its page and every bundled file", all(f'"{n}"' in pkg_src for n in need),
      [n for n in need if f'"{n}"' not in pkg_src])
check("the reader's web exports cover everything the release ships for it",
      all(re.fullmatch(ap.WEB_EXPORTS, n) for n in need if n != "anking_pdf.py"))

print("== a long line in heading-sized type next to a short heading of that size")
long_line = " ".join(["word"] * 20)
mixed = labels(ap.items_from_pages([page(2, [line("Short heading", 560, 30), line(long_line, 500, 30),
                                             *[line(f"Body sentence {i} about renal sodium and water handling.",
                                                    440 - 30 * i, 18) for i in range(6)]])]))
check("the short line is a heading, the 20-word line in the same big type isn't",
      mixed[0][1:] == ("section_header", 1, "Short heading") and mixed[1][1] == "text"
      and mixed[1][3].startswith(long_line), mixed)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
