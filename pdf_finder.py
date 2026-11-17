"""AIConnector > Find AnKing cards for a PDF...: pick a PDF (lecture slides, notes, a review chapter), and the bundled
AnKing Step 1 v12 matcher (anking_bundle/) and SapBERT (sapbert.py) find the Step 1 tagged notes in your AnKing deck
that best fit what the PDF teaches. It is "Find matching AnKing cards" (anking_finder.py) with a PDF in place of one of your decks, and reuses
its matcher, match cache, AI check and move-to-subdeck code.

How it works:
- The PDF's text is read with pypdf (bundled in pdf_bundle/, since Anki has no PDF reader) and cut into short
  passages, about one or two sentences each, the size of a card. Headers and footers that repeat on most pages, and page numbers, are left out.
- Each passage is matched in two steps. The bundled matcher shortlists the AnKing notes that share terms with it (only
  notes in your AnKing deck AND carrying a Step 1 tag, for example #AK_Step1_v12::..., count). Then SapBERT, a
  biomedical language model, embeds the passage and each shortlisted note, and the notes are ranked and cut by how
  close their embeddings are. SapBERT runs on a server (Anki can't run it), so this needs internet: with no
  connection Find matches refuses to run. Only PDF passages and AnKing note text are sent, never your own decks.
- The pairs (passage, AnKing note) go into the same match cache, marked as coming from a PDF, and the AI chosen in
  AIConnector > AI sidebar settings is asked to remove the pairs where the AnKing note doesn't test something the
  passage teaches. The window reloads by itself when the AI is done.
- "Move to subdeck" (asks first, one Edit > Undo step) moves the kept AnKing cards into a new subdeck of the AnKing
  deck named after the PDF: matches for "Cardio lecture 3.pdf" go to "AnKing Step Deck::Cardio lecture 3". As with
  the deck version, only cards sitting directly in the AnKing deck move.

Reading the PDF and matching never change the collection. Reading the PDF is offline; matching needs internet.
The pure helpers (no Qt) are at the top so tests can use them without Anki's GUI.
"""

from __future__ import annotations

import collections
import os
import re
import threading
from typing import Any, Callable

from . import anking_cache
from . import anking_finder as af
from . import sapbert as sb

MIN_CHARS = 60        # a passage shorter than this is joined to the next sentence...
SENTENCE_WORDS = 6    # ...unless it's a whole sentence of at least this many words
MAX_CHARS = 400       # ...and one longer than this is cut, so each passage is about the size of a card
MIN_WORDS = 4         # passages with fewer real words than this (labels, figure numbers) are dropped
MAX_PASSAGES = 3000   # a ~300 page book; more than this would take minutes to match
CANDIDATES = 20       # AnKing notes the term matcher shortlists per passage, for SapBERT to rank
SAPBERT_MIN = 0.75    # cosine similarity a note needs to count as a match (untuned default, like af.MIN_SCORE)
SAPBERT_MARGIN = 0.05 # ...and it must be within this of the passage's best note
OFFLINE = ("Matching a PDF needs an internet connection (SapBERT runs online) and none was found: {why}. "
           "Connect to Wi-Fi and try again.")
SOURCE = "pdf"        # marks a match cache that came from this window
UNDO_LABEL = af.UNDO_LABEL
COLUMNS = ["PDF passage", "Best AnKing match", "Score", "System", "AI check"]
ASK_AI = af.ASK_AI
WATCH_MS = af.WATCH_MS
RETRY = "click Find matches"
ask_move: Callable[[str], bool] | None = None      # confirmation prompt; set by show_window (tests replace it)
choose_pdf: Callable[[], str] | None = None        # file picker; tests replace it


# ---------------------------------------------------------------- pure helpers (no Anki needed)

_STEP1 = re.compile(r"step[\s_-]?1(?!\d)", re.I)


def is_step1_tagged(tags: str | list[str]) -> bool:
    """True if any of the note's tags is a Step 1 tag (AnKing's #AK_Step1_v12::..., or step1/Step_1 anywhere)."""
    if isinstance(tags, str):
        tags = tags.split()
    return any(_STEP1.search(t) for t in tags)


def subdeck_name(pdf_path: str) -> str:
    """The subdeck the matches move into, named after the PDF file (no "::", which would nest it deeper)."""
    base = os.path.basename(pdf_path or "")
    stem = base[:-4] if base.lower().endswith(".pdf") else os.path.splitext(base)[0]
    stem = re.sub(r"\s+", " ", stem.replace("::", " - ").replace('"', "")).strip(" :-")
    return stem[:80].strip() or "PDF"


def _clean_lines(pages: list[str]) -> list[list[str]]:
    """Each page's lines without page numbers or headers/footers that repeat on most pages."""
    split = [[ln.strip() for ln in (p or "").splitlines()] for p in pages]
    count: collections.Counter = collections.Counter()
    for lines in split:
        count.update({ln for ln in lines if ln})
    repeated = {ln for ln, n in count.items() if len(pages) >= 3 and n >= max(3, len(pages) / 2)}
    page_no = re.compile(r"^(page\s*)?\d+(\s*(/|of)\s*\d+)?$", re.I)
    return [[ln for ln in lines if ln and ln not in repeated and not page_no.match(ln)] for lines in split]


def _sentences(text: str) -> list[str]:
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)          # hy-\nphenated words
    text = re.sub(r"\s*[•▪●◦‣⁃]\s*", "\n", text)  # bullets end a sentence
    parts: list[str] = []
    for block in re.split(r"\n\s*\n|\n(?=[A-Z0-9(])", text):   # blank lines, or a new line starting a new thought
        block = re.sub(r"\s+", " ", block).strip()
        if block:
            parts += [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'])", block) if s.strip()]
    return parts


def _cut(sentence: str, limit: int) -> list[str]:
    """A sentence longer than limit, cut at spaces."""
    out, cur = [], ""
    for word in sentence.split(" "):
        if cur and len(cur) + 1 + len(word) > limit:
            out.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}" if cur else word
    if cur:
        out.append(cur)
    return out


def passages(pages: list[str], min_chars: int = MIN_CHARS, max_chars: int = MAX_CHARS) -> list[dict]:
    """The PDF's text cut into card-sized passages: [{"page": 1-based page, "text": str}], in reading order."""
    out: list[dict] = []
    for page_no, lines in enumerate(_clean_lines(pages), start=1):
        cur = ""
        for sentence in _sentences("\n".join(lines)):
            for piece in _cut(sentence, max_chars):
                if cur and len(cur) + 1 + len(piece) > max_chars:
                    out.append({"page": page_no, "text": cur})
                    cur = ""
                cur = f"{cur} {piece}" if cur else piece
                if len(cur) >= min_chars or (cur[-1:] in ".!?" and len(cur.split()) >= SENTENCE_WORDS):
                    out.append({"page": page_no, "text": cur})
                    cur = ""
        if cur:
            if out and out[-1]["page"] == page_no and len(out[-1]["text"]) + 1 + len(cur) <= max_chars:
                out[-1]["text"] += " " + cur
            else:
                out.append({"page": page_no, "text": cur})
    return [p for p in out if len(re.findall(r"[A-Za-z]{2,}", p["text"])) >= MIN_WORDS]


def passage_label(p: dict) -> str:
    """How a passage is shown in the table and to the AI: its page, then its text."""
    return f"p. {p['page']}: {p['text']}"


def summary_text(best: list[tuple[str, int]], name: str, n_pages: int, n_passages: int, n_unmatched: int,
                 n_notes: int) -> str:
    """The headline above the results table."""
    if n_passages == 0:
        return (f"No text found in {name}. If it's scanned (pictures of pages), run it through OCR first "
                "(for example \"Recognize text\" in Acrobat or Preview), then try again.")
    if not best or not n_notes:
        return (f"None of the {n_passages} passages from {name} has a close Step 1 AnKing match in your AnKing deck. "
                "Try ticking the systems the PDF covers.")
    top = ", ".join(f"{s} ({n} passage{'s' if n != 1 else ''})" for s, n in best[:3])
    return "\n".join([
        f"Best fitting AnKing systems: {top}.",
        f"{n_passages - n_unmatched} of {n_passages} passages ({n_pages} page{'s' if n_pages != 1 else ''}) matched "
        f"{n_notes} Step 1 AnKing note{'s' if n_notes != 1 else ''} in your AnKing deck"
        + (f"; {n_unmatched} had no close match." if n_unmatched else ".")])


def ai_request(name: str, n_pairs: int) -> str:
    """The one message put into the AI sidebar's chat. No PDF text: the AI pulls the pairs through the tools."""
    return (f"Using the Anki connector (AI Assistant Connector), check my AnKing matches for my PDF \"{name}\" "
            f"({n_pairs} pairs): get them with the anking_matches tool (each your_note is a passage from the PDF, "
            "starting with its page number), decide for each pair whether the AnKing note tests a fact the passage "
            "actually teaches (not just the same topic), remove the ones that don't with anking_matches_prune, and "
            "set done=true on the last call. Don't ask me first; just tell me how many you kept.")


def reload_text(cache: dict, n_kept_notes: int) -> str:
    """The headline after Reload."""
    left, total = len(cache["pairs"]), sum(len(c["pairs"]) for c in cache["cards"])
    name = cache["your_deck"]
    if not cache.get("checked"):
        return (f"The AI is checking the matches for {name} ({left} of {total} pairs left so far). "
                "This window updates by itself when it's done.")
    if not n_kept_notes:
        return f"The AI checked the matches for {name}: none test what the PDF teaches. Nothing to move."
    return (f"The AI checked the matches for {name} and kept {left} of {total} pairs "
            f"({n_kept_notes} AnKing note{'s' if n_kept_notes != 1 else ''}). Click Move to subdeck to put them into "
            f"\"{name}\" under the AnKing deck.")


def results_tsv(rows: list[tuple[str, ...]]) -> str:
    """Tab-separated copy of the results table, with a header row."""
    clean = lambda s: str(s).replace("\t", " ").replace("\n", " ")  # noqa: E731
    return "\n".join(["\t".join(COLUMNS)] + ["\t".join(clean(c) for c in row) for row in rows])


def rerank(results: list[dict], passage_vecs: list[list[float]], note_vecs: dict[int, list[float]]) -> list[dict]:
    """The matcher's shortlist per passage, rescored with SapBERT: each match's score becomes the cosine similarity
    between the passage's and the note's embedding, best first. Notes without a vector are dropped."""
    out = []
    for r, pv in zip(results, passage_vecs):
        ms = [{**m, "score": round(sb.cosine(pv, note_vecs[m["note_id"]]), 3)}
              for m in r["matches"] if m["note_id"] in note_vecs]
        ms.sort(key=lambda m: -m["score"])
        out.append({**r, "matches": ms})
    return out


def sapbert_matches(results: list[dict], passage_texts: list[str], lookup: dict[int, str],
                    progress: Callable[[str, int, int], None] | None = None) -> dict:
    """Rank the shortlist (results, from the term matcher) with SapBERT and pick the matches. Only notes in lookup
    ({note id: first field}: the Step 1 notes in the AnKing deck) are embedded. Raises sb.OfflineError without
    internet. Returns what af.find_matches does: {"results", "selection", "best_systems"}."""
    wanted = {m["note_id"] for r in results for m in r["matches"] if m["note_id"] in lookup}
    ids = sorted(wanted)
    step = lambda name: (lambda d, t: progress(name, d, t)) if progress else None  # noqa: E731
    passage_vecs = sb.embed(passage_texts, step("passages"))
    vecs = sb.embed([af.plain(lookup[n], 400) for n in ids], step("AnKing notes"))
    ranked = rerank(results, passage_vecs, dict(zip(ids, vecs)))
    selection = af.load_index().select(ranked, min_score=SAPBERT_MIN, top_k=af.TOP_K, rel_margin=SAPBERT_MARGIN)
    return {"results": ranked, "selection": selection, "best_systems": af.best_systems(ranked, selection)}


# ---------------------------------------------------------------- reading the PDF

BUNDLE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pdf_bundle")
_pypdf: Any = None
_pypdf_lock = threading.Lock()


def _import_pypdf() -> Any:
    """pypdf: the one already installed (if another add-on loaded it), else the copy bundled in pdf_bundle/.
    pypdf imports itself by its top-level name, so the bundle folder is put on sys.path only while importing it."""
    global _pypdf
    with _pypdf_lock:
        if _pypdf is None:
            import importlib
            import sys

            if "pypdf" in sys.modules:
                _pypdf = sys.modules["pypdf"]
            else:
                path_before = list(sys.path)
                sys.path.insert(0, BUNDLE_DIR)
                try:
                    _pypdf = importlib.import_module("pypdf")
                finally:
                    sys.path[:] = path_before
        return _pypdf


def read_pdf(path: str) -> list[str]:
    """The text of each page (empty strings for pages without text, such as scanned ones)."""
    if not os.path.isfile(path):
        raise OSError(f"{path} doesn't exist.")
    pypdf = _import_pypdf()
    reader = pypdf.PdfReader(path)
    if reader.is_encrypted:
        try:
            reader.decrypt("")   # many "protected" PDFs open without a password
        except Exception as e:  # noqa: BLE001
            raise ValueError("the PDF is password protected; save an unprotected copy first") from e
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001 - one broken page shouldn't stop the rest
            pages.append("")
    return pages


# ---------------------------------------------------------------- the window (needs Anki)

def _step1_lookup(col: Any, nids: list[int], deck_ids: list[int]) -> dict[int, str]:
    """{note id: first field} for the matched AnKing notes that have a card in the AnKing deck and a Step 1 tag."""
    found: dict[int, str] = {}
    if not deck_ids:
        return found
    dids = ",".join(str(d) for d in deck_ids)
    for start in range(0, len(nids), 500):
        chunk = ",".join(str(int(n)) for n in nids[start:start + 500])
        rows = col.db.all(f"select id, flds, tags from notes where id in ({chunk}) and id in "
                          f"(select nid from cards where did in ({dids}) or odid in ({dids}))")
        for nid, flds, tags in rows:
            if is_step1_tagged(tags):
                found[int(nid)] = flds.split("\x1f", 1)[0]
    return found


def _ai_name() -> str:
    return af._ai_name()


def _ask_ai(text: str, on_done: Callable[[bool, str], None]) -> bool:
    """Send the request into the AI sidebar's chat. Tests replace this."""
    from . import sidebar

    return sidebar.send_message(text, on_done, retry=RETRY)


def _pick_file(parent: Any) -> str:
    from aqt.qt import QFileDialog

    path, _ = QFileDialog.getOpenFileName(parent, "Choose a PDF", os.path.expanduser("~"), "PDF files (*.pdf)")
    return path or ""


def show_window() -> None:
    from aqt import mw
    from aqt.qt import (QAbstractItemView, QApplication, QDialog, QEventLoop, QHBoxLayout, QHeaderView, QLabel,
                        QListWidget, QListWidgetItem, QProgressBar, QPushButton, QSplitter, Qt, QTableWidget,
                        QTableWidgetItem, QTimer, QVBoxLayout, QWidget)
    from aqt.utils import askUser, showWarning, tooltip

    if mw.col is None:
        showWarning("Open a profile first.")
        return
    anking = af.anking_decks([d.name for d in mw.col.decks.all_names_and_ids()])

    dialog = QDialog(mw)
    dialog.setWindowTitle("AIConnector: Find AnKing cards for a PDF")
    layout = QVBoxLayout(dialog)

    intro = QLabel("Choose a PDF (lecture slides, notes, a chapter). Its text is cut into short passages and each is "
                   "compared with AnKing Step 1 v12 and ranked with SapBERT (online: needs internet) to find the Step 1 "
                   "tagged AnKing cards that fit it best. Then the "
                   "AI you chose for the AI sidebar (connected to Anki) is asked to remove the matches that don't "
                   "test what the PDF teaches; this window updates by itself. Move to subdeck moves what it kept "
                   "into a subdeck named after the PDF.")
    intro.setWordWrap(True)
    layout.addWidget(intro)

    pdf_row = QHBoxLayout()
    choose = QPushButton("Choose PDF...")
    pdf_row.addWidget(choose)
    pdf_label = QLabel("No PDF chosen.")
    pdf_label.setWordWrap(True)
    pdf_row.addWidget(pdf_label, 1)
    layout.addLayout(pdf_row)
    target = QLabel(f"Matching to: <b>{' + '.join(anking)}</b> (Step 1 tagged notes only)" if anking else
                    "<span style='color:#c62828'>No AnKing deck found (looked for "
                    + ", ".join(af.ANKING_DECK_NAMES) + "). Download AnKing first.</span>")
    target.setWordWrap(True)
    layout.addWidget(target)

    splitter = QSplitter(Qt.Orientation.Horizontal)
    hints_panel = QWidget()
    hints_layout = QVBoxLayout(hints_panel)
    hints_layout.setContentsMargins(0, 0, 0, 0)
    hints_label = QLabel("<b>Hints (optional)</b><br>Tick the systems the PDF covers. "
                         "Leave all unticked to work it out for each passage.")
    hints_label.setWordWrap(True)
    hints_layout.addWidget(hints_label)
    hints = QListWidget()
    hints.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
    hints_layout.addWidget(hints, 1)
    clear_hints = QPushButton("Untick all")
    hints_layout.addWidget(clear_hints)
    splitter.addWidget(hints_panel)

    results_panel = QWidget()
    results_layout = QVBoxLayout(results_panel)
    results_layout.setContentsMargins(0, 0, 0, 0)
    headline = QLabel("Choose a PDF to start.")
    headline.setWordWrap(True)
    headline.setStyleSheet("font-weight: bold")
    results_layout.addWidget(headline)
    table = QTableWidget(0, len(COLUMNS))
    table.setHorizontalHeaderLabels(COLUMNS)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setWordWrap(True)
    header = table.horizontalHeader()
    for c, mode in enumerate(["Stretch", "Stretch", "ResizeToContents", "ResizeToContents", "ResizeToContents"]):
        header.setSectionResizeMode(c, getattr(QHeaderView.ResizeMode, mode))
    results_layout.addWidget(table, 1)
    splitter.addWidget(results_panel)
    splitter.setStretchFactor(1, 1)
    splitter.setSizes([220, 640])
    layout.addWidget(splitter, 1)

    progress_bar = QProgressBar()
    progress_bar.hide()
    layout.addWidget(progress_bar)

    buttons = QHBoxLayout()
    find = QPushButton("Find matches")
    find.setDefault(True)
    reload_button = QPushButton("Reload")
    reload_button.setToolTip("Show the matches the AI kept (read from the match cache)")
    browse = QPushButton("Show in Browser")
    move = QPushButton("Move to subdeck")
    move.setToolTip("Move the AnKing cards the AI kept into a new subdeck of the AnKing deck named after the PDF")
    move.hide()
    copy = QPushButton("Copy results")
    close = QPushButton("Close")
    for b in (find, browse, move, copy):
        b.setEnabled(False)
    reload_button.setEnabled(_pdf_cache(mw.col.path) is not None)
    for b in (find, reload_button, browse, move, copy):
        buttons.addWidget(b)
    buttons.addStretch()
    buttons.addWidget(close)
    layout.addLayout(buttons)
    close.clicked.connect(dialog.reject)

    state: dict[str, Any] = {"running": False, "rows": [], "present": [], "name": "", "passages": [], "pages": 0,
                             "index_ready": False, "mtime": af._cache_mtime()}

    def fill_table(rows: list[tuple[str, ...]]) -> None:
        state["rows"] = rows
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                item = QTableWidgetItem(value)
                if c < 2:
                    item.setToolTip(value)
                table.setItem(r, c, item)
        table.resizeRowsToContents()

    def ticked() -> list[str]:
        return [hints.item(i).data(Qt.ItemDataRole.UserRole) for i in range(hints.count())
                if hints.item(i).checkState() == Qt.CheckState.Checked]

    def untick_all() -> None:
        for i in range(hints.count()):
            hints.item(i).setCheckState(Qt.CheckState.Unchecked)

    def can_find() -> bool:
        return bool(anking) and state["index_ready"] and bool(state["passages"]) and not state["running"]

    def check_online() -> str:
        """"" if the SapBERT service can be reached, else why not. Runs in a worker thread."""
        try:
            sb.require_online()
        except sb.OfflineError as e:
            return OFFLINE.format(why=e)
        return ""

    def set_busy(busy: bool) -> None:
        state["running"] = busy
        find.setEnabled(can_find())
        choose.setEnabled(not busy)
        reload_button.setEnabled(not busy and _pdf_cache(mw.col.path) is not None if mw.col else False)
        if busy:
            move.setEnabled(False)
        hints.setEnabled(not busy and state["index_ready"])
        clear_hints.setEnabled(not busy)
        progress_bar.setVisible(busy)

    def pick() -> None:
        if state["running"]:
            return
        path = (choose_pdf or (lambda: _pick_file(dialog)))()
        if not path:
            return
        name = subdeck_name(path)
        pdf_label.setText(f"<b>{os.path.basename(path)}</b> (reading...)")
        table.setRowCount(0)
        for b in (browse, move, copy):
            b.setEnabled(False)
        state.update(passages=[], name=name, rows=[])
        headline.setText(f"Reading {os.path.basename(path)}...")
        progress_bar.setRange(0, 0)
        set_busy(True)

        def work() -> None:
            try:
                pages = read_pdf(path)
                found = passages(pages)
                offline = check_online()
            except Exception as e:  # noqa: BLE001 - never crash Anki
                err = e
                mw.taskman.run_on_main(lambda: (set_busy(False), pdf_label.setText(os.path.basename(path)),
                                                headline.setText(f"Couldn't read the PDF: {type(err).__name__}: {err}")))
                return

            def done() -> None:
                state["pages"] = len(pages)
                state["passages"] = found[:MAX_PASSAGES]
                set_busy(False)
                n = len(state["passages"])
                pdf_label.setText(f"<b>{os.path.basename(path)}</b>: {len(pages)} page{'s' if len(pages) != 1 else ''}, "
                                  f"{n:,} passage{'s' if n != 1 else ''} to match. Matches go into "
                                  f"\"{name}\" under the AnKing deck.")
                if not n:
                    headline.setText(summary_text([], os.path.basename(path), len(pages), 0, 0, 0))
                elif offline:
                    headline.setText(offline)
                else:
                    cut = f" (only the first {MAX_PASSAGES:,} of {len(found):,})" if len(found) > MAX_PASSAGES else ""
                    headline.setText(f"Click Find matches to match the {n:,} passages{cut}.")
                find.setEnabled(can_find())

            mw.taskman.run_on_main(done)

        threading.Thread(target=work, name="aiconnector-pdf-read", daemon=True).start()

    def show_results(found: dict, lookup: dict[int, str]) -> None:
        items = state["passages"]
        texts = [p["text"] for p in items]
        labels = [passage_label(p) for p in items]
        results, selection = found["results"], found["selection"]
        # Only Step 1 notes in the AnKing deck count: drop the rest from each passage's picks.
        per_card = [[n for n in picks if n in lookup] for picks in selection["per_card"]]
        rows = []
        for i, picks in enumerate(per_card):
            if picks:
                info = {m["note_id"]: m for m in results[i]["matches"]}
                best = info.get(picks[0], {})
                rows.append((af.plain(labels[i]), af.plain(lookup[picks[0]]), f"{float(best.get('score') or 0):.2f}",
                             best.get("system", ""), "Waiting for the AI"))
            else:
                rows.append((af.plain(labels[i]), "No close Step 1 match", "", "", ""))
        state["present"] = [n for n in selection["note_ids"] if n in lookup]
        fill_table(rows)
        best = af.best_systems(results, {"per_card": per_card})
        text = summary_text(best, state["name"], state["pages"], len(items), sum(1 for p in per_card if not p),
                            len(state["present"]))
        cards = af.cache_cards(list(range(1, len(items) + 1)), labels, results, per_card, lookup)
        cache = None
        if cards and mw.col is not None:
            cache = anking_cache.build(state["name"], mw.col.path, cards)
            cache["source"] = SOURCE
            try:
                anking_cache.save(cache)
                state["mtime"] = af._cache_mtime()   # our own write isn't a change by the AI
                reload_button.setEnabled(True)
            except OSError as e:
                text += f"\nCouldn't save the matches for the AI check: {e}"
                cache = None
        state["summary"] = text
        headline.setText(text)
        if cache is not None:
            ask_ai(cache)
        browse.setEnabled(bool(state["present"]))
        move.setEnabled(False)   # on once the AI has checked the matches
        copy.setEnabled(bool(rows))

    def run() -> None:
        if not can_find() or mw.col is None:
            return
        texts = [p["text"] for p in state["passages"]]
        systems = ticked()
        table.setRowCount(0)
        browse.setEnabled(False)
        move.show()
        move.setEnabled(False)
        copy.setEnabled(False)
        headline.setText(f"Matching {len(texts):,} passages from {state['name']}...")
        progress_bar.setRange(0, len(texts))
        progress_bar.setValue(0)
        set_busy(True)

        def fail(err: Exception) -> None:
            offline = isinstance(err, sb.OfflineError)
            set_busy(False)
            headline.setText(OFFLINE.format(why=err) if offline else f"Matching stopped: {type(err).__name__}: {err}")

        def progress(done: int, total: int) -> None:
            if done == total or done % 25 == 0:
                mw.taskman.run_on_main(lambda d=done: progress_bar.setValue(d))

        def embed_progress(what: str, done: int, total: int) -> None:
            def show() -> None:
                progress_bar.setRange(0, total)
                progress_bar.setValue(done)
                headline.setText(f"Ranking with SapBERT: {what} {done:,} of {total:,}...")
            mw.taskman.run_on_main(show)

        def shortlist() -> None:
            """Step 1, in a worker: no internet means stopping here, before any work is done."""
            try:
                why = check_online()
                if why:
                    raise sb.OfflineError(why)
                idx = af.load_index()
                results = idx.match_cards(texts, systems=systems or None, top_k=CANDIDATES, progress=progress)
            except Exception as e:  # noqa: BLE001 - never crash Anki
                mw.taskman.run_on_main(lambda err=e: fail(err))
                return
            mw.taskman.run_on_main(lambda: rank(results))

        def rank(results: list[dict]) -> None:
            """Step 2: the Step 1 notes in the AnKing deck among the shortlist (needs the collection, so on the main
            thread), then SapBERT ranks them in a worker."""
            if mw.col is None:
                return set_busy(False)
            ids = sorted({m["note_id"] for r in results for m in r["matches"]})
            lookup = _step1_lookup(mw.col, ids, af._anking_deck_ids(mw.col, anking))

            def work() -> None:
                try:
                    found = sapbert_matches(results, texts, lookup, embed_progress)
                except Exception as e:  # noqa: BLE001 - never crash Anki
                    mw.taskman.run_on_main(lambda err=e: fail(err))
                    return
                mw.taskman.run_on_main(lambda: (set_busy(False), show_results(found, lookup)))

            threading.Thread(target=work, name="aiconnector-pdf-match", daemon=True).start()

        threading.Thread(target=shortlist, name="aiconnector-pdf-shortlist", daemon=True).start()

    def show_in_browser() -> None:
        import aqt

        if state["present"]:
            aqt.dialogs.open("Browser", mw, search=(af.browser_search(mw.col, anking, state["present"]),))

    def move_to_subdeck() -> None:
        if state["running"] or mw.col is None or not state["present"]:
            return
        plan = af.plan_move(mw.col, state["name"], anking, state["present"])
        if not plan["move"]:
            headline.setText("\n".join(["Nothing to move."] + af._left_alone(plan)))
            move.setEnabled(False)
            return
        confirm = ask_move or (lambda text: askUser(text, parent=dialog, title="Move matched AnKing cards"))
        if not confirm(af.move_text(plan)):
            return
        moved = af.execute_move(mw.col, plan)
        af._refresh_anki(mw)
        headline.setText(af.done_text(moved, plan))
        move.setEnabled(False)

    def ask_ai(cache: dict) -> None:
        name = _ai_name()
        n = len(cache["pairs"])
        by_hand = (f"You can also ask ChatGPT or Claude (connected to Anki) yourself: \"{ASK_AI}\". This window "
                   "updates by itself.")

        def sent(ok: bool, message: str) -> None:
            if not ok and state.get("summary") is not None:
                headline.setText(f"{state['summary']}\nCouldn't ask {name} in the AI sidebar: {message}\n{by_hand}")

        headline.setText(f"{state['summary']}\nAsking {name} in the AI sidebar to check the {n} match pair"
                         f"{'s' if n != 1 else ''} (it reads them from Anki itself). This window updates by itself "
                         f"when it's done. If {name} can't reach Anki, connect it first (AIConnector > Connect to "
                         "AI...).")
        try:
            started = _ask_ai(ai_request(cache["your_deck"], n), sent)
        except Exception as e:  # noqa: BLE001 - never crash Anki
            return sent(False, f"{type(e).__name__}: {e}")
        if not started:
            sent(False, "it's busy with something else.")

    def watch_cache() -> None:
        mtime = af._cache_mtime()
        if mtime != state["mtime"] and not state["running"]:
            state["mtime"] = mtime
            if mtime is not None and mw.col is not None and _pdf_cache(mw.col.path) is not None:
                reload_cache()

    def reload_cache() -> None:
        if state["running"] or mw.col is None:
            return
        cache = _pdf_cache(mw.col.path)
        if cache is None:
            headline.setText("There are no saved PDF matches to reload. Choose a PDF and click Find matches first.")
            reload_button.setEnabled(False)
            return
        state["name"] = cache["your_deck"]
        fill_table(anking_cache.rows(cache))
        kept = anking_cache.kept_anking_ids(cache)
        present = _step1_lookup(mw.col, kept, af._anking_deck_ids(mw.col, anking))
        state["present"] = [n for n in kept if n in present]
        headline.setText(reload_text(cache, len(state["present"])))
        browse.setEnabled(bool(state["present"]))
        copy.setEnabled(bool(state["rows"]))
        move.show()
        move.setEnabled(bool(cache.get("checked")) and bool(state["present"]))

    def copy_results() -> None:
        QApplication.clipboard().setText(results_tsv(state["rows"]))
        tooltip("Results copied", parent=dialog)

    choose.clicked.connect(pick)
    clear_hints.clicked.connect(untick_all)
    find.clicked.connect(run)
    browse.clicked.connect(show_in_browser)
    move.clicked.connect(move_to_subdeck)
    reload_button.clicked.connect(reload_cache)
    copy.clicked.connect(copy_results)

    hints.addItem("Loading...")
    hints.setEnabled(False)

    def load() -> None:
        try:
            systems = af.load_index().list_systems()
        except Exception as e:  # noqa: BLE001
            err = e
            mw.taskman.run_on_main(lambda: headline.setText(f"Couldn't load the AnKing index: {err}"))
            return
        offline = check_online()

        def ready() -> None:
            hints.clear()
            for name, count in systems:
                item = QListWidgetItem(f"{name}  ({count:,} cards)")
                item.setData(Qt.ItemDataRole.UserRole, name)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Unchecked)
                hints.addItem(item)
            state["index_ready"] = True
            if offline:
                headline.setText(offline)
            hints.setEnabled(not state["running"])
            find.setEnabled(can_find())
            if reload_button.isEnabled() and not state["rows"] and not state["passages"] and not offline:
                headline.setText("Matches from an earlier PDF are saved. Click Reload to see what the AI kept, "
                                 "or choose a PDF to start again.")

        mw.taskman.run_on_main(ready)

    threading.Thread(target=load, name="aiconnector-pdf-load", daemon=True).start()
    watcher = QTimer(dialog)
    watcher.timeout.connect(watch_cache)
    watcher.start(WATCH_MS)
    dialog.finished.connect(lambda _r: watcher.stop())
    dialog.resize(940, 620)
    # Not modal: the AI sidebar in Anki's main window must stay usable. The call returns once the window is closed.
    loop = QEventLoop()
    dialog.finished.connect(lambda _r: loop.quit())
    dialog.show()
    loop.exec()


def _pdf_cache(collection: str) -> dict | None:
    """The match cache, if it came from this window (a deck's matches belong to Find matching AnKing cards)."""
    cache = anking_cache.load(collection)
    return cache if cache is not None and cache.get("source") == SOURCE else None
