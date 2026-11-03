# Changelog

Each version's section becomes the "What's new" part of its GitHub release.

## Unreleased

- **ChatGPT support:** Tools > Connect ChatGPT (Codex)... adds Anki to Codex in the ChatGPT desktop app, point
  and click. Still local only: it works on this computer while Anki is open.

## 0.1.0

First testing version.

- **Safer by default:** raw Python and SQL writes are off unless you enable them; read-only SQL can't write.
- **Works only with Anki open on this computer.** No headless or cloud use.
- **FSRS is read-only:** Claude can read FSRS settings and memory states but not change them.
- **Grammar check (off by default):** fixes misspelled single words in tomorrow's review cards, with extra care
  for medical terms.
- **Restrict edits (off by default):** limit Claude to the editing tools you list.
