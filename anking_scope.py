"""AIConnector > Filter AnKing subdeck by lectures...: pick an AnKing subdeck and your lecture PDFs, and find the AnKing
cards that are out of scope: they test material beyond the PDFs, or material the PDFs label as not assessed.

How it works (the methods are from document parsing and fact-checking research):

1. Reading the PDFs, on this computer (anking_pdf.py): PDF.js reads each page's text with its size and position, and
   Tesseract OCR reads the text inside each picture (a labelled diagram, a table pasted as an image), both running
   in a hidden page inside Anki. Headings come from font size, list items from bullets, wrapped lines are joined,
   page numbers and repeated logos dropped. No PDF and no picture leaves the computer; the result is kept here
   (user_files/scope_cache/) until the profile closes, so the same PDF isn't read twice in a session.
2. Not assessed: lines such as "not tested", "not examinable", "FYI", "for your interest only", "beyond the scope".
   One in a section header marks that whole section (until the next header at its level or above); one anywhere
   else marks its page (a slide). The pages found are shown per PDF and can be edited, for labels the reader can't see
   (a red box, a strikethrough).
3. Chunks: the PDF's items, grouped under their section header the way Docling's hierarchical chunker does, merged
   up to about a card's size (MAX_CHUNK_CHARS); each chunk carries its heading (a "contextual chunk header").
4. Evidence for each AnKing card, retrieve-then-rerank as in FEVER-style claim verification: BM25 (on this computer)
   shortlists SHORTLIST chunks, SapBERT (cloud) ranks them, the two rankings are fused (reciprocal rank fusion), and
   the MedCPT cross-encoder (cloud; NCBI, 18M PubMed search pairs) reads the card with each of its top RERANK_DEPTH
   chunks. Similarity alone isn't enough: a chunk on the same topic often lacks the tested fact (ELOQ, SIGIR'25), so
   each pair is also checked for the card's answer (its cloze text) appearing in the chunk.
5. Verdict: a card's coverage is the best chunk's chance of supporting it (coverage()). In scope: some chunk on an
   assessed page reaches the cutoff. Not assessed: only chunks on not-assessed pages do. Beyond the PDFs: none does.
   The coverage weights are hand-set, not fitted on judged pairs like the AnKing finder's match chance: check the
   cards near the cutoff, and move the cutoff (Advanced) if the split looks wrong.

Nothing changes until Suspend or Tag is clicked (each asks first and is one Edit > Undo step). Only text goes to the
cloud: the subdeck's card text (the Text field) and the passages read from the PDFs; nothing is stored there. This window is not an MCP tool.
The pure helpers (no Qt) are at the top so tests can use them without Anki's GUI.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
from typing import Any, Callable

from . import anking_concept, anking_finder as af

SHORTLIST = 30          # chunks BM25 hands to SapBERT per card
RERANK_DEPTH = 10       # chunks per card the cross-encoder reads (after fusing BM25 and SapBERT)
RRF_K = 60              # reciprocal rank fusion constant (Cormack et al. 2009)
CARDS_PER_REQUEST = 100
MAX_CHUNK_CHARS = 600   # a chunk is merged from items under one heading up to about this size
MIN_CHUNK_WORDS = 3
COVERAGE_CUTOFF = 0.5
CUTOFF_RANGE = (0.05, 0.95)
MAX_PDF_BYTES = 200 * 1024 * 1024   # read on this computer; bigger is almost surely not a lecture
PARSER_VERSION = 2      # how PDFs are read (2: on this computer); recorded with each reading
UNDO_SUSPEND = "Suspend out-of-scope AnKing cards"
UNDO_TAG = "Tag out-of-scope AnKing cards"
TAGS = {"beyond": "OutOfScope::beyond_lectures", "not_assessed": "OutOfScope::not_assessed"}
VERDICTS = {"in": "In scope", "beyond": "Beyond the PDFs", "not_assessed": "Not assessed"}
ask_confirm: Callable[[str], bool] | None = None   # set by show_window (tests replace it)
choose_pdfs: Callable[[], list[str]] | None = None  # file picker; tests replace it

# ---------------------------------------------------------------- pure helpers (no Anki needed)

NOT_ASSESSED_RE = re.compile(
    r"\b(?:not|won'?t|will\s+not|do\s+not|don'?t|need\s+not)\s+(?:be\s+)?(?:directly\s+)?"
    r"(?:tested|assessed|examined|examinable|testable|required|responsible|on\s+the\s+(?:exam|test|quiz))\b"
    r"|\bnon[-\s]?(?:examinable|assessable|testable|assessed)\b|\buntested\b|\bunassessed\b"
    r"|\bnot\s+for\s+(?:the\s+)?(?:exam|assessment|testing)\b"
    r"|\b(?:don'?t|do\s+not|no\s+need\s+to)\s+(?:need\s+to\s+)?(?:know|memori[sz]e|learn)\b"
    r"|\bfor\s+your\s+(?:information|interest|reference)(?:\s+only)?\b|\bFYI\b"
    r"|\bfor\s+(?:interest|reference|background|enrichment)\s+only\b"
    r"|\b(?:beyond|outside)\s+the\s+scope\b|\bsupplementa(?:l|ry)\s+(?:material|slides?|information|reading)\b"
    r"|\boptional\s+(?:material|slides?|reading|content)\b",
    re.I)
HEADER_LABELS = {"title", "section_header"}
SKIP_LABELS = {"page_header", "page_footer", "footnote"}   # footnotes rarely carry tested facts
WHOLE_PAGE_WORDS = 8    # a label standing alone on a slide ("Not tested", "FYI only") covers the whole slide


def not_assessed_reason(text: str) -> str:
    """The words that mark text as not assessed ("" if none)."""
    m = NOT_ASSESSED_RE.search(text or "")
    return m.group(0) if m else ""


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?;])\s+(?=\S)|\s+(?=(?:FYI|For your (?:information|interest))\b)", text)
    return [p.strip() for p in parts if p and p.strip()]


def drop_repeats(items: list[dict]) -> list[dict]:
    """Without text that repeats on most pages (a footer or header read as body text)."""
    pages = {int(it.get("page") or 0) for it in items}
    seen: dict[str, set[int]] = {}
    for it in items:
        if it.get("label") not in HEADER_LABELS:
            seen.setdefault(re.sub(r"\s+", " ", it.get("text") or "").strip().lower(), set()).add(
                int(it.get("page") or 0))
    limit = max(3, len(pages) / 2)
    repeated = {t for t, ps in seen.items() if len(pages) >= 3 and len(ps) >= limit}
    return [it for it in items if it.get("label") in HEADER_LABELS
            or re.sub(r"\s+", " ", it.get("text") or "").strip().lower() not in repeated]


def mark_items(items: list[dict]) -> list[dict]:
    """The items with "na": why they aren't assessed ("" if they are), split into sentences where a label covers
    only part of one. A label in a header covers its section (until the next header at its level or above); a label
    standing alone covers its page (slide); a label inside a sentence covers that sentence."""
    out: list[dict] = []
    whole_page: dict[int, str] = {}
    open_level: int | None = None
    section_why = ""
    for it in drop_repeats(items):
        label, page = it.get("label", "text"), int(it.get("page") or 0)
        text = re.sub(r"\s+", " ", it.get("text") or "").strip()
        if not text or label in SKIP_LABELS:
            continue
        reason = not_assessed_reason(text)
        if label in HEADER_LABELS:
            level = 0 if label == "title" else int(it.get("level") or 1)
            if open_level is not None and level <= open_level:
                open_level = None
            if reason:
                open_level, section_why = level, f"section “{text[:60]}”"
            out.append({**it, "text": text, "na": section_why if open_level is not None else ""})
            continue
        if open_level is not None:
            out.append({**it, "text": text, "na": section_why})
        elif reason and len(text.split()) <= WHOLE_PAGE_WORDS:
            whole_page.setdefault(page, f"“{text[:60]}” on the slide")
            out.append({**it, "text": text, "na": whole_page[page]})
        elif reason:
            for sentence in split_sentences(text):
                why = not_assessed_reason(sentence)
                out.append({**it, "text": sentence, "na": f"“{why}”" if why else ""})
        else:
            out.append({**it, "text": text, "na": ""})
    for it in out:
        if not it["na"] and int(it.get("page") or 0) in whole_page:
            it["na"] = whole_page[int(it.get("page") or 0)]
    return out


def found_labels(items: list[dict]) -> list[tuple[int, str]]:
    """(page, why) for each not-assessed label found, once per page and reason, for the PDF list."""
    seen: list[tuple[int, str]] = []
    for it in mark_items(items):
        key = (int(it.get("page") or 0), it["na"])
        if it["na"] and key not in seen:
            seen.append(key)
    return seen


def parse_pages(text: str) -> set[int]:
    """"3, 7-9" -> {3, 7, 8, 9}. Anything that isn't a page or a range is ignored."""
    pages: set[int] = set()
    for part in re.split(r"[,\s;]+", text or ""):
        m = re.fullmatch(r"(\d+)(?:\s*[-–]\s*(\d+))?", part.strip())
        if m:
            a, b = int(m.group(1)), int(m.group(2) or m.group(1))
            if a <= b and b - a < 2000:
                pages.update(range(a, b + 1))
    return pages


def format_pages(pages: set[int] | list[int]) -> str:
    """{3, 7, 8, 9} -> "3, 7-9"."""
    out, run = [], []
    for p in sorted(set(pages)):
        if run and p == run[-1] + 1:
            run.append(p)
            continue
        if run:
            out.append(str(run[0]) if len(run) == 1 else f"{run[0]}-{run[-1]}")
        run = [p]
    if run:
        out.append(str(run[0]) if len(run) == 1 else f"{run[0]}-{run[-1]}")
    return ", ".join(out)


def chunks_from_items(items: list[dict], pdf: str = "") -> list[dict]:
    """Card-sized chunks: consecutive items under the same heading, on the same page and equally (not) assessed,
    merged up to MAX_CHUNK_CHARS. Each {"pdf", "page", "heading", "text", "na"}."""
    chunks: list[dict] = []
    headings: list[tuple[int, str]] = []
    cur: dict | None = None

    def flush() -> None:
        nonlocal cur
        if cur and len(re.findall(r"[A-Za-z]{2,}", cur["text"])) >= MIN_CHUNK_WORDS:
            chunks.append(cur)
        cur = None

    for it in mark_items(items):
        label, text, page = it.get("label", "text"), it["text"], int(it.get("page") or 0)
        if label in HEADER_LABELS:
            flush()
            level = 0 if label == "title" else int(it.get("level") or 1)
            headings = [h for h in headings if h[0] < level] + [(level, text)]
            continue
        heading = " › ".join(h[1] for h in headings[-2:])
        if cur and (cur["page"] != page or cur["heading"] != heading or cur["na"] != it["na"]
                    or len(cur["text"]) + 1 + len(text) > MAX_CHUNK_CHARS):
            flush()
        if cur is None:
            cur = {"pdf": pdf, "page": page, "heading": heading, "text": text, "na": it["na"]}
        else:
            cur["text"] += " " + text
    flush()
    return chunks


def chunk_text(chunk: dict) -> str:
    """What is compared with the cards: the chunk with its heading in front."""
    return f"{chunk['heading']}: {chunk['text']}" if chunk.get("heading") else chunk["text"]


_STOP = set("""a an the of in on at to for from by with and or but not no is are was were be been being as that this
these those it its which who whom what when where why how than then there their they them can could may might will
would should shall do does did has have had into onto over under about between through during most more less least
very also such each other some any all both either neither one two three via per vs""".split())


_SUFFIXES = ("ations", "ation", "ions", "ion", "ings", "ing", "ors", "or", "ory", "ers", "er",
             "ed", "es", "ic", "ia", "al", "s")


def stem(word: str) -> str:
    """A light stemmer: one common ending off (inhibits/inhibitor/inhibition -> inhibit, hypercalcemia/hypercalcemic
    -> hypercalcem). Cutting words to a fixed length would merge hyperCALcemia with hyperCHLoremic."""
    for suffix in _SUFFIXES:
        if len(word) - len(suffix) >= 4 and word.endswith(suffix):
            word = word[: -len(suffix)]
            break
    return word[:-1] if len(word) > 5 and word.endswith("e") else word   # thiazide / thiazides


def tokens(text: str) -> list[str]:
    """Lower-case stemmed words for BM25 and the answer check: runs of letters/digits, stop words dropped."""
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [stem(w) for w in words if w not in _STOP and (len(w) > 1 or w.isdigit())]


class BM25:
    """Okapi BM25 over the chunks (k1 = 1.2, b = 0.75), with an inverted index so each card only touches chunks that
    share a word with it."""

    def __init__(self, docs: list[str], k1: float = 1.2, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        toks = [tokens(d) for d in docs]
        self.lengths = [len(t) for t in toks]
        self.avg = (sum(self.lengths) / len(toks)) if toks else 0.0
        self.postings: dict[str, dict[int, int]] = {}
        for i, t in enumerate(toks):
            for w in t:
                row = self.postings.setdefault(w, {})
                row[i] = row.get(i, 0) + 1
        n = len(toks)
        self.idf = {w: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5)) for w, p in self.postings.items()}

    def top(self, query: str, k: int) -> list[tuple[int, float]]:
        scores: dict[int, float] = {}
        for w in set(tokens(query)):
            row = self.postings.get(w)
            if not row:
                continue
            idf = self.idf[w]
            for i, tf in row.items():
                norm = tf + self.k1 * (1 - self.b + self.b * self.lengths[i] / (self.avg or 1))
                scores[i] = scores.get(i, 0.0) + idf * tf * (self.k1 + 1) / norm
        return sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:k]


def answer_found(answers: list[list[str]], text: str) -> float:
    """Share of the card's answers (cloze groups) whose words appear in text: an answer counts when at least 3/4 of
    its words do. 1.0 when the card has no answer to look for (nothing to hold against it)."""
    have = set(tokens(text))
    groups = [g for g in answers if any(tokens(a) for a in g)]
    if not groups:
        return 1.0
    found = 0
    for g in groups:
        words = [w for a in g for w in tokens(a)]
        if words and sum(w in have for w in words) >= math.ceil(0.75 * len(words)):
            found += 1
    return found / len(groups)


def rrf(*rankings: list[int], k: int = RRF_K) -> list[int]:
    """Reciprocal rank fusion of several rankings (lists of chunk indices, best first)."""
    score: dict[int, float] = {}
    for ranking in rankings:
        for place, i in enumerate(ranking):
            score[i] = score.get(i, 0.0) + 1.0 / (k + place + 1)
    return [i for i, _ in sorted(score.items(), key=lambda x: (-x[1], x[0]))]


# Hand-set (not fitted) weights: a chunk supports a card when the cross-encoder reads them as the same fact, and more
# so when the card's answer is in it. MedCPT's score is a logit, roughly -10 to 15.
MEDCPT_WEIGHT, ANSWER_WEIGHT, MEDCPT_BIAS = 0.35, 2.5, -2.5
SAPBERT_WEIGHT, SAPBERT_MID = 15.0, 0.80   # used only when the service can't run MedCPT


def coverage(ev: dict) -> float:
    """The chance, from 0 to 1, that one chunk supports the card (ev = {"medcpt"?, "sapbert"?, "answer"})."""
    if ev.get("medcpt") is not None:
        logit = MEDCPT_WEIGHT * ev["medcpt"] + ANSWER_WEIGHT * ev["answer"] + MEDCPT_BIAS
    elif ev.get("sapbert") is not None:
        logit = SAPBERT_WEIGHT * (ev["sapbert"] - SAPBERT_MID) + ANSWER_WEIGHT * ev["answer"] - 0.5
    else:                       # BM25 only (the service failed mid-way): the answer check decides
        logit = 3.0 * ev["answer"] - 1.5
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, logit))))


def verdict(evidence: list[dict], chunks: list[dict], na_pages: dict[str, set[int]],
            cutoff: float = COVERAGE_CUTOFF) -> dict:
    """{"verdict": "in" | "not_assessed" | "beyond", "coverage": best chunk's coverage, "best": its evidence or None}.
    A chunk isn't assessed when the PDF labels it so (chunk["na"]) or its page is in na_pages = {pdf: pages the user
    added}. The best chunk is an assessed one whenever one reaches the cutoff."""
    def na(ev: dict) -> bool:
        c = chunks[ev["chunk"]]
        return bool(c.get("na")) or c["page"] in na_pages.get(c["pdf"], set())

    scored = sorted(evidence, key=lambda e: -e["coverage"])
    ok = [e for e in scored if e["coverage"] >= cutoff and not na(e)]
    if ok:
        return {"verdict": "in", "coverage": ok[0]["coverage"], "best": ok[0]}
    if scored and scored[0]["coverage"] >= cutoff:
        return {"verdict": "not_assessed", "coverage": scored[0]["coverage"], "best": scored[0]}
    return {"verdict": "beyond", "coverage": scored[0]["coverage"] if scored else 0.0,
            "best": scored[0] if scored else None}


def evidence_label(ev: dict | None, chunks: list[dict], limit: int = 200) -> str:
    if not ev:
        return "(nothing in the PDFs shares its words)"
    c = chunks[ev["chunk"]]
    return f"{os.path.splitext(c['pdf'])[0]} p.{c['page']}: {af.plain(chunk_text(c), limit)}"


def summary_text(counts: dict[str, int], n_cards: int, n_pdfs: int, note: str = "") -> str:
    if n_cards == 0:
        return "That subdeck has no cards."
    out = counts.get("beyond", 0) + counts.get("not_assessed", 0)
    line = (f"{out} of {n_cards} AnKing notes look out of scope for your {n_pdfs} PDF{'s' if n_pdfs != 1 else ''}: "
            f"{counts.get('beyond', 0)} beyond the PDFs, {counts.get('not_assessed', 0)} labelled not assessed. "
            f"{counts.get('in', 0)} in scope.")
    return line + (f"\n{note}" if note else "")


# ---------------------------------------------------------------- matching (talks to the service; no Qt)

def _batches(n: int, size: int = CARDS_PER_REQUEST) -> list[range]:
    return [range(i, min(i + size, n)) for i in range(0, n, size)]


def _body(cards: list[str], rows: list[list[int]], texts: list[str], extra: dict) -> tuple[dict, list[int]]:
    """A /match body whose candidates are only the chunks these cards need. Returns it and candidate -> chunk."""
    ids: list[int] = sorted({i for r in rows for i in r})
    pos = {c: j for j, c in enumerate(ids)}
    body = {"queries": cards, "candidates": [texts[i] for i in ids], "shortlist": [[pos[i] for i in r] for r in rows],
            **extra}
    return body, ids


def find_evidence(cards: list[str], answers: list[list[list[str]]], chunks: list[dict],
                  send: Callable[[dict], dict] | None,
                  progress: Callable[[int, int], None] | None = None) -> dict:
    """For each card, its top chunks with their scores: {"evidence": [[{"chunk", "bm25", "sapbert"?, "medcpt"?,
    "answer", "coverage"}, ...] per card], "note": why a stage was skipped ("" if none)}. send(body) posts one /match
    request (None: BM25 and the answer check only). Safe off the main thread."""
    from . import sapbert_client as sc

    texts = [chunk_text(c) for c in chunks]
    index = BM25(texts)
    shortlists = [[i for i, _ in index.top(c, SHORTLIST)] for c in cards]
    bm25 = [{i: s for i, s in index.top(c, SHORTLIST)} for c in cards]
    batches = _batches(len(cards))
    total = 2 * len(batches)
    done, note = 0, ""
    sapbert: list[dict[int, float]] = [{} for _ in cards]
    if send is not None:
        try:
            for b in batches:
                rows = [shortlists[i] for i in b]
                if any(rows):
                    body, ids = _body([cards[i] for i in b], rows, texts, {"top_k": SHORTLIST})
                    resp = send(body)
                    got = resp.get("results") if isinstance(resp, dict) else None
                    if not isinstance(got, list) or len(got) != len(b):
                        raise sc.SapbertError("The matching service sent back an answer that doesn't fit the request.")
                    for card, row in zip(b, got):
                        sapbert[card] = {ids[j]: float(s) for j, s in row if isinstance(j, int) and 0 <= j < len(ids)}
                done += 1
                if progress:
                    progress(done, total)
        except sc.SapbertBusy:
            raise
        except sc.SapbertError as e:
            note, send = f"SapBERT couldn't rank the chunks ({e}); BM25 only.", None
    top = []
    for i in range(len(cards)):
        fused = rrf(shortlists[i], sorted(sapbert[i], key=lambda j: -sapbert[i][j])) if sapbert[i] else shortlists[i]
        top.append(fused[:RERANK_DEPTH])
    medcpt: list[dict[int, float]] = [{} for _ in cards]
    if send is not None:
        try:
            for b in batches:
                rows = [top[i] for i in b]
                if any(rows):
                    body, ids = _body([cards[i] for i in b], rows, texts, {"rerank": "medcpt", "top_k": RERANK_DEPTH})
                    resp = send(body)
                    got = resp.get("results") if isinstance(resp, dict) else None
                    if not isinstance(got, list) or len(got) != len(b):
                        raise sc.SapbertError("The matching service sent back an answer that doesn't fit the request.")
                    for card, row in zip(b, got):
                        medcpt[card] = {ids[j]: float(s) for j, s in row if isinstance(j, int) and 0 <= j < len(ids)}
                done += 1
                if progress:
                    progress(done, total)
        except sc.SapbertError as e:
            note = (note + " " if note else "") + ("MedCPT isn't on the matching service yet" if e.status == 409
                                                   else f"MedCPT couldn't check the chunks ({e})") + "."
    evidence = []
    for i in range(len(cards)):
        rows = []
        for j in top[i]:
            ev = {"chunk": j, "bm25": round(bm25[i].get(j, 0.0), 3), "answer": answer_found(answers[i], texts[j])}
            if j in sapbert[i]:
                ev["sapbert"] = round(sapbert[i][j], 4)
            if j in medcpt[i]:
                ev["medcpt"] = round(medcpt[i][j], 3)
            elif medcpt[i]:            # the cross-encoder read this card but had no score for this chunk
                ev["medcpt"] = -12.0
            ev["coverage"] = round(coverage(ev), 3)
            rows.append(ev)
        evidence.append(rows)
    if progress:
        progress(total, total)
    return {"evidence": evidence, "note": note}


# What each PDF read says is saved on this computer while Anki is open (one small JSON file per PDF, named by the
# file's sha256), so adding the same PDF again (or checking another subdeck) doesn't read it again, without holding
# readings in memory. At most CACHE_PDFS files (the oldest is deleted), and the whole folder is deleted when Anki
# closes (or the profile is switched) and again at startup, so nothing is left behind.
CACHE_PDFS = 10          # most PDF readings kept at once (a 150-page lecture is ~0.5 MB)
_cache_lock = threading.Lock()


def cache_dir() -> str:
    """The folder readings are saved in during a session (user_files/scope_cache, also used by versions up to 0.3.0,
    whose leftovers clear_cache() deletes too)."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_files", "scope_cache")


def clear_cache(folder: str | None = None) -> None:
    """Delete every saved PDF reading (the whole folder). Runs when the profile closes (Anki closing or switching
    profile) and at startup (in case Anki crashed or an older version left files)."""
    import shutil

    with _cache_lock:
        shutil.rmtree(folder or cache_dir(), ignore_errors=True)


def init() -> None:
    """At startup: delete leftovers, and clear the cache whenever the profile closes."""
    from aqt import gui_hooks

    clear_cache()
    if clear_cache not in gui_hooks.profile_will_close._hooks:
        gui_hooks.profile_will_close.append(clear_cache)


def _prune(folder: str, keep: int) -> None:
    """Delete the oldest readings beyond keep (oldest by last use)."""
    try:
        files = [os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(".json")]
        files.sort(key=lambda f: os.path.getmtime(f))
        for f in files[:max(0, len(files) - keep)]:
            os.remove(f)
    except OSError:
        pass


def read_pdf(path: str, progress: Callable[[str], None] | None = None,
             reader: Callable[..., list[dict]] | None = None, folder: str | None = None) -> dict:
    """The parsed PDF {"name", "path", "pages", "items", "chunks", "labels": [(page, why)]}: from the saved reading
    when this exact file was read earlier while Anki has been open, else read on this computer (anking_pdf.read_pdf)
    and saved (see CACHE_PDFS). Call it off the main thread. Raises anking_pdf.PdfReadError with a message to show."""
    from . import anking_pdf

    if os.path.getsize(path) > MAX_PDF_BYTES:
        raise anking_pdf.PdfReadError(f"{os.path.basename(path)} is over {MAX_PDF_BYTES // (1024 * 1024)} MB; "
                                      "add only the pages you need.")
    with open(path, "rb") as f:
        data = f.read()
    digest = hashlib.sha256(data).hexdigest()
    folder = folder or cache_dir()
    saved = os.path.join(folder, f"{digest}.json")
    parsed = None
    with _cache_lock:
        try:
            with open(saved, encoding="utf-8") as f:
                parsed = json.load(f)
            if parsed.get("version") != PARSER_VERSION:
                parsed = None
            else:
                os.utime(saved)          # just used: the last to be deleted when over CACHE_PDFS
        except (OSError, ValueError, AttributeError):
            parsed = None
    if parsed is None:
        items = (reader or anking_pdf.read_pdf)(data, progress=progress)
        parsed = {"version": PARSER_VERSION, "pages": max([int(it.get("page") or 0) for it in items] + [0]),
                  "items": items, "parser": f"PDF.js {anking_pdf.PDFJS_VERSION} + Tesseract "
                                            f"(tesseract.js {anking_pdf.TESSERACT_JS_VERSION}), on this computer"}
        with _cache_lock:
            try:
                os.makedirs(folder, exist_ok=True)
                with open(saved, "w", encoding="utf-8") as f:
                    json.dump(parsed, f)
                _prune(folder, CACHE_PDFS)
            except OSError:
                pass
    del data
    name = os.path.basename(path)
    return {"name": name, "path": path, "pages": parsed["pages"], "items": parsed["items"],
            "chunks": chunks_from_items(parsed["items"], name), "labels": found_labels(parsed["items"])}


# ---------------------------------------------------------------- changing the collection

def subdeck_cards(col: Any, deck: str) -> dict[int, list[int]]:
    """{note id: its card ids in the subdeck (and its children)}."""
    from anki.collection import SearchNode

    out: dict[int, list[int]] = {}
    cids = ",".join(map(str, col.find_cards(col.build_search_string(SearchNode(deck=deck)))))
    for cid, nid in col.db.all(f"select id, nid from cards where id in ({cids}) order by id"):
        out.setdefault(int(nid), []).append(int(cid))
    return out


def suspend(col: Any, card_ids: list[int]) -> int:
    """Suspend the cards, as one Edit > Undo step. Returns how many."""
    if not card_ids:
        return 0
    pos = col.add_custom_undo_entry(UNDO_SUSPEND)
    col.sched.suspend_cards(card_ids)
    col.merge_undo_entries(pos)
    return len(card_ids)


def tag(col: Any, by_tag: dict[str, list[int]]) -> int:
    """Add each tag to its notes, as one Edit > Undo step. Returns how many notes."""
    notes = sum(len(v) for v in by_tag.values())
    if not notes:
        return 0
    pos = col.add_custom_undo_entry(UNDO_TAG)
    for name, nids in by_tag.items():
        if nids:
            col.tags.bulk_add(nids, name)
    col.merge_undo_entries(pos)
    return notes


# ---------------------------------------------------------------- the window (needs Anki)

COLUMNS = ["", "AnKing card", "Verdict", "Coverage", "Best evidence in your PDFs"]
COLUMN_TIPS = {
    "": "Ticked cards are suspended or tagged by the buttons below. Out-of-scope cards start ticked.",
    "AnKing card": "An AnKing note in the subdeck (its Text field).",
    "Verdict": "In scope: a PDF covers it. Beyond the PDFs: nothing in them does. Not assessed: only pages labelled "
               "not assessed cover it.",
    "Coverage": "How likely the best PDF passage supports the card, from 0 to 1. The cutoff is under Advanced.",
    "Best evidence in your PDFs": "The PDF passage that best supports the card (file and page).",
}
SHOW = ["Out of scope", "All", "Beyond the PDFs", "Not assessed", "In scope"]
PDF_COLUMNS = ["PDF", "Pages", "Labelled not assessed (found)", "Also not assessed: pages (editable)"]


def show_window() -> None:
    from aqt import mw
    from aqt.qt import (QAbstractItemView, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
                        QHeaderView, QLabel, QProgressBar, QPushButton, Qt, QTableWidget, QTableWidgetItem,
                        QToolButton, QVBoxLayout, QWidget)
    from aqt.utils import askUser, showWarning

    from . import anking_pdf, sapbert_client as sc

    if mw.col is None:
        showWarning("Open a profile first.")
        return
    all_names = [d.name for d in mw.col.decks.all_names_and_ids()]
    subdecks = sorted((n for n in all_names if af.is_anking_deck(n)), key=lambda n: n.lower().split("::"))
    if not subdecks:
        showWarning("No AnKing deck found. Download AnKing first.")
        return

    dialog = QDialog(mw)
    dialog.setWindowTitle("AIConnector: Filter AnKing subdeck by lectures")
    layout = QVBoxLayout(dialog)
    intro = QLabel("Finds the cards in an AnKing subdeck that your lectures don't cover, or that they label as not "
                   "assessed, and ticks them for you. Nothing changes until you click Suspend ticked or Tag ticked.")
    intro.setWordWrap(True)
    layout.addWidget(intro)
    service = af._sapbert_service()
    mode = QLabel("<b>Online.</b> PDFs are read on this computer; only text goes to the matching service (not "
                  "stored)." if service else
                  "<b>Offline.</b> PDFs are read on this computer; without the matching service (sapbert_url) the "
                  "check uses shared words and the card's answer only.")
    mode.setWordWrap(True)
    mode.setStyleSheet("background: %s; color: %s; border-radius: 4px; padding: 6px 8px;"
                       % (("#e3f4e6", "#1b5e20") if service else ("#fff3e0", "#8a4b00")))
    layout.addWidget(mode)
    busy_text, busy_style = af.banner("busy")   # shown when the cloud is near capacity (sapbert_client.SapbertBusy)
    busy_banner = QLabel(busy_text)
    busy_banner.setObjectName("busy_banner")
    busy_banner.setWordWrap(True)
    busy_banner.setStyleSheet(busy_style)
    busy_banner.hide()
    layout.addWidget(busy_banner)

    # The window in three numbered steps, each in its own box: the subdeck, the PDFs, then the check and its results.
    step1 = QGroupBox("1. Pick an AnKing subdeck")
    step1.setObjectName("step_subdeck")
    layout.addWidget(step1)
    deck_row = QHBoxLayout(step1)
    deck_box = af._deck_picker(subdecks)
    deck_box.setMinimumWidth(320)
    deck_row.addWidget(deck_box, 1)
    deck_count = QLabel()
    deck_row.addWidget(deck_count)
    step2 = QGroupBox("2. Add your lecture PDFs")
    step2.setObjectName("step_pdfs")
    layout.addWidget(step2)
    step2_layout = QVBoxLayout(step2)

    pdf_table = QTableWidget(0, len(PDF_COLUMNS))
    pdf_table.setObjectName("pdf_table")
    pdf_table.setHorizontalHeaderLabels(PDF_COLUMNS)
    pdf_table.horizontalHeaderItem(2).setToolTip("Labels like “not tested” or “FYI” found in the PDF: in a heading "
                                                 "they cover its section, alone on a slide the slide, in a sentence "
                                                 "that sentence.")
    pdf_table.horizontalHeaderItem(3).setToolTip("More pages whose material isn't assessed, e.g. 3, 7-9: for labels "
                                                 "the PDF shows another way (a red box, a strikethrough).")
    for c, how in enumerate(["Stretch", "ResizeToContents", "Stretch", "Stretch"]):
        pdf_table.horizontalHeader().setSectionResizeMode(c, getattr(QHeaderView.ResizeMode, how))
    pdf_table.setMaximumHeight(130)
    pdf_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    step2_layout.addWidget(pdf_table)
    pdf_buttons = QHBoxLayout()
    add_pdfs = QPushButton("Add PDFs...")
    remove_pdf = QPushButton("Remove")
    pdf_status = QLabel()
    pdf_buttons.addWidget(add_pdfs)
    pdf_buttons.addWidget(remove_pdf)
    pdf_buttons.addWidget(pdf_status, 1)
    step2_layout.addLayout(pdf_buttons)

    step3 = QGroupBox("3. Check scope, then suspend or tag the ticked cards")
    step3.setObjectName("step_results")
    layout.addWidget(step3, 1)
    results_layout = QVBoxLayout(step3)
    headline = QLabel("Add your PDFs, then click Check scope.")
    headline.setWordWrap(True)
    headline.setStyleSheet("font-weight: bold")
    results_layout.addWidget(headline)
    show_row = QHBoxLayout()
    show_row.addWidget(QLabel("Show:"))
    show_box = QComboBox()
    show_box.setObjectName("show_box")
    show_box.addItems(SHOW)
    show_row.addWidget(show_box)
    show_row.addStretch()
    results_layout.addLayout(show_row)
    table = QTableWidget(0, len(COLUMNS))
    table.setObjectName("results")
    table.setHorizontalHeaderLabels(COLUMNS)
    for i, name in enumerate(COLUMNS):
        table.horizontalHeaderItem(i).setToolTip(COLUMN_TIPS[name])
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setWordWrap(True)
    h = table.horizontalHeader()
    for c, how in enumerate(["ResizeToContents", "Stretch", "ResizeToContents", "ResizeToContents", "Stretch"]):
        h.setSectionResizeMode(c, getattr(QHeaderView.ResizeMode, how))
    results_layout.addWidget(table, 1)
    progress_bar = QProgressBar()
    progress_bar.hide()
    layout.addWidget(progress_bar)

    buttons = QHBoxLayout()
    check = QPushButton("Check scope")
    check.setDefault(True)
    suspend_btn = QPushButton("Suspend ticked")
    tag_btn = QPushButton("Tag ticked")
    tag_btn.setToolTip(f"Adds {TAGS['beyond']} or {TAGS['not_assessed']} to the ticked notes")
    for b in (suspend_btn, tag_btn):
        b.setEnabled(False)
    advanced = QToolButton()
    advanced.setText("Advanced")
    advanced.setCheckable(True)
    advanced.setAutoRaise(True)
    advanced.setArrowType(Qt.ArrowType.RightArrow)
    advanced.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    close = QPushButton("Close")
    for w in (check, suspend_btn, tag_btn):
        buttons.addWidget(w)
    buttons.addStretch()
    buttons.addWidget(advanced)
    buttons.addWidget(close)
    layout.addLayout(buttons)
    close.clicked.connect(dialog.reject)

    advanced_panel = QWidget()
    form = QFormLayout(advanced_panel)
    form.setContentsMargins(8, 0, 0, 0)
    cutoff_box = QDoubleSpinBox()
    cutoff_box.setObjectName("cutoff")
    cutoff_box.setRange(*CUTOFF_RANGE)
    cutoff_box.setSingleStep(0.05)
    cutoff_box.setDecimals(2)
    cutoff_box.setValue(COVERAGE_CUTOFF)
    cutoff_box.setMaximumWidth(90)
    cutoff_box.setToolTip("Coverage a card needs to count as covered by the PDFs. Higher = more cards out of scope.")
    form.addRow("Coverage needed to be in scope:", cutoff_box)
    advanced_panel.hide()
    layout.addWidget(advanced_panel)

    def toggle_advanced(on: bool) -> None:
        advanced.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        advanced_panel.setVisible(on)
    advanced.toggled.connect(toggle_advanced)

    state: dict[str, Any] = {"pdfs": [], "busy": False, "result": None, "rows": [], "ticked": {}}

    def set_busy(busy: bool) -> None:
        state["busy"] = busy
        for w in (check, add_pdfs, remove_pdf, deck_box):
            w.setEnabled(not busy)
        if busy:
            suspend_btn.setEnabled(False)
            tag_btn.setEnabled(False)
        progress_bar.setVisible(busy)

    def deck_changed() -> None:
        if mw.col is None:
            return
        nids = af._deck_note_ids(mw.col, deck_box.currentText())
        deck_count.setText(af.deck_count_text(len(nids), af._deck_card_count(mw.col, deck_box.currentText())))
        state["result"] = None
        table.setRowCount(0)
        suspend_btn.setEnabled(False)
        tag_btn.setEnabled(False)

    def fill_pdfs() -> None:
        pdf_table.blockSignals(True)
        pdf_table.setRowCount(len(state["pdfs"]))
        for r, p in enumerate(state["pdfs"]):
            name = QTableWidgetItem(p["name"])
            name.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            name.setToolTip(p["path"])
            pages = QTableWidgetItem(str(p["pages"]))
            pages.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            labels = "; ".join(f"p.{pg} {why}" for pg, why in p["labels"]) or "none found"
            found = QTableWidgetItem(labels)
            found.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            found.setToolTip("\n".join(f"p.{pg}: {why}" for pg, why in p["labels"]) or
                             "No “not assessed” labels found. Type pages in the next column if the PDF marks them "
                             "another way.")
            extra = QTableWidgetItem(format_pages(p["na_pages"]))
            for c, item in enumerate([name, pages, found, extra]):
                pdf_table.setItem(r, c, item)
        pdf_table.blockSignals(False)

    def na_edited(item: Any) -> None:
        if item.column() != 3 or item.row() >= len(state["pdfs"]):
            return
        state["pdfs"][item.row()]["na_pages"] = parse_pages(item.text())
        if state["result"] is not None:
            show_results()

    def pick_pdfs() -> list[str]:
        if choose_pdfs is not None:
            return choose_pdfs()
        paths, _ = QFileDialog.getOpenFileNames(dialog, "Add lecture PDFs", "", "PDF files (*.pdf)")
        return paths

    def add() -> None:
        have = {p["path"] for p in state["pdfs"]}
        paths = [p for p in pick_pdfs() if p not in have]
        if not paths:
            return
        set_busy(True)
        progress_bar.setRange(0, 0)

        def work() -> None:
            done, errors = [], []
            for i, path in enumerate(paths):
                label = f"Reading {os.path.basename(path)} on this computer ({i + 1}/{len(paths)})"
                mw.taskman.run_on_main(lambda label=label: pdf_status.setText(label + "..."))

                def progress(text: str, label=label) -> None:
                    mw.taskman.run_on_main(lambda: pdf_status.setText(f"{label}: {text}..."))
                try:
                    parsed = read_pdf(path, progress)
                    parsed["na_pages"] = set()
                    done.append(parsed)
                except (anking_pdf.PdfReadError, OSError) as e:
                    errors.append(str(e))

            def finish() -> None:
                state["pdfs"].extend(done)
                fill_pdfs()
                set_busy(False)
                n_chunks = sum(len(p["chunks"]) for p in state["pdfs"])
                pdf_status.setText("; ".join(errors) if errors else
                                   f"{len(state['pdfs'])} PDF{'s' if len(state['pdfs']) != 1 else ''}, "
                                   f"{n_chunks} passages.")
                pdf_status.setStyleSheet("color: #c62828" if errors else "")
                state["result"] = None
            mw.taskman.run_on_main(finish)
        threading.Thread(target=work, name="aiconnector-scope-pdf", daemon=True).start()

    def remove() -> None:
        rows = sorted({i.row() for i in pdf_table.selectedIndexes()}, reverse=True)
        for r in rows:
            del state["pdfs"][r]
        fill_pdfs()
        state["result"] = None
        table.setRowCount(0)

    def run() -> None:
        if not state["pdfs"]:
            headline.setText("Add at least one lecture PDF first.")
            return
        chunks = [c for p in state["pdfs"] for c in p["chunks"]]
        if not chunks:
            headline.setText("No text was found in the PDFs. If they're scanned pictures, run OCR on them first.")
            return
        deck = deck_box.currentText()
        notes = subdeck_cards(mw.col, deck)
        nids = sorted(notes)
        if not nids:
            headline.setText(summary_text({}, 0, len(state["pdfs"])))
            return
        texts, answers = [], []
        for nid in nids:
            fields = list(mw.col.get_note(nid).items())
            texts.append(anking_concept.reveal(af.note_text(fields)))
            answers.append(anking_concept.note_answers(fields))
        busy_banner.hide()
        set_busy(True)
        progress_bar.setRange(0, 0)
        headline.setText(f"Checking {len(nids)} AnKing notes against {len(chunks)} PDF passages...")

        def progress(done: int, total: int) -> None:
            mw.taskman.run_on_main(lambda: (progress_bar.setRange(0, total), progress_bar.setValue(done)))

        def cloud_busy() -> None:
            set_busy(False)
            busy_banner.show()
            headline.setText("The cloud is busy right now. Click Check scope again in a few minutes.")

        def work() -> None:
            send = None
            note = ""
            if service is not None:
                try:
                    base, key = service()
                    job = sc.new_job()             # the service counts runs: a started check is never refused
                    sc.check_busy(base, key, job)  # near capacity: show the busy banner and stop
                    send = sc.with_job(lambda body: sc.post(base, key, body), job)
                except sc.SapbertBusy:
                    return mw.taskman.run_on_main(cloud_busy)
                except sc.SapbertError as e:
                    note = f"Couldn't reach the matching service ({e}); BM25 only."
            try:
                found = find_evidence(texts, answers, chunks, send, progress)
            except sc.SapbertBusy:
                return mw.taskman.run_on_main(cloud_busy)
            except Exception as e:  # noqa: BLE001
                err = e
                mw.taskman.run_on_main(lambda: (set_busy(False), headline.setText(f"Check scope failed: {err}")))
                return
            found["note"] = " ".join(filter(None, [note, found["note"]]))

            def finish() -> None:
                state["result"] = {"nids": nids, "texts": texts, "chunks": chunks, "notes": notes, **found}
                state["ticked"] = {}
                set_busy(False)
                show_results()
            mw.taskman.run_on_main(finish)
        threading.Thread(target=work, name="aiconnector-scope", daemon=True).start()

    def verdicts() -> list[dict]:
        res = state["result"]
        na = {p["name"]: p["na_pages"] for p in state["pdfs"]}
        return [verdict(ev, res["chunks"], na, cutoff_box.value()) for ev in res["evidence"]]

    def show_results() -> None:
        res = state["result"]
        if res is None:
            return
        vs = verdicts()
        counts: dict[str, int] = {}
        for v in vs:
            counts[v["verdict"]] = counts.get(v["verdict"], 0) + 1
        headline.setText(summary_text(counts, len(vs), len(state["pdfs"]), res.get("note", "")))
        want = show_box.currentText()
        rows = [i for i, v in enumerate(vs) if want == "All"
                or (want == "Out of scope" and v["verdict"] != "in") or VERDICTS[v["verdict"]] == want]
        rows.sort(key=lambda i: vs[i]["coverage"])
        state["rows"] = rows
        table.blockSignals(True)
        table.setRowCount(len(rows))
        for r, i in enumerate(rows):
            v = vs[i]
            box = QTableWidgetItem("")
            box.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            on = state["ticked"].get(i, v["verdict"] != "in")
            box.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            ev = evidence_label(v["best"], res["chunks"])
            values = [af.plain(res["texts"][i], 220), VERDICTS[v["verdict"]], f"{v['coverage']:.2f}", ev]
            table.setItem(r, 0, box)
            for c, value in enumerate(values, start=1):
                item = QTableWidgetItem(value)
                if c in (1, 4):
                    item.setToolTip(value)
                table.setItem(r, c, item)
        table.blockSignals(False)
        table.resizeRowsToContents()
        any_rows = bool(res["nids"])
        suspend_btn.setEnabled(any_rows)
        tag_btn.setEnabled(any_rows)

    def ticked_changed(item: Any) -> None:
        if item.column() == 0 and item.row() < len(state["rows"]):
            state["ticked"][state["rows"][item.row()]] = item.checkState() == Qt.CheckState.Checked

    def ticked() -> list[tuple[int, dict]]:
        """(note index, verdict) of every ticked note, including ones the Show filter hides."""
        return [(i, v) for i, v in enumerate(verdicts()) if state["ticked"].get(i, v["verdict"] != "in")]

    def confirm(text: str, title: str) -> bool:
        if ask_confirm is not None:
            return ask_confirm(text)
        return askUser(text, parent=dialog, title=title, defaultno=True)

    def do_suspend() -> None:
        res = state["result"]
        picked = ticked()
        cids = [c for i, _ in picked for c in res["notes"].get(res["nids"][i], [])]
        if not cids:
            headline.setText("Nothing ticked.")
            return
        if not confirm(f"Suspend {len(cids)} card{'s' if len(cids) != 1 else ''} of {len(picked)} ticked AnKing "
                       f"note{'s' if len(picked) != 1 else ''}?\n\nYou can undo this with Edit > Undo.",
                       "Suspend out-of-scope cards"):
            return
        n = suspend(mw.col, cids)
        af._refresh_anki(mw)
        headline.setText(f"Suspended {n} card{'s' if n != 1 else ''}. Edit > Undo puts them back.")

    def do_tag() -> None:
        res = state["result"]
        by_tag: dict[str, list[int]] = {}
        for i, v in ticked():
            by_tag.setdefault(TAGS.get(v["verdict"], TAGS["beyond"]), []).append(res["nids"][i])
        n = sum(len(v) for v in by_tag.values())
        if not n:
            headline.setText("Nothing ticked.")
            return
        if not confirm(f"Tag {n} ticked AnKing note{'s' if n != 1 else ''}?\n\n"
                       + "\n".join(f"{t}: {len(v)}" for t, v in by_tag.items())
                       + "\n\nYou can undo this with Edit > Undo.", "Tag out-of-scope cards"):
            return
        tag(mw.col, by_tag)
        af._refresh_anki(mw)
        headline.setText(f"Tagged {n} note{'s' if n != 1 else ''}. Edit > Undo removes the tags.")

    deck_box.currentIndexChanged.connect(lambda _i: deck_changed())
    add_pdfs.clicked.connect(add)
    remove_pdf.clicked.connect(remove)
    pdf_table.itemChanged.connect(na_edited)
    check.clicked.connect(run)
    show_box.currentIndexChanged.connect(lambda _i: show_results())
    cutoff_box.valueChanged.connect(lambda _v: show_results())
    table.itemChanged.connect(ticked_changed)
    suspend_btn.clicked.connect(do_suspend)
    tag_btn.clicked.connect(do_tag)
    deck_changed()
    dialog.resize(980, 680)
    dialog.exec()
