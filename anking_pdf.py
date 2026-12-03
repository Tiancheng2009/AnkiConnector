"""Reading lecture PDFs on this computer for "Filter AnKing subdeck by lectures" (anking_scope.py).

No PDF and no picture leaves the computer: only the text found here goes to the cloud (as card-sized passages, for
matching). A hidden page inside Anki (pdf_read.html) does the reading with libraries shipped in pdf_bundle/:

- PDF.js (Mozilla, Apache-2.0) gives each page's text runs with their size and position, and where each picture is.
- Tesseract OCR (tesseract.js, Apache-2.0; English "best_int" model) reads the text inside each picture: a labelled
  diagram, a table pasted as an image, a screenshot of a slide.

items_from_pages() then turns that into the items the rest of anking_scope expects (the same shape Docling gave):
{"page", "label", "level", "text"} with label title / section_header / list_item / text / picture / page_footer, in
reading order. Headings come from font size (bigger than the body text), list items from their bullets, wrapped lines
are joined back into sentences, page numbers are dropped, and a picture that repeats on many pages (a logo) is
dropped. That part is plain Python (no Qt), so tests can drive it directly.

Made to work on old, slow laptops: pages are read one at a time, a repeated picture is read once, pictures are scaled
down before OCR (OCR time grows with pixels), each picture has a time limit, nothing needs a graphics card, PDF.js is
its build for older browsers and Tesseract falls back to a build for processors without SIMD. Results are cached by
anking_scope (user_files/scope_cache/), so each PDF is read once.
"""

from __future__ import annotations

import base64
import collections
import json
import mimetypes
import os
import re
import statistics
import threading
import time
from typing import Any, Callable

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON_KEY = __name__.split(".")[0]
BUNDLE_DIR = "pdf_bundle"
PDFJS_VERSION = "6.5.438"          # pdfjs-dist, legacy build (for older browsers)
TESSERACT_JS_VERSION = "7.0.0"     # tesseract.js and tesseract.js-core
TESSDATA = "@tesseract.js-data/eng 1.0.0, 4.0.0_best_int"
# The files the page loads, unchanged from npm (see pdf_bundle/NOTICE.txt), and their SHA-256.
BUNDLE = {
    "pdf.min.mjs": "522ad2c83bc8a0010e7f0cc60d0892b77c8d2bf2c9702dc12288311d94270f42",
    "pdf.worker.min.mjs": "b4c8353ded0d88d2e2009574a29eb4e0c3ff7e942ecdf51ef5f71566a9667f31",
    "tesseract.min.js": "000c27d9cd0def655f77b36c72a389c0ab13793aa31cb4d7aab56d09c0afbc7e",
    "worker.min.js": "576b7df7e3393e137e51849357c9adb53fe7ac1bb69bfa06cf3d61520f182c6d",
    "tesseract-core-simd-lstm.wasm.js": "c58b46a4c796c0b8afccf77591d5b875b6896b45d402bbce8caa6f5362447b38",
    "tesseract-core-lstm.wasm.js": "eef5f8b2f8e20e150680b20adaec4a60babafee3adbe8a94583c81fee46e8680",
    "eng.traineddata.gz": "45b4cb346724ac1774f1c36f42f182b887bcdb28ebe63e6fff90ac41f3fcff91",
}
WEB_EXPORTS = r"(pdf_read\.html|pdf_bundle/[A-Za-z0-9_.-]+)"
MESSAGE_PREFIX = "aicpdf:"
CHUNK = 512 * 1024             # base64 characters per hand-over to the page
STALL_SECONDS = 240            # no word from the page for this long (one picture's OCR is capped at 60 s): give up
HEADING_RATIO = 1.18           # a line this much bigger than the body text is a heading
MAX_HEADING_WORDS = 16
MIN_CONFIDENCE = 45            # Tesseract's mean word confidence (0-100) below which a picture's text is noise
REPEAT_PAGES = 3               # a picture on at least this many pages, and on REPEAT_SHARE of them, is a logo
REPEAT_SHARE = 0.3

BULLET_RE = re.compile(r"^\s*(?:[•●▪◦‣∙·■□◆◇⁃–—"
                       r"➢►▶✓✔*\-]+"
                       r"|\(?\d{1,2}[.)]|\(?[a-hA-H][.)])\s+")
PAGE_NUMBER_RE = re.compile(r"^\s*(?:(?:page|slide|p\.)\s*)?\d{1,4}(?:\s*(?:/|of)\s*\d{1,4})?\s*$", re.I)
_PRIVATE = re.compile(r"[-�]")   # glyphs some PDF makers map to private codes
# Bullets drawn with a symbol font come through as private codes: keep them as bullets (_PRIVATE would drop them).
_PRIVATE_BULLET = re.compile("^(\\s*)[\uf0b7\uf0a7\uf076\uf0d8\uf0fc\uf0a8\uf06e\uf071]")


class PdfReadError(Exception):
    pass


# ---------------------------------------------------------------- pure helpers (no Qt)

def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", _PRIVATE.sub(" ", text or "")).strip()


def page_lines(runs: list[list]) -> list[dict]:
    """PDF.js text runs [text, x, y, size, end-of-line] -> lines {"text", "x", "y", "size"} in reading order.
    y is from the bottom of the page (PDF coordinates); size is the biggest run's."""
    lines: list[dict] = []
    cur: dict | None = None
    for run in runs:
        text, x, y, size, eol = (list(run) + [0] * 5)[:5]
        text = str(text or "")
        size = abs(float(size or 0))
        if cur is not None and text.strip() and abs(float(y) - cur["y"]) > max(2.0, 0.6 * max(size, cur["size"])):
            lines.append(cur)
            cur = None
        if cur is None:
            if not text.strip():
                continue
            cur = {"text": "", "x": float(x), "y": float(y), "size": size, "chars": 0}
        cur["text"] += text
        if text.strip():
            cur["chars"] += len(text.strip())
            cur["size"] = max(cur["size"], size)
        if eol:
            lines.append(cur)
            cur = None
    if cur is not None:
        lines.append(cur)
    out = []
    for ln in lines:
        text = _clean(_PRIVATE_BULLET.sub("\\1\u2022 ", ln["text"]))
        if text:
            out.append({"text": text, "x": ln["x"], "y": ln["y"], "size": round(ln["size"], 1)})
    return out


def body_size(pages_lines: list[list[dict]]) -> float:
    """The font size most text is in (weighted by characters), across the whole PDF."""
    weight: collections.Counter = collections.Counter()
    for lines in pages_lines:
        for ln in lines:
            weight[round(ln["size"] * 2) / 2] += len(ln["text"])
    if not weight:
        return 0.0
    return max(weight.items(), key=lambda kv: (kv[1], -kv[0]))[0]


def picture_text(text: str, confidence: float, page_text: str = "") -> str:
    """The useful text of one picture's OCR: lines with real words, not already in the page's own text, joined with
    " · " (as Docling joined a picture's labels). "" if the OCR was unsure (noise from a photo)."""
    if float(confidence or 0) < MIN_CONFIDENCE:
        return ""
    have = re.sub(r"\W+", " ", page_text.lower())
    keep = []
    for line in (text or "").splitlines():
        line = _clean(line)
        words = re.findall(r"[A-Za-z]{2,}", line)
        if not words or sum(len(w) for w in words) < 0.5 * len(line.replace(" ", "")):
            continue                              # stray marks and symbols, not words
        norm = re.sub(r"\W+", " ", line.lower()).strip()
        if len(norm.split()) >= 3 and norm in have:
            continue                              # the PDF already has this text (a label laid over the picture)
        keep.append(line)
    return " · ".join(keep)


def items_from_pages(pages: list[dict]) -> list[dict]:
    """The PDF's items, in reading order, from the page messages pdf_read.html sends
    ({"page", "height", "text": [runs], "pictures": [{"id", "text", "confidence", "box": [x0, top, x1, bottom]}]})."""
    pages = sorted(pages, key=lambda p: int(p.get("page") or 0))
    all_lines = [page_lines(p.get("text") or []) for p in pages]
    body = body_size(all_lines) or 12.0
    n_pages = len(pages)
    picture_pages: dict[str, set[int]] = collections.defaultdict(set)
    for p in pages:
        for pic in p.get("pictures") or []:
            picture_pages[str(pic.get("id"))].add(int(p.get("page") or 0))
    logos = {pid for pid, ps in picture_pages.items()
             if n_pages >= REPEAT_PAGES and len(ps) >= REPEAT_PAGES and len(ps) >= REPEAT_SHARE * n_pages}

    items: list[dict] = []
    for p, lines in zip(pages, all_lines):
        page = int(p.get("page") or 0)
        height = float(p.get("height") or 0) or max([ln["y"] for ln in lines] + [800.0]) + 20
        heading_sizes = sorted({ln["size"] for ln in lines if ln["size"] >= body * HEADING_RATIO
                                and len(ln["text"].split()) <= MAX_HEADING_WORDS}, reverse=True)
        page_items: list[tuple[float, dict]] = []    # (distance from the top, item)
        for ln in lines:
            text, top = ln["text"], height - ln["y"]
            if PAGE_NUMBER_RE.match(text):
                page_items.append((top, {"page": page, "label": "page_footer", "level": 0, "text": text}))
                continue
            prev = page_items[-1][1] if page_items else None
            if ln["size"] in heading_sizes and len(text.split()) <= MAX_HEADING_WORDS:
                level = 1 + heading_sizes.index(ln["size"])
                label = "title" if page == 1 and level == 1 and not any(
                    it["label"] == "title" for _, it in page_items) else "section_header"
                if (prev and prev["label"] in ("title", "section_header") and prev.get("_size") == ln["size"]):
                    prev["text"] += " " + text            # a heading wrapped over two lines
                    continue
                page_items.append((top, {"page": page, "label": label, "level": 0 if label == "title" else level,
                                         "text": text, "_size": ln["size"]}))
                continue
            m = BULLET_RE.match(text)
            if m and len(text) > m.end():
                page_items.append((top, {"page": page, "label": "list_item", "level": 0, "text": text[m.end():],
                                         "_size": ln["size"]}))
                continue
            if (prev and prev["label"] in ("text", "list_item") and abs(prev["_size"] - ln["size"]) <= 0.15 * body
                    and (not re.search(r"[.!?:;]$", prev["text"]) or text[:1].islower())):
                prev["text"] += " " + text                 # a sentence wrapped onto the next line
                continue
            page_items.append((top, {"page": page, "label": "text", "level": 0, "text": text, "_size": ln["size"]}))
        page_text = " ".join(ln["text"] for ln in lines)
        for pic in p.get("pictures") or []:
            if str(pic.get("id")) in logos:
                continue
            text = picture_text(pic.get("text") or "", pic.get("confidence") or 0, page_text)
            if text:
                box = pic.get("box") or [0, 0, 0, 0]
                page_items.append((float(box[1]) + 0.01, {"page": page, "label": "picture", "level": 0, "text": text}))
        page_items.sort(key=lambda t: t[0])           # pictures go where they sit on the page
        for _, it in page_items:
            it.pop("_size", None)
            items.append(it)
    return items


def bundle_ok(folder: str | None = None, check_hashes: bool = False) -> bool:
    import hashlib

    folder = folder or os.path.join(HERE, BUNDLE_DIR)
    for name, digest in BUNDLE.items():
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            return False
        if check_hashes and digest:
            with open(path, "rb") as f:
                if hashlib.sha256(f.read()).hexdigest() != digest:
                    return False
    return True


# ---------------------------------------------------------------- the hidden page (needs Anki)

try:
    from aqt import mw
    from aqt.qt import QUrl, QWebEnginePage, QWebEngineView
except ImportError:  # the helpers above are tested without Anki
    mw = None


def page_url() -> str:
    return f"http://127.0.0.1:{mw.mediaServer.getPort()}/_addons/{os.path.basename(HERE)}/pdf_read.html"


def _same_origin(url: Any) -> bool:
    page = QUrl(page_url())
    return (url.scheme(), url.host(), url.port()) == (page.scheme(), page.host(), page.port())


def register_web_exports() -> None:
    """Let Anki's web server hand out the page and pdf_bundle/, next to whatever else the add-on already exports
    (Anki keeps one pattern per add-on)."""
    mimetypes.add_type("text/javascript", ".mjs")     # module scripts need a JavaScript type (Windows' registry
    mimetypes.add_type("application/wasm", ".wasm")   # may not know .mjs)
    manager = mw.addonManager
    current = (getattr(manager, "_webExports", {}) or {}).get(ADDON_KEY)
    if current and WEB_EXPORTS in current:
        return
    manager.setWebExports(ADDON_KEY, f"(?:{current}|{WEB_EXPORTS})" if current else WEB_EXPORTS)


class _Reading:
    """One PDF being read: the page messages, collected on the main thread, waited for on the worker thread."""

    def __init__(self, progress: Callable[[str], None] | None) -> None:
        self.pages: list[dict] = []
        self.done = threading.Event()
        self.error = ""
        self.last = time.monotonic()
        self.progress = progress or (lambda _text: None)
        self.total = 0

    def on_message(self, msg: dict) -> None:
        self.last = time.monotonic()
        kind = msg.get("kind")
        if kind == "start":
            self.total = int(msg.get("pages") or 0)
        elif kind == "page":
            self.pages.append(msg)
            self.progress(f"page {msg.get('page')} of {msg.get('pages')}")
        elif kind == "ocr":
            self.progress(f"page {msg.get('page')} of {self.total or '?'}: reading picture {msg.get('picture')}")
        elif kind == "done":
            self.done.set()
        elif kind in ("error", "cancelled"):
            self.error = str(msg.get("message") or kind)
            self.done.set()


if mw is not None:
    class _Page(QWebEnginePage):
        def __init__(self, parent: Any, on_message: Callable[[dict], None]) -> None:
            super().__init__(parent)
            self._on_message = on_message

        def javaScriptConsoleMessage(self, level, message, line, source) -> None:  # noqa: N802 - Qt's name
            if message.startswith(MESSAGE_PREFIX) and _same_origin(QUrl(source)):
                try:
                    self._on_message(json.loads(message[len(MESSAGE_PREFIX):]))
                except Exception as e:  # noqa: BLE001 - one bad message mustn't stop the reading
                    print(f"PDF reader: {e}")


def read_pdf(data: bytes, progress: Callable[[str], None] | None = None, run_on_main: Callable | None = None,
             ocr: bool = True) -> list[dict]:
    """The PDF's items (items_from_pages), read on this computer. Call it from a worker thread: the page runs on the
    main thread. Raises PdfReadError with a message to show."""
    if mw is None:
        raise PdfReadError("Reading PDFs needs Anki.")
    if not bundle_ok():
        raise PdfReadError("The add-on's PDF reader files are missing (pdf_bundle/); reinstall the add-on.")
    run_on_main = run_on_main or mw.taskman.run_on_main
    reading = _Reading(progress)
    holder: dict = {}
    b64 = base64.b64encode(data).decode("ascii")

    def start() -> None:
        register_web_exports()
        view = QWebEngineView()                 # never shown
        holder["view"] = view

        def on_message(msg: dict) -> None:
            if msg.get("kind") == "ready":
                for i in range(0, len(b64), CHUNK):
                    view.page().runJavaScript(f"pdfReader.addChunk('{b64[i:i + CHUNK]}')")
                view.page().runJavaScript(f"pdfReader.read({json.dumps({'ocr': bool(ocr)})})")
                return
            reading.on_message(msg)

        view.setPage(_Page(view, on_message))
        view.loadFinished.connect(lambda ok: ok or reading.on_message(
            {"kind": "error", "message": "the PDF reader page didn't load"}))
        view.load(QUrl(page_url()))

    def stop() -> None:
        view = holder.pop("view", None)
        if view is not None:
            view.setPage(None)
            view.deleteLater()

    run_on_main(start)
    try:
        while not reading.done.wait(1.0):
            if time.monotonic() - reading.last > STALL_SECONDS:
                raise PdfReadError("The PDF reader stopped answering. Try again, or add a smaller PDF.")
    finally:
        run_on_main(stop)
    if reading.error:
        raise PdfReadError(f"Couldn't read the PDF: {reading.error}")
    return items_from_pages(reading.pages)
