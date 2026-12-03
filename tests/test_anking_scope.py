"""AIConnector > Filter AnKing subdeck by lectures (anking_scope.py). Lecture PDFs are read on this computer
(anking_pdf.py; its own tests: tests/test_anking_pdf.py, tests/test_anking_pdf_e2e.py); only text goes to the service:

- "not assessed" labels: in a header they cover the section, alone on a slide the slide, in a sentence the sentence;
  footers repeated on most pages are dropped; chunks keep their heading
- BM25, the light stemmer, the answer check, rank fusion, coverage and the three verdicts
- the add-on: a PDF is read on this computer once (a stand-in reader here) and then taken from memory (by SHA-256;
  a changed file is read again; at most CACHE_PDFS kept, the oldest dropped); nothing is written to disk;
  clear_cache() empties memory and deletes the old user_files/scope_cache folder; init() does that at startup and
  hooks it to profile_will_close once; __init__._start() survives anking_scope.init() raising;
  reader errors and oversize PDFs say why; nothing PDF-shaped is ever
  sent to the service (it has no /parse any more); Check scope -> MedCPT -> verdicts, with a note when MedCPT isn't on
  the service
- the real window (Anki's Qt, no screen) on a real collection: add PDFs, Check scope, the Show filter, editing the
  not-assessed pages, Suspend and Tag (each one Edit > Undo step); the cloud busy (80% of its capacity): the busy
  banner, no verdicts and no BM25-only fallback, also when busy arrives at the first matching request; the banner
  hides again on the next Check scope
Needs `pip install anki aqt==<Anki version>` and numpy. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import hashlib, importlib.util, json, re, sys, tempfile, threading, time, types
from http.server import ThreadingHTTPServer

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from anki.collection import Collection
from aqt.qt import QApplication, QComboBox, QDialog, QDoubleSpinBox, QLabel, QMainWindow, QObject, QPushButton, \
    QTableWidget, QTimer, Qt, pyqtSignal

app = QApplication.instance() or QApplication(["test"])
slot_errors = []
import traceback
def _hook(kind, err, tb):
    slot_errors.append(f"{kind.__name__}: {err}"); traceback.print_exception(kind, err, tb)
sys.excepthook = _hook

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m
s = load("claude_anki_mcp.anking_scope", "anking_scope.py")
sc = sys.modules["claude_anki_mcp.sapbert_client"] if "claude_anki_mcp.sapbert_client" in sys.modules else \
    load("claude_anki_mcp.sapbert_client", "sapbert_client.py")
af = sys.modules["claude_anki_mcp.anking_finder"]
srv_app = load("sapbert_app", "sapbert_server/app.py")
ap = load("claude_anki_mcp.anking_pdf", "anking_pdf.py")

# A parsed lecture as anking_pdf.items_from_pages gives it (the shape Docling gave for slides: every header level 1).
FOOT = {"label": "text", "level": 0, "text": "Lecture 4 - Dr Smith"}
ITEMS = [
    {"page": 1, "label": "section_header", "level": 1, "text": "Lithium"},
    {"page": 1, "label": "text", "level": 0, "text": "Lithium can cause nephrogenic diabetes insipidus by blocking "
                                                     "ADH response in the collecting duct."},
    {"page": 1, "label": "list_item", "level": 0, "text": "Thiazides increase lithium levels"}, {**FOOT, "page": 1},
    {"page": 2, "label": "section_header", "level": 1, "text": "Loop diuretics"},
    {"page": 2, "label": "text", "level": 0, "text": "Furosemide inhibits the Na-K-2Cl cotransporter in the thick "
                                                     "ascending limb and causes ototoxicity."}, {**FOOT, "page": 2},
    {"page": 3, "label": "section_header", "level": 1, "text": "Rare toxicities (not tested)"},
    {"page": 3, "label": "text", "level": 0, "text": "Lithium may cause Ebstein anomaly in pregnancy."},
    {**FOOT, "page": 3},
    {"page": 4, "label": "section_header", "level": 1, "text": "Carbonic anhydrase inhibitors"},
    {"page": 4, "label": "text", "level": 0, "text": "Acetazolamide causes hyperchloremic metabolic acidosis. "
                                                     "FYI it is used for altitude sickness."},
    {"page": 4, "label": "picture", "level": 0, "text": "Drug · Site · Acetazolamide PCT · Mannitol · whole tubule"},
    {**FOOT, "page": 4},
    {"page": 5, "label": "section_header", "level": 1, "text": "Osmotic diuretics"},
    {"page": 5, "label": "text", "level": 0, "text": "Not examinable"},
    {"page": 5, "label": "text", "level": 0, "text": "Mannitol is contraindicated in anuria and heart failure."},
    {"page": 5, "label": "page_footer", "level": 0, "text": "Page 5"},
]

print("== not assessed labels")
check("labels are found in their usual wordings",
      all(s.not_assessed_reason(t) for t in ["Not tested", "This will not be examined", "non-examinable",
          "FYI: used for altitude sickness", "For your interest only", "Beyond the scope of this course",
          "You don't need to memorize these", "Supplementary material", "not on the exam"]))
check("plain sentences about tests aren't labels",
      not any(s.not_assessed_reason(t) for t in ["The Coombs test is positive", "Assess volume status first",
                                                 "Examine the abdomen"]))
marked = s.mark_items(ITEMS)
by_text = {it["text"]: it["na"] for it in marked}
check("a label in a header covers its section",
      by_text["Lithium may cause Ebstein anomaly in pregnancy."].startswith("section"))
check("a label inside a sentence covers only that sentence",
      by_text["FYI it is used for altitude sickness."] and not by_text["Acetazolamide causes hyperchloremic metabolic acidosis."])
check("a label standing alone on a slide covers the whole slide",
      by_text["Mannitol is contraindicated in anuria and heart failure."].endswith("on the slide"))
check("a section ends at the next header at its level", not by_text["Acetazolamide causes hyperchloremic metabolic acidosis."]
      and not by_text["Carbonic anhydrase inhibitors"])
check("a footer repeated on most pages and page footers are dropped",
      not any(it["text"] in ("Lecture 4 - Dr Smith", "Page 5") for it in marked))
check("the PDF list shows each label found with its page",
      [p for p, _ in s.found_labels(ITEMS)] == [3, 4, 5])
chunks = s.chunks_from_items(ITEMS, "Renal 4.pdf")
check("chunks keep their heading, page and PDF", chunks[0] == {
      "pdf": "Renal 4.pdf", "page": 1, "heading": "Lithium", "na": "",
      "text": "Lithium can cause nephrogenic diabetes insipidus by blocking ADH response in the collecting duct. "
              "Thiazides increase lithium levels"})
check("a not-assessed sentence gets a chunk of its own",
      [c["na"] != "" for c in chunks if c["page"] == 4] == [False, True, False])
check("a picture's text (a diagram, a table drawn as lines) is a chunk too",
      any("Mannitol" in c["text"] and c["page"] == 4 for c in chunks))
check("the heading goes in front of a chunk's text", s.chunk_text(chunks[1]).startswith("Loop diuretics: "))
long_items = [{"page": 1, "label": "text", "text": "Word " * 80 + "end."} for _ in range(4)]
check("chunks stay about a card's size", all(len(c["text"]) <= s.MAX_CHUNK_CHARS for c in s.chunks_from_items(long_items)))
check("pages: typed ranges are read and written back", s.parse_pages("3, 7-9;12 x 2-1") == {3, 7, 8, 9, 12}
      and s.format_pages({3, 7, 8, 9, 12}) == "3, 7-9, 12" and s.format_pages(set()) == "")

print("== evidence")
check("the stemmer joins word forms but keeps hyperCALcemia apart from hyperCHLoremic",
      s.stem("inhibits") == s.stem("inhibitor") == s.stem("inhibition") and s.stem("thiazide") == s.stem("thiazides")
      and s.stem("hypercalcemia") == s.stem("hypercalcemic") and s.stem("hypercalcemia") != s.stem("hyperchloremic"))
bm = s.BM25([s.chunk_text(c) for c in chunks])
check("BM25 ranks the chunk sharing the card's rare words first",
      chunks[bm.top("loop diuretic ototoxicity furosemide", 3)[0][0]]["heading"] == "Loop diuretics")
check("BM25 finds nothing for words no chunk has", bm.top("zzz qqq", 3) == [])
check("answer check: the cloze answer's words in the chunk",
      s.answer_found([["nephrogenic diabetes insipidus"]], chunks[0]["text"]) == 1.0
      and s.answer_found([["gynecomastia"]], chunks[0]["text"]) == 0.0
      and s.answer_found([["thiazide"], ["Ebstein anomaly"]], chunks[0]["text"]) == 0.5
      and s.answer_found([], "anything") == 1.0)
check("rank fusion rewards chunks both rankings like", s.rrf([1, 2, 3], [3, 1, 4])[:2] == [1, 3])
check("coverage: MedCPT reading the same fact with the answer in it -> near 1; a same-topic chunk without the "
      "answer stays under the cutoff; an unrelated chunk -> near 0",
      s.coverage({"medcpt": 14, "answer": 1}) > 0.95 and s.coverage({"medcpt": 7, "answer": 0}) < 0.5
      and s.coverage({"medcpt": -12, "answer": 0}) < 0.01)
check("coverage without MedCPT falls back on SapBERT, then on the answer check alone",
      s.coverage({"sapbert": 0.9, "answer": 1}) > 0.9 and s.coverage({"answer": 1}) > 0.5 > s.coverage({"answer": 0}))
ev = lambda j, cov: {"chunk": j, "coverage": cov}
p3 = next(i for i, c in enumerate(chunks) if c["page"] == 3)
check("verdict: covered by an assessed chunk -> in scope", s.verdict([ev(0, 0.9), ev(p3, 0.95)], chunks, {})["verdict"] == "in")
check("verdict: covered only by a not-assessed chunk -> not assessed",
      s.verdict([ev(0, 0.2), ev(p3, 0.95)], chunks, {})["verdict"] == "not_assessed")
check("verdict: covered by nothing -> beyond the PDFs", s.verdict([ev(0, 0.2)], chunks, {})["verdict"] == "beyond"
      and s.verdict([], chunks, {})["verdict"] == "beyond")
check("verdict: pages the user adds count as not assessed",
      s.verdict([ev(0, 0.9)], chunks, {"Renal 4.pdf": {1}})["verdict"] == "not_assessed")
check("verdict: the cutoff moves the line", s.verdict([ev(0, 0.6)], chunks, {}, 0.7)["verdict"] == "beyond")
check("summary counts each verdict", s.summary_text({"beyond": 2, "not_assessed": 1, "in": 5}, 8, 2).startswith(
      "3 of 8 AnKing notes look out of scope for your 2 PDFs: 2 beyond the PDFs, 1 labelled not assessed. 5 in scope."))


def fake_embed(texts):
    out = np.zeros((len(texts), 64), dtype=np.float32)
    for i, t in enumerate(texts):
        for w in s.tokens(t):
            out[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)


def fake_cross(pairs):   # word overlap as a MedCPT-like logit (-10 .. 15)
    out = []
    for q, c in pairs:
        a, b = set(s.tokens(q)), set(s.tokens(c))
        out.append(25 * len(a & b) / max(1, len(a)) - 10)
    return np.array(out, dtype=np.float32)


read_calls = []
def fake_reader(data, progress=None):
    """Stands in for anking_pdf.read_pdf (the real one, with Qt WebEngine, is tests/test_anking_pdf_e2e.py)."""
    read_calls.append(data)
    if progress:
        progress("page 1 of 5")
    if b"BROKEN" in data:
        raise ap.PdfReadError("Couldn't read the PDF: bad xref")
    return json.loads(json.dumps(ITEMS))


served_paths = []
def serve(key="", cross=fake_cross):
    Base = srv_app.make_handler(fake_embed, key, None, cross)
    class H(Base):
        def do_POST(self):
            served_paths.append(self.path); return super().do_POST()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


import requests
http = requests.Session(); http.trust_env = False
print("== the service only gets text")
srv, base = serve("k3y")
r = http.post(base + "/parse", data=b"%PDF-1.4 fake lecture", headers={"Content-Type": "application/pdf",
                                                                      "Authorization": "Bearer k3y"})
check("the service has no /parse any more (404): PDFs are read on this computer", r.status_code == 404)
check("/health says nothing about a PDF parser", "parser" not in http.get(base + "/health").json())
srv.shutdown()
check("anking_scope has no way to send a PDF (no post_pdf / parse_url)",
      not hasattr(s, "post_pdf") and not hasattr(s, "parse_url"))
scope_src = open(os.path.join(ROOT, "anking_scope.py")).read()
check("anking_scope.py never mentions /parse or application/pdf", "/parse" not in scope_src
      and "application/pdf" not in scope_src)

print("== the add-on: reading PDFs and finding evidence")
served_paths.clear()
srv, base = serve()
pdf = b"%PDF-1.4 fake lecture"
folder = tempfile.mkdtemp()
lec = os.path.join(folder, "Renal 4.pdf"); open(lec, "wb").write(pdf)


def files_under(*tops):
    """Every file and folder below these folders (to see that reading a PDF writes nothing)."""
    out = set()
    for top in tops:
        for d, dirs, names in os.walk(top):
            dirs[:] = [x for x in dirs if x not in (".git", "__pycache__")]
            out |= {os.path.join(d, x) for x in dirs + names}
    return out


watched = (ROOT, folder)
old_dir_existed = os.path.exists(s.old_cache_dir())
before = files_under(*watched)
s.clear_cache(os.path.join(folder, "none-yet"))
check("readings are kept in memory (at most 30 PDFs), starting empty", s._CACHE == {} and s.CACHE_PDFS == 30)
check("there is no on-disk cache any more: no cache_dir(), and read_pdf takes no folder",
      not hasattr(s, "cache_dir") and "folder" not in __import__("inspect").signature(s.read_pdf).parameters)
check("the old cache folder is user_files/scope_cache in the add-on's folder",
      s.old_cache_dir() == os.path.join(ROOT, "user_files", "scope_cache"))
progress_seen = []
got = s.read_pdf(lec, progress_seen.append, reader=fake_reader)
check("a PDF is read on this computer: the reader gets the file's bytes, progress is passed on",
      read_calls == [pdf] and progress_seen == ["page 1 of 5"])
check("the result: name, pages (the last page with an item), items, chunks, labels",
      got["name"] == "Renal 4.pdf" and got["pages"] == 5 and got["items"] == ITEMS
      and got["chunks"] == s.chunks_from_items(ITEMS, "Renal 4.pdf") and got["labels"] == s.found_labels(ITEMS))
def no_reader(data, progress=None):
    raise AssertionError("read again")
again = s.read_pdf(lec, None, reader=no_reader)
check("the same file is then taken from memory, not read again", again["chunks"] == got["chunks"]
      and len(read_calls) == 1)
digest = hashlib.sha256(pdf).hexdigest()
mem = s._CACHE.get(digest) or {}
check("the memory is keyed by the file's SHA-256 and records version 2 and the local reader",
      list(s._CACHE) == [digest] and mem.get("version") == s.PARSER_VERSION == 2
      and "on this computer" in mem.get("parser", "") and "PDF.js" in mem["parser"] and "Tesseract" in mem["parser"])
copy = os.path.join(folder, "Renal 4 (copy).pdf"); open(copy, "wb").write(pdf)
dup = s.read_pdf(copy, None, reader=no_reader)
check("the same bytes under another name come from memory too, with their own name",
      dup["name"] == "Renal 4 (copy).pdf" and dup["path"] == copy and len(read_calls) == 1)
open(lec, "wb").write(pdf + b" edited")
s.read_pdf(lec, None, reader=fake_reader)
check("a changed file is read again (its SHA-256 differs)", len(read_calls) == 2
      and read_calls[-1] == pdf + b" edited" and len(s._CACHE) == 2)
open(lec, "wb").write(pdf)
broken = os.path.join(folder, "broken.pdf"); open(broken, "wb").write(b"%PDF BROKEN")
try:
    s.read_pdf(broken, None, reader=fake_reader)
    check("a PDF the reader can't read raises PdfReadError with the reason", False)
except ap.PdfReadError as e:
    check("a PDF the reader can't read raises PdfReadError with the reason", "bad xref" in str(e))
check("... and nothing is kept for it", hashlib.sha256(b"%PDF BROKEN").hexdigest() not in s._CACHE)
check("PDFs up to 200 MB are read (no 40 MB service limit)", s.MAX_PDF_BYTES == 200 * 1024 * 1024)
old_max = s.MAX_PDF_BYTES
s.MAX_PDF_BYTES = len(pdf) - 1
try:
    n = len(read_calls)
    s.read_pdf(lec, None, reader=fake_reader)
    check("an oversize PDF is refused before it's read, saying why", False)
except ap.PdfReadError as e:
    check("an oversize PDF is refused before it's read, saying why", "Renal 4.pdf is over" in str(e)
          and len(read_calls) == n)
finally:
    s.MAX_PDF_BYTES = old_max
try:
    s.read_pdf(os.path.join(folder, "missing.pdf"), None, reader=fake_reader)
    check("a missing file raises OSError (the window shows it)", False)
except OSError:
    check("a missing file raises OSError (the window shows it)", True)
after = files_under(*watched)
made = sorted(p for p in after - before if not p.startswith(os.path.join(folder, "")))
check("reading PDFs writes nothing to disk (the add-on's folder, user_files, the PDFs' folder)", not made)
if made:
    print("     new files:", made[:10])
check("... and the old cache folder isn't created", os.path.exists(s.old_cache_dir()) == old_dir_existed)
check("... only the test's own PDFs are in its folder",
      sorted(os.listdir(folder)) == ["Renal 4 (copy).pdf", "Renal 4.pdf", "broken.pdf"])

print("== the memory cap and clearing")
old_cap, s.CACHE_PDFS = s.CACHE_PDFS, 3
s.clear_cache(os.path.join(folder, "none-yet"))
cap_dir = tempfile.mkdtemp()
cap_files = []
for i in range(5):
    p = os.path.join(cap_dir, f"L{i}.pdf"); open(p, "wb").write(b"%%PDF cap %d" % i); cap_files.append(p)
    s.read_pdf(p, None, reader=fake_reader)
keys = [hashlib.sha256(b"%%PDF cap %d" % i).hexdigest() for i in range(5)]
check("over the cap, the oldest readings are dropped (the newest 3 kept, in order)", list(s._CACHE) == keys[2:])
n = len(read_calls)
s.read_pdf(cap_files[4], None, reader=no_reader)
s.read_pdf(cap_files[0], None, reader=fake_reader)
check("... a kept one comes from memory; a dropped one is read again (and drops the next oldest)",
      len(read_calls) == n + 1 and list(s._CACHE) == keys[3:] + keys[:1])
s.CACHE_PDFS = old_cap
leftover = os.path.join(tempfile.mkdtemp(), "user_files", "scope_cache")
os.makedirs(os.path.join(leftover, "sub"))
for name in ("a.json", "sub/b.json"):
    open(os.path.join(leftover, name), "w").write("{}")
s.clear_cache(leftover)
check("clear_cache() empties the memory", s._CACHE == {})
check("... and deletes the old cache folder with the files in it", not os.path.exists(leftover)
      and os.path.isdir(os.path.dirname(leftover)))
try:
    s.clear_cache(leftover)
    s.clear_cache(os.path.join(folder, "never-existed"))
    check("clearing when the folder is missing doesn't fail", True)
except Exception as e:  # noqa: BLE001
    check(f"clearing when the folder is missing doesn't fail ({e})", False)
s.read_pdf(lec, None, reader=fake_reader)
real_old = s.old_cache_dir
fake_old = os.path.join(tempfile.mkdtemp(), "user_files", "scope_cache")
s.old_cache_dir = lambda: fake_old
os.makedirs(fake_old); open(os.path.join(fake_old, "x.json"), "w").write("{}")
s.clear_cache()
check("with no folder given, clear_cache() deletes old_cache_dir()", not os.path.exists(fake_old) and s._CACHE == {})

print("== init(): at startup and when the profile closes")
from aqt import gui_hooks
hooks = gui_hooks.profile_will_close._hooks
hooks_before = list(hooks)
os.makedirs(fake_old); open(os.path.join(fake_old, "x.json"), "w").write("{}")
s.read_pdf(lec, None, reader=fake_reader)
s.init()
check("init() deletes a folder left by an older version (or a crash) and empties the memory",
      not os.path.exists(fake_old) and s._CACHE == {})
check("init() registers clear_cache on profile_will_close", hooks.count(s.clear_cache) == 1)
s.init(); s.init()
check("... once, however often init() runs", hooks.count(s.clear_cache) == 1
      and len(hooks) == len(hooks_before) + 1)
s.read_pdf(lec, None, reader=fake_reader)
os.makedirs(fake_old); open(os.path.join(fake_old, "y.json"), "w").write("{}")
check("(a reading is in memory before the profile closes)", len(s._CACHE) == 1)
gui_hooks.profile_will_close()
check("closing the profile (Anki closing or switching profile) forgets every reading and deletes the old folder",
      s._CACHE == {} and not os.path.exists(fake_old))
n = len(read_calls)
s.read_pdf(lec, None, reader=fake_reader)
check("... so the next read reads the PDF again", len(read_calls) == n + 1)
hooks.remove(s.clear_cache)
s.old_cache_dir = real_old
s.clear_cache(os.path.join(folder, "none-yet"))

print("== Anki's startup survives anking_scope.init() failing")
start_pkg = types.ModuleType("aic_start"); start_pkg.__path__ = [ROOT]; sys.modules["aic_start"] = start_pkg
calls = []
def stub(name, **funcs):
    m = types.ModuleType(f"aic_start.{name}")
    for k, f in funcs.items():
        setattr(m, k, f)
    sys.modules[m.__name__] = m; setattr(start_pkg, name, m)
# The modules __init__.py imports, read from its own import line (named here, the push-time suite selector would tie this
# suite to every one of them).
init_src = open(os.path.join(ROOT, "__init__.py"), encoding="utf-8").read()
for name in re.search(r"(?m)^from \. import (.+)$", init_src).group(1).replace(" ", "").split(","):
    stub(name, start=lambda *a, n=name: calls.append(n), init=lambda *a, n=name: calls.append(n),
         init_toolbar=lambda: None, apply=lambda *a, n=name: calls.append(n + ".apply"))
def broken_init():
    calls.append("anking_scope"); raise RuntimeError("disk on fire")
stub("anking_scope", init=broken_init)
start_mw = types.SimpleNamespace(addonManager=types.SimpleNamespace(
    getConfig=lambda n: {}, setConfigUpdatedAction=lambda n, f: calls.append("config_action")),
    form=types.SimpleNamespace(menuAIConnector=None))
had_mw, aqt.mw = getattr(aqt, "mw", None), start_mw
did_init_before = list(gui_hooks.main_window_did_init._hooks)
try:
    init_mod = load("aic_start.__init__", "__init__.py")
    init_mod._start()
    check("_start() goes on after anking_scope.init() raises: head gestures and the config action still set up",
          calls[calls.index("anking_scope") + 1:][1:] == [calls[-2], "config_action"] and calls[-2].endswith(".apply")
          and len(calls[calls.index("anking_scope") + 1:]) == 3)
    stub("anking_scope", init=lambda: calls.append("scope ok"))
    calls.clear(); init_mod._start()
    check("... and _start() calls anking_scope.init() once, after the server starts and before power saving",
          calls.count("scope ok") == 1 and 0 < calls.index("scope ok") < [c.endswith(".apply") for c in calls].index(True))
except Exception as e:  # noqa: BLE001
    check(f"_start() goes on after anking_scope.init() raises ({type(e).__name__}: {e})", False)
finally:
    gui_hooks.main_window_did_init._hooks[:] = did_init_before
    aqt.mw = had_mw
    for k in [k for k in sys.modules if k == "aic_start" or k.startswith("aic_start.")]:
        del sys.modules[k]
cards = ["Lithium can cause {{c1::nephrogenic diabetes insipidus}}",
         "Lithium in pregnancy causes {{c1::Ebstein anomaly}}",
         "Acetazolamide is used for {{c1::altitude sickness}}",
         "Loop diuretics like furosemide cause {{c1::ototoxicity}}",
         "Spironolactone causes {{c1::gynecomastia}}"]
ac = sys.modules["claude_anki_mcp.anking_concept"]
texts, answers = [ac.reveal(c) for c in cards], [ac.cloze_answers(c) for c in cards]
sent = []
def send(body):
    sent.append(body); return sc.post(base, "", body)
steps = []
found = s.find_evidence(texts, answers, chunks, send, lambda d, t: steps.append((d, t)))
verdicts = [s.verdict(e, chunks, {})["verdict"] for e in found["evidence"]]
check("only /match was ever posted to the service (no PDF)", served_paths and set(served_paths) == {"/match"})
check("SapBERT ranks BM25's shortlist, then MedCPT reads the top chunks", [("rerank" in b) for b in sent] == [False, True]
      and all("medcpt" in e for e in found["evidence"][0]) and found["note"] == "")
check("only the chunks the cards need are sent", len(sent[0]["candidates"]) <= len(chunks))
check("each card gets its verdict", verdicts == ["in", "not_assessed", "not_assessed", "in", "beyond"], )
check("progress counts the requests", steps[-1] == (2, 2))
srv.shutdown()
srv, base = serve(cross=None)
found = s.find_evidence(texts, answers, chunks, lambda b: sc.post(base, "", b))
check("a service without MedCPT: SapBERT's score is used, and the note says why",
      "MedCPT isn't on the matching service" in found["note"] and all("medcpt" not in e for e in found["evidence"][0]))
srv.shutdown()
found = s.find_evidence(texts, answers, chunks, None)
check("with no service at all, BM25 and the answer check still give verdicts",
      [s.verdict(e, chunks, {})["verdict"] for e in found["evidence"]][0] == "in")

print("== the window")
tmp = tempfile.mkdtemp()
col = Collection(os.path.join(tmp, "c.anki2"))
cloze = col.models.by_name("Cloze")
sub = col.decks.id("AnKing Step Deck::Renal::Pharm")
col.decks.id("My own deck")
for text in cards:
    n = col.new_note(cloze); n["Text"] = text; col.add_note(n, sub)
n = col.new_note(cloze); n["Text"] = "{{c1::Gynecomastia}} with {{c2::spironolactone}}"; col.add_note(n, sub)
cards.append(n["Text"])

class Invoker(QObject):
    call = pyqtSignal(object)
    def __init__(self):
        super().__init__(); self.call.connect(lambda f: f())
invoker = Invoker()
mw = QMainWindow(); mw.col = col
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f))
aqt.mw = mw
srv, base = serve()
af._sapbert_service = lambda: (lambda: (base, ""))
lec2 = os.path.join(tmp, "Renal 4.pdf"); open(lec2, "wb").write(b"%PDF window")
s.choose_pdfs = lambda: [lec2]
window_reads = []
ap.read_pdf = lambda data, progress=None: (window_reads.append(data), fake_reader(data, progress))[1]
confirms = []
s.ask_confirm = lambda text: (confirms.append(text), True)[1]

def pump(until, seconds=30):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.processEvents(); time.sleep(0.02)

seen = {}
def drive():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        box = next(b for b in d.findChildren(QComboBox) if b.objectName() != "show_box")
        seen["title"] = d.windowTitle()
        seen["mode"] = " ".join(l.text() for l in d.findChildren(QLabel))
        seen["decks"] = [box.itemText(i) for i in range(box.count())]
        box.setCurrentIndex(box.findText("AnKing Step Deck::Renal::Pharm"))
        labels = lambda: " ".join(l.text() for l in d.findChildren(QLabel))
        seen["count"] = "6 notes" in labels()
        buttons["Check scope"].click()
        seen["needs_pdf"] = "Add at least one lecture PDF" in labels()
        pdfs = d.findChild(QTableWidget, "pdf_table")
        buttons["Add PDFs..."].click()
        pump(lambda: pdfs.rowCount() == 1 and buttons["Check scope"].isEnabled())
        seen["pdf_row"] = [pdfs.item(0, c).text() for c in range(4)]
        table = d.findChild(QTableWidget, "results")
        buttons["Check scope"].click()
        pump(lambda: buttons["Check scope"].isEnabled() and buttons["Suspend ticked"].isEnabled())
        seen["headline"] = labels()
        rows = lambda: [[table.item(r, c).text() for c in range(1, 5)] for r in range(table.rowCount())]
        ticks = lambda: [table.item(r, 0).checkState() == Qt.CheckState.Checked for r in range(table.rowCount())]
        seen["out_rows"] = rows()
        seen["out_ticked"] = ticks()
        show = d.findChild(QComboBox, "show_box")
        show.setCurrentText("All"); app.processEvents()
        seen["all_rows"] = rows()
        seen["all_ticked"] = ticks()
        # Mark page 1 not assessed: the lithium/NDI card moves out of scope.
        pdfs.item(0, 3).setText("1"); app.processEvents()
        seen["after_edit"] = {r[0][:20]: r[1] for r in rows()}
        pdfs.item(0, 3).setText(""); app.processEvents()
        # Untick the gynecomastia note with its own card, keep the other out-of-scope ones.
        show.setCurrentText("Out of scope"); app.processEvents()
        for r in range(table.rowCount()):
            if table.item(r, 1).text().startswith("Gynecomastia"):
                table.item(r, 0).setCheckState(Qt.CheckState.Unchecked)
        app.processEvents()
        buttons["Suspend ticked"].click(); app.processEvents()
        seen["suspended"] = sorted(col.get_note(col.get_card(c).nid)["Text"][:20]
                                   for c in col.find_cards("is:suspended"))
        seen["undo"] = col.undo_status().undo
        col.undo()
        seen["unsuspended"] = col.find_cards("is:suspended") == []
        buttons["Tag ticked"].click(); app.processEvents()
        seen["tags"] = sorted((col.get_note(n)["Text"][:20], " ".join(col.get_note(n).tags))
                              for n in col.find_notes("tag:OutOfScope::*"))
        seen["undo_tag"] = col.undo_status().undo
        cutoff = d.findChild(QDoubleSpinBox, "cutoff")
        cutoff.setValue(0.95); app.processEvents()
        seen["strict"] = labels()
    finally:
        d.accept()

QTimer.singleShot(50, drive)
s.show_window()
check("the window opens with its own title", seen.get("title") == "AIConnector: Filter AnKing subdeck by lectures")
check("only AnKing decks and their subdecks are offered", "My own deck" not in seen.get("decks", ["My own deck"])
      and "AnKing Step Deck::Renal::Pharm" in seen.get("decks", []))
check("the subdeck's note count is shown", seen.get("count"))
check("Check scope with no PDF asks for one", seen.get("needs_pdf"))
check("the window says PDFs are read on this computer and only text goes to the service",
      "read on this computer" in seen.get("mode", "") and "only text" in seen.get("mode", "")
      and "Docling" not in seen.get("mode", ""))
check("Add PDFs reads the PDF on this computer (anking_pdf.read_pdf)", window_reads == [b"%PDF window"])
check("the PDF list shows pages and the labels found", seen.get("pdf_row", [""])[0] == "Renal 4.pdf"
      and seen["pdf_row"][1] == "5" and "p.3 section" in seen["pdf_row"][2] and seen["pdf_row"][3] == "")
check("the headline counts the verdicts", "out of scope" in seen.get("headline", ""))
verd = {r[0][:20]: r[1] for r in seen.get("all_rows", [])}
check("verdicts in the table", verd.get("Lithium can cause ne") == "In scope"
      and verd.get("Lithium in pregnancy") == "Not assessed" and verd.get("Spironolactone cause") == "Beyond the PDFs"
      and verd.get("Acetazolamide is use") == "Not assessed")
check("Show: Out of scope hides the in-scope cards, and they start ticked",
      seen.get("out_rows") and all(r[1] != "In scope" for r in seen["out_rows"]) and all(seen["out_ticked"]))
check("Show: All lists every note, in-scope ones unticked", len(seen.get("all_rows", [])) == 6
      and sum(seen["all_ticked"]) == len(seen["out_rows"]))
check("evidence shows the PDF and page", any("Renal 4 p.1:" in r[3] for r in seen.get("all_rows", [])))
check("pages typed as not assessed change the verdicts at once",
      seen.get("after_edit", {}).get("Lithium can cause ne") == "Not assessed")
check("Suspend asks first, then suspends only the ticked notes' cards",
      confirms and "Suspend" in confirms[0] and "Gynecomastia with sp" not in seen.get("suspended", [])
      and "Spironolactone cause" in seen.get("suspended", []) and "Lithium can cause ne" not in seen["suspended"])
check("Suspend is one Edit > Undo step", seen.get("undo") == s.UNDO_SUSPEND and seen.get("unsuspended"))
check("Tag adds a tag saying why", ("Spironolactone cause", "OutOfScope::beyond_lectures") in seen.get("tags", [])
      and ("Lithium in pregnancy", "OutOfScope::not_assessed") in seen.get("tags", []))
check("Tag is one Edit > Undo step", seen.get("undo_tag") == s.UNDO_TAG)
check("a stricter cutoff puts more cards out of scope", "out of scope" in seen.get("strict", "")
      and seen["strict"] != seen["headline"])
check("no errors inside the window", not slot_errors)
srv.shutdown()

print("== the window: the cloud is busy (80% of its capacity)")
class MidRunBusy(srv_app.Load):
    """Says it isn't busy when asked, then refuses the run's first request: busy arriving between the question and
    the SapBERT stage (find_evidence must pass SapbertBusy up, not fall back to BM25)."""
    def status(self):
        return {"busy": False, "load": self.snapshot()}
    def start(self, job):
        return None
scope_load = srv_app.Load(memory_limit_mb=1, memory=lambda: 0)
def serve_load(load_):
    Base = srv_app.make_handler(fake_embed, "", None, fake_cross, load=load_)
    class H(Base):
        def do_POST(self):
            served_paths.append(self.path); return super().do_POST()
    srv_ = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv_.serve_forever, daemon=True).start()
    return srv_, f"http://127.0.0.1:{srv_.server_address[1]}"
busy_srv, busy_base = serve_load(scope_load)
mid_srv, mid_base = serve_load(MidRunBusy(memory_limit_mb=1, memory=lambda: 0))
target = {"base": busy_base}
af._sapbert_service = lambda: (lambda: (target["base"], ""))
for i in range(scope_load.busy_at):                      # other people checking right now
    scope_load.jobs[f"job:someone-{i}"] = scope_load.clock()
bseen = {}
def drive_busy():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        box = next(b for b in d.findChildren(QComboBox) if b.objectName() != "show_box")
        box.setCurrentIndex(box.findText("AnKing Step Deck::Renal::Pharm"))
        labels = lambda: " ".join(l.text() for l in d.findChildren(QLabel) if l.isVisible())
        banner = d.findChild(QLabel, "busy_banner")
        table = d.findChild(QTableWidget, "results")
        pdfs = d.findChild(QTableWidget, "pdf_table")
        bseen["banner_text"] = banner.text() if banner else None
        bseen["hidden_at_start"] = banner is not None and banner.isHidden()
        buttons["Add PDFs..."].click()
        pump(lambda: pdfs.rowCount() == 1 and buttons["Check scope"].isEnabled())
        def check_scope(until):
            n = len(served_paths)
            buttons["Check scope"].click()
            pump(lambda: buttons["Check scope"].isEnabled() and until())
            return len(served_paths) - n
        bseen["requests"] = check_scope(lambda: banner.isVisible())
        bseen["shown"] = banner.isVisible()
        bseen["headline"] = labels()
        bseen["rows"] = table.rowCount()
        bseen["suspend"] = buttons["Suspend ticked"].isEnabled()
        target["base"] = mid_base                       # asked: not busy; the first matching request: busy
        banner.hide()
        bseen["mid_requests"] = check_scope(lambda: banner.isVisible())
        bseen["mid_shown"] = banner.isVisible()
        bseen["mid_headline"] = labels()
        bseen["mid_rows"] = table.rowCount()
        target["base"] = busy_base
        for j in [j for j in scope_load.jobs if j.startswith("job:someone-")]:
            scope_load.jobs.pop(j)                       # the others are done
        check_scope(lambda: buttons["Suspend ticked"].isEnabled())
        bseen["after_hidden"] = banner.isHidden()
        bseen["after_rows"] = table.rowCount()
        bseen["after_headline"] = labels()
    finally:
        d.accept()
slot_errors.clear()
QTimer.singleShot(50, drive_busy)
s.show_window()
check("the busy banner (objectName busy_banner) has the finder's busy text and starts hidden",
      bseen.get("banner_text") == af.banner("busy")[0] and bseen.get("hidden_at_start"))
check("busy: Check scope shows the busy banner", bseen.get("shown"))
check("... the headline says to click Check scope again in a few minutes",
      "The cloud is busy right now. Click Check scope again in a few minutes." in bseen.get("headline", ""))
check("... only the 'are you busy?' question was sent, and no verdicts are shown (no BM25-only fallback)",
      bseen.get("requests") == 1 and bseen.get("rows") == 0 and not bseen.get("suspend")
      and "BM25 only" not in bseen.get("headline", ""))
check("busy at the first matching request (after 'not busy'): the busy banner too, not a BM25-only result",
      bseen.get("mid_shown") and bseen.get("mid_requests") == 2 and bseen.get("mid_rows") == 0
      and "The cloud is busy right now." in bseen.get("mid_headline", "") and "BM25 only" not in bseen.get("mid_headline", ""))
check("once the others are done: Check scope hides the banner and gives verdicts",
      bseen.get("after_hidden") and bseen.get("after_rows", 0) > 0 and "out of scope" in bseen.get("after_headline", ""))
check("no errors inside the window when busy", not slot_errors)
busy_srv.shutdown(); mid_srv.shutdown()

print("== the menu and the release")
setup_src = open(os.path.join(ROOT, "setup.py")).read()
check("the AIConnector menu has the item", "Filter AnKing subdeck by lectures..." in setup_src
      and "anking_scope.show_window()" in setup_src)
pkg_src = open(os.path.join(ROOT, "scripts", "package.py")).read()
check("the release includes anking_scope.py", '"anking_scope.py"' in pkg_src)
check("the release includes the PDF reader: anking_pdf.py, pdf_read.html and every pdf_bundle/ file",
      all(f'"{f}"' in pkg_src for f in ["anking_pdf.py", "pdf_read.html", "pdf_bundle/NOTICE.txt"]
          + [f"pdf_bundle/{n}" for n in ap.BUNDLE]))
match_runtime = open(os.path.join(ROOT, "sapbert_server", "Dockerfile")).read().split("\nFROM ")[-1]
check("the matching image doesn't carry Docling or torch at runtime",
      "docling" not in match_runtime.lower() and "torch" not in match_runtime)
check("no Docling image or parser in sapbert_server any more",
      not os.path.exists(os.path.join(ROOT, "sapbert_server", "Dockerfile.docling"))
      and not os.path.exists(os.path.join(ROOT, "sapbert_server", "docling_parse.py")))
wrangler = open(os.path.join(ROOT, "sapbert_server", "wrangler.toml")).read()
worker = open(os.path.join(ROOT, "sapbert_server", "worker", "index.js")).read()
check("no container reads PDFs: no Docling image, binding or /parse route",
      "Dockerfile.docling" not in wrangler and "DOCLING" not in worker and "/parse" not in worker)
relay = open(os.path.join(ROOT, "relay", "src", "index.js")).read()
check("the relay has no PDF route (/agent/sapbert/parse, PARSE_*)", "/agent/sapbert/parse" not in relay
      and "PARSE_" not in relay and "application/pdf" not in relay)

col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
