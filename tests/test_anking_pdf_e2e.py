"""Reading a lecture PDF on this computer, end to end, with Anki's real Qt WebEngine and no screen (anking_pdf.py,
pdf_read.html, pdf_bundle/), offline:

- tests/lecture_scope_fixture.pdf (made by tests/make_lecture_scope_fixture.py: 4 slides, a "MedSchool" logo on each,
  a labelled diagram, a table pasted as a JPEG, a noise photo, "Not tested" on slide 4) is read through the hidden
  page: PDF.js finds the title, headings, bullets and page numbers; Tesseract OCR reads the diagram and the table; the
  logo and the photo give nothing;
- nothing reaches the internet: Chromium's only way out is a recording proxy (it must see no request), Python can
  only connect to 127.0.0.1, and the stand-in for Anki's web server only hands out what the add-on exports
  (the reader's pattern combined with head gestures', as register_web_exports() leaves it);
- anking_scope.read_pdf() then reads the same PDF through it into chunks and the "Not tested" label on page 4, and
  saves the reading as one <sha256>.json in its cache folder (a temp folder here), so a second read loads it from
  there without loading the page;
- Tesseract's plain (non-SIMD) core, for old processors, reads the pictures too; ocr=False skips pictures; a file that
  isn't a PDF, a page that stops answering, a missing bundle and a message from another address are handled.

Needs `pip install anki aqt==<Anki version>` and, on Linux, libegl1 (as the Daily tests workflow installs). Takes about
10-30 s. Run from the repo root."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, "tests", "lecture_scope_fixture.pdf")

import socket
import threading

# Chromium's only way to the internet: a "proxy" that records what was asked for and refuses it. (Chromium never sends
# 127.0.0.1 through a proxy, so Anki's own web server is still reached directly.)
proxy_seen = []
_proxy = socket.socket()
_proxy.bind(("127.0.0.1", 0))
_proxy.listen(16)


def _proxy_loop():
    while True:
        try:
            conn, _ = _proxy.accept()
        except OSError:
            return
        try:
            conn.settimeout(2)
            proxy_seen.append(conn.recv(4096).split(b"\r\n", 1)[0].decode("latin-1", "replace"))
            conn.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        except OSError:
            pass
        finally:
            conn.close()


threading.Thread(target=_proxy_loop, daemon=True).start()

if sys.platform.startswith("linux"):   # Windows and macOS runners have a screen
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
                                            + f" --proxy-server=http://127.0.0.1:{_proxy.getsockname()[1]}")

blocked = []
_real_connect = socket.socket.connect


def _offline_connect(sock, address):   # and nothing in Python reaches the internet either
    if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "localhost", "::1"):
        blocked.append(address)
        raise OSError(f"test is offline: {address}")
    return _real_connect(sock, address)


socket.socket.connect = _offline_connect

import hashlib, http.server, importlib.util, json, re, shutil, tempfile, time, traceback, types  # noqa: E401,E402

import aqt  # noqa: E402
from aqt.qt import QApplication, QCoreApplication, QObject, Qt, QUrl, pyqtSignal  # noqa: E402
from aqt.qt import QWebEngineScript, QWebEngineView  # noqa: E402,F401 - must load before the QApplication exists

QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
app = QApplication.instance() or QApplication(["test"])

slot_errors = []


def _hook(kind, err, tb):
    slot_errors.append(f"{kind.__name__}: {err}"); traceback.print_exception(kind, err, tb)


sys.excepthook = _hook

ok = fail = 0


def check(label, cond, detail=""):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or detail == "" else f"  [{str(detail)[:600]}]"))


# ---------------------------------------------------------------- a stand-in Anki

ADDON = "claude_anki_mcp"
HG = r"(head_gestures\.html|head_gestures_bundle/[A-Za-z0-9_.]+)"   # what head gestures exports at startup


class Invoker(QObject):
    call = pyqtSignal(object)

    def __init__(self):
        super().__init__(); self.call.connect(lambda f: f())


invoker = Invoker()


class Manager:   # Anki's AddonManager, as far as web exports go
    def __init__(self):
        self._webExports = {ADDON: HG}

    def setWebExports(self, module, pattern):
        self._webExports[module.split(".")[0]] = pattern

    def getWebExports(self, addon):
        return self._webExports.get(addon)


# The add-on folder, as installed: the page and the bundle (and files that must never be handed out).
addon = os.path.join(tempfile.mkdtemp(), ADDON)
os.makedirs(os.path.join(addon, "user_files"))
shutil.copy(os.path.join(ROOT, "pdf_read.html"), addon)
shutil.copytree(os.path.join(ROOT, "pdf_bundle"), os.path.join(addon, "pdf_bundle"))
with open(os.path.join(addon, "config.json"), "w") as f:
    f.write("{}")
with open(os.path.join(addon, "pdf_bundle", "stall.html"), "w") as f:   # says it's ready, then never answers
    f.write('<script>window.pdfReader = {addChunk() {}, read() {}};'
            'console.log("aicpdf:" + JSON.stringify({kind: "ready"}));</script>')

import aqt.mediasrv  # noqa: E402

served = []   # (path, status)
mw = types.SimpleNamespace(addonManager=Manager(),
                           taskman=types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f)))


class Handler(http.server.SimpleHTTPRequestHandler):
    """Anki's web server for /_addons/<folder>/...: only what the add-on's web export pattern allows."""

    def guess_type(self, path):   # the file types Anki's web server sends
        return aqt.mediasrv._mime_for_path(path)

    def translate_path(self, path):
        path = path.split("?")[0]
        prefix = f"/_addons/{ADDON}/"
        sub = path[len(prefix):] if path.startswith(prefix) else None
        pattern = mw.addonManager.getWebExports(ADDON)
        if sub is None or not pattern or not re.fullmatch(pattern, sub):
            return "/nonexistent"
        return os.path.join(addon, sub)

    def log_request(self, code="-", size="-"):
        served.append((self.path.split("?")[0], int(code) if str(code).isdigit() else code))

    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
port = server.server_address[1]
mw.mediaServer = types.SimpleNamespace(getPort=lambda: port)
aqt.mw = mw

pkg = types.ModuleType(ADDON); pkg.__path__ = [ROOT]; sys.modules[ADDON] = pkg


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m


ap = load(f"{ADDON}.anking_pdf", "anking_pdf.py")
ap.HERE = addon
ap.STALL_SECONDS = 90          # a hang fails the test in 1.5 min, not 4

messages = []                  # (message, source) of every console message the page sent
_orig_console = ap._Page.javaScriptConsoleMessage


def _record(self, level, message, line, source):
    messages.append((message, source))
    return _orig_console(self, level, message, line, source)


ap._Page.javaScriptConsoleMessage = _record


def in_worker(fn, timeout=300):
    """Run fn on a worker thread (as the add-on does) while the main thread runs Qt. -> (result, error, seconds)"""
    res = {}

    def work():
        t = time.time()
        try:
            res["value"] = fn()
        except Exception as e:  # noqa: BLE001
            res["error"] = e
        res["t"] = time.time() - t

    th = threading.Thread(target=work, daemon=True)
    th.start()
    end = time.time() + timeout
    while th.is_alive() and time.time() < end:
        app.processEvents(); time.sleep(0.01)
    for _ in range(50):           # let stop() (deleteLater) run
        app.processEvents(); time.sleep(0.01)
    if th.is_alive():
        return None, TimeoutError(f"still reading after {timeout} s"), timeout
    return res.get("value"), res.get("error"), res.get("t", 0)


def words(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def most(found, wanted, allow_missing=1):
    """OCR is tolerant: all but allow_missing of the wanted words."""
    return len(set(wanted) - found) <= allow_missing


data = open(FIXTURE, "rb").read()


# ---------------------------------------------------------------- reading the fixture

print("== reading the lecture PDF on this computer (PDF.js + Tesseract)")
progress = []
items, err, secs = in_worker(lambda: ap.read_pdf(data, progress=progress.append))
print(f"     read in {secs:.1f} s")
check("the PDF is read without error", err is None and isinstance(items, list) and items, repr(err))
items = items or []
got = [(it["page"], it["label"], it["text"]) for it in items]
for g in got:
    print("     ", g)
check("slide 1: the title", got[:1] == [(1, "title", "Renal Physiology Lecture 4")], got[:1])
p2 = [g for g in got if g[0] == 2]
check("slide 2: the heading and both bullets (the wrapped one joined into one sentence)",
      p2[:3] == [(2, "section_header", "Diuretics"),
                 (2, "list_item", "Loop diuretics inhibit the Na-K-2Cl cotransporter and cause hypokalemia and "
                                  "metabolic alkalosis."),
                 (2, "list_item", "Thiazides act on the distal convoluted tubule.")], p2)
pics2 = [g[2] for g in p2 if g[1] == "picture"]
check("slide 2: OCR read the diagram (Proximal tubule, Loop of Henle, Furosemide blocks NKCC2 ...)",
      len(pics2) == 1 and most(words(pics2[0]), {"proximal", "tubule", "loop", "henle", "furosemide", "blocks",
                                                 "nkcc2", "thick", "ascending", "limb"}), pics2)
check("slide 2: the diagram comes after the bullets (it sits below them)",
      p2 and p2[-2][1] == "picture" and p2[-1] == (2, "page_footer", "2"), p2)
p3 = [g for g in got if g[0] == 3]
check("slide 3: heading and bullet", p3[:2] == [(3, "section_header", "Adverse effects"),
                                                (3, "list_item", "Know the classic adverse effect of each class.")], p3)
pics3 = [g[2] for g in p3 if g[1] == "picture"]
check("slide 3: OCR read the table pasted as a JPEG (Drug / Thiazides Hypercalcemia / Spironolactone Gynecomastia)",
      len(pics3) == 1 and most(words(pics3[0]), {"drug", "adverse", "effect", "thiazides", "hypercalcemia",
                                                 "spironolactone", "gynecomastia"}), pics3)
check("slide 3: the table's rows stay rows (Thiazides with Hypercalcemia, Spironolactone with Gynecomastia)",
      pics3 and re.search(r"thiazides\W+hypercalcemia", pics3[0].lower())
      and re.search(r"spironolactone\W+gynecomastia", pics3[0].lower()), pics3)
p4 = [g for g in got if g[0] == 4]
check("slide 4: heading, \"Not tested\" and the bullet below it", [g[2] for g in p4[:3]]
      == ["History of diuretics", "Not tested", "Mercurial diuretics were used in the 1920s."], p4)
check("slide 4: the noise photo gives no picture item", not any(g[1] == "picture" for g in p4), p4)
check("the MedSchool logo (on every slide) is nowhere", not any("medschool" in g[2].lower() for g in got), got)
check("page numbers are page_footer items", [g[2] for g in got if g[1] == "page_footer"] == ["1", "2", "3", "4"], got)
check("progress went page by page and told about the pictures",
      "page 4 of 4" in progress and any("reading picture" in p for p in progress), progress)
ready = [json.loads(m[len(ap.MESSAGE_PREFIX):]) for m, _ in messages if m.startswith(ap.MESSAGE_PREFIX + '{"kind":"ready"')]
check("the page said it was ready (SIMD core on this computer)", ready and ready[0].get("simd") is True, ready)
pages_msgs = [json.loads(m[len(ap.MESSAGE_PREFIX):]) for m, _ in messages
              if m.startswith(ap.MESSAGE_PREFIX + '{"kind":"page"')]
logo_ids = {p["id"] for msg in pages_msgs for p in msg["pictures"] if "MedSchool" in p["text"]}
check("the logo was found on all 4 slides as one picture (fingerprint), and read once",
      len(logo_ids) == 1 and sum(1 for msg in pages_msgs for p in msg["pictures"] if p["id"] in logo_ids) == 4
      and sum(1 for m, _ in messages if '"kind":"ocr"' in m) == 4, logo_ids)
check("all page messages came from the reader's own page",
      all(src.startswith(f"http://127.0.0.1:{port}/_addons/{ADDON}/") for m, src in messages
          if m.startswith(ap.MESSAGE_PREFIX)))
check("no Python errors in Qt's callbacks", not slot_errors, slot_errors)

print("== offline: nothing left this computer")
pattern = mw.addonManager._webExports[ADDON]
check("Chromium asked the (recording) proxy for nothing: no request to any other address", proxy_seen == [], proxy_seen)
check("Python tried no connection to any other address", blocked == [], blocked)
addon_reqs = [(p, c) for p, c in served if p.startswith(f"/_addons/{ADDON}/")]
others = [(p, c) for p, c in served if not p.startswith(f"/_addons/{ADDON}/") and p != "/favicon.ico"]
check("everything the page loaded came from Anki's web server, under the add-on's folder", served and not others,
      others)
check("only pdf_read.html and pdf_bundle/ files were asked for, and all were there (200)",
      all(re.fullmatch(rf"/_addons/{ADDON}/(pdf_read\.html|pdf_bundle/[A-Za-z0-9_.-]+)", p) and c == 200
          for p, c in addon_reqs), addon_reqs)
asked = {p.rsplit("/", 1)[-1] for p, _ in addon_reqs}
check("PDF.js, its worker, Tesseract, its worker, the SIMD core and the English model were loaded from the bundle",
      {"pdf_read.html", "pdf.min.mjs", "pdf.worker.min.mjs", "tesseract.min.js", "worker.min.js",
       "tesseract-core-simd-lstm.wasm.js", "eng.traineddata.gz"} <= asked, asked)
check("web exports: the reader's files were added next to head gestures' (not replacing them)",
      pattern != HG and all(re.fullmatch(pattern, p) for p in ("head_gestures.html", "head_gestures_bundle/x.mjs",
                                                              "pdf_read.html", "pdf_bundle/pdf.min.mjs"))
      and not re.fullmatch(pattern, "config.json"), pattern)

print("== anking_scope.read_pdf reads it through the same reader")
s = load(f"{ADDON}.anking_scope", "anking_scope.py")
real_cache_existed = os.path.exists(s.cache_dir())
scope_cache = os.path.join(tempfile.mkdtemp(), "user_files", "scope_cache")
s.cache_dir = lambda: scope_cache          # never the checkout's user_files/scope_cache
scope_progress = []
parsed, err, secs = in_worker(lambda: s.read_pdf(FIXTURE, scope_progress.append))
print(f"     read in {secs:.1f} s")
check("anking_scope.read_pdf reads the PDF on this computer", err is None and parsed, repr(err))
parsed = parsed or {"chunks": [], "labels": [], "items": [], "pages": 0}
check("4 pages, the same items as anking_pdf.read_pdf", parsed["pages"] == 4 and [(i["page"], i["label"])
      for i in parsed["items"]] == [(i["page"], i["label"]) for i in items], parsed["pages"])
check("the \"Not tested\" label is found on page 4", [p for p, _ in parsed["labels"]] == [4], parsed["labels"])
check("chunks carry their heading, the picture text included (OCR'd words reach matching)",
      parsed["chunks"] and any(c["heading"].endswith("Diuretics") and "furosemide" in c["text"].lower()
                               for c in parsed["chunks"])
      and any("gynecomastia" in c["text"].lower() for c in parsed["chunks"]), parsed["chunks"])
check("page 4's chunk is marked not assessed; slides 2 and 3 aren't",
      all(c["na"] for c in parsed["chunks"] if c["page"] == 4) and any(c["page"] == 4 for c in parsed["chunks"])
      and not any(c["na"] for c in parsed["chunks"] if c["page"] in (2, 3)), parsed["chunks"])
check("progress reached the window's callback", any("page" in p for p in scope_progress), scope_progress)
saved_name = hashlib.sha256(data).hexdigest() + ".json"
saved_files = sorted(os.listdir(scope_cache)) if os.path.isdir(scope_cache) else []
try:
    kept = json.load(open(os.path.join(scope_cache, saved_name), encoding="utf-8"))
except Exception:  # noqa: BLE001
    kept = {}
check("the reading is saved as one <sha256>.json (version 2, its items) in the cache folder",
      saved_files == [saved_name] and kept.get("version") == 2 and len(kept.get("items") or []) == len(parsed["items"]),
      saved_files)
check("... and the checkout's own user_files/scope_cache isn't touched",
      os.path.exists(os.path.join(ROOT, "user_files", "scope_cache")) == real_cache_existed)
n = len(served)
again, err, _ = in_worker(lambda: s.read_pdf(FIXTURE, None))
check("read again: loaded from the saved file, the page isn't even loaded",
      err is None and again["chunks"] == parsed["chunks"] and len(served) == n, (err, served[n:]))
s.clear_cache()
check("clear_cache() deletes the saved reading", not os.path.exists(scope_cache))

print("== old processors: Tesseract's plain (non-SIMD) core")
_orig_init = ap._Page.__init__


def _no_simd_init(self, parent, on_message):
    _orig_init(self, parent, on_message)
    script = QWebEngineScript()
    script.setSourceCode("WebAssembly.validate = () => false;")   # what a processor without SIMD reports
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    self.scripts().insert(script)


ap._Page.__init__ = _no_simd_init
messages.clear()
n = len(served)
plain, err, secs = in_worker(lambda: ap.read_pdf(data))
ap._Page.__init__ = _orig_init
print(f"     read in {secs:.1f} s")
ready = [json.loads(m[len(ap.MESSAGE_PREFIX):]) for m, _ in messages if m.startswith(ap.MESSAGE_PREFIX + '{"kind":"ready"')]
asked = {p.rsplit("/", 1)[-1] for p, _ in served[n:]}
check("without SIMD the page picks the plain core", ready and ready[0].get("simd") is False
      and "tesseract-core-lstm.wasm.js" in asked and "tesseract-core-simd-lstm.wasm.js" not in asked, (ready, asked))
plain_pics = [it["text"] for it in plain or [] if it["label"] == "picture" and it["page"] == 3]
check("... and still reads the table", err is None and len(plain_pics) == 1
      and most(words(plain_pics[0]), {"thiazides", "hypercalcemia", "spironolactone", "gynecomastia"}), (err, plain_pics))

print("== without OCR, errors, stalls")
n = len(served)
no_ocr, err, _ = in_worker(lambda: ap.read_pdf(data, ocr=False))
asked = {p.rsplit("/", 1)[-1] for p, _ in served[n:]}
check("ocr=False: the text, no picture items, no OCR core loaded", err is None and no_ocr
      and not any(it["label"] == "picture" for it in no_ocr)
      and [i for i in items if i["label"] != "picture"] == no_ocr
      and not any(a.startswith("tesseract-core") for a in asked), (err, asked))
_, err, _ = in_worker(lambda: ap.read_pdf(b"this is not a PDF at all"))
check("a file that isn't a PDF: PdfReadError saying it couldn't be read", isinstance(err, ap.PdfReadError)
      and "Couldn't read the PDF" in str(err), repr(err))
orig_url, orig_stall = ap.page_url, ap.STALL_SECONDS
ap.page_url = lambda: f"http://127.0.0.1:{port}/_addons/{ADDON}/pdf_bundle/stall.html"
ap.STALL_SECONDS = 3
_, err, secs = in_worker(lambda: ap.read_pdf(data), timeout=60)
ap.page_url, ap.STALL_SECONDS = orig_url, orig_stall
check("a page that stops answering: PdfReadError after STALL_SECONDS", isinstance(err, ap.PdfReadError)
      and "stopped answering" in str(err) and secs < 20, (repr(err), secs))
check("same origin only: messages from another address or port don't count",
      ap._same_origin(QUrl(f"http://127.0.0.1:{port}/_addons/{ADDON}/pdf_read.html"))
      and not ap._same_origin(QUrl(f"http://127.0.0.1:{port + 1}/_addons/{ADDON}/pdf_read.html"))
      and not ap._same_origin(QUrl("https://evil.example/pdf_read.html"))
      and not ap._same_origin(QUrl(f"file://{addon}/pdf_read.html")))
fake_page = ap._Page(None, lambda msg: got_msgs.append(msg))
got_msgs = []
fake_page.javaScriptConsoleMessage(0, ap.MESSAGE_PREFIX + '{"kind": "done"}', 1, "https://evil.example/x.html")
fake_page.javaScriptConsoleMessage(0, ap.MESSAGE_PREFIX + "{not json", 1, ap.page_url())
fake_page.javaScriptConsoleMessage(0, ap.MESSAGE_PREFIX + '{"kind": "done"}', 1, ap.page_url())
check("... a message from another address is ignored, a broken one doesn't stop the reading",
      got_msgs == [{"kind": "done"}], got_msgs)
fake_page.deleteLater()
ap.HERE = tempfile.mkdtemp()
_, err, _ = in_worker(lambda: ap.read_pdf(data))
ap.HERE = addon
check("a missing pdf_bundle/: PdfReadError asking to reinstall", isinstance(err, ap.PdfReadError)
      and "reinstall" in str(err), repr(err))
check("still nothing asked of any other address", proxy_seen == [] and blocked == [], (proxy_seen, blocked))
check("no Python errors in Qt's callbacks", not slot_errors, slot_errors)

server.shutdown()
print(f"\n{ok} passed, {fail} failed")
sys.stdout.flush()
os._exit(1 if fail else 0)   # skip Qt WebEngine's slow teardown
