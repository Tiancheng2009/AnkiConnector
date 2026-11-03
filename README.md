# Claude MCP Server (Anki add-on)

Gives Claude full read/write access to the open Anki collection over MCP. Works on Windows, macOS and Linux.

## Install (Windows or macOS)

There are two parts: this Anki add-on, and the Claude side.

1. **Anki:** Tools > Add-ons > Install from file... and pick `claude_anki_mcp.ankiaddon`. Restart Anki.
2. **Claude desktop app:** double-click `anki-plus.mcpb` (or drag it into Claude's Settings > Extensions)
   and click Install.
3. **Claude Code (optional):** in Anki, Tools > Connect Claude Code (MCP)..., then restart Claude Code.

Keep Anki open while using the connector.

## macOS power saving

To save battery, macOS puts apps you aren't looking at to sleep ("App Nap"). While Anki is in the background,
Claude's Anki actions can then be slow. The `macos_power_saving` setting
(Tools > Add-ons > Claude MCP Server > Config) controls this:

- `true` (default) – normal macOS behaviour; Anki may nap in the background.
- `false` – Anki stays responsive in the background. Uses a little more battery; the Mac can still sleep.
  Applies immediately, no restart, and lasts only while Anki is open (nothing system-wide is changed).

The setting is ignored on Windows and Linux.

## Files

- `server.py` – MCP over HTTP on `127.0.0.1:8767/mcp` (port in `config.json`), bearer token in `user_files/token.txt`
  (generated per computer, never shipped in the package).
- `tools.py` – the 62 tools. Writes are merged into one Anki undo step per call; destructive tools back up the
  collection first (at most every 10 minutes); schema changes refuse to run without `confirm_full_sync=true`.
- `bridge.ps1` (Windows) / `bridge.sh` (macOS, Linux; needs only `/bin/sh` and `curl`) – the stdio bridge Claude
  launches. The same scripts ship inside `anki-plus.mcpb`; from there they find this add-on in Anki's default
  add-ons folder (override with the `ANKI_MCP_ADDON_DIR` environment variable).
- `setup.py` – the Tools menu item that registers Claude Code (backs `~/.claude.json` up once as `.bak-anki`).
- `appnap.py` – applies the macOS power saving setting.

## Changing it

After editing `tools.py`, restart Anki or hot-reload via the `run_python` tool:

```python
import importlib, sys
importlib.reload(sys.modules["claude_anki_mcp.tools"])
sys.modules["claude_anki_mcp.server"]._write_tool_cache()
```

To revoke access: disable the add-on in Tools > Add-ons, or delete `user_files/token.txt` and restart Anki
(a new token is generated).
