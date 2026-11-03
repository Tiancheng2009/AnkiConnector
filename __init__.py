"""AI Assistant Connector: exposes the open Anki collection to AI assistants (Claude, ChatGPT's Codex) over MCP.

The server listens on 127.0.0.1 only and requires the bearer token stored in
user_files/token.txt. bridge.ps1 (Windows) or bridge.sh (macOS/Linux) connects the AI app
(stdio) to it; the Tools > Connect ... menu items register it with Claude Code or ChatGPT (Codex).
"""

from aqt import gui_hooks, mw

from . import appnap, server, setup


def _on_config_changed(config: dict) -> None:
    _apply_power_saving(config)
    try:
        server.write_tool_cache()  # enable_raw_access shows or hides run_python / sql_execute
    except Exception as e:  # noqa: BLE001
        print(f"AI Assistant Connector: could not refresh the tool list: {e}")


def _apply_power_saving(config: dict) -> None:
    try:
        appnap.apply(bool(config.get("macos_power_saving", True)))
    except Exception as e:  # noqa: BLE001 - never let this break Anki startup
        print(f"AI Assistant Connector: could not change macOS power saving: {e}")


def _start() -> None:
    config = mw.addonManager.getConfig(__name__) or {}
    server.start(config)
    setup.add_menu()
    _apply_power_saving(config)
    mw.addonManager.setConfigUpdatedAction(__name__, _on_config_changed)


gui_hooks.main_window_did_init.append(_start)
