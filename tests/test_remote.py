"""Remote access end to end: the add-on <-> the real relay Worker <-> a client that signs in like ChatGPT/Claude.

Uses the relay at $RELAY_URL, or starts one with `npx wrangler dev` (needs Node). Run from the repo root
(needs `pip install anki requests`)."""
import base64, hashlib, importlib.util, json, os, re, secrets, socket, subprocess, sys, tempfile, threading, time, types
from urllib.parse import parse_qs, urlencode, urlparse

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
http = requests.Session(); http.trust_env = False          # talk to the local relay directly

relay_proc = None
RELAY = os.environ.get("RELAY_URL")
if RELAY:
    # Right after `wrangler deploy` Cloudflare is still rolling out the new version, which can restart the relay's
    # mailboxes and drop the add-on's connection mid-test. Let the rollout settle before testing the live relay.
    settle = float(os.environ.get("RELAY_SETTLE_SECONDS", "60"))
    print(f"Waiting {settle:g}s for the deployed relay to settle..."); sys.stdout.flush()
    time.sleep(settle)
else:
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
tools = load("tools"); server = load("server"); remote = load("remote")
asked = []
def _ask_change(app, title, details, can_undo):
    asked.append((app, title)); return True
tools.ask_change = _ask_change
remote.user_files_dir = lambda: tmp
remote.handle_mcp = server.handle
answers = []                                   # what the person at Anki clicks, in order
prompts = []
def ask(name, host, known):
    prompts.append((name, host, known)); return answers.pop(0) if answers else False
remote.ask_approval = ask

# The last few relay answers, so a failure shows what the relay actually said. Public CI logs: only the status,
# content type and the error/message of a JSON body are shown, never tokens, secrets or codes.
recent = []
def _remember(r, *a, **k):
    recent.append(r); del recent[:-3]
http.hooks["response"].append(_remember)
def describe(r):
    try:
        body = r.json()
        shown = {k: body[k] for k in ("error", "message") if isinstance(body, dict) and k in body}
        text = f"json keys={sorted(body) if isinstance(body, dict) else type(body).__name__} {shown}"
    except ValueError:
        text = "body=" + repr(r.text[:120]) if "html" not in r.headers.get("content-type", "") else "html page"
    return f"{r.request.method} {re.sub(r"/u/[^/]+", "/u/<id>", urlparse(r.url).path)[:60]} -> {r.status_code} {r.headers.get('content-type', '')} {text}"
def show_recent():
    for r in recent:
        print("    relay said: " + describe(r))

# Live relay only: after a deploy, Cloudflare restarts the relay's mailboxes to load the new code, at a moment the
# fixed wait above can't predict. That drops the add-on's connection and the add-on reconnects within seconds, as it
# does for real users. A request landing in that gap gets 503 anki_offline from the relay itself, without reaching
# the add-on, so sending it again can't repeat anything. Wait for the reconnect and resend, a few times at most;
# more restarts than that is a real problem and fails. Local runs (wrangler dev) never restart, so they stay strict.
MAX_RESTARTS = 3
restarts = 0
watching = False                               # on while the add-on is supposed to be connected
def _offline(r):
    try: return r.status_code == 503 and r.json().get("error") == "anki_offline"
    except ValueError: return False
_send = http.request
def _request(method, url, **kw):
    global restarts
    r = _send(method, url, **kw)
    if relay_proc or not watching or not _offline(r) or restarts >= MAX_RESTARTS:
        return r
    restarts += 1
    print(f"NOTE relay restarted and dropped the add-on's connection ({restarts} of {MAX_RESTARTS} allowed); "
          "waiting for the reconnect"); sys.stdout.flush()
    for _ in range(30):
        time.sleep(1)
        r = _send(method, url, **kw)
        if not _offline(r): break
    return r
http.request = _request
# The add-on's own requests (a paused Anki asking whether another copy still answers) must not go through the resend
# above: "offline" is exactly the answer it's waiting for, and resending would hold it up until the test times out.
addon_http = requests.Session(); addon_http.trust_env = False

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        show_recent()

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
    up = {"Upgrade": "websocket", "Connection": "Upgrade", "Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ=="}
    check("agent with the wrong secret is refused",
          http.get(f"{RELAY}/u/{state['id']}/agent/connect", headers={**up, "Authorization": "Bearer nope"}).status_code == 401)
    check("agent must use a WebSocket", http.get(f"{RELAY}/u/{state['id']}/agent/connect",
          headers={"Authorization": f"Bearer {state['secret']}"}).status_code == 426)
    check("the old long-poll endpoint is gone", http.get(f"{RELAY}/u/{state['id']}/agent/next",
          headers={"Authorization": f"Bearer {state['secret']}"}).status_code == 404)
    client = remote.RelayClient(addon_http); client.start()
    for _ in range(50):
        if client.status == "online": break
        time.sleep(0.1)
    check("background connection is online", client.status == "online")
    watching = True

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
    check("a used refresh token still works for a moment (its answer may have been lost when the connection broke)",
          tok({"grant_type": "refresh_token", "refresh_token": refresh}).status_code == 200)
    real_now = remote._now
    remote._now = lambda: real_now() + remote.REFRESH_GRACE + 5
    check("but not after that", tok({"grant_type": "refresh_token", "refresh_token": refresh}).status_code == 400)
    remote._now = real_now
    access2 = r2.json()["access_token"]

    print("== removing an app")
    remote.remove_app(cid)
    check("removed app loses access at once", http.post(addr, json={"jsonrpc": "2.0", "id": 6, "method": "tools/list"},
                                                        headers={"Authorization": f"Bearer {access2}"}).status_code == 401)
    check("connected apps is empty", remote.connected_apps() == [])

    reg3 = http.post(asm["registration_endpoint"], json={"client_name": "Claude", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]}).json()
    v3 = secrets.token_urlsafe(48)
    code3 = parse_qs(urlparse(authorize(v3, True, client_id=reg3["client_id"], redirect="https://claude.ai/api/mcp/auth_callback").headers["location"]).query)["code"][0]
    t3 = tok({"grant_type": "authorization_code", "code": code3, "client_id": reg3["client_id"],
              "redirect_uri": "https://claude.ai/api/mcp/auth_callback", "code_verifier": v3})
    check("Claude signs in the same way", t3.status_code == 200 and prompts[-1] == ("Claude", "claude.ai", True))
    H2 = {"Authorization": f"Bearer {t3.json()['access_token']}"}

    print("== spam protection")
    remote._prompt_times.clear()                # start the 10-minute window fresh for this section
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

    print("== the sleeping connection")
    remote.PING_EVERY = 1                       # ping every second for this test (normally once a minute)
    time.sleep(3.5)
    check("pings are answered: still online", client.status == "online")
    remote.PING_EVERY = 60
    t_rows = http.post(addr, json={"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                                   "params": {"name": "count", "arguments": {"query": ""}}}, headers=H2)
    check("requests still work after idling", t_rows.status_code == 200)
    old_ws = client.ws
    old_ws.sock.shutdown(socket.SHUT_RDWR)      # the network drops (wakes the listener, like a real drop)
    for _ in range(150):
        time.sleep(0.1)
        if client.status == "online" and client.ws is not None and client.ws is not old_ws:
            break
    time.sleep(0.5)
    check("reconnects by itself after the network drops", client.status == "online"
          and http.post(addr, json={"jsonrpc": "2.0", "id": 10, "method": "tools/list"}, headers=H2).status_code == 200)
    big = http.post(addr, json={"jsonrpc": "2.0", "id": 11, "method": "tools/list", "params": {"pad": "x" * 200_000}}, headers=H2)
    check("large messages pass through", big.status_code == 200)

    print("== large images, in pieces")
    check("the add-on and the relay both take messages in pieces", client.ws is not None and client.ws.chunks)
    # 6 MB by default: far over the old 1 MB limit. The "Preview relay" workflow sets IMAGE_MB=23, about the largest
    # image that fits the relay's 32 MB as base64, to check the real Cloudflare memory and message limits.
    image_mb = float(os.environ.get("IMAGE_MB", "6"))
    image = b"\x89PNG\r\n\x1a\n" + os.urandom(int(image_mb * 1_000_000))
    up = http.post(addr, json={"jsonrpc": "2.0", "id": 20, "method": "tools/call", "params": {"name": "store_media",
                   "arguments": {"filename": "big.png", "data_base64": base64.b64encode(image).decode()}}}, headers=H2)
    stored = json.loads(up.json()["result"]["content"][0]["text"]) if up.status_code == 200 else {}
    check(f"a {image_mb:g} MB image goes up to Anki whole", stored.get("bytes") == len(image))
    down = http.post(addr, json={"jsonrpc": "2.0", "id": 21, "method": "tools/call", "params": {"name": "get_media",
                     "arguments": {"filename": stored.get("filename", "big.png")}}}, headers=H2)
    got = down.json()["result"]["content"][0] if down.status_code == 200 else {}
    check("and comes back from Anki whole, as an image", got.get("type") == "image"
          and base64.b64decode(got.get("data", "")) == image)
    huge = http.post(addr, data=b"x" * 33_000_000, headers={**H2, "content-type": "application/json"})
    check("a request over 32 MB is refused by the relay", huge.status_code == 413)
    check("and the connection is still fine afterwards", http.post(addr, json={"jsonrpc": "2.0", "id": 22,
          "method": "tools/list"}, headers=H2).status_code == 200)
    # An add-on from before pieces (no ?chunks=1) keeps the old 1 MB limit for requests, with a clear message.
    old = remote.WebSocket(remote._ws_url(state).split("?")[0], {"Authorization": f"Bearer {state['secret']}"})
    old.send_text("ping"); old.recv(5)
    r = http.post(addr, data=b"x" * 2_000_000, headers={**H2, "content-type": "application/json"})
    check("an older add-on gets a 'please update' answer for a big request instead of a broken message",
          r.status_code == 413 and "Update" in r.json().get("message", ""))
    old.close()
    client.stop()                               # the older add-on took the address; this Anki starts afresh
    client = remote.RelayClient(addon_http); client.start()
    for _ in range(50):
        if client.status == "online": break
        time.sleep(0.1)
    check("the current add-on takes the address back", http.post(addr, json={"jsonrpc": "2.0", "id": 23,
          "method": "tools/list"}, headers=H2).status_code == 200)
    many = []
    def one(i):
        many.append(http.post(addr, json={"jsonrpc": "2.0", "id": 100 + i, "method": "tools/call",
                                          "params": {"name": "count", "arguments": {"query": ""}}}, headers=H2).status_code)
    ts = [threading.Thread(target=one, args=(i,)) for i in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    check("several requests at once all answered", many == [200] * 8)

    print("== a connection that goes silent (laptop sleep, Wi-Fi change)")
    # Anki's old connection stops answering without closing. Requests already sent down it must not hang for
    # minutes: once Anki reconnects, the relay sends a safe (GET) request again on the new connection and tells the
    # app at once about one it can't safely resend.
    client.stop()
    silent = remote.WebSocket(remote._ws_url(state), {"Authorization": f"Bearer {state['secret']}"})
    silent.send_text("ping"); silent.recv(5)                # the relay sees it as Anki's live connection
    got = {}
    def timed(key, method, url, **kw):
        t0 = time.time()
        try:
            r = _send(method, url, timeout=60, **kw); got[key] = (r, time.time() - t0)
        except requests.RequestException as e:
            got[key] = (e, time.time() - t0)
    tg = threading.Thread(target=timed, args=("get", "GET", as_url)); tg.start()
    tp = threading.Thread(target=timed, args=("post", "POST", addr),
                          kwargs={"json": {"jsonrpc": "2.0", "id": 13, "method": "tools/list"}, "headers": H2}); tp.start()
    time.sleep(1.5)
    client = remote.RelayClient(addon_http); client.start()       # Anki notices and reconnects
    tg.join(30); tp.join(30)
    r, took = got.get("get", (None, 99))
    check("an in-flight sign-in lookup is answered by the reconnected Anki within seconds",
          isinstance(r, requests.Response) and r.status_code == 200 and r.json().get("issuer") == issuer and took < 15)
    r, took = got.get("post", (None, 99))
    check("an in-flight call that can't be resent safely gets a quick 'try again', not minutes of waiting",
          isinstance(r, requests.Response) and r.status_code == 503 and took < 15)
    silent.sock.close()
    for _ in range(50):
        if client.status == "online": break
        time.sleep(0.1)
    check("and the next call works", http.post(addr, json={"jsonrpc": "2.0", "id": 14, "method": "tools/list"},
                                               headers=H2).status_code == 200)

    print("== waking from sleep")
    jump = [0.0]
    real_time = remote.time
    remote.time = types.SimpleNamespace(time=lambda: real_time.time() + jump[0], sleep=real_time.sleep)
    before = client.ws
    jump[0] = 600                                            # the clock jumps 10 minutes: the computer slept
    for _ in range(100):
        time.sleep(0.1)
        if client.status == "online" and client.ws is not None and client.ws is not before:
            break
    remote.time = real_time
    check("after the computer sleeps, Anki reconnects within seconds instead of waiting for a missing pong",
          client.ws is not before and client.status == "online")
    check("and calls work right away", http.post(addr, json={"jsonrpc": "2.0", "id": 15, "method": "tools/list"},
                                                 headers=H2).status_code == 200)
    remote.RETRY_SLOW = 1                       # a paused Anki checks every second in this test (normally every few minutes)
    remote.TAKEOVER_GRACE = 6                   # and asks again 6 s after finding the address offline (normally 20 s)
    second = remote.RelayClient(addon_http); second.start()
    for _ in range(100):
        time.sleep(0.1)
        if client.status == "error" and second.status == "online":
            break
    check("a second Anki on the same address takes over; the first pauses instead of fighting",
          client.status == "error" and "Another copy of Anki" in client.error and second.status == "online")
    check("and requests reach the new one", http.post(addr, json={"jsonrpc": "2.0", "id": 12, "method": "tools/list"},
                                                      headers=H2).status_code == 200)
    time.sleep(2.5)
    check("while the second one is open, the first stays paused", client.status == "error" and second.status == "online")
    # A relay restart (Cloudflare does one after every deploy) drops the copy in use; it is back a few seconds later.
    # The paused copy mustn't take the address in that gap. (This is what failed the Deploy relay run of 2026-11-30.)
    reconnect, dropped = second.connect, second.ws
    second.connect = lambda *a, **k: (time.sleep(2), reconnect(*a, **k))[1]
    dropped.sock.close()
    for _ in range(100):
        time.sleep(0.1)
        if second.status == "online" and second.ws not in (None, dropped):
            break
    second.connect = reconnect
    time.sleep(6)
    check("a relay restart that drops the copy in use doesn't hand the address to the paused one",
          client.status == "error" and second.status == "online")
    second.stop()
    for _ in range(200):
        time.sleep(0.1)
        if client.status == "online":
            break
    remote.RETRY_SLOW, remote.TAKEOVER_GRACE = 300, 20
    check("once the second one closes, the first takes the same address back by itself", client.status == "online"
          and http.post(addr, json={"jsonrpc": "2.0", "id": 16, "method": "tools/list"}, headers=H2).status_code == 200)

    print("== Connection Status, for real")
    diag = load("diagnostics")
    denv = diag.Env(config=lambda: {"remote_access": True, "relay_url": RELAY}, collection_open=lambda: True,
                    call_mcp=server.handle, remote=remote, client=lambda: client, restart_client=client.start,
                    http=http, local_url=lambda: "http://127.0.0.1:9/mcp", local_token=lambda: "x")
    results = {c.title: c for c in diag.run_checks(denv)}
    for title in ("Anki is open", "The add-on's tools work", "The internet can reach the relay", "You have an address",
                  "Anki is connected to the relay", "ChatGPT and Claude can reach Anki", "Sign-in is ready", "Apps are connected"):
        check(f"check passes against the real relay: {title}", results.get(title) and results[title].status == "ok")
    check("no problems found", not any(c.status == "fail" for c in results.values()))

    print("== turning it off")
    watching = False                            # from here on, offline is the expected answer
    client.stop(); time.sleep(1)
    check("after turning off, the address says Anki is offline right away", http.post(addr, json={}).status_code == 503)
except Exception:
    print("Crashed; the last answers from the relay were:"); show_recent(); sys.stdout.flush()
    raise
finally:
    if relay_proc:
        relay_proc.terminate()
print(f"\n{ok} passed, {fail} failed")
col.close()
sys.exit(1 if fail else 0)
