"""The address stays the same: whatever breaks the connection, Anki keeps its address and gets back on by itself.

No relay or Anki needed: tiny local servers stand in for the relay's answers. Run from the repo root."""
import importlib.util, json, os, socket, sys, tempfile, threading, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.remote", os.path.join(ROOT, "remote.py"))
remote = importlib.util.module_from_spec(spec); sys.modules[spec.name] = remote; spec.loader.exec_module(remote)
tmp = tempfile.mkdtemp()
remote.user_files_dir = lambda: tmp

ok = fail = 0
def check(name, cond):
    global ok, fail
    if cond: ok += 1; print("  ok  ", name)
    else: fail += 1; print("  FAIL", name)

def wait_for(cond, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if cond(): return True
        time.sleep(0.02)
    return cond()


def answer_once(status, content_type, body):
    """A server that answers one WebSocket handshake with this HTTP response; returns its ws:// url."""
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
    def serve():
        conn, _ = srv.accept()
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += conn.recv(4096)
        data = body.encode()
        conn.sendall(f"HTTP/1.1 {status} X\r\ncontent-type: {content_type}\r\ncontent-length: {len(data)}\r\n\r\n".encode() + data)
        time.sleep(0.2); conn.close(); srv.close()
    threading.Thread(target=serve, daemon=True).start()
    return f"ws://127.0.0.1:{srv.getsockname()[1]}/u/x/agent/connect"

def handshake(status, content_type, body):
    try:
        remote.WebSocket(answer_once(status, content_type, body), {}, timeout=5)
    except Exception as e:  # noqa: BLE001
        return e
    return None


print("== only the relay itself can say the address is gone")
e = handshake(404, "application/json", json.dumps({"error": "unknown address"}))
check("the relay's own 'unknown address' counts as refused", isinstance(e, remote.AddressRefused))
e = handshake(401, "application/json", json.dumps({"error": "unauthorized"}))
check("the relay's own 'unauthorized' counts as refused", isinstance(e, remote.AddressRefused))
e = handshake(403, "text/html", "<html>Sign in to the Wi-Fi</html>")
check("a 403 page from a Wi-Fi portal or firewall is just network trouble", isinstance(e, ConnectionError)
      and not isinstance(e, remote.AddressRefused))
e = handshake(404, "text/html", "<html>Not found</html>")
check("a 404 page from something else on the way is just network trouble", isinstance(e, ConnectionError))
e = handshake(401, "application/json", json.dumps({"error": "something else"}))
check("another JSON 401 is just network trouble", isinstance(e, ConnectionError))


# ---- a pretend relay connection for the client's loop
class FakeWS:
    def __init__(self, script):
        self.script, self.closed = list(script), False
    def send_text(self, text): pass
    def recv(self, timeout):
        if self.closed: raise remote.Closed("connection closed")
        if self.script:
            step = self.script.pop(0)
            if isinstance(step, Exception): raise step
            return step
        time.sleep(min(timeout or 0.05, 0.05)); return None
    def close(self): self.closed = True

remote.save_state({"relay": "https://relay.example", "id": "i" * 22, "secret": "s", "base": "https://relay.example/u/" + "i" * 22,
                   "clients": {}, "codes": {}, "tokens": {}})
address_before = remote.address()
remote.RETRY_SLOW = 0.3
remote.RETRY_MAX = 0.2
remote.TAKEOVER_GRACE = 0.6

print("== the relay says it doesn't know the address")
attempts = []
def refused_then_ok(url, headers, **kw):
    attempts.append(time.time())
    if len(attempts) <= 2: raise remote.AddressRefused("unknown address")
    return FakeWS([])
client = remote.RelayClient(); client.connect = refused_then_ok; client.start()
check("shown as a problem, with a hint", wait_for(lambda: client.status == "error") and "no longer knows" in client.error)
check("but it doesn't give up: it keeps the address and is back once the relay knows it again",
      wait_for(lambda: client.status == "online") and len(attempts) == 3)
check("the address didn't change", remote.address() == address_before)
client.stop()

print("== a 403/404 from the network on the way")
attempts.clear()
def blocked_then_ok(url, headers, **kw):
    attempts.append(1)
    if len(attempts) <= 3: raise ConnectionError("HTTP 403")
    return FakeWS([])
client = remote.RelayClient(); client.connect = blocked_then_ok; client.start()
check("retried quickly like any network trouble, then online", wait_for(lambda: client.status == "online"))
client.stop()

print("== another copy of Anki takes the address for a while")
other_online = [True]
probes = []
class Probe:
    def post(self, url, **kw):
        probes.append(url); return types.SimpleNamespace(status_code=401 if other_online[0] else 503)
attempts.clear()
def replaced_once(url, headers, **kw):
    attempts.append(1)
    return FakeWS([remote.Closed("closed by the relay (replaced by a newer connection)")] if len(attempts) == 1 else [])
client = remote.RelayClient(Probe()); client.connect = replaced_once; client.start()
check("pauses instead of fighting over it", wait_for(lambda: client.status == "error") and "Another copy" in client.error)
time.sleep(1)
check("while the other copy answers, it stays paused (and doesn't reconnect)", client.status == "error" and len(attempts) == 1
      and probes and probes[-1].endswith("/mcp"))
# A relay restart drops the other copy for a moment; it reconnects within seconds. This copy mustn't grab the address
# in that gap (it would pause the copy the person is using).
seen = len(probes)
other_online[0] = False
wait_for(lambda: len(probes) > seen, 2)
time.sleep(0.1); other_online[0] = True
time.sleep(1.5)
check("a moment offline (a relay restart) doesn't make it take the address from the other copy",
      client.status == "error" and len(attempts) == 1)
other_online[0] = False
check("once the other copy closes, it takes the address back by itself", wait_for(lambda: client.status == "online")
      and len(attempts) == 2)
client.stop()

print("== turning it off and on again quickly")
def slow_connect(url, headers, **kw):
    time.sleep(0.3); return FakeWS([])
client = remote.RelayClient(); client.connect = slow_connect
client.start(); time.sleep(0.05)
client.stop(); client.start()                   # the first thread is still connecting when it's started again
check("it comes back on (the restart isn't lost)", wait_for(lambda: client.status == "online"))
time.sleep(0.5)
check("and stays on: the old thread doesn't turn it off as it finishes", client.status == "online")
client.stop()
check("off means off", client.status == "off")

print("== a refresh answer lost when the connection breaks")
cid = "c1"
with remote._lock:
    st = remote.load_state(); st["clients"][cid] = {"redirect_uris": [], "label": "ChatGPT", "host": "chatgpt.com",
                                                    "known": True, "created": 0}
    first = remote._issue(st, cid); remote.save_state(st)
def refresh(token, at=None):
    real = remote._now
    if at: remote._now = lambda: real() + at
    try:
        return remote._token({}, f"grant_type=refresh_token&refresh_token={token}&client_id={cid}".encode())
    finally:
        remote._now = real
s1, _, b1 = refresh(first["refresh_token"])
check("refresh works", s1 == 200)
s2, _, b2 = refresh(first["refresh_token"])
check("the app never got the answer and tries the old token again: still works (no signing in again)", s2 == 200)
s3, _, _ = refresh(first["refresh_token"], at=remote.REFRESH_GRACE + 5)
check("but the old token ends a few minutes later", s3 == 400)
s4, _, _ = refresh(json.loads(b2)["refresh_token"], at=remote.REFRESH_GRACE + 5)
check("the new one keeps working", s4 == 200)

print("== the address isn't replaced by a stray space in the relay setting")
class NoHTTP:
    def post(self, *a, **k): raise AssertionError("asked the relay for a new address")
try:
    remote.register(" https://relay.example/ ", NoHTTP()); kept = True
except AssertionError:
    kept = False
check("same relay, same address", kept and remote.address() == address_before)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
