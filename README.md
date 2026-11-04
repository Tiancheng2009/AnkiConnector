# AI Assistant Connector (Anki add-on)

Lets an AI assistant read and change your open Anki collection, safely and on your own computer. Works with
**Claude** (desktop app or Claude Code) and **ChatGPT** (Codex in the ChatGPT desktop app), on Windows, macOS and
Linux. It's one add-on for all of them; you just connect the app you use.

## Is it safe?

In short: it only works on your computer, you hold the key, and you can undo its changes.

- **It only works on your computer.** The add-on only accepts connections from the computer it's installed on.
  Nothing on the internet, and no other device on your Wi-Fi, can connect to it. It runs only while Anki is open.
- **You have your own secret key.** Each install creates its own random key (a "token"). An app needs it to
  connect, and the Connect menu items set it up for you. You can see it, copy it, or replace it at any time in
  **AIConnector > Connection details...**, under **Advanced**. Replacing it locks out anything that had the old one. Treat it like a
  password and don't share it.
- **You can undo its changes.** Each change the assistant makes is a single step in **Edit > Undo**, and Anki
  backs up your collection before big changes such as deleting. The exceptions are syncing with AnkiWeb and the
  raw database tool (which is off unless you turn it on).
- **Your study schedule is protected.** The assistant can read your FSRS settings and how well you know each card,
  but it can't change them. Reviewing cards still updates them, the same as studying in Anki.
- **Risky powers are off.** Running code and editing the database directly are off unless you turn them on in
  the add-on's settings. Read-only database searches can't change anything.
- **You decide what it can change.** Turn on "restrict edits" in the add-on's settings to allow only the kinds of
  changes you list, for example only grammar fixes.
- **Syncing is up to you.** It only syncs with AnkiWeb when the sync tool is used; nothing syncs by itself.
- **What does leave your computer:** when the assistant reads your cards, that text is sent to the AI company
  you use (Anthropic for Claude, OpenAI for ChatGPT) so it can answer you, just like anything you type in a chat.
  The add-on itself sends nothing anywhere else.

The technical details are below.

## Limits (by design)

- **Anki must be open.** The server runs inside the Anki desktop app and refuses every call unless Anki's main
  window is open. There is no headless or cloud mode.
- **This computer only.** It listens on 127.0.0.1, rejects any connection that doesn't come from this computer,
  and needs the per-computer token.
- **FSRS is read-only.** The assistant can read FSRS parameters, desired retention and card memory states, but the tools
  refuse to change them (deck options, switching presets, raw card edits). Normal reviews still update memory
  states, as in Anki itself.
- **No raw code or SQL by default.** `run_python` and `sql_execute` are off unless you set `enable_raw_access`
  (see config). `sql_query` is enforced read-only.
- **Grammar check (off by default).** With `grammar_check` on, the assistant can fix misspelled single words in
  tomorrow's review cards, within strict limits enforced by the add-on (see config). Medical terms get stricter
  limits. Changes are logged to `user_files/grammar_log.jsonl`.
- **Restrict edits (off by default).** With `restrict_edits` on, the only editing tools the assistant can see or run are
  the ones you list in `allowed_edit_tools`; reading is unaffected. No tool can change the add-on's config.
- `store_media` only copies media-type files, never from Anki's own folders, and only downloads public http(s) URLs.

## Install

**Step 1, everyone:** in Anki, Tools > Add-ons > Install from file..., pick `ai_assistant_connector.ankiaddon`,
then restart Anki.

**Step 2, the app you use** (you can connect more than one):

- **Claude desktop app:** double-click `anki-plus.mcpb` (or drag it into Claude's Settings > Extensions) and click
  Install.
- **Claude Code:** in Anki, AIConnector > Connect Claude Code..., then restart Claude Code. It connects straight to
  Anki's local address (no helper process). If you start Claude Code before Anki, type `/mcp` in Claude Code and
  reconnect `anki-plus`.
- **ChatGPT:** in Anki, AIConnector > Connect ChatGPT (Codex)..., then restart the ChatGPT desktop app and use Codex there.
  This adds Anki to Codex's `config.toml` (backed up once as `config.toml.bak-anki`). Regular ChatGPT chats can't
  use it, because they only reach servers on the internet, and this add-on stays on your computer.

Keep Anki open while you use it. Everything AI-related is in the **AIConnector** menu in Anki's menu bar, next to
Help.

### Connecting by URL (any MCP app)

Apps that connect to an MCP server by URL can use the add-on's server directly. In Anki, open
**AIConnector > Connection details...** to see your own URL (`http://127.0.0.1:8767/mcp`, or your configured port).
Click **Advanced (for developers)** for your token and ready-to-paste setup for Claude Code, ChatGPT's Codex and other
MCP apps. Every install generates its
own random token; **New token...** replaces it if it ever leaks (apps connected through the Connect menu items or the
Claude extension keep working; anything set up with the old token must be given the new one). The URL only works on
this computer while Anki is open. Regular ChatGPT chats can't use it, because they only reach servers on the
internet.

## macOS power saving

To save battery, macOS puts apps you aren't looking at to sleep ("App Nap"). While Anki is in the background,
the assistant's Anki actions can then be slow. The `macos_power_saving` setting
(Tools > Add-ons > AI Assistant Connector > Config) controls this:

- `true` (default) – normal macOS behaviour; Anki may nap in the background.
- `false` – Anki stays responsive in the background. Uses a little more battery; the Mac can still sleep.
  Applies immediately, no restart, and lasts only while Anki is open (nothing system-wide is changed).

The setting is ignored on Windows and Linux.

## Files

- `server.py` – MCP over HTTP on `127.0.0.1:8767/mcp` (port in `config.json`), bearer token in `user_files/token.txt`
  (generated per computer, never shipped in the package).
- `tools.py` – the 64 tools (58 by default: raw access and grammar check add 2 each). Writes are merged into one Anki undo step per call; destructive tools back up the
  collection first (at most every 10 minutes); schema changes refuse to run without `confirm_full_sync=true`.
- `bridge.ps1` (Windows) / `bridge.sh` (macOS, Linux; needs only `/bin/sh` and `curl`) – the stdio bridge Claude
  launches. The same scripts ship inside `anki-plus.mcpb`; from there they find this add-on in Anki's default
  add-ons folder (override with the `ANKI_MCP_ADDON_DIR` environment variable).
- `setup.py` – the AIConnector menu (Connection details, and the items that register Claude Code (`~/.claude.json`, as a
  direct http connection) and ChatGPT's Codex
  (`~/.codex/config.toml`, or `$CODEX_HOME`); each file is backed up once as `.bak-anki`).
- `appnap.py` – applies the macOS power saving setting.

## Changing it

After editing `tools.py`, restart Anki, or hot-reload from Anki's Debug Console (Ctrl+Shift+;):

```python
import importlib, sys
importlib.reload(sys.modules["claude_anki_mcp.tools"])
sys.modules["claude_anki_mcp.server"]._write_tool_cache()
```

To revoke access: disable the add-on in Tools > Add-ons, or delete `user_files/token.txt` and restart Anki
(a new token is generated).

## Releases

When a new version lands on `main`, GitHub Actions runs the tests, builds `ai_assistant_connector.ankiaddon` and
`anki-plus.mcpb`, and publishes them as the `vX.Y.Z` release (`.github/workflows/release.yml`). Nothing is
published if a test fails, and a version that already has a release is skipped. The release text comes from that
version's section in `CHANGELOG.md`, so add one before bumping the version (editing it later updates the text).

```
python scripts/package.py --set-version 0.2.0
git commit -am "Version 0.2.0"
git push origin main
```

To build locally without Anki: `python scripts/package.py` (output in `dist/`). Tests need `pip install anki`.

All test suites (`tests/test_*.py`, including the edge-case and safety checks in `test_edge.py`) also run
every day at 04:00 US Central time (`.github/workflows/daily-tests.yml`); start a run by hand from the Actions tab.

## License

MIT. See [LICENSE](LICENSE).
