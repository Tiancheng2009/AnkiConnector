# Changelog

Each version's section becomes the "What's new" part of its GitHub release.

## 0.1.0

First testing version.

- **Safer by default:** raw Python and SQL writes are off unless you enable them; read-only SQL can't write.
- **Works only with Anki open on this computer.** No headless or cloud use.
- **FSRS is read-only:** the assistant can read FSRS settings and memory states but not change them.
- **Grammar check (off by default):** fixes misspelled single words in tomorrow's review cards, with extra care
  for medical terms.
- **Restrict edits (off by default):** limit the assistant to the editing tools you list.
- **ChatGPT support:** AIConnector > Connect ChatGPT (Codex)... adds Anki to Codex in the ChatGPT desktop app, point
  and click. Still local only: it works on this computer while Anki is open.
- **AIConnector menu:** everything AI is in its own menu in Anki's menu bar. AIConnector > Connection details... shows your own MCP URL and token, with setup to
  paste into Claude Code, Codex or any MCP app, and a button to replace the token.
