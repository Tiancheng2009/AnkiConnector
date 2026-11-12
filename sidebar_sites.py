"""Where the AI sidebar finds the message box on each chat site (no Qt, so tests and the site check can use it).

The selectors live in sidebar_sites.json. When ChatGPT, Claude or Gemini change their page, the daily site check
(.github/workflows/watch-sidebar-sites.yml) notices and opens a pull request with new selectors. Once that is merged
into main, every add-on picks it up the next time its sidebar opens (fetch_latest), without a new add-on release.

A downloaded file can only change selectors. The site addresses are fixed here, never taken from the download, and
the file holds no code.
"""

from __future__ import annotations

import json
import os
from typing import Any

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

MAX_SELECTORS = 20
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
    if not isinstance(data, dict) or not isinstance(data.get("version"), int) or data["version"] < 1:
        raise ValueError("needs a whole-number version of 1 or more")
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
    """Download the newest selectors from the repository into cache_path. True if a newer valid file was saved.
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
    if latest["version"] <= load(cache_path)["version"]:
        return False
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    tmp = cache_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, cache_path)
    return True
