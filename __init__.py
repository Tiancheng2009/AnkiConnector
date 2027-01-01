"""AI Assistant Connector: lets ChatGPT and Claude chats use the open Anki collection over MCP.

- Remote access (off by default; AIConnector > Connect to AI...): a stable address through the
  AIConnector relay, with sign-in approved in Anki. See remote.py.
- AI sidebar: an "Explain" button in the reviewer opens ChatGPT, Claude or Gemini beside the card and asks
  about it. Like AnkiTerminator, it's in Tools > 🤖 AI sidebar and an "AI" link in the top toolbar, not in the
  AIConnector menu. See sidebar.py.
- Head gestures (off by default; AIConnector > Head gestures): nod or turn your head in front of the camera to
  press the reviewer's buttons. Head tracking is MediaPipe, which ships with the add-on (works offline). See head_gestures.py.
- Claude desktop app: the anki-plus.mcpb extension runs bridge.ps1 / bridge.sh, which talk to the local server
  on 127.0.0.1 with the token in user_files/token.txt. No internet involved.
"""

from aqt import gui_hooks, mw

from . import appnap, deck_actions, head_gestures, server, setup, sidebar


def _on_config_changed(config: dict) -> None:
    _apply_power_saving(config)
    try:
        (setup.start_remote if config.get("remote_access") is True else setup.stop_remote)()
        setup.update_menu()
    except Exception as e:  # noqa: BLE001
        print(f"AI Assistant Connector: could not update remote access: {e}")
    try:
        server.write_tool_cache()  # enable_raw_access shows or hides run_python / sql_execute
    except Exception as e:  # noqa: BLE001
        print(f"AI Assistant Connector: could not refresh the tool list: {e}")
    try:
        sidebar.apply_config()
    except Exception as e:  # noqa: BLE001
        print(f"AI Assistant Connector: could not update the AI sidebar: {e}")
    try:
        head_gestures.apply_config()
    except Exception as e:  # noqa: BLE001
        print(f"AI Assistant Connector: could not update head gestures: {e}")


def _apply_power_saving(config: dict) -> None:
    try:
        appnap.apply(bool(config.get("macos_power_saving", True)))
    except Exception as e:  # noqa: BLE001 - never let this break Anki startup
        print(f"AI Assistant Connector: could not change macOS power saving: {e}")


def _start() -> None:
    config = mw.addonManager.getConfig(__name__) or {}
    server.start(config)
    setup.init()
    sidebar.init()
    deck_actions.init()
    try:
        from . import anking_scope

        anking_scope.init()   # delete saved PDF readings now and whenever the profile closes
    except Exception as e:  # noqa: BLE001 - never let this break Anki startup
        print(f"AI Assistant Connector: could not clear the lecture PDF cache: {e}")
    try:
        head_gestures.init(mw.form.menuAIConnector)
    except Exception as e:  # noqa: BLE001 - never let this break Anki startup
        print(f"AI Assistant Connector: could not set up head gestures: {e}")
    _apply_power_saving(config)
    mw.addonManager.setConfigUpdatedAction(__name__, _on_config_changed)


sidebar.init_toolbar()  # before the main window draws its toolbar, as AnkiTerminator does
gui_hooks.main_window_did_init.append(_start)
