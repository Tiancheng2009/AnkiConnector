"""MCP over HTTP (JSON responses), bound to localhost and guarded by a bearer token."""

from __future__ import annotations

import hmac
import json
import os
import secrets
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

from aqt import mw

from . import tools

SERVER_NAME = "anki-plus"
SERVER_VERSION = "0.4.0"
PROTOCOL_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
MAIN_THREAD_TIMEOUT = 300
MAX_TEXT = 800_000

INSTRUCTIONS = """\
Read/write access to the user's open Anki collection (runs inside the Anki desktop app, on this computer only).
- Targets: most card/note tools accept explicit ids OR an Anki search `query` \
(e.g. "deck:Spanish tag:verbs is:due"), so bulk edits need one call.
- Every write is one undo step in Anki (Edit > Undo, or the `undo` tool).
- Destructive tools take an automatic collection backup first (at most every 10 minutes).
- FSRS settings and card memory states are read-only: read them, but never change them.
- Change, add or delete only what the user asked for. `sync` contacts AnkiWeb; nothing else does.
- Schema changes (note type fields, adding/removing templates, changing or deleting note types) force a \
one-way full sync with AnkiWeb. Warn the user and get their OK before any of these; the dedicated tools \
refuse until confirm_full_sync=true."""

RAW_INSTRUCTIONS = """
- Raw access is enabled: `run_python` executes Python inside Anki (`mw`, `col`, `aqt`, `anki` in scope) and \
`sql_execute` writes SQL. Use them only when no dedicated tool fits, never to change FSRS data, and get the \
user's OK before schema changes made this way."""


GRAMMAR_INSTRUCTIONS = """
- Grammar check is on. When the user asks for it, call grammar_check_cards (tomorrow's review cards), then \
grammar_fix_words with single-word fixes only, and report what was applied and refused. Do not use \
update_notes or find_replace for grammar fixes. Be extra careful with medical terms: mark them medical=true and \
leave them unless you are certain the spelling is wrong. List refused medical fixes for the user and set \
user_confirmed=true only for the exact fixes they approve."""


def instructions() -> str:
    text = (INSTRUCTIONS + (RAW_INSTRUCTIONS if tools.raw_access_enabled() else "")
            + (GRAMMAR_INSTRUCTIONS if tools.grammar_check_enabled() else ""))
    allowed = tools.edit_allowlist()
    if allowed is not None:
        listed = sorted(n for n in allowed if n in tools.TOOLS and tools.TOOLS[n].edits) or ["none"]
        text += ("\n- Edits are restricted by the user. The only editing tools you may use are: " + ", ".join(listed)
                 + ". Don't make other changes by any route; if the user asks for one, say it is blocked and that "
                 "they can allow it in the add-on's config.")
    return text

_token = ""
_port = 8767
_httpd: ThreadingHTTPServer | None = None


def user_files() -> str:
    path = os.path.join(os.path.dirname(__file__), "user_files")
    os.makedirs(path, exist_ok=True)
    return path


def connection_url() -> str:
    return f"http://127.0.0.1:{_port}/mcp"


def current_token() -> str:
    return _token


def rotate_token() -> str:
    """Replace this computer's token. Connections made through the bridge pick it up on their own; apps
    connected straight to the URL must be given the new one."""
    global _token
    token = secrets.token_urlsafe(32)
    path = os.path.join(user_files(), "token.txt")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(token)
    os.replace(tmp, path)
    _token = token
    return token


def _load_token() -> str:
    path = os.path.join(user_files(), "token.txt")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            token = f.read().strip()
        if token:
            return token
    token = secrets.token_urlsafe(32)
    with open(path, "w", encoding="utf-8") as f:
        f.write(token)
    return token


def write_tool_cache() -> None:
    # The bridge serves this list when Anki is closed, so the app still sees the tools (calls still fail).
    with open(os.path.join(user_files(), "tools.json"), "w", encoding="utf-8") as f:
        json.dump(tools.specs(), f, ensure_ascii=False)


_write_tool_cache = write_tool_cache


def on_main(fn: Callable[[], Any], timeout: float = MAIN_THREAD_TIMEOUT) -> Any:
    """Run fn on Anki's main thread and wait for its result."""
    done = threading.Event()
    box: dict[str, Any] = {}
    lock = threading.Lock()

    def run() -> None:
        with lock:
            if "given_up" in box:   # the app was told this didn't happen, and may have sent it again
                return
            box["started"] = True
        try:
            box["value"] = fn()
        except BaseException as e:  # noqa: BLE001 - re-raised on the server thread
            box["error"] = e
        finally:
            done.set()

    mw.taskman.run_on_main(run)
    if not done.wait(timeout):
        with lock:
            if not done.is_set() and "started" not in box:
                box["given_up"] = True
                raise TimeoutError("Anki did not respond in time (is a modal dialog open?). Nothing was done.")
        if not done.is_set():
            raise TimeoutError("Anki is still working on this, and it may still go through. Check what changed before "
                               "trying again.")
    if "error" in box:
        raise box["error"]
    return box["value"]


def _default(o: Any) -> Any:
    if isinstance(o, (set, tuple)):
        return list(o)
    if isinstance(o, bytes):
        return o.decode("utf-8", "replace")
    return str(o)


def _call_tool(params: dict, app: str) -> dict:
    name = params.get("name", "")
    args = params.get("arguments") or {}
    try:
        value = on_main(lambda: tools.call(name, args, app=app))
    except tools.ToolError as e:
        return {"content": [{"type": "text", "text": str(e)}], "isError": True}
    except Exception as e:  # noqa: BLE001 - reported to the assistant as a tool error
        text = f"{type(e).__name__}: {e}\n\n{traceback.format_exc(limit=8)}"
        return {"content": [{"type": "text", "text": text}], "isError": True}
    if isinstance(value, tools.Content):
        return {"content": value.items, "isError": False}
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=_default)
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + f"\n... [truncated {len(text) - MAX_TEXT} chars; narrow the request or use limit/offset]"
    return {"content": [{"type": "text", "text": text}], "isError": False}


def _error(mid: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def handle(msg: Any, app: str = "An app on this computer") -> dict | None:
    if not isinstance(msg, dict):
        return _error(None, -32600, "Invalid request")
    mid = msg.get("id")
    method = msg.get("method")
    if mid is None or method is None:
        return None  # notification, or a response to us
    params = msg.get("params") or {}
    try:
        if method == "initialize":
            requested = params.get("protocolVersion")
            result = {
                "protocolVersion": requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": instructions(),
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": tools.specs()}
        elif method == "tools/call":
            result = _call_tool(params, app)
        else:
            return _error(mid, -32601, f"Method not found: {method}")
    except Exception as e:  # noqa: BLE001
        return _error(mid, -32603, f"{type(e).__name__}: {e}")
    return {"jsonrpc": "2.0", "id": mid, "result": result}


class Handler(BaseHTTPRequestHandler):
    server_version = "AnkiAIAssistantConnector"

    def log_message(self, *args: Any) -> None:
        pass

    def _reply(self, status: int, body: Any = None) -> None:
        # backslashreplace: an unpaired surrogate echoed back (e.g. an unknown method name) becomes the JSON escape \ud800
        # instead of an encoding error that would drop the reply.
        data = b"" if body is None else json.dumps(body, ensure_ascii=False, default=_default).encode(
            "utf-8", "backslashreplace")
        self.send_response(status)
        if data:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if data:
            self.wfile.write(data)

    def _authorized(self) -> bool:
        # Only this computer: the peer must be loopback, Host/Origin checks block DNS-rebinding and browser
        # pages, and the token blocks other local apps.
        if self.client_address[0] not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            return False
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost") or self.headers.get("Origin"):
            return False
        # As bytes: compare_digest raises for text with a non-ASCII character, and the app then got no reply at all.
        return hmac.compare_digest(self.headers.get("Authorization", "").encode("utf-8", "replace"), f"Bearer {_token}".encode())

    def do_POST(self) -> None:
        if self.path.rstrip("/") != "/mcp":
            return self._reply(404, {"error": "not found"})
        if not self._authorized():
            return self._reply(401, {"error": "unauthorized"})
        try:
            msg = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        except (ValueError, RecursionError):   # RecursionError: brackets nested too deep to read
            return self._reply(400, _error(None, -32700, "Parse error"))
        if isinstance(msg, list):
            out: Any = [r for r in map(handle, msg) if r is not None] or None
        else:
            out = handle(msg)
        if out is None:
            return self._reply(202)
        self._reply(200, out)

    def do_GET(self) -> None:
        self.send_response(405)
        self.send_header("Allow", "POST")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_DELETE(self) -> None:
        self._reply(200)


def start(config: dict) -> None:
    global _token, _httpd, _port
    if _httpd is not None:
        return
    _token = _load_token()
    write_tool_cache()
    port = int(config.get("port", 8767))
    if not 1024 <= port <= 65535:
        print(f"AI Assistant Connector: invalid port {port}; using 8767")
        port = 8767
    _port = port
    try:
        _httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as e:
        print(f"AI Assistant Connector: could not listen on 127.0.0.1:{port}: {e}")
        return
    _httpd.daemon_threads = True
    threading.Thread(target=_httpd.serve_forever, name="claude-mcp", daemon=True).start()
