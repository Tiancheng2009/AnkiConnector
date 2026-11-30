import importlib.util, os, sys, types, tempfile
"""Shared harness: real Anki library (pip install anki), a stand-in for Anki's window. Run from the repo root:
    python tests/test_safety.py && python tests/test_grammar.py && python tests/test_restrict.py && python tests/test_edge.py"""
ADDON = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp = tempfile.mkdtemp()
from anki.collection import Collection
col = Collection(os.path.join(tmp, "profile", "collection.anki2")) if os.makedirs(os.path.join(tmp,"profile"), exist_ok=True) is None else None
n = col.new_note(col.models.by_name("Basic")); n["Front"] = "q"; col.add_note(n, 1)
cid = col.find_cards("")[0]

cfg = {"enable_raw_access": False, "grammar_check": False}
class MW:
    visible = True
    def isVisible(self): return self.visible
    def update_undo_actions(self): pass
    def reset(self): pass
mw = MW(); mw.col = col
mw.addonManager = types.SimpleNamespace(getConfig=lambda k: dict(cfg))
mw.pm = types.SimpleNamespace(base=tmp, backupFolder=lambda: os.path.join(tmp, "backups"))
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: f())
aqt = types.ModuleType("aqt"); aqt.mw = mw
aqt.gui_hooks = types.SimpleNamespace(operation_did_execute=lambda *a: None)
sys.modules["aqt"] = aqt
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ADDON]; sys.modules["claude_anki_mcp"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"claude_anki_mcp.{name}", os.path.join(ADDON, f"{name}.py"))
    m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m; spec.loader.exec_module(m); return m
tools = load("tools"); server = load("server")
tools.ask_change = lambda *a: True   # the person clicks Allow (asking itself is tested in tests/test_confirm.py)

ok = fail = 0
def check(label, fn, expect_error=None):
    global ok, fail
    try:
        r = fn(); err = None
    except Exception as e:
        r, err = None, str(e)
    good = (err is not None and expect_error in err) if expect_error else err is None
    ok += good; fail += not good
    print(("PASS " if good else "FAIL ") + label + ("" if good else f"  -> result={r!r} err={err!r}"))
    return r
call = tools.call
names = lambda: {t["name"] for t in tools.specs()}

print("== raw access")
check("raw tools hidden by default", lambda: None if not ({"run_python","sql_execute"} & names()) else 1/0)
check("run_python refused when off", lambda: call("run_python", {"code": "1+1"}), "disabled")
check("sql_execute refused when off", lambda: call("sql_execute", {"sql": "delete from notes"}), "disabled")
check("instructions omit raw tools", lambda: None if "run_python" not in server.instructions() else 1/0)
cfg["enable_raw_access"] = True
check("raw tools listed when on", lambda: None if {"run_python","sql_execute"} <= names() else 1/0)
check("run_python works when on", lambda: call("run_python", {"code": "1+1"})["result"] == 2 or 1/0)
cfg["enable_raw_access"] = "yes"
check("non-boolean config value stays off", lambda: call("run_python", {"code": "1"}), "disabled")
cfg["enable_raw_access"] = False

print("== sql_query read-only")
check("SELECT works", lambda: call("sql_query", {"sql": "select count() from notes"}))
check("DELETE refused", lambda: call("sql_query", {"sql": "delete from notes"}), "one SELECT")
check("WITH ... DELETE refused by SQLite", lambda: call("sql_query", {"sql": "with x as (select 1) delete from notes"}), "syntax error")
check("stacked statement refused", lambda: call("sql_query", {"sql": "select 1; delete from notes"}), "one SELECT")
check("notes intact", lambda: col.db.scalar("select count() from notes") == 1 or 1/0)
check("writes work again afterwards", lambda: call("add_tags", {"note_ids": [n.id], "tags": ["t1"]}))

print("== FSRS read-only")
check("read deck options", lambda: call("get_deck_options", {"deck": "Default"})["preset"]["desiredRetention"])
check("desiredRetention refused", lambda: call("update_deck_options", {"deck": "Default", "changes": {"desiredRetention": 0.8}}), "read-only")
check("fsrsParams6 refused", lambda: call("update_deck_options", {"deck": "Default", "changes": {"fsrsParams6": [1]*21}}), "read-only")
check("easyDaysPercentages refused", lambda: call("update_deck_options", {"deck": "Default", "changes": {"easyDaysPercentages": [1]*7}}), "read-only")
check("nested FSRS key refused", lambda: call("update_deck_options", {"deck": "Default", "changes": {"rev": {"fsrsX": 1}}}), "read-only")
check("normal option change works", lambda: call("update_deck_options", {"deck": "Default", "changes": {"new": {"perDay": 33}}}))
check("retention unchanged", lambda: col.decks.config_dict_for_deck_id(1)["desiredRetention"] == 0.9 or 1/0)
check("perDay as text refused (Anki would store 0)", lambda: call("update_deck_options", {"deck": "Default", "changes": {"new": {"perDay": "30"}}}), "can't store new.perDay")
check("learning steps as text refused (Anki would store none)", lambda: call("update_deck_options", {"deck": "Default", "changes": {"new": {"delays": "1 10"}}}), "can't store new.delays")
check("negative or zero learning steps refused (Anki's dialog refuses them)", lambda: call("update_deck_options", {"deck": "Default", "changes": {"new": {"delays": [-1, 0]}}}), "greater than 0")
check("zero relearning step refused", lambda: call("update_deck_options", {"deck": "Default", "changes": {"lapse": {"delays": [0]}}}), "greater than 0")
check("option key in the wrong case refused (Anki would keep 'perday' as an unused key, perDay unchanged)", lambda: call("update_deck_options", {"deck": "Default", "changes": {"new": {"perday": 30}}}), "did you mean new.perDay")
check("section name in the wrong case refused too", lambda: call("update_deck_options", {"deck": "Default", "changes": {"New": {"perDay": 30}}}), "did you mean new")
check("... and no look-alike key was stored", lambda: not {"New"} & set(col.decks.config_dict_for_deck_id(1)) and "perday" not in col.decks.config_dict_for_deck_id(1)["new"] or 1/0)
check("refused option change left the preset alone", lambda: (col.decks.config_dict_for_deck_id(1)["new"]["perDay"], col.decks.config_dict_for_deck_id(1)["new"]["delays"]) == (33, [1.0, 10.0]) or 1/0)
other = col.decks.id("Other")
c = col.decks.config_dict_for_deck_id(1); c2 = dict(c); c2["desiredRetention"] = 0.75
col.decks.add_config_returning_id("Different", c2)
check("switch to preset with other FSRS settings refused", lambda: call("set_deck_preset", {"decks": ["Default"], "preset": "Different"}), "read-only")
check("new cloned preset (same FSRS) works", lambda: call("set_deck_preset", {"decks": ["Default", "Other"], "preset": "Clone"}))
diff_id = next(c["id"] for c in col.decks.all_config() if c["name"] == "Different")
check("changes with another preset's id refused", lambda: call("update_deck_options", {"deck": "Other", "changes": {"id": diff_id, "new": {"perDay": 7}}}), "preset id")
check("and that other preset is untouched", lambda: (col.decks.get_config(diff_id)["name"], col.decks.get_config(diff_id)["new"]["perDay"]) == ("Different", 33) or 1/0)
echo = {k: v for k, v in call("get_deck_options", {"deck": "Other"})["preset"].items() if not tools.FSRS_KEY.search(k)}
echo["new"]["perDay"] = 44; echo["mod"] -= 100  # read a while ago
check("a preset read back with one value changed is saved (Anki keeps id/mod/usn)", lambda: call("update_deck_options", {"deck": "Other", "changes": echo}))
check("and the value is stored", lambda: col.decks.config_dict_for_deck_id(other)["new"]["perDay"] == 44 or 1/0)
call("add_tags", {"note_ids": [n.id], "tags": ["before_options"]})
call("update_deck_options", {"deck": "Other", "changes": {"new": {"perDay": 55}}})
check("update_deck_options is one undo step (Anki's update_config cleared the undo history)", lambda: col.undo_status().undo == "AI assistant: update_deck_options" or 1/0)
call("undo", {})
check("... undo puts the old value back", lambda: col.decks.config_dict_for_deck_id(other)["new"]["perDay"] == 44 or 1/0)
check("... and the earlier write can still be undone", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
_conf_before = col.decks.get(other)["conf"]
call("set_deck_preset", {"decks": ["Other"], "preset": "Undoable new preset"})
check("set_deck_preset with a new preset is one undo step", lambda: col.undo_status().undo == "AI assistant: set_deck_preset" or 1/0)
check("... the deck uses the new preset", lambda: col.decks.config_dict_for_deck_id(other)["name"] == "Undoable new preset" or 1/0)
call("undo", {})
check("... undo switches the deck back", lambda: col.decks.get(other)["conf"] == _conf_before or 1/0)
check("... and the earlier write can still be undone", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
check("update_deck_options with a non-text name refused clearly", lambda: call("update_deck_options", {"deck": "Other", "changes": {"name": 5}}), "can't store these options")
check("cards_edit memory_state refused", lambda: call("cards_edit", {"card_ids": [cid], "set": {"memory_state": None}}), "read-only")
check("cards_edit desired_retention refused", lambda: call("cards_edit", {"card_ids": [cid], "set": {"desired_retention": 0.5}}), "read-only")
check("cards_edit ivl works", lambda: call("cards_edit", {"card_ids": [cid], "set": {"flags": 1}}))

print("== media")
png = os.path.join(tmp, "..", os.path.basename(tmp) + "_pic.png")
open(png, "wb").write(b"\x89PNG\r\n\x1a\n" + b"0"*10)
check("normal image file works", lambda: call("store_media", {"filename": "pic.png", "path": png}))
check("collection file refused", lambda: call("store_media", {"filename": "x.png", "path": col.path}), "Only image")
open(os.path.join(tmp, "profile", "evil.png"), "wb").write(b"x")
check("file inside Anki folder refused", lambda: call("store_media", {"filename": "x.png", "path": os.path.join(tmp, "profile", "evil.png")}), "Anki's data")
link = os.path.join(os.path.dirname(png), "link.png"); os.path.exists(link) and os.remove(link); os.symlink(col.path, link)
check("symlink to collection refused", lambda: call("store_media", {"filename": "x.png", "path": link}), "Only image")
check("token-like .txt refused", lambda: call("store_media", {"filename": "x.png", "path": "/etc/hostname"}), "Only image")
check("localhost URL refused", lambda: call("store_media", {"filename": "x.png", "url": "http://127.0.0.1:8767/mcp"}), "private network")
check("file:// URL refused", lambda: call("store_media", {"filename": "x.png", "url": "file:///etc/passwd"}), "http(s)")
check("private IP refused", lambda: call("store_media", {"filename": "x.png", "url": "http://192.168.1.1/a.png"}), "private network")

print("== needs the Anki window")
mw.visible = False
check("refused when main window not open", lambda: call("count", {"query": ""}), "not open")
mw.visible = True

print("== server")
H = server.Handler.__new__(server.Handler); server._token = "tok"
H.headers = {"Host": "127.0.0.1:8767", "Authorization": "Bearer tok"}
H.client_address = ("127.0.0.1", 5000); check("loopback peer accepted", lambda: H._authorized() or 1/0)
H.client_address = ("10.0.0.5", 5000); check("remote peer rejected", lambda: (not H._authorized()) or 1/0)
check("tool list has 64 tools when packaging", lambda: len(tools.all_specs()) == 64 or 1/0)
print(f"\n{ok} passed, {fail} failed")
col.close()
sys.exit(1 if fail else 0)
