"""Claude MCP Server: exposes the open Anki collection to Claude over the Model Context Protocol.

The server listens on 127.0.0.1 only and requires the bearer token stored in
user_files/token.txt. bridge.ps1 (Windows) or bridge.sh (macOS/Linux) connects Claude
(stdio) to it; Tools > Connect Claude (MCP) registers the right one with Claude.
"""

from aqt import gui_hooks, mw

from . import appnap, server, setup


def _apply_power_saving(config: dict) -> None:
    try:
        appnap.apply(bool(config.get("macos_power_saving", True)))
    except Exception as e:  # noqa: BLE001 - never let this break Anki startup
        print(f"Claude MCP Server: could not change macOS power saving: {e}")


def _start() -> None:
    config = mw.addonManager.getConfig(__name__) or {}
    server.start(config)
    setup.add_menu()
    _apply_power_saving(config)
    mw.addonManager.setConfigUpdatedAction(__name__, _apply_power_saving)


gui_hooks.main_window_did_init.append(_start)
