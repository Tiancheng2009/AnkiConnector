"""AIConnector > Connection Status: one click, no questions. Walks the whole path a ChatGPT/Claude request takes
(Anki, the add-on's tools, remote access, the relay, the connection, a real round trip, sign-in, connected apps,
settings, and the local connection the Claude desktop extension uses) and explains each result in plain words.

Each check returns ("ok" | "warn" | "fail" | "skip", title, what it found, what to do). The report never contains
secrets: tokens and the private part of the address are left out.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

OK, WARN, FAIL, SKIP = "ok", "warn", "fail", "skip"


@dataclass
class Check:
    status: str
    title: str
    found: str
    fix: str = ""


@dataclass
class Env:
    """Everything the checks need, so they can run (and be tested) without Anki's window."""
    config: Callable[[], dict]
    collection_open: Callable[[], bool]
    call_mcp: Callable[[dict], Any]            # the add-on's MCP handler (server.handle)
    remote: Any                                # the remote module
    client: Callable[[], Any]                  # the running RelayClient, or None
    restart_client: Callable[[], None]
    http: Any                                  # a requests-like session
    local_url: Callable[[], str]
    local_token: Callable[[], str]
    version: str = ""
    sleep: Callable[[float], None] = time.sleep
    results: list = field(default_factory=list)


def local_time(ts: float) -> str:
    """e.g. "Wed, Nov 4, 2026 at 12:31:05 PM" in the computer's own time zone (works on Windows too)."""
    import datetime

    dt = datetime.datetime.fromtimestamp(ts)
    return f"{dt:%a, %b} {dt.day}, {dt.year} at {int(dt.strftime('%I'))}:{dt:%M:%S} {dt:%p}"


def _mask(address: str) -> str:
    """Hide the private part of an address in reports: https://relay/u/AbCd…/mcp."""
    if "/u/" not in address:
        return address
    head, rest = address.split("/u/", 1)
    ident, _, tail = rest.partition("/")
    return f"{head}/u/{ident[:4]}…" + (f"/{tail}" if tail else "")


def run_checks(env: Env, progress: Callable[[Check], None] | None = None) -> list[Check]:
    out: list[Check] = []

    def add(*args: Any) -> Check:
        c = Check(*args)
        out.append(c)
        if progress:
            progress(c)
        return c

    config = env.config() or {}

    # 1. Anki itself
    if env.collection_open():
        add(OK, "Anki is open", "A profile is open, so your cards can be reached.")
    else:
        add(FAIL, "Anki is open", "No profile is open, so nothing can reach your cards.",
            "Open your profile in Anki (File > Switch Profile), then check again.")

    # 2. The add-on's tools
    try:
        tools = env.call_mcp({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
        counted = env.call_mcp({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                "params": {"name": "count", "arguments": {"query": ""}}})["result"]
        if counted.get("isError"):
            raise RuntimeError(counted["content"][0]["text"])
        cards = json.loads(counted["content"][0]["text"]).get("cards")
        add(OK, "The add-on's tools work", f"{len(tools)} tools are available, and they can read your collection "
            f"({cards} cards).")
    except Exception as e:  # noqa: BLE001
        add(FAIL, "The add-on's tools work", f"The tools didn't respond ({_plain(e)}).",
            "Restart Anki. If it keeps happening, reinstall the add-on.")

    # 3. Remote access switched on
    remote_on = config.get("remote_access") is True
    if remote_on:
        add(OK, "ChatGPT and Claude chats are switched on", "Remote access is on.")
    else:
        add(WARN, "ChatGPT and Claude chats are switched on", "Remote access is off, so ChatGPT and Claude chats "
            "can't reach Anki. (The Claude desktop extension works without it.)",
            "Open AIConnector > Connect to AI and tick the switch.")

    # 4. The relay is set up
    relay = str(config.get("relay_url") or "").rstrip("/")
    if not relay:
        add(FAIL if remote_on else SKIP, "The relay is set up", "This version has no relay address.",
            "Install the latest version of the add-on.")

    state = env.remote.load_state()
    address = env.remote.address(state) or ""
    remote_checks = remote_on and bool(relay)

    # 5. The internet can reach the relay
    relay_ok = False
    if remote_checks:
        try:
            r = env.http.get(relay + "/", timeout=10)
            relay_ok = r.status_code == 200 and "AIConnector relay" in r.text
            if relay_ok:
                add(OK, "The internet can reach the relay", f"{relay} answered.")
            else:
                add(FAIL, "The internet can reach the relay", f"{relay} answered unexpectedly (HTTP {r.status_code}).",
                    "The relay may be down. Try again in a few minutes.")
        except Exception as e:  # noqa: BLE001
            add(FAIL, "The internet can reach the relay", f"Couldn't reach {relay} ({_plain(e)}).",
                "Check your internet connection. On a school or work network, the relay may be blocked; "
                "try another network.")

    # 6. This install has an address the relay knows
    if remote_checks and relay_ok:
        if not state.get("base"):
            add(FAIL, "You have an address", "This install doesn't have an address yet.",
                "Open AIConnector > Connect to AI, untick and tick the switch again.")
        elif state.get("relay") != relay:
            add(FAIL, "You have an address", "Your address belongs to a different relay than the one this version "
                "uses.", "Open AIConnector > Connect to AI and click Get a new address, then add the new "
                "address in ChatGPT or Claude.")
        else:
            add(OK, "You have an address", _mask(address))

    # 7. Anki's connection to the relay (reconnect once if it's down)
    client_online = False
    if remote_checks and relay_ok and state.get("base") and state.get("relay") == relay:
        client = env.client()
        if client is None or client.status != "online":
            env.restart_client()
            for _ in range(20):
                env.sleep(0.5)
                client = env.client()
                if client is not None and client.status in ("online", "error"):
                    break
        client_online = client is not None and client.status == "online"
        if client_online:
            since = getattr(client, "connected_at", None)
            add(OK, "Anki is connected to the relay",
                f"Connected since {local_time(since)}." if since else "The connection is up.")
        elif client is not None and client.status == "error":
            add(FAIL, "Anki is connected to the relay", client.error or "The relay refused the connection.",
                "Anki keeps your address and retries by itself every few minutes. If this lasts, open AIConnector > "
                "Connect to AI and click Get a new address, then add the new address in ChatGPT or Claude."
                if "no longer knows" in (client.error or "") else
                "Close any other copy of Anki that uses this address. This one then takes over by itself within "
                "a few minutes.")
        else:
            add(FAIL, "Anki is connected to the relay", "Anki couldn't connect to the relay, even after retrying.",
                "Check your internet connection, then check again. A firewall or VPN can also block it.")

    # 8. A full round trip: the relay -> Anki -> back, exactly as ChatGPT/Claude would start
    if client_online:
        try:
            started = time.time()
            r = env.http.post(address, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                              timeout=20)
            ms = int((time.time() - started) * 1000)
            if r.status_code == 401 and "resource_metadata" in r.headers.get("www-authenticate", ""):
                add(OK, "ChatGPT and Claude can reach Anki", f"A test request went through the relay to Anki and back "
                    f"in {ms} ms.")
            elif r.status_code == 503:
                add(FAIL, "ChatGPT and Claude can reach Anki", "The relay says Anki isn't connected.",
                    "Wait a few seconds and check again. If it keeps happening, restart Anki.")
            elif r.status_code == 404:
                add(FAIL, "ChatGPT and Claude can reach Anki", "The relay doesn't recognise your address.",
                    "Open AIConnector > Connect to AI and click Get a new address, then add the new "
                    "address in ChatGPT or Claude.")
            else:
                add(FAIL, "ChatGPT and Claude can reach Anki", f"The test request came back unexpectedly "
                    f"(HTTP {r.status_code}).", "Try again in a few minutes.")
        except Exception as e:  # noqa: BLE001
            add(FAIL, "ChatGPT and Claude can reach Anki", f"The test request didn't come back ({_plain(e)}).",
                "Check your internet connection, then check again.")

        # 9. Sign-in can be found (what ChatGPT/Claude look up when you add the connector)
        try:
            ident = state["id"]
            meta = env.http.get(f"{relay}/.well-known/oauth-authorization-server/u/{ident}", timeout=20).json()
            if meta.get("issuer") == state["base"] and meta.get("registration_endpoint") \
                    and "S256" in meta.get("code_challenge_methods_supported", []):
                add(OK, "Sign-in is ready", "ChatGPT and Claude can find how to sign in.")
            else:
                add(FAIL, "Sign-in is ready", "The sign-in details don't match this install.",
                    "Click Get a new address in AIConnector > Connect to AI.")
        except Exception as e:  # noqa: BLE001
            add(FAIL, "Sign-in is ready", f"The sign-in details couldn't be read ({_plain(e)}).",
                "Try again in a few minutes.")

    # 10. Connected apps
    if remote_on and state.get("base"):
        apps = env.remote.connected_apps()
        if apps:
            names = ", ".join(sorted({a["name"] for a in apps}))
            add(OK, "Apps are connected", f"Connected: {names}.")
        else:
            add(WARN, "Apps are connected", "No app has been approved yet.",
                "In ChatGPT or Claude, add a custom connector with your address, then click Allow when Anki asks. "
                "If you removed an app, add the connector again.")

    # 11. Settings that can make it look broken
    if config.get("restrict_edits") is True:
        allowed = config.get("allowed_edit_tools")
        if not isinstance(allowed, list) or not allowed:
            add(WARN, "Your settings allow changes", "\"Restrict edits\" is on with nothing allowed, so ChatGPT and "
                "Claude can read your cards but can't change anything.",
                "If you want changes, add tools to allowed_edit_tools in the add-on's settings.")
        else:
            add(OK, "Your settings allow changes", f"\"Restrict edits\" is on; allowed: {', '.join(map(str, allowed))}.")
    if config.get("enable_raw_access") is True:
        add(WARN, "Risky powers are off", "Raw code and database access are turned on.",
            "Turn enable_raw_access off in the add-on's settings unless you need it right now.")

    # 12. The local connection (Claude desktop extension)
    try:
        r = env.http.post(env.local_url(), json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, timeout=5,
                          headers={"Authorization": f"Bearer {env.local_token()}"}, proxies={"http": None, "https": None})
        if r.status_code == 200:
            add(OK, "The Claude desktop extension can connect", "Anki's local connection on this computer works.")
        else:
            add(WARN, "The Claude desktop extension can connect", f"The local connection answered unexpectedly "
                f"(HTTP {r.status_code}).", "Restart Anki. Only matters if you use the Claude desktop extension.")
    except Exception as e:  # noqa: BLE001
        add(WARN, "The Claude desktop extension can connect", f"Anki's local connection isn't answering "
            f"({_plain(e)}).", "Restart Anki. If another program uses port "
            f"{config.get('port', 8767)}, change \"port\" in the add-on's settings. Only matters if you use the "
            "Claude desktop extension.")
    return out


def summary(checks: list[Check]) -> str:
    fails = [c for c in checks if c.status == FAIL]
    warns = [c for c in checks if c.status == WARN]
    if fails:
        return f"Found {len(fails)} problem{'s' if len(fails) > 1 else ''}. Start with the first one marked ✗."
    if warns:
        n = len(warns)
        return f"Everything needed is working. {n} thing{'s are' if n > 1 else ' is'} worth a look (marked ⚠)."
    return "Everything is working."


def report(checks: list[Check], version: str = "") -> str:
    """Plain-text report for support. Contains no tokens or full addresses."""
    marks = {OK: "OK  ", WARN: "WARN", FAIL: "FAIL", SKIP: "SKIP"}
    lines = [f"AIConnector check{(' (version ' + version + ')') if version else ''} — {time.strftime('%Y-%m-%d %H:%M')}",
             summary(checks), ""]
    for c in checks:
        lines.append(f"[{marks[c.status]}] {c.title}: {c.found}")
        if c.fix and c.status in (WARN, FAIL):
            lines.append(f"       What to do: {c.fix}")
    return "\n".join(lines)


def _plain(e: Exception) -> str:
    name = type(e).__name__
    return {"ConnectTimeout": "timed out", "ReadTimeout": "timed out", "Timeout": "timed out",
            "ConnectionError": "no connection", "SSLError": "a security certificate problem",
            "JSONDecodeError": "an unreadable answer"}.get(name, name)
