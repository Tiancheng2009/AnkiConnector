"""Large images through the relay: requests and answers over PIECE bytes travel in pieces (remote.py <-> relay/src/index.js).

Fast unit checks, no relay or Anki needed (the end-to-end run through `wrangler dev` is in tests/test_remote.py):
remote._assemble putting a request back together, RelayClient._answer sending a big answer in pieces only when the relay
said it takes them (x-aiconnector-chunks: 1), the ?chunks=1 the add-on connects with, handle_request taking item["raw"],
and the limits being the same on both sides. Run from the repo root."""
import base64, hashlib, importlib.util, json, os, re, socket, sys, tempfile, threading, time, types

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

PIECE, MAX_BODY = remote.PIECE, remote.MAX_BODY

def split(rid, body, **head):
    """A request as the relay sends it in pieces: the head (no body), then each piece as base64 of its own."""
    pieces = [body[i:i + PIECE] for i in range(0, len(body), PIECE)]
    return [{"rid": rid, **head, "parts": len(pieces)}] + \
           [{"rid": rid, "part": i, "data": base64.b64encode(p).decode()} for i, p in enumerate(pieces)]

def feed(assembling, msgs):
    return [remote._assemble(assembling, m) for m in msgs]


print("== remote._assemble: a request in pieces")
body = os.urandom(PIECE * 3 + 1234)     # a large image: 4 pieces, the last one short
asm = {}
out = feed(asm, split("r1", body, method="POST", path="/mcp", headers={"a": "b"}))
check("nothing is handed on until the last piece is in", out[:-1] == [None] * (len(out) - 1))
whole = out[-1]
check("the last piece gives the whole request", isinstance(whole, dict) and whole.get("raw") == body)
check("its head is kept (method, path, headers, rid)", whole and whole["method"] == "POST" and whole["path"] == "/mcp"
      and whole["headers"] == {"a": "b"} and whole["rid"] == "r1")
check("'parts' is gone from the whole request", whole and "parts" not in whole)
check("nothing is left half-assembled", asm == {})

out = feed({}, split("one", b"x" * (PIECE + 1)))
check("just over one piece: 2 pieces, put back together", out[-1] and out[-1]["raw"] == b"x" * (PIECE + 1))
plain = {"rid": "small", "method": "POST", "path": "/mcp", "body": base64.b64encode(b"{}").decode()}
check("a small request (with body, no parts) passes straight through", remote._assemble({}, plain) is plain)

print("== two requests in pieces at once, interleaved")
a, b = os.urandom(PIECE * 2 + 5), os.urandom(PIECE + 7)
ma, mb = split("A", a), split("B", b)
asm, done = {}, []
for m in [ma[0], mb[0], ma[1], mb[1], ma[2], mb[2], ma[3]]:
    r = remote._assemble(asm, m)
    if r: done.append(r)
check("both arrive whole, each with its own bytes", {d["rid"]: d["raw"] for d in done} == {"A": a, "B": b})
check("... and nothing is left over", asm == {})

print("== pieces out of order or broken are dropped")
msgs = split("o", os.urandom(PIECE * 3))
asm = {}
out = feed(asm, [msgs[0], msgs[2], msgs[1], msgs[3]])
check("a piece out of order drops the request (no wrong image)", out == [None] * 4 and "o" not in asm)
asm = {}
out = feed(asm, [msgs[0], msgs[1], msgs[1]])
check("a repeated piece drops it too", out == [None] * 3 and asm == {})
check("a piece for an unknown request is ignored", remote._assemble({}, {"rid": "nobody", "part": 0, "data": "AA=="}) is None)
asm = {}
remote._assemble(asm, {"rid": "d", "parts": 2})
check("a piece whose data isn't text drops the request",
      remote._assemble(asm, {"rid": "d", "part": 0, "data": 5}) is None and asm == {})
asm = {}
out = feed(asm, [{"rid": "bad", "parts": 1}, {"rid": "bad", "part": 0, "data": "not base64!!"}])
check("a piece that isn't base64 drops the request (no crash)", out == [None, None] and asm == {})
check("parts: 0 isn't a request in pieces (passes through as it is)",
      remote._assemble({}, {"rid": "z", "parts": 0}) == {"rid": "z", "parts": 0})
check("parts that isn't a number isn't either", remote._assemble({}, {"rid": "z", "parts": "3"}) == {"rid": "z", "parts": "3"})

print("== size caps")
asm = {}
too_many = MAX_BODY // PIECE + 3
check("a head promising more pieces than MAX_BODY allows is refused",
      remote._assemble(asm, {"rid": "big", "parts": too_many}) is None and asm == {})
check("... while the most a MAX_BODY request needs is accepted",
      remote._assemble(asm, {"rid": "max", "parts": -(-MAX_BODY // PIECE)}) is None and "max" in asm)
# Pieces bigger than PIECE (a relay that lies) must not let more than MAX_BODY pile up.
asm = {}
parts = MAX_BODY // PIECE + 2
remote._assemble(asm, {"rid": "fat", "parts": parts})
huge = base64.b64encode(b"\0" * (4 * 1024 * 1024)).decode()   # 4 MB a piece, 8x the agreed size
dropped_at = None
for i in range(parts):
    if remote._assemble(asm, {"rid": "fat", "part": i, "data": huge}) is None and "fat" not in asm:
        dropped_at = i; break
check("oversized pieces: dropped once over MAX_BODY, before the last piece",
      dropped_at is not None and dropped_at < parts - 1 and (dropped_at + 1) * len(huge) > MAX_BODY * 4 // 3)
check("... and only then (not at the first piece)", dropped_at is not None and dropped_at * len(huge) <= MAX_BODY * 4 // 3 + 8)

print("== at most MAX_ASSEMBLING requests half-assembled at once")
asm = {}
for i in range(remote.MAX_ASSEMBLING + 3):
    remote._assemble(asm, {"rid": f"q{i}", "parts": 2})
check(f"never more than {remote.MAX_ASSEMBLING} kept", len(asm) == remote.MAX_ASSEMBLING)
check("the oldest unfinished ones made room", "q0" not in asm and "q2" not in asm and f"q{remote.MAX_ASSEMBLING + 2}" in asm)
newest = f"q{remote.MAX_ASSEMBLING + 2}"
got = feed(asm, [{"rid": newest, "part": 0, "data": "QQ=="}, {"rid": newest, "part": 1, "data": "Qg=="}])
check("the newest still finishes", got[-1] and got[-1]["raw"] == b"AB")


print("== RelayClient._answer: big answers in pieces only when the relay takes them")
class FakeWs:
    def __init__(self, chunks):
        if chunks is not None: self.chunks = chunks
        self.sent = []
    def send_text(self, text): self.sent.append(json.loads(text))

def answer(body, chunks, status=200, headers=None):
    real = remote.handle_request
    remote.handle_request = lambda state, item: (status, {"content-type": "image/png"} if headers is None else headers, body)
    try:
        ws = FakeWs(chunks)
        remote.RelayClient()._answer({}, ws, {"rid": "R"})
        return ws.sent
    finally:
        remote.handle_request = real

def rejoin(sent):
    head, rest = sent[0], sent[1:]
    return head, b"".join(base64.b64decode(m["data"]) for m in rest)

img = os.urandom(PIECE * 2 + 99)
sent = answer(img, True)
check("a big answer goes as a head + one message per piece", len(sent) == 1 + 3)
head, joined = rejoin(sent)
check("the head has rid, status, headers and parts, but no body",
      head == {"rid": "R", "status": 200, "headers": {"content-type": "image/png"}, "parts": 3})
check("the pieces are numbered 0, 1, 2 in order, all for this rid",
      [m.get("part") for m in sent[1:]] == [0, 1, 2] and all(m["rid"] == "R" for m in sent[1:]))
check("no piece holds more than PIECE bytes", all(len(base64.b64decode(m["data"])) <= PIECE for m in sent[1:]))
check("the pieces join back to the exact answer", joined == img)
check("the add-on's own _assemble reads the same format", feed({}, sent)[-1]["raw"] == img)

sent = answer(img, False)
check("an old relay (no x-aiconnector-chunks): one message with the whole body",
      len(sent) == 1 and "parts" not in sent[0] and base64.b64decode(sent[0]["body"]) == img)
sent = answer(img, None)
check("a ws without a chunks attribute at all: one message too", len(sent) == 1 and "body" in sent[0])
sent = answer(b"y" * PIECE, True)
check("exactly PIECE bytes: still one message", len(sent) == 1 and base64.b64decode(sent[0]["body"]) == b"y" * PIECE)
sent = answer(b"y" * (PIECE + 1), True)
check("PIECE + 1 bytes: two pieces", len(sent) == 3 and sent[0]["parts"] == 2 and rejoin(sent)[1] == b"y" * (PIECE + 1))
sent = answer(b"", True, status=202, headers={})
check("an empty answer: one message with an empty body", sent == [{"rid": "R", "status": 202, "headers": {}, "body": ""}])
sent = answer(b"z" * (MAX_BODY + 1), True)
check("an answer over MAX_BODY becomes a short 413 instead",
      len(sent) == 1 and sent[0]["status"] == 413 and
      json.loads(base64.b64decode(sent[0]["body"]))["error"] == "answer_too_large")
sent = answer(b"z" * MAX_BODY, True)
check("exactly MAX_BODY is still sent (in pieces)", sent[0].get("parts") == -(-MAX_BODY // PIECE)
      and sum(len(base64.b64decode(m["data"])) for m in sent[1:]) == MAX_BODY)

class BrokenWs(FakeWs):
    def send_text(self, text): raise OSError("connection lost")
real = remote.handle_request
remote.handle_request = lambda s, i: (200, {}, img)
try:
    w = BrokenWs(True); remote.RelayClient()._answer({}, w, {"rid": "R"})
    check("a connection lost while sending pieces doesn't raise (the relay times it out)", True)
except Exception as e:  # noqa: BLE001
    check(f"a connection lost while sending pieces doesn't raise ({e!r})", False)
remote.handle_request = lambda s, i: (_ for _ in ()).throw(RuntimeError("boom"))
w = FakeWs(True); remote.RelayClient()._answer({}, w, {"rid": "E"})
check("a crash in handle_request still answers (500)", len(w.sent) == 1 and w.sent[0]["status"] == 500)
remote.handle_request = real


print("== RelayClient._serve: a request in pieces is answered once it's whole")
class LoopWs(FakeWs):
    def __init__(self, texts, stop):
        super().__init__(True); self.texts = list(texts); self.stop = stop; self.lock = threading.Lock()
    def send_text(self, text):
        with self.lock: self.sent.append(json.loads(text))
    def recv(self, timeout=None):
        if self.texts: return self.texts.pop(0)
        time.sleep(0.05); return None
got_items = []
def fake_handle(state, item):
    got_items.append(item); return 200, {}, b"ok"
remote.handle_request = fake_handle
upload = os.urandom(PIECE * 2 + 10)
texts = [json.dumps(m) for m in split("S", upload, method="POST", path="/mcp")]
texts.insert(2, json.dumps({"rid": "small", "method": "GET", "path": "/x", "body": ""}))   # a small one in between
texts.insert(1, "[1, 2]")       # not an object: ignored
stop = threading.Event()
ws = LoopWs(texts, stop)
t = threading.Thread(target=remote.RelayClient()._serve, args=({}, ws, stop), daemon=True); t.start()
end = time.time() + 5
while time.time() < end and len(ws.sent) < 2: time.sleep(0.02)
stop.set(); t.join(10)
remote.handle_request = real
check("both the small request and the one in pieces were answered", sorted(m["rid"] for m in ws.sent) == ["S", "small"])
big = next((i for i in got_items if i.get("rid") == "S"), None)
check("handle_request got the big request's bytes as item['raw']", big is not None and big.get("raw") == upload)
check("each request was handled once (pieces aren't treated as requests)", len(got_items) == 2)


print("== handle_request takes item['raw'] like a base64 body")
state = {"base": "https://relay.example/u/abc", "relay": "https://relay.example", "id": "abc"}
meta = json.dumps({"redirect_uris": ["https://claude.ai/api/mcp/auth_callback"], "client_name": "Claude"}).encode()
s1, _, b1 = remote.handle_request(state, {"path": "/register", "method": "POST", "raw": meta})
s2, _, b2 = remote.handle_request(state, {"path": "/register", "method": "POST", "body": base64.b64encode(meta).decode()})
check("a request in pieces (raw bytes) is read the same as a base64 body",
      s1 == s2 == 201 and json.loads(b1)["client_name"] == json.loads(b2)["client_name"] == "Claude")
s3, _, _ = remote.handle_request(state, {"path": "/register", "method": "POST", "raw": "not bytes",
                                         "body": base64.b64encode(meta).decode()})
check("a 'raw' that isn't bytes is ignored (the body is used)", s3 == 201)


print("== connecting: ?chunks=1 out, x-aiconnector-chunks: 1 back")
check("the add-on asks for pieces when it connects",
      remote._ws_url({"relay": "https://relay.example", "id": "abc"}) == "wss://relay.example/u/abc/agent/connect?chunks=1")

def handshake(extra_header):
    """A server that accepts one WebSocket handshake (adding this header line); returns (ws, request line seen)."""
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
    seen = {}
    def serve():
        conn, _ = srv.accept()
        buf = b""
        while b"\r\n\r\n" not in buf: buf += conn.recv(4096)
        head = buf.decode("latin-1"); seen["line"] = head.split("\r\n", 1)[0]
        key = next(l.split(":", 1)[1].strip() for l in head.split("\r\n") if l.lower().startswith("sec-websocket-key:"))
        acc = base64.b64encode(hashlib.sha1((key + remote.WebSocket.GUID).encode()).digest()).decode()
        conn.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Accept: {acc}\r\n{extra_header}\r\n").encode())
        time.sleep(0.3); conn.close(); srv.close()
    threading.Thread(target=serve, daemon=True).start()
    url = remote._ws_url({"relay": f"http://127.0.0.1:{srv.getsockname()[1]}", "id": "abc"})
    ws = remote.WebSocket(url, {}, timeout=5)
    ws.sock.close()
    return ws, seen.get("line", "")

ws, line = handshake("x-aiconnector-chunks: 1\r\n")
check("the handshake request carries ?chunks=1", "/u/abc/agent/connect?chunks=1 " in line)
check("a relay that says x-aiconnector-chunks: 1 gets big answers in pieces", ws.chunks is True)
ws, _ = handshake("X-AIConnector-Chunks:1\r\n")
check("... whatever the header's case or spacing", ws.chunks is True)
ws, _ = handshake("")
check("an older relay (no header) gets whole answers", ws.chunks is False)
ws, _ = handshake("x-aiconnector-chunks: 0\r\n")
check("x-aiconnector-chunks: 0 doesn't count", ws.chunks is False)


print("== the relay (relay/src/index.js) agrees with the add-on")
js = open(os.path.join(ROOT, "relay", "src", "index.js"), encoding="utf-8").read()
def js_const(name):
    m = re.search(r"const\s+" + name + r"\s*=\s*([\d_]+)\s*;", js)
    return int(m.group(1).replace("_", "")) if m else None
check("same PIECE on both sides", js_const("PIECE") == PIECE)
check("same MAX_BODY on both sides", js_const("MAX_BODY") == MAX_BODY)
check("older add-ons keep the 1 MB request limit", js_const("LEGACY_MAX_BODY") == 1_000_000)
check("the relay reads ?chunks=1", 'searchParams.get("chunks") === "1"' in js)
check("the relay answers the 101 with x-aiconnector-chunks: 1", re.search(r'"x-aiconnector-chunks":\s*"1"', js) is not None)
check("an old add-on is told to update for large files", "Update the AIConnector add-on" in js)
check("a piece's head carries parts, pieces carry part + data",
      "parts: pieces.length" in js and re.search(r"\{\s*rid,\s*part,\s*data\s*\}", js) is not None)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
