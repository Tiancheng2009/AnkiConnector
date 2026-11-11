# Changelog

Each version's section becomes the "What's new" part of its GitHub release.

## Unreleased

- **Move a card's review history to another card** (`transfer_history`): copies the reviews, the schedule and
  matching FSRS memory onto a new card, syncs normally, asks in Anki first, backs up first, and puts everything
  back if anything fails.
- **Find matching AnKing cards:** AIConnector > Find matching AnKing cards... picks one of your own decks, lets you
  tick the systems it covers as hints, and finds the AnKing Step 1 v12 cards that fit each card best, plus the
  AnKing systems that fit the deck. Matches always resolve into your AnKing deck ("AnKing Step Deck",
  "AnKingMed" or "AnKing"). Read-only and offline.

## 0.1.0

First testing version.

- **Safer by default:** raw Python and SQL writes are off unless you enable them; read-only SQL can't write.
- **Works only while Anki is open.** Nothing runs without the Anki desktop app.
- **FSRS is read-only:** the assistant can read FSRS settings and memory states but not change them.
- **Grammar check (off by default):** fixes misspelled single words in tomorrow's review cards, with extra care
  for medical terms.
- **Restrict edits (off by default):** limit the assistant to the editing tools you list.
- **ChatGPT and Claude chats:** AIConnector > Connect ChatGPT or Claude... gives you your own address to add as a
  custom connector in ChatGPT or Claude (web, desktop or phone). You approve each app in Anki and can remove it at
  any time. Off until you turn it on.
- **Claude desktop app without the internet:** the anki-plus.mcpb extension.
- **Check my connection:** one click in the AIConnector menu checks everything and says what to fix.
- **Asks before deleting cards or changing note types:** Anki shows exactly what would happen and waits for you
  to click Allow; Deny is the default.
