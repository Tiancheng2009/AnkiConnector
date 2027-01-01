"""Find matching AnKing cards: "Cram picks" (anking_finder.py cram_picks / cram_text and the window's "cram" button),
and the offline matcher's quality on two judged first-year decks (scripts/eval_anking_offline.py, which drives
anking_bundle/anking_match.py and the concept check).

1. The pure helpers: one pick per card of yours, its surest movable match (online engine "sapbert": only from
   CRAM_MIN_CHANCE up, stopping at the first match below it; offline: the first in per_card); a match that can't move
   gives way to the next; a match already in the target subdeck (done) covers the card with no pick; your notes kept
   unsuspended (green) get no pick; the headline line.
2. The real window (Anki's Qt, no screen) against a real collection, SapBERT stood in for: the button is hidden until
   results are shown, clicking it selects one match per card and adds the Cram picks line to the headline, clicking a
   match afterwards clears the line, and Move to subdeck after it moves only the picked notes (then the button is off).
3. scripts/eval_anking_offline.py still runs and reports no duplicate matches and at least the coverage it had when
   Cram picks was added, so a change to the index (anking_bundle/anking_match.py) or the offline thresholds that makes
   matching worse is caught. AnKingIndex.match_cards never returns one note twice for a card.

Needs `pip install anki aqt==<Anki version>` and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util, re, subprocess, sys, tempfile, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from anki.collection import Collection
from aqt.qt import QApplication, QComboBox, QDialog, QLabel, QMainWindow, QObject, QPushButton, QTableWidget, QTimer, \
    Qt, pyqtSignal

app = QApplication.instance() or QApplication(["test"])
ok = fail = 0
def check(label, cond, extra=""):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or extra == "" else f"  [{extra}]"))

def pump(until, seconds=20):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.processEvents(); time.sleep(0.01)
    return until()

pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.anking_finder", os.path.join(ROOT, "anking_finder.py"))
af = importlib.util.module_from_spec(spec); sys.modules[spec.name] = af; spec.loader.exec_module(af)
real_load_index = af.load_index

# ---------------------------------------------------------------------------------------------------------------------
print("== cram_picks / cram_text (pure)")

def found_of(per_card, scores=None, engine=None):
    """A found dict: per_card = [[note ids, best first], ...]; scores = [{note: match chance}, ...] for each card."""
    scores = scores or [{} for _ in per_card]
    out = {"selection": {"per_card": per_card},
           "results": [{"matches": [{"note_id": n, "score": s} for n, s in sc.items()]} for sc in scores]}
    if engine:
        out["engine"] = engine
    return out

check("CRAM_MIN_CHANCE is 0.50 and CRAM_TIP says how it picks",
      af.CRAM_MIN_CHANCE == 0.50 and "0.50" in af.CRAM_TIP and "one AnKing match per card" in af.CRAM_TIP
      and "Nothing moves until Move to subdeck" in af.CRAM_TIP)

# Offline: the first movable note of each card, whatever its score (there is none).
off = found_of([[1, 2], [3], [], [4, 5]])
check("offline: each card's first match is picked", af.cram_picks(off, {1, 2, 3, 4, 5}) == ({1, 3, 4}, 3))
check("offline: a match that can't move gives way to the card's next one",
      af.cram_picks(off, {2, 3, 5}) == ({2, 3, 5}, 3))
check("offline: a card none of whose matches can move gets no pick and isn't covered",
      af.cram_picks(off, {3}) == ({3}, 1))
check("offline: nothing movable, nothing picked", af.cram_picks(off, set()) == (set(), 0))
check("offline: no cards at all", af.cram_picks(found_of([]), {1}) == (set(), 0))
check("one note per card at most (never the card's second match too)",
      len(af.cram_picks(found_of([[1, 2, 3]]), {1, 2, 3})[0]) == 1)
check("a match already in the target subdeck covers the card with nothing to select",
      af.cram_picks(off, {1, 2, 3, 4, 5}, done={1}) == ({3, 4}, 3))
check("... even when it can't move (in done, not movable)", af.cram_picks(off, {2, 3, 4}, done={1}) == ({3, 4}, 3))
check("... but only when it is the card's surest: a later match in done doesn't stop the first being picked",
      af.cram_picks(off, {1, 2, 3, 4, 5}, done={2}) == ({1, 3, 4}, 3))
check("your notes kept unsuspended (green) get no pick and aren't counted",
      af.cram_picks(off, {1, 2, 3, 4, 5}, mine=[101, 102, 103, 104], keep={101, 104}) == ({3}, 1))
check("keep without mine changes nothing", af.cram_picks(off, {1, 2, 3, 4, 5}, keep={101}) == ({1, 3, 4}, 3))
check("a shorter mine list leaves the cards past it alone",
      af.cram_picks(off, {1, 2, 3, 4, 5}, mine=[101], keep={101}) == ({3, 4}, 2))
check("a note matched by two cards is picked once but covers both",
      af.cram_picks(found_of([[7], [7]]), {7}) == ({7}, 2))
check("the offline engine ignores match chances (scores below the cut still picked)",
      af.cram_picks(found_of([[1]], [{1: 0.01}], engine="offline"), {1}) == ({1}, 1))

# Online (engine "sapbert"): a pick needs match chance >= min_chance; the rest are less sure still, so stop there.
on = found_of([[1, 2], [3, 4], [5], [6, 7]],
              [{1: 0.90, 2: 0.70}, {3: 0.40, 4: 0.80}, {5: 0.50}, {6: 0.60, 7: 0.55}], engine="sapbert")
check("online: the best match from CRAM_MIN_CHANCE up is picked; exactly 0.50 counts",
      af.cram_picks(on, {1, 2, 3, 4, 5, 6, 7}) == ({1, 5, 6}, 3))
check("online: a best match below the threshold stops the card (no falling through to a later one)",
      3 not in af.cram_picks(on, {1, 2, 3, 4, 5, 6, 7})[0] and 4 not in af.cram_picks(on, {1, 2, 3, 4, 5, 6, 7})[0])
check("online: a match that can't move gives way to the next one that is still sure enough",
      af.cram_picks(on, {2, 7}) == ({2, 7}, 2))
check("online: ... but not to one below the threshold",
      af.cram_picks(found_of([[1, 2]], [{1: 0.9, 2: 0.3}], engine="sapbert"), {2}) == (set(), 0))
check("online: min_chance can be changed", af.cram_picks(on, {1, 2, 3, 4, 5, 6, 7}, min_chance=0.3) == ({1, 3, 5, 6}, 4)
      and af.cram_picks(on, {1, 2, 3, 4, 5, 6, 7}, min_chance=0.95) == (set(), 0))
check("online: a match with no score counts as chance 0 (not picked)",
      af.cram_picks(found_of([[1]], [{1: None}], engine="sapbert"), {1}) == (set(), 0))
check("online: a match in done below the threshold doesn't cover the card",
      af.cram_picks(found_of([[1]], [{1: 0.2}], engine="sapbert"), set(), done={1}) == (set(), 0))
check("online: a sure match in done covers the card", af.cram_picks(on, {3, 4, 5}, done={1, 6}) == ({5}, 3))

line = af.cram_text(2, 3, 6, True)
check("cram_text online", line == "Cram picks: 2 AnKing notes selected, one per card (match chance 0.50 or more), "
      "covering 3 of your 6 cards. The other 3 are left as they are.", line)
line = af.cram_text(1, 1, 1, False)
check("cram_text offline, singular", line == "Cram picks: 1 AnKing note selected, one per card (its best concept "
      "match), covering 1 of your 1 cards. The other 0 are left as they are.", line)
check("cram_text with nothing picked", af.cram_text(0, 0, 4, True).startswith("Cram picks: 0 AnKing notes selected")
      and "The other 4 are left as they are" in af.cram_text(0, 0, 4, True))

# ---------------------------------------------------------------------------------------------------------------------
print("== the window: the Cram picks button")
tmp = tempfile.mkdtemp()
af.SNAPSHOT_FILE = os.path.join(tmp, "user_files", "anking_last_move.json")
af.KEEP_FILE = os.path.join(tmp, "user_files", "anking_keep_unsuspended.json")   # never the real user_files

col = Collection(os.path.join(tempfile.mkdtemp(), "c.anki2"))
basic = col.models.by_name("Basic")
top, mine_deck = col.decks.id("AnKing Step Deck"), col.decks.id("Mine")
target = col.decks.id("AnKing Step Deck::Mine")
def add(deck, front):
    n = col.new_note(basic); n["Front"] = front; n["Back"] = "b"; col.add_note(n, deck); return n.id
A, B, C, D = (add(top, f"AnKing {x}") for x in "ABCD")
E = add(target, "AnKing E")                    # already in the target subdeck
F, G = add(top, "AnKing F"), add(top, "AnKing G")
M0 = add(mine_deck, "mine zero")      # A 0.90, B 0.60: A picked
M1 = add(mine_deck, "mine one")       # C 0.40: below 0.50, no pick
M2 = add(mine_deck, "mine two")       # D 0.80: D picked
M3 = add(mine_deck, "mine three")     # no match
M4 = add(mine_deck, "mine four")      # E 0.95 (already in the subdeck), F 0.70: covered, F not picked
M5 = add(mine_deck, "mine five")      # G 0.90, but kept unsuspended (green): no pick
cids = lambda n: list(col.get_note(n).card_ids())
queue = lambda c: col.get_card(c).queue
deck_of = lambda n: {col.decks.name(col.get_card(c).did) for c in cids(n)}
NAMES = {A: "AnKing A", B: "AnKing B", C: "AnKing C", D: "AnKing D", E: "AnKing E", F: "AnKing F", G: "AnKing G"}

MATCHES = {"mine zero": [(A, 0.90), (B, 0.60)], "mine one": [(C, 0.40)], "mine two": [(D, 0.80)], "mine three": [],
           "mine four": [(E, 0.95), (F, 0.70)], "mine five": [(G, 0.90)]}
SYSTEM = {A: "Cardio", B: "Renal", C: "Endocrine", D: "Pulm", E: "Heme", F: "Neuro", G: "GI"}

def fake_sapbert(texts, lookup, service, progress=None, min_score=None, **kw):
    res = []
    for t in texts:
        row = next((v for k, v in MATCHES.items() if k in t), [])
        res.append({"matches": [{"note_id": n, "score": s, "system": SYSTEM[n]} for n, s in row]})
    return af.reselect({"results": res, "concept_scores": {}, "concept_dropped": 0, "concept_unmatched": [],
                        "engine": "sapbert", "seconds": 1}, min_score)
af.sapbert_matches = fake_sapbert
af._sapbert_service = lambda: (lambda: ("https://sapbert.example", "k"))
af._anking_all = lambda c, ids: dict(NAMES)
af.load_index = lambda: None

class Invoker(QObject):
    call = pyqtSignal(object)
    def __init__(self):
        super().__init__(); self.call.connect(lambda f: f())
invoker = Invoker()
mw = QMainWindow(); mw.col = col; aqt.mw = mw
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f))
def _timer(delay, func, repeat, *a, **k):
    t = QTimer(app); t.setSingleShot(not repeat); t.timeout.connect(func); t.start(delay); return t
mw.progress = types.SimpleNamespace(timer=_timer)

PICKED = {tuple(af.PICK_GREEN) + (255,), tuple(af.PICK_PURPLE) + (255,)}
def rgba(brush):
    return None if brush.style() == Qt.BrushStyle.NoBrush else brush.color().getRgb()

def selected(table):
    """The AnKing notes whose match cells are painted selected."""
    by_text = {v: k for k, v in NAMES.items()}
    return {by_text[table.item(r, 1).text()] for r in range(table.rowCount())
            if table.item(r, 1).text() in by_text and rgba(table.item(r, 1).background()) in PICKED}

def headline(d):
    return "\n".join(l.text() for l in d.findChildren(QLabel))

def open_window():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    return d, d.findChild(QTableWidget), {b.text(): b for b in d.findChildren(QPushButton)}

def find(d, table, buttons):
    d.findChild(QComboBox).setCurrentText("Mine")
    pump(lambda: buttons["Find matches"].isEnabled())
    buttons["Find matches"].click()
    pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)

def row_of(table, anking_text):
    return next(r for r in range(table.rowCount()) if table.item(r, 1).text() == anking_text)

# M5 is kept unsuspended (green), as if clicked in an earlier window.
af.save_keep(col, {M5})

seen = {}
EXPECTED_LINE = af.cram_text(2, 3, 6, True)   # A and D picked; M0, M2 and M4 (E already there) covered, of 6 notes

def window_one():
    d = None
    try:
        d, table, buttons = open_window()
        cram = d.findChild(QPushButton, "cram")
        seen["cram_exists"] = cram is not None and cram.text() == "Cram picks" and cram.toolTip() == af.CRAM_TIP
        seen["hidden_before"] = cram is not None and not cram.isVisible()
        find(d, table, buttons)
        seen["shown_after"] = cram.isVisible() and cram.isEnabled()
        seen["selected_before"] = selected(table)
        seen["line_before"] = "Cram picks:" in headline(d)
        cram.click(); app.processEvents()
        seen["selected_cram"] = selected(table)
        seen["headline_cram"] = headline(d)
        seen["queues_unmoved"] = [queue(c) for n in (M0, M1, M2, M3, M4, M5) for c in cids(n)]
        seen["decks_unmoved"] = [deck_of(n) for n in (A, B, D)]
        cram.click(); app.processEvents()            # clicking again gives the same selection
        seen["selected_again"] = selected(table)
        table.cellClicked.emit(row_of(table, "AnKing B"), 1); app.processEvents()   # the user changes it
        seen["selected_click"] = selected(table)
        seen["headline_click"] = headline(d)
        # Selecting by hand first, then Cram picks: the hand picks are replaced.
        table.cellClicked.emit(row_of(table, "AnKing F"), 1); app.processEvents()
        cram.click(); app.processEvents()
        seen["selected_replace"] = selected(table)
    finally:
        if d is not None:
            d.accept()

def window_two():
    d = None
    try:
        d, table, buttons = open_window()
        cram = d.findChild(QPushButton, "cram")
        find(d, table, buttons)
        cram.click(); app.processEvents()
        seen["selected2"] = selected(table)
        asked = []
        af.ask_move = lambda text: (asked.append(text), True)[1]
        buttons["Move to subdeck"].click(); app.processEvents()
        af.ask_move = None
        seen["asked"] = bool(asked)
        seen["cram_after_move"] = cram.isEnabled()
        seen["done_text"] = headline(d)
    finally:
        if d is not None:
            d.accept()

QTimer.singleShot(50, window_one)
af.show_window()
check("the window has a Cram picks button (objectName cram) with CRAM_TIP", seen.get("cram_exists") is True)
check("it is hidden before Find matches", seen.get("hidden_before") is True)
check("it shows up (enabled) with the results", seen.get("shown_after") is True)
check("nothing starts selected and the headline has no Cram picks line",
      seen.get("selected_before") == set() and seen.get("line_before") is False, seen.get("selected_before"))
check("clicking it selects each card's surest match, one per card (A, D); not B (second), C (0.40), F (E already "
      "there), G (kept green)", seen.get("selected_cram") == {A, D}, seen.get("selected_cram"))
check("the headline shows the Cram picks line", EXPECTED_LINE in seen.get("headline_cram", ""),
      seen.get("headline_cram"))
check("... and counts the selection", "Selected to move: 2 of" in seen.get("headline_cram", ""), seen.get("headline_cram"))
check("clicking it moves and suspends nothing", seen.get("queues_unmoved") == [0] * 6
      and seen.get("decks_unmoved") == [{"AnKing Step Deck"}] * 3)
check("clicking it again gives the same selection", seen.get("selected_again") == {A, D})
check("clicking a match afterwards selects it and clears the Cram picks line",
      seen.get("selected_click") == {A, B, D} and "Cram picks:" not in seen.get("headline_click", "x"),
      (seen.get("selected_click"), seen.get("headline_click")))
check("Cram picks replaces a selection made by hand", seen.get("selected_replace") == {A, D}, seen.get("selected_replace"))

QTimer.singleShot(50, window_two)
af.show_window()
check("second window: Cram picks selects A and D again", seen.get("selected2") == {A, D}, seen.get("selected2"))
check("Move to subdeck asked first", seen.get("asked") is True)
check("Move to subdeck after Cram picks moves the picked notes into the subdeck",
      deck_of(A) == deck_of(D) == {"AnKing Step Deck::Mine"}, (deck_of(A), deck_of(D)))
check("... and only them (B, C, F, G stay in the master deck; E was already there)",
      [deck_of(n) for n in (B, C, F, G)] == [{"AnKing Step Deck"}] * 4 and deck_of(E) == {"AnKing Step Deck::Mine"},
      [deck_of(n) for n in (B, C, F, G, E)])
check("your cards whose match Cram picks selected are suspended (M0, M2)",
      all(queue(c) == -1 for n in (M0, M2) for c in cids(n)),
      {n: [queue(c) for c in cids(n)] for n in (M0, M2)})
check("your other cards are left as they are: no sure match, no match, kept green, or covered only by a match "
      "already in the subdeck that nobody selected (M1, M3, M4, M5)",
      all(queue(c) >= 0 for n in (M1, M3, M4, M5) for c in cids(n)),
      {n: [queue(c) for c in cids(n)] for n in (M1, M3, M4, M5)})
check("Cram picks is disabled after the move", seen.get("cram_after_move") is False)
col.close()

# ---------------------------------------------------------------------------------------------------------------------
print("== offline matching quality: scripts/eval_anking_offline.py")
# Floors from when Cram picks was added (deck 1: covered 37/40, kept 77, wrong 15, Cram right 37 wrong 2; deck 2:
# covered 27/27, kept 54, wrong 7, Cram right 27 wrong 1). Coverage and Cram's right picks may only go up; wrong
# matches may only go down.
FLOORS = {"deck 1": dict(covered=37, answerable=40, wrong=15, cram_right=37, cram_wrong=2),
          "deck 2": dict(covered=27, answerable=27, wrong=7, cram_right=27, cram_wrong=1)}
EVAL = os.path.join(ROOT, "scripts", "eval_anking_offline.py")
sys.path.insert(0, os.path.dirname(EVAL))
import eval_anking_offline as ev
N_CARDS = {"deck 1": len(ev.DECK1), "deck 2": len(ev.DECK2)}
r = subprocess.run([sys.executable, EVAL], capture_output=True, text=True, cwd=ROOT, timeout=600)
check("scripts/eval_anking_offline.py runs (exit 0)", r.returncode == 0, r.stdout[-500:] + r.stderr[-1500:])
pat = re.compile(r"^(deck \d)[^:]*: covered (\d+)/(\d+), kept (\d+), wrong (\d+) .*?duplicates (\d+) \| Cram picks: "
                 r"(\d+) AnKing notes, right fact (\d+)/(\d+), wrong (\d+)$", re.M)
rows = {m.group(1): dict(zip(("covered", "answerable", "kept", "wrong", "duplicates", "picks", "cram_right",
                              "cram_answerable", "cram_wrong"), map(int, m.groups()[1:]))) for m in pat.finditer(r.stdout)}
check("it reports both decks", set(rows) == {"deck 1", "deck 2"}, r.stdout)
for deck, floor in FLOORS.items():
    got = rows.get(deck)
    if not got:
        continue
    check(f"{deck}: no AnKing note kept twice for one card (duplicates 0)", got["duplicates"] == 0, got)
    check(f"{deck}: coverage at least {floor['covered']}/{floor['answerable']}",
          got["answerable"] == floor["answerable"] and got["covered"] >= floor["covered"], got)
    check(f"{deck}: wrong matches at most {floor['wrong']}", got["wrong"] <= floor["wrong"], got)
    check(f"{deck}: at most TOP_K ({af.TOP_K}) kept per card", got["kept"] <= af.TOP_K * N_CARDS[deck], got)
    check(f"{deck}: Cram picks right fact at least {floor['cram_right']}, wrong at most {floor['cram_wrong']}",
          got["cram_right"] >= floor["cram_right"] and got["cram_wrong"] <= floor["cram_wrong"], got)
    check(f"{deck}: Cram picks selects at most one note per covered card",
          got["picks"] <= got["cram_right"] + got["cram_wrong"], got)

print("== AnKingIndex.match_cards: one note once per card (anking_bundle/anking_match.py)")
af.load_index = real_load_index
idx = af.load_index()
res = idx.match_cards(ev.DECK1 + ev.DECK2, top_k=af.CANDIDATES)
dups = [(i, [m["note_id"] for m in x["matches"]]) for i, x in enumerate(res)
        if len({m["note_id"] for m in x["matches"]}) != len(x["matches"])]
check("no card's matches list one AnKing note twice", not dups, dups[:3])
check("each card still gets up to top_k notes (the extra DUP_SLACK hits fill the slots)",
      all(len(x["matches"]) <= af.CANDIDATES for x in res) and sum(len(x["matches"]) == af.CANDIDATES for x in res) >= len(res) // 2,
      [len(x["matches"]) for x in res])

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
