"""Check my connection: each fault is found, explained, and paired with the right fix. No Anki or network needed."""
import importlib.util, json, os, sys, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("diagnostics", os.path.join(ROOT, "diagnostics.py"))
d = importlib.util.module_from_spec(spec); sys.modules["diagnostics"] = d; spec.loader.exec_module(d)

RELAY = "https://aiconnector-relay.example.workers.dev"
ID = "AbCdEfGhIjKlMnOpQrStUv"
SECRET, TOKEN = "relay-secret-XYZ", "local-token-123"


class Resp:
    def __init__(self, status=200, text="", headers=None, data=None):
        self.status_code, self.text, self.headers, self._data = status, text, headers or {}, data
    def json(self):
        return self._data


class FakeHTTP:
    def __init__(self, **faults):
        self.f = faults
    def get(self, url, **kw):
        if self.f.get("offline"):
            raise type("ConnectionError", (Exception,), {})("no route")
        if url == RELAY + "/":
            return Resp(200, "AIConnector relay. This address is used by the AIConnector Anki add-on.\n")
        if "/.well-known/oauth-authorization-server/u/" in url:
            return Resp(200, data={"issuer": f"{RELAY}/u/{ID}", "registration_endpoint": f"{RELAY}/u/{ID}/register",
                                   "code_challenge_methods_supported": ["S256"]})
        return Resp(404)
    def post(self, url, **kw):
        if url.startswith("http://127.0.0.1"):
            if self.f.get("local_down"):
                raise type("ConnectionError", (Exception,), {})("refused")
            return Resp(200, data={"result": {}})
        if self.f.get("offline"):
            raise type("ConnectionError", (Exception,), {})("no route")
        if self.f.get("relay_says") is not None:
            return Resp(self.f["relay_says"])
        return Resp(401, headers={"www-authenticate": f'Bearer resource_metadata="{RELAY}/.well-known/x"'})


class FakeRemote:
    def __init__(self, apps=True, state=None):
        self.state = state if state is not None else {"relay": RELAY, "id": ID, "secret": SECRET, "base": f"{RELAY}/u/{ID}"}
        self.apps = [{"name": "ChatGPT"}] if apps else []
    def load_state(self): return dict(self.state)
    def address(self, state=None):
        st = self.state if state is None else state
        return f"{st['base']}/mcp" if st.get("base") else None
    def connected_apps(self): return self.apps


class Client:
    def __init__(self, status="online", error=""):
        self.status, self.error = status, error


def mcp(msg):
    if msg["method"] == "tools/list":
        return {"result": {"tools": [{}] * 60}}
    return {"result": {"content": [{"text": json.dumps({"notes": 10, "cards": 12})}], "isError": False}}


def env(config=None, http=None, remote=None, client="online", client_error="", restart_to=None, col=True, mcp_fn=mcp):
    state = {"client": None if client is None else Client(client, client_error)}
    def restart():
        if restart_to:
            state["client"] = Client(*restart_to)
    cfg = {"remote_access": True, "relay_url": RELAY, "port": 8767}
    cfg.update(config or {})
    return d.Env(config=lambda: cfg, collection_open=lambda: col, call_mcp=mcp_fn, remote=remote or FakeRemote(),
                 client=lambda: state["client"], restart_client=restart, http=http or FakeHTTP(),
                 local_url=lambda: "http://127.0.0.1:8767/mcp", local_token=lambda: TOKEN, version="0.1.0",
                 sleep=lambda s: None)


ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

def by_title(checks):
    return {c.title: c for c in checks}

print("== everything working")
res = d.run_checks(env())
check("every check passes", all(c.status == d.OK for c in res) and len(res) >= 10)
check("summary says so", d.summary(res) == "Everything is working.")
check("the round trip is timed", "ms" in by_title(res)["ChatGPT and Claude can reach Anki"].found)
check("progress is reported as each check finishes", (lambda seen: (d.run_checks(env(), seen.append), len(seen) == len(res))[1])([]))

print("== faults are found, with the right fix")
res = by_title(d.run_checks(env(config={"remote_access": False})))
c = res["ChatGPT and Claude chats are switched on"]
check("remote access off: flagged, and how to turn it on", c.status == d.WARN and "tick the switch" in c.fix)
check("remote access off: no relay checks run", "The internet can reach the relay" not in res)
res = by_title(d.run_checks(env(http=FakeHTTP(offline=True))))
c = res["The internet can reach the relay"]
check("no internet: fails with internet advice", c.status == d.FAIL and "internet connection" in c.fix and "no connection" in c.found)
res = by_title(d.run_checks(env(client="connecting", restart_to=("online",))))
check("dropped connection: reconnects by itself and passes", res["Anki is connected to the relay"].status == d.OK)
res = by_title(d.run_checks(env(client=None, restart_to=("connecting",))))
c = res["Anki is connected to the relay"]
check("can't reconnect: fails with network advice", c.status == d.FAIL and "firewall" in c.fix)
res = by_title(d.run_checks(env(client="error", client_error="The relay no longer knows this address. Get a new address.")))
c = res["Anki is connected to the relay"]
check("relay forgot the address: says to get a new address", c.status == d.FAIL and "Get a new address" in c.fix)
res = by_title(d.run_checks(env(client="error", client_error="Another copy of Anki is using this address, so this one stopped.")))
check("another Anki took over: says to close it", "Close any other copy of Anki" in res["Anki is connected to the relay"].fix)
res = by_title(d.run_checks(env(http=FakeHTTP(relay_says=503))))
check("relay can't reach Anki: fails", res["ChatGPT and Claude can reach Anki"].status == d.FAIL)
res = by_title(d.run_checks(env(remote=FakeRemote(apps=False))))
c = res["Apps are connected"]
check("no apps yet: explains adding the connector and clicking Allow", c.status == d.WARN and "Allow" in c.fix)
res = by_title(d.run_checks(env(config={"restrict_edits": True, "allowed_edit_tools": []})))
check("restrict edits with nothing allowed: warns it can't change anything",
      res["Your settings allow changes"].status == d.WARN)
res = by_title(d.run_checks(env(config={"enable_raw_access": True})))
check("raw access on: warns", res["Risky powers are off"].status == d.WARN)
res = by_title(d.run_checks(env(col=False)))
check("no profile open: fails with how to open it", res["Anki is open"].status == d.FAIL and "Switch Profile" in res["Anki is open"].fix)
res = by_title(d.run_checks(env(remote=FakeRemote(state={}))))
check("no address yet: says to switch it off and on", res["You have an address"].status == d.FAIL)
res = by_title(d.run_checks(env(remote=FakeRemote(state={"relay": "https://old.example", "id": ID, "secret": SECRET,
                                                           "base": f"https://old.example/u/{ID}"}))))
check("address from another relay: says to get a new one", "Get a new address" in res["You have an address"].fix)
res = by_title(d.run_checks(env(http=FakeHTTP(local_down=True))))
c = res["The Claude desktop extension can connect"]
check("local connection down: only a warning (ChatGPT/Claude chats still fine)", c.status == d.WARN and "Restart Anki" in c.fix)
def broken(msg): raise RuntimeError("boom")
res = by_title(d.run_checks(env(mcp_fn=broken)))
check("tools broken: fails with restart advice", res["The add-on's tools work"].status == d.FAIL)
check("summary points to the first problem", d.summary(list(res.values())).startswith("Found"))

print("== times")
import re as _re
check("local time reads like 'Wed, Nov 4, 2026 at 12:31:05 PM'", _re.fullmatch(r"\w{3}, \w{3} \d{1,2}, \d{4} at \d{1,2}:\d{2}:\d{2} [AP]M", d.local_time(1793816465)) is not None)
c = Client("online"); c.connected_at = 1793816465
res = by_title(d.run_checks(d.Env(**{**env().__dict__, "client": lambda: c})))
check("the connection check shows when it connected", res["Anki is connected to the relay"].found.startswith("Connected since ")
      and d.local_time(1793816465) in res["Anki is connected to the relay"].found)

print("== the report")
text = d.report(d.run_checks(env(http=FakeHTTP(offline=True))), "0.1.0")
check("report has the results and fixes", "[FAIL] The internet can reach the relay" in text and "What to do:" in text)
check("report never contains secrets or the full address", SECRET not in text and TOKEN not in text and ID not in text)
check("address shown masked", d._mask(f"{RELAY}/u/{ID}/mcp") == f"{RELAY}/u/AbCd…/mcp")
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
