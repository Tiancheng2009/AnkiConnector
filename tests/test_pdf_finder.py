"""AIConnector > Find AnKing cards for a PDF: the helpers, reading real PDFs with the bundled pypdf, and the real window
(Anki's Qt, no screen) against a real collection. Needs `pip install anki aqt==<Anki version>` and, on Linux, libegl1.
Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import hashlib, http.server, importlib.util, json, math, sys, tempfile, threading, time, traceback, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from pdf_maker import make_pdf
sys.path.pop(0)
import aqt
from anki.collection import Collection
from aqt.qt import (QApplication, QDialog, QLabel, QListWidget, QMainWindow, QObject, QPushButton, QTableWidget,
                    QTimer, Qt, pyqtSignal)

app = QApplication.instance() or QApplication(["test"])
slot_errors = []
def _hook(kind, err, tb):  # errors inside Qt slots are swallowed by Qt; record them, and show them
    slot_errors.append(f"{kind.__name__}: {err}"); traceback.print_exception(kind, err, tb)
sys.excepthook = _hook

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

pypdf_before = "pypdf" in sys.modules
path_before = list(sys.path)
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.pdf_finder", os.path.join(ROOT, "pdf_finder.py"))
pf = importlib.util.module_from_spec(spec); sys.modules[spec.name] = pf; spec.loader.exec_module(pf)
af = sys.modules["claude_anki_mcp.anking_finder"]
cache_mod = sys.modules["claude_anki_mcp.anking_cache"]
sb = sys.modules["claude_anki_mcp.sapbert"]
tmp = tempfile.mkdtemp()
cache_mod.PATH = os.path.join(tmp, "anking_matches.json")  # not the repo's user_files

print("== helpers")
check("AnKing's Step 1 tags count", pf.is_step1_tagged("#AK_Step1_v12::#B&B::Cardio::Pharm other")
      and pf.is_step1_tagged(["step1"]) and pf.is_step1_tagged("Step_1::Renal") and pf.is_step1_tagged("USMLE_Step-1"))
check("other tags don't", not pf.is_step1_tagged("#AK_Step2_v12::Cardio") and not pf.is_step1_tagged("")
      and not pf.is_step1_tagged("step10 Step12::x") and not pf.is_step1_tagged("#AK_Step3"))
check("subdeck named after the PDF file", pf.subdeck_name("/home/me/Lectures/Cardio lecture 3.pdf") == "Cardio lecture 3")
check("subdeck name can't nest deeper or be empty", pf.subdeck_name("a::b.pdf") == "a - b" and pf.subdeck_name(".pdf") == "PDF"
      and pf.subdeck_name('"::".pdf') == "PDF" and len(pf.subdeck_name("x" * 300 + ".pdf")) == 80)

pages = ["Pharmacology Block 2\nBeta blockers decrease heart rate and contractility, which lowers oxygen de-\nmand in angina.\n1",
         "Pharmacology Block 2\n• Fig. 3\n• Propranolol is a nonselective beta blocker used for essential tremor and migraine.\n"
         "• Metoprolol is beta-1 selective.\n2",
         "Pharmacology Block 2\n" + "Warfarin inhibits vitamin K epoxide reductase. " * 12 + "\nPage 3 of 3"]
ps = pf.passages(pages)
texts = [p["text"] for p in ps]
check("headers that repeat on most pages, and page numbers, are left out",
      not any("Pharmacology Block 2" in t for t in texts) and not any(t.endswith((" 1", " 2", "of 3")) for t in texts))
check("a sentence broken across lines (and a hyphenated word) is put back together",
      texts[0] == "Beta blockers decrease heart rate and contractility, which lowers oxygen demand in angina.")
check("bullets become passages; a short bullet is joined to the next, a label alone is dropped",
      "Propranolol is a nonselective beta blocker used for essential tremor and migraine." in texts[1]
      and not any(t == "Fig. 3" for t in texts) and any("Metoprolol is beta-1 selective." in t for t in texts))
check("each passage remembers its page", [p["page"] for p in ps][:2] == [1, 2] and ps[-1]["page"] == 3)
check("long text is cut into card-sized passages", all(len(t) <= pf.MAX_CHARS for t in texts)
      and sum("Warfarin" in t for t in texts) >= 2)
check("a passage shows its page", pf.passage_label(ps[0]).startswith("p. 1: Beta blockers"))
check("empty pages give no passages", pf.passages(["", "  \n 3 \n"]) == [])
check("summary for a PDF without text points to OCR", "OCR" in pf.summary_text([], "scan.pdf", 4, 0, 0, 0))
check("summary names the best systems and counts passages", pf.summary_text([("Cardio", 2)], "x", 3, 5, 3, 2) ==
      "Best fitting AnKing systems: Cardio (2 passages).\n2 of 5 passages (3 pages) matched 2 Step 1 AnKing notes in "
      "your AnKing deck; 3 had no close match.")
req = pf.ai_request("Cardio lecture 3", 4)
check("the AI request names the PDF and the tools, and carries no PDF text", '"Cardio lecture 3"' in req
      and "anking_matches tool" in req and "anking_matches_prune" in req and "done=true" in req)
check("copy has a header and no stray tabs", pf.results_tsv([("p. 1: a\tb", "c", "0.50", "Renal", "x")]).splitlines()
      == ["PDF passage\tBest AnKing match\tScore\tSystem\tAI check", "p. 1: a b\tc\t0.50\tRenal\tx"])

print("== reading a real PDF")
lecture = [["Cardio and Renal review", "Digoxin inhibits the Na+/K+ ATPase in cardiac myocytes, which",
            "increases intracellular calcium.", "1"],
           ["Cardio and Renal review", "Nephrotic syndrome in children is most commonly due to minimal change disease.", "2"],
           ["Cardio and Renal review", "Lithium can cause nephrogenic diabetes insipidus.",
            "The best way to pick a study schedule is to ask a friend.", "3"]]
pdf = make_pdf(os.path.join(tmp, "Cardio lecture 3.pdf"), lecture)
read = pf.read_pdf(pdf)
check("every page's text is read", len(read) == 3 and "minimal change disease" in read[1])
check("the bundled pypdf was used without leaving the bundle on sys.path",
      pypdf_before or sys.modules["pypdf"].__file__.startswith(os.path.join(ROOT, "pdf_bundle")))
check("sys.path unchanged", sys.path == path_before)
lecture_passages = pf.passages(read)
check("one passage per idea in the lecture", [p["text"] for p in lecture_passages] == [
      "Digoxin inhibits the Na+/K+ ATPase in cardiac myocytes, which increases intracellular calcium.",
      "Nephrotic syndrome in children is most commonly due to minimal change disease.",
      "Lithium can cause nephrogenic diabetes insipidus.",
      "The best way to pick a study schedule is to ask a friend."])
try:
    pf.read_pdf(os.path.join(tmp, "missing.pdf")); missing = False
except OSError:
    missing = True
check("a missing file is an error", missing)
scanned = make_pdf(os.path.join(tmp, "scan.pdf"), [[], []])
check("a PDF with no text gives empty pages", pf.passages(pf.read_pdf(scanned)) == [])

print("== SapBERT (the service is a local fake)")
check("the add-on's own embedding settings default to Hugging Face's SapBERT",
      "SapBERT-from-PubMedBERT-fulltext" in sb.endpoint() and sb.endpoint().startswith("https://"))
check("a flat vector is used as is; per-token vectors give the [CLS] (first) one",
      sb.cls_vector([1, 2]) == [1.0, 2.0] and sb.cls_vector([[1, 2], [9, 9]]) == [1.0, 2.0]
      and sb.cls_vector([[[3, 4], [9, 9]]]) == [3.0, 4.0])
check("cosine similarity", abs(sb.cosine([1, 0], [1, 1]) - math.sqrt(0.5)) < 1e-9 and sb.cosine([0, 0], [1, 1]) == 0.0)
served = []
class FakeService(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        served.append(body["inputs"])
        out = [[[float(len(t)), 1.0], [0.0, 0.0]] for t in body["inputs"]]   # token-level, [CLS] first
        data = json.dumps(out).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def log_message(self, *a): pass
server = http.server.HTTPServer(("127.0.0.1", 0), FakeService)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_address[1]}/"
sb.endpoint = lambda: url
sb._cache.clear()
vecs = sb.embed(["ab", "abcd", "ab"])
check("embed sends the texts to the service and returns each one's [CLS] vector",
      vecs == [[2.0, 1.0], [4.0, 1.0], [2.0, 1.0]] and served == [["ab", "abcd"]])
sb.embed(["ab", "abcd"])
check("texts already embedded aren't sent again", len(served) == 1)
check("the service being reachable passes the connection check", sb.require_online() is None)
server.shutdown(); server.server_close()
sb._cache.clear()
try:
    sb.require_online(); down = None
except sb.OfflineError as e:
    down = e
check("no connection: the check raises OfflineError", isinstance(down, sb.OfflineError))
try:
    sb.embed(["anything"]); down = None
except sb.OfflineError as e:
    down = e
check("no connection: embedding raises OfflineError", isinstance(down, sb.OfflineError))
r = pf.rerank([{"matches": [{"note_id": 1, "score": 0.9}, {"note_id": 2, "score": 0.5}, {"note_id": 3, "score": 0.4}]}],
              [[1.0, 0.0]], {1: [0.0, 1.0], 2: [1.0, 0.0]})
check("rerank re-scores with the cosine, best first, and drops notes without a vector",
      [(m["note_id"], m["score"]) for m in r[0]["matches"]] == [(2, 1.0), (1, 0.0)])

def fake_embed(texts, progress=None):
    """Offline stand-in for SapBERT: texts that share words (5+ letters) point the same way."""
    out = []
    for t in texts:
        v = [0.0] * 64
        for w in set(x for x in "".join(c if c.isalpha() else " " for c in t.lower()).split() if len(x) > 4):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1.0
        out.append(v)
    if progress:
        progress(len(texts), len(texts))
    return out
sb.embed = fake_embed
pf.SAPBERT_MIN = 0.2
online = {"up": True}
def fake_online():
    if not online["up"]:
        raise sb.OfflineError("no Wi-Fi")
sb.require_online = fake_online

print("== the window")
found = af.find_matches([p["text"] for p in lecture_passages], None)
best = [r["matches"][0]["note_id"] if r["matches"] else None for r in found["results"]]
check("the matcher finds the three medical passages", all(best[:3]))
col = Collection(os.path.join(tmp, "c.anki2"))
cloze = col.models.by_name("Cloze")
ak = col.decks.id("AnKing Step Deck")
def add_anking(text, nid, tags, deck=ak):
    n = col.new_note(cloze); n["Text"] = text; n.tags = tags; col.add_note(n, deck)
    col.db.execute("update notes set id=? where id=?", nid, n.id)
    col.db.execute("update cards set nid=? where nid=?", nid, n.id)
STEP1 = ["#AK_Step1_v12::#B&B::Renal"]
add_anking("{{c1::Minimal change disease}} is the top cause of nephrotic syndrome in kids", best[1], STEP1)
add_anking("{{c1::Lithium}} causes {{c2::nephrogenic DI}}", best[2], STEP1)
# The digoxin match is in the AnKing deck but only tagged for Step 2: it must not count.
add_anking("{{c1::Digoxin}} (Step 2 only)", best[0], ["#AK_Step2_v12::Cardio"])
mine = col.decks.id("My notes")
n = col.new_note(cloze); n["Text"] = "{{c1::My own}} card"; col.add_note(n, mine)
notes_before = col.note_count()


class Invoker(QObject):
    call = pyqtSignal(object)
    def __init__(self):
        super().__init__(); self.call.connect(lambda f: f())
invoker = Invoker()
mw = QMainWindow(); mw.col = col
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f))
def _timer(delay, func, repeat, *args, **kwargs):  # what tooltip() uses
    t = QTimer(app); t.setSingleShot(not repeat); t.timeout.connect(func); t.start(delay); return t
mw.progress = types.SimpleNamespace(timer=_timer)
aqt.mw = mw
requests = []
ai_plan = {"remove": set(), "answer": True}
def ai_check(remove_anking=()):
    """Stand-in for ChatGPT/Claude: read the cache, remove the pairs whose AnKing note is in remove_anking, finish."""
    cache = cache_mod.load(col.path)
    seen["ai_saw"] = cache_mod.view(cache)
    cache_mod.prune(cache, [p["pair"] for p in cache["pairs"] if p["anking_note"]["note_id"] in remove_anking], done=True)
    cache_mod.save(cache)
def fake_ai(text, on_done):
    requests.append(text)
    on_done(True, "")
    if ai_plan["answer"]:
        QTimer.singleShot(800, lambda: ai_check(ai_plan["remove"]))
    return True
pf._ask_ai = fake_ai
pf._ai_name = lambda: "Claude"
opened = []
aqt.dialogs = types.SimpleNamespace(open=lambda name, parent, **kw: opened.append((name, kw)))
asked = []

def pump(until, seconds=20):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.processEvents(); time.sleep(0.02)

seen = {}
def drive(path, answer=True, remove=(), tick=None):
    ai_plan["remove"] = set(remove)
    def go():
        d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
        labels = lambda: " ".join(l.text() for l in d.findChildren(QLabel))
        try:
            table, hints = d.findChild(QTableWidget), d.findChild(QListWidget)
            buttons = {b.text(): b for b in d.findChildren(QPushButton)}
            seen["title"] = d.windowTitle()
            seen["target"] = labels()
            pump(lambda: hints.isEnabled())
            seen["find_before_pdf"] = buttons["Find matches"].isEnabled()
            seen["move_hidden"] = buttons["Move to subdeck"].isHidden()
            pf.choose_pdf = lambda: path
            buttons["Choose PDF..."].click()
            pump(lambda: "to match" in labels() or "No text found" in labels() or "Couldn't read" in labels())
            seen["picked"] = labels()
            if not buttons["Find matches"].isEnabled():
                return
            if tick:
                for i in range(hints.count()):
                    if hints.item(i).data(Qt.ItemDataRole.UserRole) == tick:
                        hints.item(i).setCheckState(Qt.CheckState.Checked)
            buttons["Find matches"].click()
            pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
            seen["rows"] = [[table.item(r, c).text() for c in range(5)] for r in range(table.rowCount())]
            seen["find_headline"] = labels()
            seen["move_before"] = (not buttons["Move to subdeck"].isHidden(), buttons["Move to subdeck"].isEnabled())
            buttons["Show in Browser"].click()
            buttons["Copy results"].click()
            seen["clip"] = QApplication.clipboard().text()
            pump(lambda: "The AI checked the matches" in labels(), 15)
            seen["reload_headline"] = labels()
            seen["reload_rows"] = [[table.item(r, c).text() for c in range(5)] for r in range(table.rowCount())]
            seen["move_enabled"] = buttons["Move to subdeck"].isEnabled()
            pf.ask_move = lambda text: (asked.append(text), answer)[1]
            buttons["Move to subdeck"].click()
            seen["move_headline"] = labels()
            seen["move_after"] = buttons["Move to subdeck"].isEnabled()
        finally:
            d.accept()
    QTimer.singleShot(50, go)
    pf.show_window()

def deck_of(nid):
    return sorted({col.decks.name(col.get_card(c).did) for c in col.get_note(nid).card_ids()})

drive(pdf, answer=False)
check("window title", seen["title"] == "AIConnector: Find AnKing cards for a PDF")
check("it says it matches to the AnKing deck's Step 1 notes",
      "Matching to: <b>AnKing Step Deck</b> (Step 1 tagged notes only)" in seen["target"])
check("Find matches is off until a PDF is chosen; Move is hidden", seen["find_before_pdf"] is False and seen["move_hidden"])
check("after choosing, it says how many pages and passages, and the subdeck it'll use",
      "3 pages, 4 passages to match" in seen["picked"] and '"Cardio lecture 3" under the AnKing deck' in seen["picked"])
check("one row per passage, with its page", len(seen["rows"]) == 4 and seen["rows"][1][0].startswith("p. 2: Nephrotic"))
check("Step 1 tagged matches in the AnKing deck are shown", seen["rows"][1][1].startswith("Minimal change disease")
      and seen["rows"][2][1].startswith("Lithium causes"))
check("a match without a Step 1 tag doesn't count", seen["rows"][0][1] == "No close Step 1 match"
      and seen["rows"][3][1] == "No close Step 1 match")
check("headline counts passages and Step 1 notes", "2 of 4 passages (3 pages) matched 2 Step 1 AnKing notes" in seen["find_headline"])
check("Move shows up but stays off until the AI check", seen["move_before"] == (True, False))
check("the AI is asked for you", "Asking Claude in the AI sidebar to check the 2 match pairs" in seen["find_headline"]
      and requests and '"Cardio lecture 3"' in requests[-1] and "minimal change" not in requests[-1].lower())
check("the AI sees page-labelled passages through the same cache tools", seen["ai_saw"]["your_deck"] == "Cardio lecture 3"
      and [i["your_note"][:5] for i in seen["ai_saw"]["items"]] == ["p. 2:", "p. 3:"])
check("the saved cache is marked as coming from a PDF", cache_mod.load(col.path).get("source") == "pdf")
check("Show in Browser opens the Step 1 matches", opened and sorted(col.find_notes(opened[-1][1]["search"][0])) == sorted(best[1:3]))
check("Copy results gives a table", seen["clip"].startswith("PDF passage\tBest AnKing match") and len(seen["clip"].splitlines()) == 5)
check("once the AI is done, the window reloads by itself and Move turns on",
      "kept 2 of 2 pairs" in seen["reload_headline"] and seen["move_enabled"])
check("it asks first, naming the subdeck after the PDF", asked and 'into "AnKing Step Deck::Cardio lecture 3"?' in asked[-1])
check("answering No moves nothing", deck_of(best[1]) == ["AnKing Step Deck"]
      and col.decks.id_for_name("AnKing Step Deck::Cardio lecture 3") is None)
check("matching never changed the collection", col.note_count() == notes_before)

drive(pdf, answer=True, remove={best[2]})
check("Yes moves the kept matches into the PDF's subdeck", deck_of(best[1]) == ["AnKing Step Deck::Cardio lecture 3"])
check("a match the AI removed stays where it is", deck_of(best[2]) == ["AnKing Step Deck"]
      and any(r[4] == "Not the same concept" for r in seen["reload_rows"]))
check("the Step 2 only note is never moved", deck_of(best[0]) == ["AnKing Step Deck"])
check("the window says what moved", "Moved 1 card into AnKing Step Deck::Cardio lecture 3" in seen["move_headline"]
      and seen["move_after"] is False)
check("one Edit > Undo step", col.undo_status().undo == pf.UNDO_LABEL)
check("your own decks are never touched", {col.decks.name(c.did) for c in
      (col.get_card(cid) for cid in col.find_cards('"deck:My notes"'))} == {"My notes"})
col.undo()
check("undo puts the cards back", deck_of(best[1]) == ["AnKing Step Deck"])
pf.ask_move = None

print("== no Wi-Fi")
online["up"] = False
cache_before = cache_mod.load(col.path)
requests.clear()
def drive_offline(path):
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    labels = lambda: " ".join(l.text() for l in d.findChildren(QLabel))
    try:
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        table = d.findChild(QTableWidget)
        pump(lambda: "needs an internet connection" in labels())
        seen["offline_open"] = labels()
        pf.choose_pdf = lambda: path
        buttons["Choose PDF..."].click()
        pump(lambda: "to match" in labels())
        pump(lambda: buttons["Find matches"].isEnabled())
        buttons["Find matches"].click()
        pump(lambda: "Connect to Wi-Fi" in labels() and buttons["Find matches"].isEnabled(), 10)
        seen["offline_find"] = labels()
        seen["offline_rows"] = table.rowCount()
    finally:
        d.accept()
QTimer.singleShot(50, lambda: drive_offline(pdf))
pf.show_window()
check("opening the window offline says matching needs internet", "needs an internet connection" in seen["offline_open"])
check("Find matches offline stops with a Wi-Fi message and no results", "Connect to Wi-Fi" in seen["offline_find"]
      and "no Wi-Fi" in seen["offline_find"] and seen["offline_rows"] == 0)
check("offline, the AI isn't asked and the saved matches are untouched", not requests and cache_mod.load(col.path) == cache_before)
online["up"] = True

print("== a scanned PDF, and a broken one")
drive(scanned)
check("no text: it says so and points to OCR, Find matches stays off", "No text found" in seen["picked"] and "OCR" in seen["picked"])
broken = os.path.join(tmp, "broken.pdf")
with open(broken, "wb") as f:
    f.write(b"%PDF-1.4 not really")
drive(broken)
check("a broken PDF says it couldn't be read, without crashing", "Couldn't read the PDF" in seen["picked"]
      or "No text found" in seen["picked"])

print("== matches saved by Find matching AnKing cards (a deck) aren't reloaded here")
deck_cache = cache_mod.build("Pharm", col.path, [{"your_note": {"note_id": 1, "text": "x"},
                                                  "anking": [{"note_id": best[1], "text": "y", "score": 0.5, "system": "Renal"}]}])
cache_mod.save(deck_cache)
def drive_reload():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        seen["reload_on"] = {b.text(): b for b in d.findChildren(QPushButton)}["Reload"].isEnabled()
    finally:
        d.accept()
QTimer.singleShot(50, drive_reload)
pf.show_window()
check("Reload stays off for a deck's matches", seen["reload_on"] is False)

check("sys.path unchanged after everything", sys.path == path_before)
check("no errors inside the window", not slot_errors)
for e in slot_errors:
    print("   ", e)
col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
