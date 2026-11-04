"""Remote access: lets regular ChatGPT and Claude chats use Anki through the AIConnector relay.

Off by default (config "remote_access"). When on, the add-on keeps one light long-poll open to the relay, which
gives this install a stable, unguessable https address. ChatGPT and Claude add that address as a custom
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
POLL_TIMEOUT = 40                 # seconds; the relay answers a long poll within 25
KNOWN_APPS = {"chatgpt.com": "ChatGPT", "chat.openai.com": "ChatGPT", "openai.com": "ChatGPT",
              "claude.ai": "Claude", "claude.com": "Claude"}

# Set by the add-on at startup (keeps this module testable without Anki).
ask_approval: Callable[[str, str, bool], bool] | None = None   # (app name, web address, known?) -> allowed?
handle_mcp: Callable[[Any], Any] | None = None                 # the add-on's MCP handler (server.handle)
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
    with _lock:
        state = load_state()
        if state.get("base") and state.get("relay") == relay_url.rstrip("/"):
            return state
        r = http.post(relay_url.rstrip("/") + "/api/register", timeout=20)
        if r.status_code != 201:
            raise RuntimeError(f"The relay refused to create an address (HTTP {r.status_code}).")
        data = r.json()
        state = {"relay": relay_url.rstrip("/"), "id": data["id"], "secret": data["secret"], "base": data["base"],
                 "clients": {}, "codes": {}, "tokens": {}}
        save_state(state)
    _changed()
    return state


# ---------------------------------------------------------------- the background connection

class RelayClient:
    """Keeps one long poll open to the relay and answers each request on its own thread."""

    def __init__(self, http: Any) -> None:
        self.http = http
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.status = "off"          # off | connecting | online | error
        self.error = ""

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, name="aiconnector-relay", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        self._set("off")

    def _set(self, status: str, error: str = "") -> None:
        if (status, error) != (self.status, self.error):
            self.status, self.error = status, error
            _changed()

    def _run(self) -> None:
        delay = 1
        first = True                  # the first check-in returns at once, so "online" shows straight away
        self._set("connecting")
        while not self.stop_event.is_set():
            state = load_state()
            if not state.get("base"):
                self._set("error", "No address yet.")
                return
            try:
                r = self.http.get(f"{state['relay']}/u/{state['id']}/agent/next" + ("?wait=0" if first else ""),
                                  headers={"Authorization": f"Bearer {state['secret']}"}, timeout=POLL_TIMEOUT)
                if r.status_code == 401 or r.status_code == 404:
                    self._set("error", "The relay no longer knows this address. Get a new address.")
                    return
                if r.status_code not in (200, 204):
                    raise RuntimeError(f"HTTP {r.status_code}")
                self._set("online")
                delay, first = 1, False
                if r.status_code == 200:
                    item = r.json()
                    threading.Thread(target=self._answer, args=(state, item), daemon=True).start()
            except Exception as e:  # noqa: BLE001 - network trouble: wait and retry
                self._set("connecting", f"Can't reach the relay ({type(e).__name__}); retrying.")
                self.stop_event.wait(delay)
                delay = min(delay * 2, 60)

    def _answer(self, state: dict, item: dict) -> None:
        try:
            status, headers, body = handle_request(state, item)
        except Exception as e:  # noqa: BLE001
            status, headers, body = 500, {"content-type": "application/json"}, json.dumps(
                {"error": "server_error", "error_description": type(e).__name__}).encode()
        reply = {"status": status, "headers": headers, "body": base64.b64encode(body).decode()}
        try:
            self.http.post(f"{state['relay']}/u/{state['id']}/agent/reply/{item['rid']}",
                           headers={"Authorization": f"Bearer {state['secret']}"}, json=reply, timeout=30)
        except Exception:  # noqa: BLE001 - the relay will time the request out
            pass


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
    body = base64.b64decode(item.get("body") or "")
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
        if not _valid_access(headers.get("authorization", "")):
            return _json({"error": "unauthorized"}, 401, challenge)
        try:
            msg = json.loads(body or b"null")
        except ValueError:
            return _json({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}, 400)
        if isinstance(msg, list):   # a batch of messages
            out = [r for r in map(handle_mcp, msg) if r is not None] or None
        else:
            out = handle_mcp(msg)
        if out is None:
            return 202, {}, b""
        return 200, {"content-type": "application/json"}, json.dumps(out, ensure_ascii=False, default=str).encode()
    return _json({"error": "not found"}, 404)


def _register_client(body: bytes) -> tuple[int, dict, bytes]:
    try:
        meta = json.loads(body or b"{}")
    except ValueError:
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
            state["tokens"].pop(_hash(form["refresh_token"]))   # refresh tokens are single use
            out = _issue(state, old["client_id"])
        else:
            return _json({"error": "unsupported_grant_type"}, 400)
        save_state(state)
    _changed()
    return _json(out)


def _valid_access(auth: str) -> bool:
    if not auth.startswith("Bearer "):
        return False
    state = load_state()
    grant = state.get("tokens", {}).get(_hash(auth[7:].strip()))
    return bool(grant and grant["kind"] == "access" and grant["expires"] > _now()
                and grant["client_id"] in state.get("clients", {}))
