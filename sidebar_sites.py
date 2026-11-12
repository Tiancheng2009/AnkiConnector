"""Where the AI sidebar finds the message box on each chat site (no Qt, so tests and the site check can use it).

The selectors live in sidebar_sites.json. When ChatGPT, Claude or Gemini change their page, the daily site check
(.github/workflows/watch-sidebar-sites.yml) notices and opens a pull request with new selectors. Once that is merged
into main, every add-on picks it up the next time its sidebar opens (fetch_latest), without a new add-on release.

A downloaded file can only change selectors. The site addresses, and the pages the sidebar may show at all
(PANEL_HOSTS), are fixed here, never taken from the download, and the file holds no code.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLED = os.path.join(HERE, "sidebar_sites.json")
LATEST_URL = "https://raw.githubusercontent.com/Tiancheng2009/AnkiConnector/main/sidebar_sites.json"

# The only pages the sidebar opens. Not configurable, and never read from a downloaded file.
SITES: dict[str, dict[str, str]] = {
    "chatgpt": {"name": "ChatGPT", "url": "https://chatgpt.com/"},
    "claude": {"name": "Claude", "url": "https://claude.ai/new"},
    "gemini": {"name": "Gemini", "url": "https://gemini.google.com/app"},
}
DEFAULT_SITE = "chatgpt"

# The chat page itself: the only pages the add-on ever runs its own script on (to fill in the message box).
CHAT_HOSTS: dict[str, set[str]] = {
    "chatgpt": {"chatgpt.com", "chat.openai.com"},
    "claude": {"claude.ai"},
    "gemini": {"gemini.google.com"},
}
# Official sign-in pages each AI sends people through. The panel shows these (with their address and a lock) and
# nothing else; any other link opens in the user's own browser, so no look-alike sign-in page can ever appear in
# the panel, where there's no address bar to check.
_GOOGLE = {"accounts.google.com", "accounts.youtube.com", "consent.google.com", "gds.google.com"}
_APPLE = {"appleid.apple.com", "idmsa.apple.com"}
_MICROSOFT = {"login.live.com", "login.microsoftonline.com", "account.live.com"}
SIGN_IN_HOSTS: dict[str, set[str]] = {
    "chatgpt": {"auth.openai.com", "auth0.openai.com"} | _GOOGLE | _APPLE | _MICROSOFT,
    "claude": _GOOGLE | _APPLE,
    "gemini": _GOOGLE,
}
_GOOGLE_COUNTRY = re.compile(r"^accounts\.google\.(com?\.)?[a-z]{2}$")  # accounts.google.de, accounts.google.co.uk


def _host(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    return (parts.hostname or "").lower() if parts.scheme == "https" and not parts.username else ""


# The user's own chats on each site. Not other people's custom GPTs (/g/g-...), Gems (/gem/...), shared chats
# (/share/...) or published artifacts (/public/...): those can be set up by anyone, so the card is never put there.
CHAT_PATHS: dict[str, re.Pattern] = {
    "chatgpt": re.compile(r"^/(c/[\w-]+|g/g-p-[\w-]+(/(c/[\w-]+|project))?)?/?$"),
    "claude": re.compile(r"^/(new|chat/[\w-]+|project/[\w-]+)?/?$"),
    "gemini": re.compile(r"^/app(/[\w-]+)?/?$"),
}


def is_chat_page(url: str, key: str) -> bool:
    """An https page of the chosen AI's own site where the user chats with it themselves."""
    if _host(url) not in CHAT_HOSTS.get(key, set()):
        return False
    try:
        path = urlsplit(url).path or "/"
    except ValueError:
        return False
    return bool(CHAT_PATHS[key].match(path))


def allowed_in_panel(url: str, key: str) -> bool:
    """Whether the sidebar may show this page (https only): the chat site or one of its official sign-in pages."""
    host = _host(url)
    if not host:
        return False
    if host in CHAT_HOSTS.get(key, set()) or host in SIGN_IN_HOSTS.get(key, set()):
        return True
    return "accounts.google.com" in SIGN_IN_HOSTS.get(key, set()) and bool(_GOOGLE_COUNTRY.match(host))


def host_of(url: str) -> str:
    return _host(url)

MAX_SELECTORS = 20
MAX_VERSION = 1_000_000  # versions go up by one per fix; anything huge is a mistake or an attack
MAX_SELECTOR_LEN = 300


def _selectors(value: Any, what: str) -> list[str]:
    if not isinstance(value, list) or not 0 < len(value) <= MAX_SELECTORS:
        raise ValueError(f"{what}: needs 1 to {MAX_SELECTORS} selectors")
    for s in value:
        if not isinstance(s, str) or not s.strip() or len(s) > MAX_SELECTOR_LEN or "\n" in s:
            raise ValueError(f"{what}: bad selector {s!r}")
    return [s.strip() for s in value]


def validate(data: Any) -> dict:
    """The parts of a sites file the add-on uses, checked. Raises ValueError if anything is off."""
    if (not isinstance(data, dict) or not isinstance(data.get("version"), int) or isinstance(data["version"], bool)
            or not 1 <= data["version"] <= MAX_VERSION):
        raise ValueError(f"needs a whole-number version from 1 to {MAX_VERSION}")
    sites = data.get("sites")
    if not isinstance(sites, dict) or set(sites) != set(SITES):
        raise ValueError(f"needs exactly these sites: {', '.join(sorted(SITES))}")
    clean: dict[str, dict] = {}
    for key, site in sites.items():
        if not isinstance(site, dict):
            raise ValueError(f"{key}: not an object")
        clean[key] = {
            **SITES[key],
            "input": _selectors(site.get("input"), f"{key}.input"),
            "attachments": _selectors(site.get("attachments"), f"{key}.attachments"),
            "submit": _selectors(site.get("submit"), f"{key}.submit"),
        }
    return {"version": data["version"], "sites": clean}


def _read(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            return validate(json.load(f))
    except (OSError, ValueError):
        return None


def load(cache_path: str | None = None) -> dict:
    """The newest valid selectors: the downloaded copy if it is at least as new as the one shipped with the add-on."""
    bundled = _read(BUNDLED)
    if bundled is None:
        raise RuntimeError("sidebar_sites.json shipped with the add-on is missing or broken")
    cached = _read(cache_path) if cache_path else None
    if cached and cached["version"] >= bundled["version"]:
        return cached
    return bundled


def fetch_latest(cache_path: str, timeout: float = 8.0) -> bool:
    """Download the selectors on the repository's main branch into cache_path. True if a changed valid file was saved.
    Runs in the background; any failure just keeps the current selectors."""
    import urllib.request

    try:
        req = urllib.request.Request(LATEST_URL, headers={"User-Agent": "AIConnector-Anki"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(256 * 1024)
        data = json.loads(raw.decode("utf-8"))
        latest = validate(data)
    except Exception:  # noqa: BLE001 - offline, private repo, bad file: keep what we have
        return False
    # main is the authority: whatever it holds replaces the cached copy, even one with a higher version (so a bad
    # update can always be taken back by fixing main).
    try:
        with open(cache_path, encoding="utf-8") as f:
            if json.load(f) == data:
                return False
    except (OSError, ValueError):
        pass
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    tmp = cache_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, cache_path)
    return True
