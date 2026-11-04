"""Remote access end to end: the add-on <-> the real relay Worker <-> a client that signs in like ChatGPT/Claude.

Uses the relay at $RELAY_URL, or starts one with `npx wrangler dev` (needs Node). Run from the repo root
(needs `pip install anki requests`)."""
import base64, hashlib, importlib.util, json, os, secrets, socket, subprocess, sys, tempfile, threading, time, types
from urllib.parse import parse_qs, urlencode, urlparse

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
http = requests.Session(); http.trust_env = False          # talk to the local relay directly

relay_proc = None
RELAY = os.environ.get("RELAY_URL")
if not RELAY:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    relay_proc = subprocess.Popen(["npx", "--yes", "wrangler@4.157.0", "dev", "--port", str(port), "--ip", "127.0.0.1"],
                                  cwd=os.path.join(ROOT, "relay"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  env={**os.environ, "WRANGLER_SEND_METRICS": "false"})
    RELAY = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if http.get(RELAY + "/", timeout=2).ok: break
        except requests.RequestException: time.sleep(1)

# ---- the add-on, with the real Anki library and a stand-in for Anki's window
tmp = tempfile.mkdtemp()
from anki.collection import Collection
col = Collection(os.path.join(tmp, "c.anki2"))
n = col.new_note(col.models.by_name("Basic")); n["Front"] = "What pumps blood?"; col.add_note(n, 1)
class MW:
    def isVisible(self): return True
    def update_undo_actions(self): pass
    def reset(self): pass
mw = MW(); mw.col = col
mw.addonManager = types.SimpleNamespace(getConfig=lambda k: {})
mw.pm = types.SimpleNamespace(base=tmp, backupFolder=lambda: tmp)
mw.taskman = types.SimpleNamespace(run_on_main=lambda f: f())
aqt = types.ModuleType("aqt"); aqt.mw = mw; aqt.gui_hooks = types.SimpleNamespace(operation_did_execute=lambda *a: None)
sys.modules["aqt"] = aqt
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
def load(name):
    spec = importlib.util.spec_from_file_location(f"claude_anki_mcp.{name}", os.path.join(ROOT, f"{name}.py"))
    m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m; spec.loader.exec_module(m); return m
load("tools"); server = load("server"); remote = load("remote")
remote.user_files_dir = lambda: tmp
remote.handle_mcp = server.handle
answers = []                                   # what the person at Anki clicks, in order
prompts = []
def ask(name, host, known):
    prompts.append((name, host, known)); return answers.pop(0) if answers else False
remote.ask_approval = ask

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

try:
    print("== relay basics")
    check("relay answers", http.get(RELAY + "/").ok)
    check("unknown address is 404", http.post(RELAY + "/u/" + "x" * 22 + "/mcp", json={}).status_code == 404)
    check("internal step isn't reachable from outside", http.post(RELAY + "/u/" + "y" * 22 + "/__init", data="h").status_code == 404)

    print("== turning remote access on")
    state = remote.register(RELAY, http)
    addr = remote.address()
    check("got a unique address", addr == f"{RELAY}/u/{state['id']}/mcp" and len(state["id"]) >= 22)
    check("registering again keeps the same address", remote.register(RELAY, http)["id"] == state["id"])
    check("Anki closed: the address says so", http.post(addr, json={}).status_code == 503)
    check("agent with the wrong secret is refused",
          http.get(f"{RELAY}/u/{state['id']}/agent/next", headers={"Authorization": "Bearer nope"}).status_code == 401)
    client = remote.RelayClient(http); client.start()
    for _ in range(50):
        if client.status == "online": break
        time.sleep(0.1)
    check("background connection is online", client.status == "online")

    print("== ChatGPT-style sign-in")
    r = http.post(addr, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    check("no sign-in: 401 with where to sign in", r.status_code == 401 and "resource_metadata=" in r.headers.get("www-authenticate", ""))
    meta_url = r.headers["www-authenticate"].split('resource_metadata="')[1].rstrip('"')
    prm = http.get(meta_url).json()
    check("protected-resource metadata points to this install", prm["resource"] == addr and prm["authorization_servers"] == [state["base"]])
    issuer = prm["authorization_servers"][0]
    as_url = f"{RELAY}/.well-known/oauth-authorization-server/u/{state['id']}"
    asm = http.get(as_url).json()
    check("authorization-server metadata (PKCE S256, registration)", asm["issuer"] == issuer
          and asm["code_challenge_methods_supported"] == ["S256"] and asm["registration_endpoint"].endswith("/register"))
    check("same metadata at the path-style address too", http.get(issuer + "/.well-known/oauth-authorization-server").json() == asm)
    cb = "https://chatgpt.com/connector_platform_oauth_redirect"
    reg = http.post(asm["registration_endpoint"], json={"client_name": "ChatGPT", "redirect_uris": [cb]})
    check("app registers itself", reg.status_code == 201)
    cid = reg.json()["client_id"]
    check("plain-http redirect refused", http.post(asm["registration_endpoint"], json={"redirect_uris": ["http://evil.example/cb"]}).status_code == 400)

    def authorize(verifier, answer, client_id=cid, redirect=cb, state_val="xyz"):
        answers.append(answer)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        q = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect, "state": state_val,
             "code_challenge": challenge, "code_challenge_method": "S256", "scope": "anki", "resource": addr}
        return http.get(asm["authorization_endpoint"] + "?" + urlencode(q), allow_redirects=False)

    verifier = secrets.token_urlsafe(48)
    r = authorize(verifier, False)
    loc = parse_qs(urlparse(r.headers.get("location", "")).query)
    check("person clicks Deny: app gets access_denied", r.status_code == 302 and loc.get("error") == ["access_denied"])
    check("approval prompt named ChatGPT with its real web address", prompts[-1] == ("ChatGPT", "chatgpt.com", True))
    r = authorize(verifier, True)
    loc = parse_qs(urlparse(r.headers.get("location", "")).query)
    check("person clicks Allow: app gets a code and its state back", r.status_code == 302
          and r.headers["location"].startswith(cb) and loc.get("state") == ["xyz"] and "code" in loc)
    code = loc["code"][0]
    tok = lambda form: http.post(asm["token_endpoint"], data=form)
    bad = tok({"grant_type": "authorization_code", "code": code, "client_id": cid, "redirect_uri": cb, "code_verifier": "wrong"})
    check("wrong PKCE verifier refused", bad.status_code == 400)
    check("and that code is now used up", tok({"grant_type": "authorization_code", "code": code, "client_id": cid,
                                               "redirect_uri": cb, "code_verifier": verifier}).status_code == 400)
    code = parse_qs(urlparse(authorize(verifier, True).headers["location"]).query)["code"][0]
    t = tok({"grant_type": "authorization_code", "code": code, "client_id": cid, "redirect_uri": cb, "code_verifier": verifier})
    check("right verifier: access and refresh tokens", t.status_code == 200 and t.json()["token_type"] == "Bearer")
    access, refresh = t.json()["access_token"], t.json()["refresh_token"]

    print("== using Anki through the address")
    H = {"Authorization": f"Bearer {access}"}
    init = http.post(addr, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, headers=H)
    check("initialize works", init.status_code == 200 and init.json()["result"]["serverInfo"]["name"] == "anki-plus")
    tl = http.post(addr, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, headers=H).json()
    check("tools listed", len(tl["result"]["tools"]) > 40)
    call = http.post(addr, json={"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                 "params": {"name": "search_notes", "arguments": {"query": ""}}}, headers=H).json()
    check("a tool call reads the cards", "What pumps blood?" in call["result"]["content"][0]["text"])
    blocked = http.post(addr, json={"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                    "params": {"name": "run_python", "arguments": {"code": "1"}}}, headers=H).json()
    check("same safety settings apply (raw access stays off)", blocked["result"]["isError"])
    check("connected apps lists ChatGPT", [a["name"] for a in remote.connected_apps()] == ["ChatGPT"])

    print("== tokens")
    check("made-up token refused", http.post(addr, json={"jsonrpc": "2.0", "id": 5, "method": "tools/list"},
                                             headers={"Authorization": "Bearer made-up"}).status_code == 401)
    r2 = tok({"grant_type": "refresh_token", "refresh_token": refresh, "client_id": cid})
    check("refresh gives new tokens", r2.status_code == 200 and r2.json()["access_token"] != access)
    check("a refresh token works only once", tok({"grant_type": "refresh_token", "refresh_token": refresh}).status_code == 400)
    access2 = r2.json()["access_token"]

    print("== removing an app")
    remote.remove_app(cid)
    check("removed app loses access at once", http.post(addr, json={"jsonrpc": "2.0", "id": 6, "method": "tools/list"},
                                                        headers={"Authorization": f"Bearer {access2}"}).status_code == 401)
    check("connected apps is empty", remote.connected_apps() == [])

    print("== spam protection")
    reg2 = http.post(asm["registration_endpoint"], json={"client_name": "Totally ChatGPT", "redirect_uris": ["https://evil.example/cb"]}).json()
    authorize(verifier, False, client_id=reg2["client_id"], redirect="https://evil.example/cb")
    check("an unknown app is shown by its real web address, not its claimed name", prompts[-1] == ("Totally ChatGPT", "evil.example", False))
    for _ in range(5):
        authorize(verifier, False, client_id=reg2["client_id"], redirect="https://evil.example/cb")
    n_before = len(prompts)
    r = authorize(verifier, False, client_id=reg2["client_id"], redirect="https://evil.example/cb")
    check("too many approval requests: no more pop-ups for a while", r.status_code == 429 and len(prompts) == n_before)
    check("mismatched return address refused without a pop-up",
          authorize(verifier, True, redirect="https://evil.example/steal").status_code == 400 and len(prompts) == n_before)

    print("== turning it off")
    client.stop(); time.sleep(0.5)
    deadline = time.time() + 90
    while time.time() < deadline and http.post(addr, json={}).status_code != 503:
        time.sleep(5)
    check("after turning off, the address says Anki is offline", http.post(addr, json={}).status_code == 503)
finally:
    if relay_proc:
        relay_proc.terminate()
print(f"\n{ok} passed, {fail} failed")
col.close()
sys.exit(1 if fail else 0)
