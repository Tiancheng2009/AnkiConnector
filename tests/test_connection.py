"""AI connection details: the add-on's MCP server reached directly by URL + token, and token rotation.
Starts the real server on a spare port. Run from the repo root (needs `pip install anki` and curl)."""
import importlib.util, json, os, socket, subprocess, sys, tempfile, types, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp = tempfile.mkdtemp()
addon_dir = os.path.join(tmp, "addon")                      # what the bridge looks at
os.makedirs(os.path.join(addon_dir, "user_files"))
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
json.dump({"port": PORT}, open(os.path.join(addon_dir, "config.json"), "w"))

from anki.collection import Collection
col = Collection(os.path.join(tmp, "c.anki2"))
n = col.new_note(col.models.by_name("Basic")); n["Front"] = "q"; col.add_note(n, 1)
class MW:
    def isVisible(self): return True
    def update_undo_actions(self): pass
    def reset(self): pass
mw = MW(); mw.col = col
mw.addonManager = types.SimpleNamespace(getConfig=lambda k: {"port": PORT})
mw.pm = types.SimpleNamespace(base=tmp, backupFolder=lambda: tmp)
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: f())
aqt = types.ModuleType("aqt"); aqt.mw = mw; aqt.gui_hooks = types.SimpleNamespace(operation_did_execute=lambda *a: None)
qt = types.ModuleType("aqt.qt"); qt.QAction = qt.QMenu = None
ut = types.ModuleType("aqt.utils"); ut.askUser = ut.showInfo = None
sys.modules.update({"aqt": aqt, "aqt.qt": qt, "aqt.utils": ut})
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"claude_anki_mcp.{name}", os.path.join(ROOT, f"{name}.py"))
    m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m; spec.loader.exec_module(m); return m
load("tools"); server = load("server"); setup = load("setup")
server.user_files = lambda: os.path.join(addon_dir, "user_files")
server.start({"port": PORT})

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

def post(token, body={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}):
    req = urllib.request.Request(server.connection_url(), json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None

def bridge(line):
    env = {**os.environ, "ANKI_MCP_ADDON_DIR": addon_dir}
    out = subprocess.run(["/bin/sh", os.path.join(ROOT, "bridge.sh")], input=line + "\n", env=env,
                         capture_output=True, text=True, timeout=30).stdout
    return json.loads(out.strip().splitlines()[0])

print("== connection details")
url, token = server.connection_url(), server.current_token()
check("URL is this computer only", url == f"http://127.0.0.1:{PORT}/mcp")
check("token is long and random", len(token) >= 40)
snips = setup.connection_snippets(url, token)
check("every snippet has this install's URL and token", all(url in s and token in s for s in snips.values()))
check("JSON snippet is valid", json.loads(snips["Other MCP apps (JSON)"])["mcpServers"]["anki-plus"]["url"] == url)
import tomllib
toml = tomllib.loads(snips["ChatGPT (Codex)"])["mcp_servers"]["anki-plus"]
check("Codex snippet is valid TOML", toml["url"] == url and toml["http_headers"]["Authorization"] == f"Bearer {token}")

print("== direct connection")
status, body = post(token)
check("right token lists the tools", status == 200 and len(body["result"]["tools"]) > 40)
check("wrong token refused", post("wrong")[0] == 401)
check("bridge works with the same token", "tools" in bridge('{"jsonrpc":"2.0","id":7,"method":"tools/list"}')["result"])

print("== new token")
new = server.rotate_token()
check("token changed", new != token and server.current_token() == new)
check("saved for the bridge", open(os.path.join(addon_dir, "user_files", "token.txt")).read() == new)
check("old token refused at once", post(token)[0] == 401)
check("new token works", post(new)[0] == 200)
check("bridge keeps working without changes", "tools" in bridge('{"jsonrpc":"2.0","id":8,"method":"tools/list"}')["result"])
check("tokens are unique per rotation", len({server.rotate_token() for _ in range(5)}) == 5)

print("== Connect Claude Code (direct http)")
home = os.path.join(tmp, "home"); os.makedirs(home)
os.environ["HOME"] = home; os.environ["USERPROFILE"] = home
claude_json = os.path.join(home, ".claude.json")
json.dump({"numStartups": 3, "mcpServers": {"other": {"type": "stdio", "command": "x"},
                                            "anki-plus": {"type": "stdio", "command": "/bin/sh", "args": ["old/bridge.sh"]}}},
          open(claude_json, "w"))
name, path, entry = setup.config_targets()[0]
check("Claude Code entry is direct http with this install's URL and token",
      entry == {"type": "http", "url": server.connection_url(), "headers": {"Authorization": f"Bearer {server.current_token()}"}})
check("connect replaces the old bridge entry", setup.register(path, entry) == "connected")
data = json.load(open(claude_json))
check("other settings and servers untouched", data["numStartups"] == 3 and data["mcpServers"]["other"]["command"] == "x")
check("entry written", data["mcpServers"]["anki-plus"] == entry)
check("written entry works against the server", post(entry["headers"]["Authorization"].split()[1])[0] == 200)
old = server.current_token(); server.rotate_token()
check("new token: Claude Code entry updated", setup.update_direct_connections() == ["Claude Code"])
new_entry = json.load(open(claude_json))["mcpServers"]["anki-plus"]
check("updated entry has the new token and works", server.current_token() in new_entry["headers"]["Authorization"]
      and post(server.current_token())[0] == 200 and post(old)[0] == 401)
check("nothing to update when already current", setup.update_direct_connections() == [])
json.dump({"mcpServers": {"anki-plus": {"type": "stdio", "command": "/bin/sh"}}}, open(claude_json, "w"))
check("a bridge (stdio) entry is left alone on token change", setup.update_direct_connections() == []
      and json.load(open(claude_json))["mcpServers"]["anki-plus"]["type"] == "stdio")
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
