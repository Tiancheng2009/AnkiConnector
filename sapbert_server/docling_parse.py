"""PDF reading for "Filter AnKing subdeck by lectures" (anking_scope.py): Docling on the SapBERT service.

Docling (IBM, MIT licence) lays each page out with its DocLayNet-trained layout model, finds table structure with
TableFormer and puts the text in reading order, labelled as title, section header (with level), text, list item,
table, caption, footnote, page header/footer or picture. Text comes from the PDF itself through PDFium (pypdfium2
backend), so born-digital lecture slides need no OCR (OCR is off: slower, and scanned slides are rare).

    POST /parse  (body: the PDF itself, Content-Type: application/pdf, at most MAX_PDF_BYTES)
             -> {"model": str, "pages": int, "items": [{"page": int, "label": str, "level": int, "text": str}, ...]}
                in reading order; tables come as one item of Markdown

Nothing is stored: the PDF is read from memory and dropped. Docling is imported on the first /parse, so the
AnKing matching endpoints start as fast as before and work even if Docling isn't installed (then /parse is 409).
"""

from __future__ import annotations

import io
import os
import re
import threading
from typing import Any

MAX_PDF_BYTES = 40 * 1024 * 1024
MAX_PAGES = 400
MAX_ITEM_CHARS = 4000

_converter: Any = None
_lock = threading.Lock()


class NoDocling(Exception):
    pass


def model_name() -> str:
    try:
        from importlib.metadata import version

        return f"Docling {version('docling')} (layout + TableFormer, no OCR)"
    except Exception:  # noqa: BLE001
        return "Docling"


def threads() -> int:
    """Docling's threads: THREADS (Dockerfile.docling sets it to the container's vCPUs), else OMP_NUM_THREADS, else 1."""
    for var in ("THREADS", "OMP_NUM_THREADS"):
        try:
            n = int(os.environ.get(var, "0"))
        except ValueError:
            n = 0
        if n > 0:
            return n
    return 1


def converter() -> Any:
    """One Docling converter, made on first use (loads the layout and table models, a few seconds)."""
    global _converter
    with _lock:
        if _converter is None:
            try:
                from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend
                from docling.datamodel.base_models import InputFormat
                from docling.datamodel.pipeline_options import PdfPipelineOptions
                from docling.document_converter import DocumentConverter, PdfFormatOption
            except ImportError as e:
                raise NoDocling() from e
            opts = PdfPipelineOptions()
            opts.do_ocr = False
            opts.do_table_structure = True
            opts.generate_page_images = False
            try:   # one thread per usable vCPU: more just fight over the container's CPU (and are billed)
                from docling.datamodel.accelerator_options import AcceleratorOptions

                opts.accelerator_options = AcceleratorOptions(num_threads=threads(), device="cpu")
            except Exception:  # noqa: BLE001 - older Docling: it reads OMP_NUM_THREADS (set in Dockerfile.docling)
                pass
            artifacts = os.environ.get("DOCLING_ARTIFACTS_PATH")
            if artifacts:
                opts.artifacts_path = artifacts
            _converter = DocumentConverter(format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=opts, backend=PyPdfiumDocumentBackend)})
        return _converter


_PRIVATE = re.compile(r"[\ue000-\uf8ff\ufffd]")   # glyphs some PDF makers map to private codes (e.g. "-", ":")


def _picture_text(item: Any, doc: Any) -> str:
    """The text inside a picture (diagram labels, a table drawn as lines), which Docling keeps as its children."""
    parts = []
    for ref in getattr(item, "children", None) or []:
        try:
            child = ref.resolve(doc)
        except Exception:  # noqa: BLE001
            continue
        text = (getattr(child, "text", "") or "").strip()
        if text:
            parts.append(text)
        parts.extend(p for p in [_picture_text(child, doc)] if p)
    return " · ".join(parts)


def items_from_document(doc: Any) -> list[dict]:
    """A DoclingDocument as the add-on's items, in reading order. A picture's text comes as one "picture" item."""
    out = []
    for item, _depth in doc.iterate_items():
        label = str(getattr(getattr(item, "label", None), "value", getattr(item, "label", "text")))
        prov = getattr(item, "prov", None) or []
        page = int(prov[0].page_no) if prov else 0
        if label == "table":
            try:
                text = item.export_to_markdown(doc=doc)
            except TypeError:
                text = item.export_to_markdown()
        elif label in ("picture", "chart"):
            text = _picture_text(item, doc)
        else:
            text = getattr(item, "text", "") or ""
        text = re.sub(r"\s+", " ", _PRIVATE.sub(" ", text)).strip()[:MAX_ITEM_CHARS]
        if not text:
            continue
        out.append({"page": page, "label": label, "level": int(getattr(item, "level", 0) or 0), "text": text})
    return out


def parse(data: bytes, name: str = "lecture.pdf") -> dict:
    """Read one PDF (bytes) with Docling."""
    if not data.startswith(b"%PDF"):
        raise ValueError("that isn't a PDF")
    from docling.datamodel.base_models import DocumentStream

    conv = converter()
    result = conv.convert(DocumentStream(name=name or "lecture.pdf", stream=io.BytesIO(data)),
                          max_num_pages=MAX_PAGES, max_file_size=MAX_PDF_BYTES, raises_on_error=True)
    doc = result.document
    pages = len(getattr(doc, "pages", {}) or {})
    return {"model": model_name(), "pages": pages, "items": items_from_document(doc)}
