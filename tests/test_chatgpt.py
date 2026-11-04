"""Connect ChatGPT (Codex): the config.toml writer must add or replace only our entry. Run from the repo root."""
import importlib.util, os, sys, tempfile, tomllib, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
aqt = types.ModuleType("aqt"); aqt.mw = None
qt = types.ModuleType("aqt.qt"); qt.QAction = qt.QMenu = None
ut = types.ModuleType("aqt.utils"); ut.askUser = ut.showInfo = None
sys.modules.update({"aqt": aqt, "aqt.qt": qt, "aqt.utils": ut})
spec = importlib.util.spec_from_file_location("anki_setup", os.path.join(ROOT, "setup.py"))
setup = importlib.util.module_from_spec(spec); spec.loader.exec_module(setup)

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

def ours(text):
    return tomllib.loads(text)["mcp_servers"]["anki-plus"]

tmp = tempfile.mkdtemp()
path = os.path.join(tmp, ".codex", "config.toml")

print("== new file")
check("creates config.toml when missing", setup.register_codex(path) == "connected" and os.path.exists(path))
cfg = ours(open(path).read())
check("entry has command, args and timeouts",
      cfg["command"] and cfg["args"] and cfg["tool_timeout_sec"] == 330 and cfg["startup_timeout_sec"] == 20)
check("second run says already connected", setup.register_codex(path) == "already connected")
check("no backup for a file we created", not os.path.exists(path + ".bak-anki"))

print("== existing config is preserved")
existing = '''model = "gpt-5"   # keep this comment
approval_policy = "on-request"

[mcp_servers.context7]
command = "npx"
args = ["-y", "@upstash/context7-mcp"]

[mcp_servers.anki-plus]
command = "old"
args = ["old"]

[mcp_servers.anki-plus.env]
STALE = "1"

[profiles.work]
model = "o4"
'''
open(path, "w").write(existing)
check("updates the old entry", setup.register_codex(path) == "connected")
new = open(path).read(); data = tomllib.loads(new)
check("other settings untouched", data["model"] == "gpt-5" and data["approval_policy"] == "on-request")
check("comment kept", "# keep this comment" in new)
check("other MCP server untouched", data["mcp_servers"]["context7"]["command"] == "npx")
check("later tables untouched", data["profiles"]["work"]["model"] == "o4")
check("old anki-plus entry and its env sub-table replaced", ours(new)["command"] != "old" and "env" not in ours(new))
check("only one anki-plus table", new.count("[mcp_servers.anki-plus]") == 1)
check("backup of the original kept", open(path + ".bak-anki").read() == existing)

print("== quoted key and no trailing newline")
open(path, "w").write('model = "x"\n[mcp_servers."anki-plus"]\ncommand = "old"')
setup.register_codex(path); new = open(path).read()
check("quoted key replaced, still valid", ours(new)["command"] != "old" and tomllib.loads(new)["model"] == "x")

print("== Windows paths")
setup.sys = types.SimpleNamespace(platform="win32")
setup.ADDON_DIR = r"C:\Users\Jo O'Neil\AppData\Roaming\Anki2\addons21\claude_anki_mcp"
os.remove(path); setup.register_codex(path); cfg = ours(open(path).read())
check("powershell command on Windows", cfg["command"] == "powershell.exe")
check("backslashes and apostrophe survive", cfg["args"][-1].startswith(r"C:\Users\Jo O'Neil\AppData") and cfg["args"][-1].endswith("bridge.ps1"))
setup.ADDON_DIR = r"C:\Users\jo\AppData\Roaming\Anki2\addons21\claude_anki_mcp"
os.remove(path); setup.register_codex(path); cfg = ours(open(path).read())
check("plain Windows path survives", cfg["args"][-1].startswith(r"C:\Users\jo\AppData"))

print("== broken config left alone")
broken = 'model = "unterminated\n'
open(path, "w").write(broken)
check("refuses to touch invalid TOML", "syntax error" in setup.register_codex(path) and open(path).read() == broken)

print("== CODEX_HOME respected")
os.environ["CODEX_HOME"] = os.path.join(tmp, "custom")
check("uses CODEX_HOME", setup.codex_config_path() == os.path.join(tmp, "custom", "config.toml"))
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
