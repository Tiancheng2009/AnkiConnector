"""Find matching AnKing cards must not affect anything else: the rest of this add-on, other add-ons, or Anki itself.
Runs the whole add-on (menu, MCP server tools) with Anki's real Qt (no screen) on a real collection, uses the
feature end to end, and checks that nothing else moved:

- the collection, byte for byte (every table, modification time, undo history), and that Anki still works after
- Anki's hooks, menus, config, sys.path / sys.modules (no top-level `cardbreakdown` left behind for other add-ons)
- startup: nothing is imported or loaded until the menu item is used
- collection access only on the main thread; no network; no files written; no threads left running
- the add-on's MCP tools: same list and same answers before and after
- Move to subdeck works offline right after Find matches (no AI asked, no network) and changes only the moved
  cards' deck; the optional AI check's tools (anking_matches, anking_matches_prune) change only the match cache
- the release .ankiaddon: still has every earlier file, and the feature works from the installed copy

Needs `pip install anki aqt==<Anki version>` and, on Linux, libegl1. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import hashlib, importlib, importlib.util, json, socket, subprocess, sys, tempfile, threading, time, traceback, types, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import aqt
from aqt import gui_hooks
from anki.collection import Collection
from aqt.qt import (QApplication, QComboBox, QDialog, QListWidget, QMainWindow, QObject, QPushButton, QTableWidget,
                    QTimer, Qt, pyqtSignal)

app = QApplication.instance() or QApplication(["test"])
slot_errors = []
def _hook(kind, err, tb):
    slot_errors.append(f"{kind.__name__}: {err}"); traceback.print_exception(kind, err, tb)
sys.excepthook = _hook

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

def pump(until, seconds=30):
    end = time.time() + seconds
    while time.time() < end and not until():
        app.processEvents(); time.sleep(0.02)
    return until()


# ---------------------------------------------------------------- a realistic collection
tmp = tempfile.mkdtemp()
col = Collection(os.path.join(tmp, "collection.anki2"))
basic, cloze = col.models.by_name("Basic"), col.models.by_name("Cloze")
reverse = col.models.by_name("Basic (and reversed card)")

def add(model, deck, **fields):
    n = col.new_note(model)
    for k, v in fields.items():
        n[k] = v
    n.tags = ["mine"]
    col.add_note(n, col.decks.id(deck))
    return n

mine = [add(cloze, "Pharm::Cardio", Text="{{c1::Digoxin}} inhibits the Na+/K+ ATPase"),
        add(basic, "Pharm::Cardio", Front="Lithium can cause what kidney problem?", Back="Nephrogenic diabetes insipidus"),
        add(reverse, "Pharm", Front="Nephrotic syndrome in kids", Back="Minimal change disease"),
        add(basic, "Default", Front="<b>Unrelated</b>", Back="card")]
anking = add(cloze, "AnKing Step Deck::Renal", Text="{{c1::Minimal change disease}} is the top cause of nephrotic syndrome in kids")
# Some history: a reviewed card, a suspended card, a filtered deck pulling an AnKing card.
def review(card_id):
    c = col.get_card(card_id); c.start_timer(); col.sched.answerCard(c, 3)
review(mine[0].cards()[0].id)
col.sched.suspend_cards([mine[3].cards()[0].id])
filtered = col.sched.get_or_create_filtered_deck(0); filtered.name = "Filtered 1"
filtered.config.search_terms[0].search = '"deck:AnKing Step Deck"'
col.sched.add_or_update_filtered_deck(filtered)

TABLES = ("col", "notes", "cards", "revlog", "decks", "deck_config", "config", "notetypes", "fields", "templates",
          "tags", "graves")
def snapshot():
    h = hashlib.sha256()
    for t in TABLES:
        h.update(repr(col.db.all(f"select * from {t} order by 1")).encode())
    return h.hexdigest(), col.undo_status().undo, col.undo_status().redo

def files_under(path):
    out = {}
    for base, dirs, names in os.walk(path):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git", "node_modules", "dist")]
        for n in names:
            if n.endswith((".anki2-wal", ".anki2-shm")):
                continue
            full = os.path.join(base, n)
            out[full] = os.path.getmtime(full)
    return out


# ---------------------------------------------------------------- the add-on, loaded the way Anki loads it
class Invoker(QObject):
    call = pyqtSignal(object)
    def __init__(self):
        super().__init__(); self.call.connect(lambda f: f())
invoker = Invoker()
config = {"remote_access": False, "relay_url": "", "port": 0}
config_writes = []

def _timer(delay, func, repeat, *args, **kwargs):
    t = QTimer(app); t.setSingleShot(not repeat); t.timeout.connect(func); t.start(delay); return t

mw = QMainWindow()
bar = mw.menuBar()
tools_menu, help_menu = bar.addMenu("&Tools"), bar.addMenu("&Help")
tools_menu.addAction("Add-ons"); tools_menu.addAction("Preferences")
mw.form = types.SimpleNamespace(menubar=bar, menuTools=tools_menu, menuHelp=help_menu)
mw.addonManager = types.SimpleNamespace(getConfig=lambda k: dict(config),
                                        writeConfig=lambda k, c: (config_writes.append(c), config.update(c)))
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: invoker.call.emit(f))
mw.progress = types.SimpleNamespace(timer=_timer)
mw.col = col
mw.isVisible = lambda: True
mw.update_undo_actions = lambda: None
mw.reset = lambda: None
mw.pm = types.SimpleNamespace(base=tmp, backupFolder=lambda: tmp)
aqt.mw = mw
opened = []
aqt.dialogs = types.SimpleNamespace(open=lambda name, parent, **kw: opened.append((name, kw)))

def hook_sizes():
    return {name: len(getattr(obj, "_hooks", [])) for name, obj in vars(gui_hooks).items() if hasattr(obj, "_hooks")}

hooks_before_addon = hook_sizes()
path_before_addon = list(sys.path)
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"claude_anki_mcp.{name}", os.path.join(ROOT, f"{name}.py"))
    m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m; spec.loader.exec_module(m); return m
tools = load("tools"); server = load("server"); remote = load("remote"); setup = load("setup")
user_files = os.path.join(tmp, "user_files"); os.makedirs(user_files)
server.user_files = lambda: user_files
setup.init()

# Another add-on that happens to ship its own module called cardbreakdown must keep it.
other_addon_module = types.ModuleType("cardbreakdown"); other_addon_module.OWNER = "another add-on"
sys.modules["cardbreakdown"] = other_addon_module

print("== startup is unaffected")
check("the feature isn't imported at startup", not any(m.startswith(("claude_anki_mcp.anking", "claude_anki_mcp.pdf"))
      for m in sys.modules) and "pypdf" not in sys.modules)
check("the AnKing index isn't loaded at startup", "claude_anki_mcp.anking_finder" not in sys.modules)
menu = mw.form.menuAIConnector
check("menu bar: Tools, AIConnector, Help (Anki's own menus untouched)",
      [a.text() for a in bar.actions()] == ["&Tools", "AIConnector", "&Help"])
check("Anki's Tools menu untouched", [a.text() for a in tools_menu.actions()] == ["Add-ons", "Preferences"])
check("the existing AIConnector items are still there, first",
      [a.text() for a in menu.actions() if not a.isSeparator()][:2] == ["Connect to AI...", "Connection Status"])

def mcp(method, params=None):
    return server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})

def call_tool(name, args):
    box = {}
    t = threading.Thread(target=lambda: box.update(r=mcp("tools/call", {"name": name, "arguments": args})))
    t.start()
    pump(lambda: not t.is_alive(), 30)
    return box["r"]["result"]

# The match cache goes in its own folder here (in Anki: the add-on's user_files), outside the folders watched below.
cache_mod = importlib.import_module("claude_anki_mcp.anking_cache")
cache_mod.PATH = os.path.join(tempfile.mkdtemp(), "anking_matches.json")
no_cache = call_tool("anking_matches", {})
check("before Find matches, the AI is told there's nothing to check yet", no_cache["isError"]
      and "click Find matches first" in no_cache["content"][0]["text"])
tool_list_before = json.dumps(mcp("tools/list")["result"], sort_keys=True)
tool_answers_before = [call_tool("count", {"query": "deck:Pharm"}), call_tool("search_notes", {"query": "tag:mine"})]
check("MCP tools answer before using the feature", all(not r["isError"] for r in tool_answers_before))

# ---------------------------------------------------------------- use the feature, while watching everything
state_before = snapshot()
files_before = files_under(ROOT) | files_under(tmp)
hooks_before = hook_sizes()
path_before = list(sys.path)
modules_before = set(sys.modules)
threads_before = {t.ident for t in threading.enumerate()}
config_writes.clear()

off_main = []
main = threading.main_thread()
def guard(obj, name):
    real = getattr(obj, name)
    def wrapped(*a, **k):
        if threading.current_thread() is not main:
            off_main.append(name)
        return real(*a, **k)
    setattr(obj, name, wrapped)
for obj, name in [(col, "find_notes"), (col, "get_note"), (col, "build_search_string"), (col, "group_searches"),
                  (col.db, "all"), (col.db, "list"), (col.db, "execute"), (col.decks, "all_names_and_ids"),
                  (col.decks, "id_for_name"), (col.decks, "children")]:
    guard(obj, name)

network = []
real_connect, real_create = socket.socket.connect, socket.create_connection
socket.socket.connect = lambda self, addr, *a: (network.append(addr), real_connect(self, addr, *a))[1]
socket.create_connection = lambda addr, *a, **k: (network.append(addr), real_create(addr, *a, **k))[1]

seen = {}
def drive():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        box, hints, table = d.findChild(QComboBox), d.findChild(QListWidget), d.findChild(QTableWidget)
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        seen["decks"] = [box.itemText(i) for i in range(box.count())]
        pump(lambda: buttons["Find matches"].isEnabled())
        for deck, tick in (("Pharm", []), ("Pharm::Cardio", ["Cardio", "Renal"]), ("Default", [])):
            box.setCurrentText(deck)
            for i in range(hints.count()):
                item = hints.item(i)
                want = item.data(Qt.ItemDataRole.UserRole) in tick
                item.setCheckState(Qt.CheckState.Checked if want else Qt.CheckState.Unchecked)
            buttons["Find matches"].click()
            seen[deck] = pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
        box.setCurrentText("Pharm")
        buttons["Find matches"].click()
        # Closing the window while matching is running must be harmless.
    finally:
        d.reject()

QTimer.singleShot(50, drive)
menu_action = next(a for a in menu.actions() if a.text() == "Find matching AnKing cards...")
menu_action.trigger()
pump(lambda: not any(t.name.startswith("aiconnector-anking") for t in threading.enumerate()), 30)
pump(lambda: False, 0.5)   # let late results arrive at the closed window

socket.socket.connect, socket.create_connection = real_connect, real_create

print("== using the feature")
check("the window ran a match for each deck", all(seen.get(d) for d in ("Pharm", "Pharm::Cardio", "Default")))
check("the AnKing deck and the filtered deck aren't offered", "AnKing Step Deck" not in seen["decks"]
      and not any(x.startswith("AnKing Step Deck::") for x in seen["decks"]))

print("== nothing else changed")
check("collection unchanged: every table, modification time and undo history", snapshot() == state_before)
check("no config written", config_writes == [])
check("no files written or changed (add-on folder, profile folder)", files_under(ROOT) | files_under(tmp) == files_before)
check("no Anki hooks added or removed", hook_sizes() == hooks_before == hooks_before_addon)
check("sys.path unchanged", sys.path == path_before == path_before_addon)
check("another add-on's `cardbreakdown` module is left alone", sys.modules.get("cardbreakdown") is other_addon_module)
new_modules = set(sys.modules) - modules_before
check("only the feature's own modules were imported", all(m.startswith("claude_anki_mcp.anking") or m.split(".")[0] in
      sys.stdlib_module_names for m in new_modules))
check("collection only used from Anki's main thread", off_main == [])
check("no network connections", network == [])
check("no threads left running", not any(t.name.startswith("aiconnector-anking") for t in threading.enumerate()))
check("no errors in any window", not slot_errors)

print("== Move to subdeck changes only the moved cards")
af = sys.modules["claude_anki_mcp.anking_finder"]
# An AnKing note (two cards) directly in the AnKing deck that matches "Pharm::Cardio"'s lithium card.
lith = af.find_matches([af.note_text(list(mine[1].items()))], None)["results"][0]["matches"][0]["note_id"]
n = col.new_note(cloze); n["Text"] = "{{c1::Lithium}} causes {{c2::nephrogenic diabetes insipidus}}"
col.add_note(n, col.decks.id("AnKing Step Deck"))
col.db.execute("update notes set id=? where id=?", lith, n.id)
col.db.execute("update cards set nid=? where nid=?", lith, n.id)
moved_ids = set(col.db.list("select id from cards where nid=?", lith))

# Column names are read once, before moving: Anki treats a non-SELECT statement (even a pragma) as a possible
# write and clears the undo history, which would hide the move's undo step.
COLUMNS = {t: [r[1] for r in col.db.all(f"pragma table_info({t})")] for t in TABLES}
def rows(table):
    return COLUMNS[table], {r[0]: r for r in col.db.all(f"select * from {table}")}

before_tables = {t: rows(t) for t in TABLES}
before_full = snapshot()
hooks_before, path_before, writes_before = hook_sizes(), list(sys.path), len(config_writes)
asked = []
af.ask_move = lambda text: (asked.append(text), True)[1]
# Offline: Find matches, then Move. The AI must never be asked, and nothing may touch the network.
ai_requests = []
af._ask_ai = lambda text, on_done: (ai_requests.append(text), True)[1]
af._ai_name = lambda: "Claude"
offline = []
socket.socket.connect = lambda self, addr, *a: (offline.append(addr), real_connect(self, addr, *a))[1]
socket.create_connection = lambda addr, *a, **k: (offline.append(addr), real_create(addr, *a, **k))[1]
def drive_move():
    d = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    try:
        box, table = d.findChild(QComboBox), d.findChild(QTableWidget)
        buttons = {b.text(): b for b in d.findChildren(QPushButton)}
        pump(lambda: buttons["Find matches"].isEnabled())
        box.setCurrentText("Pharm::Cardio")
        buttons["Find matches"].click()
        pump(lambda: buttons["Find matches"].isEnabled() and table.rowCount() > 0)
        seen["move_right_away"] = buttons["Move to subdeck"].isEnabled()
        buttons["Move to subdeck"].click()
    finally:
        d.accept()
QTimer.singleShot(50, drive_move)
menu_action.trigger()
pump(lambda: not any(t.name.startswith("aiconnector-anking") for t in threading.enumerate()), 30)
af.ask_move = None
socket.socket.connect, socket.create_connection = real_connect, real_create

target = "AnKing Step Deck::Pharm::Cardio"
check("offline: Move works right after Find matches, without asking the AI or using the network",
      seen["move_right_away"] and ai_requests == [] and offline == [])
check("asked before moving", len(asked) == 1 and target in asked[0])
check("the matched AnKing cards moved to the new subdeck",
      {col.decks.name(col.get_card(c).did) for c in moved_ids} == {target})
cols, before_cards = before_tables["cards"]
_, after_cards = rows("cards")
allowed = {cols.index(c) for c in ("did", "mod", "usn")}
check("moved cards: only their deck changed (scheduling, history, flags untouched)", all(
      [v for i, v in enumerate(after_cards[c]) if i not in allowed] == [v for i, v in enumerate(before_cards[c]) if i not in allowed]
      for c in moved_ids))
check("every other card is exactly as before", {k: v for k, v in after_cards.items() if k not in moved_ids}
      == {k: v for k, v in before_cards.items() if k not in moved_ids})
_, before_decks = before_tables["decks"]
_, after_decks = rows("decks")
new_decks = [after_decks[k] for k in set(after_decks) - set(before_decks)]
check("only the subdeck (and its parent path) was added, no other deck changed",
      sorted(d[1] for d in new_decks) == ["AnKing Step Deck\x1fPharm", "AnKing Step Deck\x1fPharm\x1fCardio"]
      and all(after_decks[k] == v for k, v in before_decks.items()))
check("notes, review history, note types, deck options, tags and settings untouched",
      all(rows(t)[1] == before_tables[t][1] for t in ("notes", "revlog", "notetypes", "fields", "templates",
                                                      "deck_config", "tags", "graves", "config")))
check("still only on the main thread, no hooks, no add-on config, sys.path unchanged",
      off_main == [] and hook_sizes() == hooks_before and len(config_writes) == writes_before and sys.path == path_before)
check("a single Edit > Undo step", col.undo_status().undo == af.UNDO_LABEL)
col.undo()
check("undo puts every table back exactly", snapshot()[0] == before_full[0])
check("no errors in the move", not slot_errors)

print("== the optional AI check: the add-on's MCP tools")
state_before_tools = snapshot()
ai_read = call_tool("anking_matches", {})
ai_read = json.loads(ai_read["content"][0]["text"]) if not ai_read["isError"] else {}
check("the AI reads the pairs from the cache, your note and the AnKing note labelled", ai_read.get("your_deck") == "Pharm::Cardio"
      and ai_read["items"][0]["your_note"].startswith("Lithium can cause")
      and ai_read["items"][0]["anking_notes"][0]["anking_note"].startswith("Lithium causes"))
pair = ai_read["items"][0]["anking_notes"][0]["pair"]
pruned = call_tool("anking_matches_prune", {"remove_pairs": [pair], "done": True})
check("the AI's prune call works", not pruned["isError"] and cache_mod.load(col.path)["checked"]
      and pair not in [p["pair"] for p in cache_mod.load(col.path)["pairs"]])
check("reading and pruning change only the cache, never the collection", snapshot() == state_before_tools)

print("== the rest of the add-on and Anki still work")
check("MCP tool list unchanged", json.dumps(mcp("tools/list")["result"], sort_keys=True) == tool_list_before)
check("MCP tools give the same answers", [call_tool("count", {"query": "deck:Pharm"}),
                                          call_tool("search_notes", {"query": "tag:mine"})] == tool_answers_before)
listed = {t["name"]: t for t in mcp("tools/list")["result"]["tools"]}
check("ChatGPT/Claude get exactly the two AnKing match tools", sorted(n for n in listed if "anking" in n)
      == ["anking_matches", "anking_matches_prune"])
check("reading the matches is read-only; pruning is marked as a change",
      listed["anking_matches"]["annotations"]["readOnlyHint"] and not listed["anking_matches_prune"]["annotations"]["readOnlyHint"])
n = add(basic, "Pharm", Front="new", Back="note")
check("adding a note still works", col.find_notes("Front:new") == [n.id])
review(mine[1].cards()[0].id)
check("reviewing still works", col.db.scalar("select count() from revlog") == 2)
col.undo()
check("undo still works", col.db.scalar("select count() from revlog") == 1)
check("filtered deck still holds the AnKing card", col.db.scalar("select count() from cards where odid != 0") == 1)
check("Connect window still opens", (QTimer.singleShot(50, lambda: next(w for w in app.topLevelWidgets()
      if isinstance(w, QDialog) and w.isVisible()).accept()), setup.show_connect_window(), True)[2] and not slot_errors)

print("== the release file")
out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "package.py")], capture_output=True, text=True, cwd=ROOT)
check("the add-on builds", out.returncode == 0)
names = zipfile.ZipFile(os.path.join(ROOT, "dist", "ai_assistant_connector.ankiaddon")).namelist()
earlier = ["LICENSE", "README.md", "__init__.py", "appnap.py", "diagnostics.py", "bridge.ps1", "bridge.sh",
           "config.json", "config.md", "manifest.json", "remote.py", "server.py", "setup.py", "tools.py"]
check("every earlier file is still in the release", all(f in names for f in earlier))
check("the feature and its index are in the release", all(f in names for f in [
      "anking_finder.py", "anking_cache.py", "anking_concept.py", "anking_embed.py", "anking_bundle/__init__.py",
      "anking_bundle/anking_match.py", "anking_bundle/cardbreakdown.py", "anking_bundle/anking_index.bin.gz",
      "anking_bundle/embed_pubmedbert.bin.gz", "anking_bundle/embed_sapbert.bin.gz", "anking_bundle/EMBEDDINGS_NOTICE.txt"]))
check("the PDF finder and its bundled pypdf are in the release", all(f in names for f in [
      "pdf_finder.py", "pdf_bundle/__init__.py", "pdf_bundle/pypdf/__init__.py", "pdf_bundle/pypdf/LICENSE",
      "pdf_bundle/pypdf/_page.py"]) and not any("__pycache__" in f or f.endswith(".pyc") for f in names))
installed = tempfile.mkdtemp()
zipfile.ZipFile(os.path.join(ROOT, "dist", "ai_assistant_connector.ankiaddon")).extractall(os.path.join(installed, "addon_1234"))
code = ("import sys, types, importlib; pkg = types.ModuleType('addon_1234'); pkg.__path__ = [sys.argv[1]]; "
        "sys.modules['addon_1234'] = pkg; af = importlib.import_module('addon_1234.anking_finder'); "
        "r = af.find_matches(['{{c1::Lithium}} can cause nephrogenic diabetes insipidus'], None); "
        "a = af.concept_matcher().score('{{c1::Lithium}} causes nephrogenic DI', 'Lithium causes nephrogenic DI', 0.5); "
        "print(len(r['selection']['note_ids']) > 0 and a['score'] > 0.9, 'cardbreakdown' in sys.modules)")
out = subprocess.run([sys.executable, "-c", code, os.path.join(installed, "addon_1234")], capture_output=True, text=True)
check("the installed copy works under Anki's numeric add-on folder name", out.stdout.split() == ["True", "False"])
if out.returncode:
    print(out.stderr[-2000:])

col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
