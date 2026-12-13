# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Tiancheng Zheng. Based on Anki Terminator by Shige (https://github.com/shigeyukey/Anki-Terminator-).
# Licensed under the GNU Affero General Public License v3; see LICENSE-AGPL. The rest of the add-on is MIT (LICENSE).
"""Where the AI sidebar finds the message box on each chat site (no Qt, so tests and the site check can use it).

The selectors live in sidebar_sites.json, shipped inside the add-on: the add-on never downloads them. When ChatGPT,
Claude or Gemini change their page, the daily site check (.github/workflows/watch-sidebar-sites.yml) notices and
opens a pull request with new selectors; once merged, they reach users in the next add-on release.

The file can only hold selectors: the site addresses, and the pages the sidebar may show at all (CHAT_HOSTS,
SIGN_IN_HOSTS), are fixed here in code, and the file holds no code.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLED = os.path.join(HERE, "sidebar_sites.json")

# The only pages the sidebar opens. Not configurable, and not read from sidebar_sites.json.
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


# The user's own project with their lecture PDFs (set in AI sidebar settings): a ChatGPT project, a Claude project
# or a Gemini Gem. Gems share their address pattern with other people's Gems, so a Gem only counts as the user's own
# when it is exactly the one they set.
PROJECT_PATHS: dict[str, re.Pattern] = {
    "chatgpt": re.compile(r"^/g/g-p-[\w-]+(/project)?/?$"),
    "claude": re.compile(r"^/project/[\w-]+/?$"),
    "gemini": re.compile(r"^/gem/[\w-]+/?$"),
}


# One particular chat of the user's own (it has its own address once a message is in it), for "Explain always uses the
# same chat". Narrower than CHAT_PATHS: not the blank new-chat page, not a project's start page.
CHAT_ID_PATHS: dict[str, re.Pattern] = {
    "chatgpt": re.compile(r"^/(c|g/g-p-[\w-]+/c)/[\w-]+/?$"),
    "claude": re.compile(r"^/chat/[\w-]+/?$"),
    "gemini": re.compile(r"^/app/[\w-]+/?$"),
}


def chat_url(url: Any, key: str) -> str | None:
    """The address of one particular chat of the user's own on this AI (https, the AI's own host, no query or
    fragment), or None if `url` isn't one."""
    if not isinstance(url, str) or len(url) > 300 or key not in CHAT_ID_PATHS:
        return None
    url = url.strip()
    host = _host(url)
    if host not in CHAT_HOSTS[key]:
        return None
    try:
        path = urlsplit(url).path
    except ValueError:
        return None
    return f"https://{host}{path.rstrip('/')}" if CHAT_ID_PATHS[key].match(path) else None


def chat_id(url: str) -> str:
    """The last part of a chat's address, which names the chat (a site may add a project folder before it)."""
    return urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]


def project_path(url: str, key: str) -> str | None:
    """The path of the user's project address for this AI, or None if it isn't one (wrong site, not https, not a
    project/Gem address)."""
    if not isinstance(url, str) or len(url) > 300 or _host(url.strip()) not in CHAT_HOSTS.get(key, set()):
        return None
    try:
        path = urlsplit(url.strip()).path
    except ValueError:
        return None
    return path.rstrip("/") if PROJECT_PATHS[key].match(path) else None


def project_url(url: str, key: str) -> str | None:
    """The address to open for the user's project (https, the AI's own host, no query or fragment), or None."""
    path = project_path(url, key)
    return f"https://{_host(url.strip())}{path}" if path else None


def is_chat_page(url: str, key: str, project: str | None = None) -> bool:
    """An https page of the chosen AI's own site where the user chats with it themselves: their own chats, or chats
    in the project they set (`project`, a path from project_path)."""
    if _host(url) not in CHAT_HOSTS.get(key, set()):
        return False
    try:
        path = urlsplit(url).path or "/"
    except ValueError:
        return False
    if project and (path.rstrip("/") == project or path.startswith(project + "/")):
        return True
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


def load() -> dict:
    """The selectors shipped with this version of the add-on, checked."""
    bundled = _read(BUNDLED)
    if bundled is None:
        raise RuntimeError("sidebar_sites.json shipped with the add-on is missing or broken")
    return bundled
