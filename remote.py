"""Remote access: lets regular ChatGPT and Claude chats use Anki through the AIConnector relay.

Off by default (config "remote_access"). When on, the add-on keeps one WebSocket open to the relay, which gives
this install a stable, unguessable https address. The relay side hibernates while idle, so an idle connection
costs (almost) nothing; a "ping" once a minute keeps it alive. ChatGPT and Claude add that address as a custom
connector and sign in with OAuth. The sign-in server lives here, in the add-on: every new app must be approved
in Anki by the person at the computer, and the relay only passes messages along.

Requests that arrive this way go through the same tools and settings as everything else (FSRS read-only,
restrict edits, raw access off, Anki must be open).
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import secrets
import socket
import ssl
import struct
import threading
import time
from typing import Any, Callable
from urllib.parse import parse_qs, urlencode, urlparse

ACCESS_TTL = 3600                 # seconds an access token lasts
REFRESH_TTL = 60 * 24 * 3600      # seconds a refresh token lasts (renewed on every use)
CODE_TTL = 300                    # seconds an approval code lasts
APPROVAL_WAIT = 120               # seconds the browser waits for the person to click Allow/Deny
MAX_CLIENTS = 20                  # registered apps kept (oldest unapproved dropped first)
PROMPTS_PER_10_MIN = 5            # approval pop-ups allowed in 10 minutes (stops spam)
PING_EVERY = 60                   # seconds between keep-alive pings (answered by the relay without waking it)
PONG_WAIT = 10                    # seconds to wait for "pong" (Cloudflare answers it at once) before reconnecting
WAKE_GAP = 40                     # a pause this long in the loop below means the computer slept: reconnect at once
RETRY_MAX = 15                    # longest wait between reconnect attempts, so Anki is back soon after the network is
RETRY_SLOW = 300                  # when the relay refused this address or another Anki holds it: check again this often
TAKEOVER_GRACE = 20               # a paused Anki that finds the address offline asks again this much later before taking it
PIECE = 524_288                   # bytes of body per WebSocket message when a big request or answer goes in pieces
MAX_BODY = 32_000_000             # bytes: the largest request or answer that passes through the relay (same as the relay's)
MAX_ASSEMBLING = 8                # big requests being received in pieces at once
REFRESH_GRACE = 300               # seconds a used refresh token still works, in case its answer was lost on the way
KNOWN_APPS = {"chatgpt.com": "ChatGPT", "chat.openai.com": "ChatGPT", "openai.com": "ChatGPT",
              "claude.ai": "Claude", "claude.com": "Claude"}

# Set by the add-on at startup (keeps this module testable without Anki).
ask_approval: Callable[[str, str, bool], bool] | None = None   # (app name, web address, known?) -> allowed?
handle_mcp: Callable[..., Any] | None = None                   # the add-on's MCP handler: (msg, app name)
on_change: Callable[[], None] | None = None                     # called when status or connected apps change
user_files_dir: Callable[[], str] | None = None


def _now() -> int:
    return int(time.time())


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


# ---------------------------------------------------------------- saved state

_lock = threading.RLock()


def _state_path() -> str:
    return os.path.join(user_files_dir(), "remote.json")


def load_state() -> dict:
    with _lock:
        try:
            with open(_state_path(), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}


def save_state(state: dict) -> None:
    with _lock:
        path = _state_path()
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=1)
        os.replace(tmp, path)


def address(state: dict | None = None) -> str | None:
    state = load_state() if state is None else state
    return f"{state['base']}/mcp" if state.get("base") else None


def connected_apps() -> list[dict]:
    """Apps the person approved that still hold a valid sign-in."""
    state = load_state()
    now, apps = _now(), {}
    for grant in state.get("tokens", {}).values():
        if grant["expires"] > now and grant["client_id"] in state.get("clients", {}):
            client = state["clients"][grant["client_id"]]
            apps[grant["client_id"]] = {"client_id": grant["client_id"], "name": client["label"],
                                        "since": client.get("approved_at", 0)}
    return sorted(apps.values(), key=lambda a: a["since"])


def remove_app(client_id: str) -> None:
    with _lock:
        state = load_state()
        state.get("clients", {}).pop(client_id, None)
        state["tokens"] = {k: v for k, v in state.get("tokens", {}).items() if v["client_id"] != client_id}
        state["codes"] = {k: v for k, v in state.get("codes", {}).items() if v["client_id"] != client_id}
        save_state(state)
    _changed()


def forget_everything() -> None:
    """New address: drop the registration and every approved app."""
    with _lock:
        save_state({})
    _changed()


def _changed() -> None:
    if on_change:
        try:
            on_change()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------- registering with the relay

def register(relay_url: str, http: Any) -> dict:
    """Get this install's own address from the relay (once; it then stays the same)."""
    relay_url = relay_url.strip().rstrip("/")
    with _lock:
        state = load_state()
        if state.get("base") and state.get("relay") == relay_url:
            return state
        r = http.post(relay_url + "/api/register", timeout=20)
        if r.status_code != 201:
            raise RuntimeError(f"The relay refused to create an address (HTTP {r.status_code}).")
        data = r.json()
        state = {"relay": relay_url, "id": data["id"], "secret": data["secret"], "base": data["base"],
                 "clients": {}, "codes": {}, "tokens": {}}
        save_state(state)
    _changed()
    return state


# ---------------------------------------------------------------- a small WebSocket client (stdlib only)

class Closed(Exception):
    pass


class AddressRefused(Exception):
    """The relay itself said it doesn't know this address or its secret (not a proxy, portal or hiccup)."""


class WebSocket:
    """Just enough of RFC 6455 for one client connection: text frames, ping/pong, close."""

    GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

    def __init__(self, url: str, headers: dict, timeout: float = 20) -> None:
        u = urlparse(url)
        secure = u.scheme in ("wss", "https")
        port = u.port or (443 if secure else 80)
        raw = socket.create_connection((u.hostname, port), timeout=timeout)
        if secure:
            ctx = ssl.create_default_context()
            try:
                import certifi  # bundled with Anki (via requests); some systems lack root certificates

                ctx.load_verify_locations(certifi.where())
            except Exception:  # noqa: BLE001
                pass
            raw = ctx.wrap_socket(raw, server_hostname=u.hostname)
        self.sock = raw
        self.chunks = False            # does the relay take big answers in pieces? (it says so on connecting)
        self.send_lock = threading.Lock()
        self.buf = b""
        key = base64.b64encode(os.urandom(16)).decode()
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        lines = [f"GET {path} HTTP/1.1", f"Host: {u.netloc}", "Upgrade: websocket", "Connection: Upgrade",
                 f"Sec-WebSocket-Key: {key}", "Sec-WebSocket-Version: 13"]
        lines += [f"{k}: {v}" for k, v in headers.items()]
        self.sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        head = self._read_until(b"\r\n\r\n", limit=16384).decode("latin-1")
        status = int(head.split(" ", 2)[1]) if head.startswith("HTTP/") else 0
        if status != 101:
            error = self._error_of(head)
            self.sock.close()
            # Only the relay's own JSON answer means the address is really refused. A 401/403/404 from anything
            # else on the way (a Wi-Fi sign-in page, a firewall, a moment of trouble at Cloudflare) is just
            # network trouble: keep the address and try again.
            if (status, error) in ((401, "unauthorized"), (404, "unknown address")):
                raise AddressRefused(error)
            raise ConnectionError(f"HTTP {status}")
        accept = next((l.split(":", 1)[1].strip() for l in head.split("\r\n") if l.lower().startswith("sec-websocket-accept:")), "")
        self.chunks = any(l.lower().replace(" ", "") == "x-aiconnector-chunks:1" for l in head.split("\r\n"))
        if accept != base64.b64encode(hashlib.sha1((key + self.GUID).encode()).digest()).decode():
            self.sock.close()
            raise ConnectionError("bad WebSocket handshake")

    def _error_of(self, head: str) -> str:
        """The "error" of a short JSON answer that came instead of the WebSocket, or ""."""
        try:
            fields = {l.split(":", 1)[0].strip().lower(): l.split(":", 1)[1].strip()
                      for l in head.split("\r\n")[1:] if ":" in l}
            if "json" not in fields.get("content-type", ""):
                return ""
            n = int(fields.get("content-length", "0"))
            if not 0 < n <= 4096:
                return ""
            self.sock.settimeout(5)
            error = json.loads(self._read(n)).get("error")
            return error if isinstance(error, str) else ""
        except Exception:  # noqa: BLE001
            return ""

    def _read_until(self, marker: bytes, limit: int) -> bytes:
        while marker not in self.buf:
            if len(self.buf) > limit:
                raise ConnectionError("response too long")
            chunk = self.sock.recv(4096)
            if not chunk:
                raise Closed("connection closed")
            self.buf += chunk
        head, self.buf = self.buf.split(marker, 1)
        return head

    def _read(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise Closed("connection closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        header = bytes([0x80 | opcode])
        n = len(payload)
        if n < 126:
            header += bytes([0x80 | n])
        elif n < 65536:
            header += bytes([0x80 | 126]) + struct.pack("!H", n)
        else:
            header += bytes([0x80 | 127]) + struct.pack("!Q", n)
        mask = os.urandom(4)  # clients must mask every frame
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload)) if n < 4096 else _mask_fast(payload, mask)
        with self.send_lock:
            self.sock.sendall(header + mask + masked)

    def send_text(self, text: str) -> None:
        self._send_frame(0x1, text.encode("utf-8"))

    def recv(self, timeout: float | None) -> str | None:
        """Next text message, or None if nothing arrived within timeout. Raises Closed when the connection ends."""
        self.sock.settimeout(timeout)
        message, opcode0 = b"", None
        while True:
            try:
                b1, b2 = self._read(2)
            except socket.timeout:
                if message:
                    raise ConnectionError("timed out mid-message")
                return None
            self.sock.settimeout(30)   # the rest of a started frame must come promptly
            fin, opcode, n = b1 & 0x80, b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._read(8))[0]
            if b2 & 0x80:
                raise ConnectionError("server frames must not be masked")
            if n > 64 * 1024 * 1024:
                raise ConnectionError("message too large")
            payload = self._read(n)
            if opcode == 0x8:
                try:
                    self._send_frame(0x8, payload[:2])
                except OSError:
                    pass
                raise Closed(f"closed by the relay ({payload[2:].decode('utf-8', 'replace')})")
            if opcode == 0x9:
                self._send_frame(0xA, payload)
            elif opcode in (0x1, 0x2, 0x0):
                opcode0 = opcode if opcode else opcode0
                message += payload
                if fin:
                    return message.decode("utf-8", "replace")
            self.sock.settimeout(timeout)

    def close(self) -> None:
        try:
            self._send_frame(0x8, struct.pack("!H", 1000))
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


def _mask_fast(payload: bytes, mask: bytes) -> bytes:
    n = len(payload)
    key = int.from_bytes((mask * (n // 4 + 1))[:n], "big")
    return (int.from_bytes(payload, "big") ^ key).to_bytes(n, "big")


def _ws_url(state: dict) -> str:
    base = state["relay"].replace("https://", "wss://", 1).replace("http://", "ws://", 1)
    return f"{base}/u/{state['id']}/agent/connect?chunks=1"   # this add-on takes big requests in pieces


# ---------------------------------------------------------------- the background connection

class RelayClient:
    """Keeps one WebSocket open to the relay and answers each request on its own thread.

    The address never changes by itself: whatever goes wrong (no network, the computer slept, the relay had a bad
    moment, another copy of Anki held the address for a while), this keeps the same address and keeps trying until
    it's back. Only "Get a new address" in the window makes a new one."""

    connect = WebSocket   # replaceable in tests

    def __init__(self, http: Any = None) -> None:
        self.http = http
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.ws: Any = None
        self.status = "off"          # off | connecting | online | error
        self.error = ""
        self.connected_at: float | None = None   # when the current connection came up (epoch seconds)

    def start(self) -> None:
        if self.thread and self.thread.is_alive() and not self.stop_event.is_set():
            return
        # A thread that was just told to stop may still be finishing (it notices within seconds). Start a fresh one
        # with its own stop signal instead of returning early, or turning it off and on again would leave it off.
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(self.stop_event,), name="aiconnector-relay", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        ws, self.ws = self.ws, None
        if ws is not None:
            ws.close()
        self._set("off")

    def _set(self, status: str, error: str = "", stop: threading.Event | None = None) -> None:
        if stop is not None and stop is not self.stop_event:
            return                   # an old thread that was stopped: it no longer speaks for the connection
        if status != "online":
            self.connected_at = None
        if (status, error) != (self.status, self.error):
            self.status, self.error = status, error
            _changed()

    def _someone_else_online(self, state: dict) -> bool:
        """Is another copy of Anki answering on this address right now? (The relay says "offline" if not.)"""
        if self.http is None:
            return False
        try:
            r = self.http.post(f"{state['base']}/mcp", json={}, timeout=20)
        except Exception:  # noqa: BLE001 - can't tell; connecting will show whether the network works
            return False
        return r.status_code != 503

    def _run(self, stop: threading.Event) -> None:
        delay = 1
        self._set("connecting", stop=stop)
        while not stop.is_set():
            state = load_state()
            if not state.get("base"):
                self._set("error", "No address yet.", stop)
                return
            ws, paused = None, None
            try:
                ws = self.connect(_ws_url(state), {"Authorization": f"Bearer {state['secret']}",
                                                   "User-Agent": "AIConnector-Anki"})
                if stop.is_set():
                    break
                self.ws = ws
                self.connected_at = time.time()
                self._set("online", stop=stop)
                delay = 1
                self._serve(state, ws, stop)
            except AddressRefused:
                # The relay itself says it doesn't know this address. Keep it anyway and check now and then: if the
                # relay was only confused it comes back by itself, and ChatGPT/Claude never need a new address.
                self._set("error", "The relay no longer knows this address. Retrying every few minutes; if it keeps "
                          "happening, click Get a new address.", stop)
                paused = "refused"
            except Closed as e:
                if stop.is_set():
                    break
                if "replaced" in str(e):
                    # Another copy of Anki connected with this address. Don't fight over it, but take it back once
                    # that copy is closed, so the address keeps working on whichever computer has Anki open.
                    self._set("error", "Another copy of Anki is using this address, so this one is paused. It takes "
                              "over by itself once the other copy closes.", stop)
                    paused = "replaced"
                else:
                    self._set("connecting", "Lost the connection to the relay; reconnecting.", stop)
            except Exception as e:  # noqa: BLE001 - network trouble: wait and retry
                if stop.is_set():
                    break
                self._set("connecting", f"Can't reach the relay ({type(e).__name__}); retrying.", stop)
            finally:
                if self.ws is ws:
                    self.ws = None
                if ws is not None:
                    ws.close()
            if paused == "refused":
                stop.wait(RETRY_SLOW)
                delay = 1
            elif paused == "replaced":
                # "Offline" can be only a moment: a relay restart (Cloudflare does one on every deploy) drops the other
                # copy too, and it is back within seconds. Take the address only if it is still offline a bit later,
                # or this copy would pause the one the person is using.
                while not stop.wait(RETRY_SLOW) and (self._someone_else_online(state) or (
                        not stop.wait(TAKEOVER_GRACE) and self._someone_else_online(state))):
                    pass
                delay = 1
            else:
                stop.wait(delay)
                delay = min(delay * 2, RETRY_MAX)

    def _serve(self, state: dict, ws: Any, stop: threading.Event) -> None:
        last_ping, waiting_since, last_turn = time.time(), None, time.time()
        assembling: dict[str, dict] = {}   # rid -> request arriving in pieces: {"item", "pieces", "size"}
        while not stop.is_set():
            now = time.time()
            # This loop comes round at least every 5 s. A much longer pause means the computer was asleep: the
            # connection is almost certainly dead even though nothing said so, and the relay is holding requests
            # for it. Reconnect now instead of waiting for a missing pong.
            if now - last_turn > WAKE_GAP:
                raise ConnectionError("woke from sleep")
            last_turn = now
            if waiting_since is not None and now - waiting_since > PONG_WAIT:
                raise ConnectionError("no pong")
            if waiting_since is None and now - last_ping >= PING_EVERY:
                ws.send_text("ping")
                last_ping, waiting_since = now, now
            text = ws.recv(timeout=max(0.5, min(PING_EVERY - (now - last_ping), 5)))
            if text is None:
                continue
            if text == "pong":
                waiting_since = None
                continue
            try:
                item = json.loads(text)
            except ValueError:
                continue
            if not isinstance(item, dict):
                continue
            item = _assemble(assembling, item)
            if item is None:
                continue
            threading.Thread(target=self._answer, args=(state, ws, item), daemon=True).start()

    def _answer(self, state: dict, ws: Any, item: dict) -> None:
        try:
            status, headers, body = handle_request(state, item)
        except Exception as e:  # noqa: BLE001
            status, headers, body = 500, {"content-type": "application/json"}, json.dumps(
                {"error": "server_error", "error_description": type(e).__name__}).encode()
        if len(body) > MAX_BODY:
            status, headers, body = _json({"error": "answer_too_large", "error_description":
                                           f"The answer is over {MAX_BODY // 1_000_000} MB."}, 413)
        rid = item.get("rid")
        try:
            if len(body) > PIECE and getattr(ws, "chunks", False):
                # A big answer (a large image): in pieces, so no single message is huge. The pieces of one answer
                # come from this thread only, so they arrive in order; other answers may go in between.
                pieces = [body[i:i + PIECE] for i in range(0, len(body), PIECE)]
                ws.send_text(json.dumps({"rid": rid, "status": status, "headers": headers, "parts": len(pieces)}))
                for i, piece in enumerate(pieces):
                    ws.send_text(json.dumps({"rid": rid, "part": i, "data": base64.b64encode(piece).decode()}))
            else:
                ws.send_text(json.dumps({"rid": rid, "status": status, "headers": headers,
                                         "body": base64.b64encode(body).decode()}))
        except Exception:  # noqa: BLE001 - the relay will time the request out
            pass


def _assemble(assembling: dict, item: dict) -> dict | None:
    """The whole request once it's all here, or None while a request in pieces is still arriving (or was dropped).

    A big request comes as {rid, method, path, ..., parts: n} without a body, then n x {rid, part: i, data}."""
    rid = item.get("rid")
    if isinstance(item.get("part"), int):
        got = assembling.get(rid)
        if got is None or item["part"] != len(got["pieces"]) or not isinstance(item.get("data"), str):
            assembling.pop(rid, None)
            return None
        got["pieces"].append(item["data"])
        got["size"] += len(item["data"])
        if got["size"] > MAX_BODY * 4 // 3 + 8:
            assembling.pop(rid, None)
            return None
        if len(got["pieces"]) < got["item"]["parts"]:
            return None
        del assembling[rid]
        whole = dict(got["item"])
        whole.pop("parts")
        # Each piece is base64 on its own; decode them one by one and join the bytes.
        try:
            whole["raw"] = b"".join(base64.b64decode(p, validate=True) for p in got["pieces"])
        except ValueError:   # binascii.Error
            return None
        return whole
    parts = item.get("parts")
    if isinstance(parts, int) and parts > 0:
        if parts > MAX_BODY // PIECE + 2:
            return None
        while len(assembling) >= MAX_ASSEMBLING:          # the oldest unfinished one was abandoned
            assembling.pop(next(iter(assembling)))
        assembling[rid] = {"item": item, "pieces": [], "size": 0}
        return None
    return item


# ---------------------------------------------------------------- answering requests (OAuth + MCP)

def _json(obj: Any, status: int = 200, extra: dict | None = None) -> tuple[int, dict, bytes]:
    return status, {"content-type": "application/json", "cache-control": "no-store", **(extra or {})}, \
        json.dumps(obj).encode()


def _page(title: str, text: str, status: int = 200) -> tuple[int, dict, bytes]:
    body = (f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
            f"<title>{html.escape(title)}</title><body style='font-family:system-ui;max-width:32rem;margin:3rem auto;"
            f"padding:0 1rem'><h2>{html.escape(title)}</h2><p>{html.escape(text)}</p></body>")
    return status, {"content-type": "text/html; charset=utf-8"}, body.encode()


def _redirect(url: str, params: dict) -> tuple[int, dict, bytes]:
    sep = "&" if urlparse(url).query else "?"
    return 302, {"location": url + sep + urlencode({k: v for k, v in params.items() if v is not None})}, b""


def handle_request(state: dict, item: dict) -> tuple[int, dict, bytes]:
    path, method = item.get("path", "/"), item.get("method", "GET")
    headers = {k.lower(): v for k, v in (item.get("headers") or {}).items()}
    body = item["raw"] if isinstance(item.get("raw"), bytes) else base64.b64decode(item.get("body") or "")
    query = {k: v[0] for k, v in parse_qs(item.get("query") or "").items()}
    base = state["base"]
    root = state["relay"]
    install = state["id"]

    if path.startswith("/.well-known/oauth-protected-resource"):
        return _json({"resource": f"{base}/mcp", "authorization_servers": [base],
                      "bearer_methods_supported": ["header"], "resource_name": "AIConnector (your Anki)"})
    if path.startswith("/.well-known/oauth-authorization-server") or path.startswith("/.well-known/openid-configuration"):
        return _json({"issuer": base, "authorization_endpoint": f"{base}/authorize", "token_endpoint": f"{base}/token",
                      "registration_endpoint": f"{base}/register", "response_types_supported": ["code"],
                      "grant_types_supported": ["authorization_code", "refresh_token"],
                      "code_challenge_methods_supported": ["S256"],
                      "token_endpoint_auth_methods_supported": ["none"], "scopes_supported": ["anki"]})
    if path == "/register" and method == "POST":
        return _register_client(body)
    if path == "/authorize" and method == "GET":
        return _authorize(query)
    if path == "/token" and method == "POST":
        return _token(headers, body)
    if path == "/mcp":
        if method == "GET":
            return 405, {"allow": "POST"}, b""
        if method == "DELETE":
            return 200, {}, b""
        if method != "POST":
            return 405, {"allow": "POST"}, b""
        challenge = {"www-authenticate": f'Bearer resource_metadata="{root}/.well-known/oauth-protected-resource/u/{install}/mcp"'}
        app = _valid_access(headers.get("authorization", ""))
        if not app:
            return _json({"error": "unauthorized"}, 401, challenge)
        try:
            msg = json.loads(body or b"null")
        except (ValueError, RecursionError):   # RecursionError: brackets nested too deep to read
            return _json({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}, 400)
        if isinstance(msg, list):   # a batch of messages
            out = [r for r in (handle_mcp(m, app) for m in msg) if r is not None] or None
        else:
            out = handle_mcp(msg, app)
        if out is None:
            return 202, {}, b""
        return 200, {"content-type": "application/json"}, json.dumps(out, ensure_ascii=False, default=str).encode(
            "utf-8", "backslashreplace")   # an echoed unpaired surrogate becomes \ud800, not a failed reply
    return _json({"error": "not found"}, 404)


def _register_client(body: bytes) -> tuple[int, dict, bytes]:
    try:
        meta = json.loads(body or b"{}")
    except (ValueError, RecursionError):
        return _json({"error": "invalid_client_metadata"}, 400)
    uris = meta.get("redirect_uris")
    if not isinstance(uris, list) or not uris or len(uris) > 10:
        return _json({"error": "invalid_redirect_uri", "error_description": "redirect_uris is required"}, 400)
    for uri in uris:
        u = urlparse(str(uri))
        if not (u.scheme == "https" and u.hostname) and not (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1")):
            return _json({"error": "invalid_redirect_uri", "error_description": "redirect URIs must use https"}, 400)
    host = urlparse(uris[0]).hostname or ""
    label = next((name for domain, name in KNOWN_APPS.items() if host == domain or host.endswith("." + domain)),
                 str(meta.get("client_name") or host)[:60])
    client_id = secrets.token_urlsafe(16)
    with _lock:
        state = load_state()
        clients = state.setdefault("clients", {})
        while len(clients) >= MAX_CLIENTS:   # drop the oldest app that was never approved, else the oldest
            unapproved = [c for c in clients if not clients[c].get("approved_at")]
            victim = min(unapproved or clients, key=lambda c: clients[c]["created"])
            clients.pop(victim)
        clients[client_id] = {"redirect_uris": [str(u) for u in uris], "label": label, "host": host,
                              "known": label in KNOWN_APPS.values(), "created": _now()}
        save_state(state)
    return _json({"client_id": client_id, "client_id_issued_at": _now(), "client_name": label,
                  "redirect_uris": uris, "grant_types": ["authorization_code", "refresh_token"],
                  "response_types": ["code"], "token_endpoint_auth_method": "none"}, 201)


_prompt_times: list[float] = []
_prompt_lock = threading.Lock()


def _authorize(q: dict) -> tuple[int, dict, bytes]:
    state = load_state()
    client = state.get("clients", {}).get(q.get("client_id", ""))
    redirect_uri = q.get("redirect_uri", "")
    if not client or redirect_uri not in client["redirect_uris"]:
        return _page("Can't connect", "This app isn't registered with your Anki, or its return address doesn't match. "
                     "Try adding the connector again.", 400)
    if q.get("response_type") != "code" or q.get("code_challenge_method") != "S256" or not q.get("code_challenge"):
        return _redirect(redirect_uri, {"error": "invalid_request", "state": q.get("state"),
                                        "error_description": "PKCE (S256) is required"})
    now = time.time()
    with _prompt_lock:
        _prompt_times[:] = [t for t in _prompt_times if now - t < 600]
        if len(_prompt_times) >= PROMPTS_PER_10_MIN:
            return _page("Too many requests", "Anki has been asked to approve too many apps recently. "
                         "Wait a few minutes and try again.", 429)
        _prompt_times.append(now)
    # Not under the lock: if the person tries again while an older prompt is still open (say it was hidden behind
    # the browser), the new attempt must not queue behind the old one. The newest prompt replaces the older one,
    # whose attempt the app has already given up on.
    allowed = bool(ask_approval and ask_approval(client["label"], client["host"], client["known"]))
    if not allowed:
        return _redirect(redirect_uri, {"error": "access_denied", "state": q.get("state"), "iss": state["base"]})
    code = secrets.token_urlsafe(32)
    with _lock:
        state = load_state()
        state.setdefault("codes", {})[_hash(code)] = {
            "client_id": q["client_id"], "redirect_uri": redirect_uri, "challenge": q["code_challenge"],
            "expires": _now() + CODE_TTL}
        if q["client_id"] in state.get("clients", {}):
            state["clients"][q["client_id"]]["approved_at"] = _now()
        save_state(state)
    _changed()
    return _redirect(redirect_uri, {"code": code, "state": q.get("state"), "iss": state["base"]})


def _issue(state: dict, client_id: str) -> dict:
    access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    tokens = state.setdefault("tokens", {})
    now = _now()
    for k in [k for k, v in tokens.items() if v["expires"] <= now]:
        tokens.pop(k)
    tokens[_hash(access)] = {"client_id": client_id, "kind": "access", "expires": now + ACCESS_TTL}
    tokens[_hash(refresh)] = {"client_id": client_id, "kind": "refresh", "expires": now + REFRESH_TTL}
    return {"access_token": access, "token_type": "Bearer", "expires_in": ACCESS_TTL,
            "refresh_token": refresh, "scope": "anki"}


def _token(headers: dict, body: bytes) -> tuple[int, dict, bytes]:
    form = {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace")).items()}
    grant = form.get("grant_type")
    with _lock:
        state = load_state()
        if grant == "authorization_code":
            entry = state.get("codes", {}).pop(_hash(form.get("code", "")), None)
            save_state(state)   # a code works once, even if the rest fails
            if not entry or entry["expires"] < _now() or entry["client_id"] != form.get("client_id") \
                    or entry["redirect_uri"] != form.get("redirect_uri"):
                return _json({"error": "invalid_grant"}, 400)
            verifier = form.get("code_verifier", "")
            if _b64url(hashlib.sha256(verifier.encode()).digest()) != entry["challenge"]:
                return _json({"error": "invalid_grant", "error_description": "PKCE check failed"}, 400)
            if entry["client_id"] not in state.get("clients", {}):
                return _json({"error": "invalid_client"}, 400)
            out = _issue(state, entry["client_id"])
        elif grant == "refresh_token":
            old = state.get("tokens", {}).get(_hash(form.get("refresh_token", "")))
            if not old or old["kind"] != "refresh" or old["expires"] < _now() \
                    or old["client_id"] not in state.get("clients", {}) \
                    or (form.get("client_id") and form["client_id"] != old["client_id"]):
                return _json({"error": "invalid_grant"}, 400)
            # A used refresh token stops working soon, not at once: if the connection broke while its answer was
            # on the way, ChatGPT/Claude still hold only the old one and try it again. Ending it at once would make
            # them sign in again from scratch every time that happens.
            old["expires"] = min(old["expires"], _now() + REFRESH_GRACE)
            out = _issue(state, old["client_id"])
        else:
            return _json({"error": "unsupported_grant_type"}, 400)
        save_state(state)
    _changed()
    return _json(out)


def _valid_access(auth: str) -> str | None:
    """The approved app's name if this is a valid sign-in, else None."""
    if not auth.startswith("Bearer "):
        return None
    state = load_state()
    grant = state.get("tokens", {}).get(_hash(auth[7:].strip()))
    if grant and grant["kind"] == "access" and grant["expires"] > _now() and grant["client_id"] in state.get("clients", {}):
        return state["clients"][grant["client_id"]].get("label") or "An app"
    return None
