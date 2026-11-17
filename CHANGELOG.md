# Changelog

Each version's section becomes the "What's new" part of its GitHub release.

## Unreleased

- **AI sidebar: Explain.** A **Explain** button in the review screen opens ChatGPT, Claude or Gemini in a
  panel beside the card, pastes the front of the card (text and images) into the chat and sends it. No API key:
  you sign in once inside the panel. Choose the AI in **AIConnector > AI sidebar settings...**. A daily check spots it
  when the chat sites change their pages, and fixes ship in add-on releases. Sign-in is locked down: the panel only shows the AI's own
  site and its official sign-in pages (with their address), never runs the add-on's script on them, and can't read
  your clipboard. Only what's visible on the card is sent, never hidden text or images.
  **AIConnector > Sign out of AI sidebar...** deletes the saved sign-in, and **Keep me signed in** can be turned off
  so nothing about it is stored.
- **Find matching AnKing cards:** AIConnector > Find matching AnKing cards... picks one of your own decks, lets you
  tick the systems it covers as hints, and finds the AnKing Step 1 v12 cards that fit each card best, plus the
  AnKing systems that fit the deck. Matches always resolve into your AnKing deck ("AnKing Step Deck",
  "AnKingMed" or "AnKing"). Finding matches is read-only and offline; the matched pairs go into a match cache.
  The add-on then asks the AI in the AI sidebar for you (one short request, no card text): the AI, connected to
  Anki, reads the pairs through the new `anking_matches` tool and removes the ones that aren't the same concept
  with `anking_matches_prune`. The window reloads by itself as the AI works (**Reload** does it by hand), and
  **Move to subdeck** moves those into a new AnKing subdeck named like your deck (asks
  first, one undo step); cards already in a subdeck, for example from an overlapping deck, stay where they are.
- **Find AnKing cards for a PDF:** AIConnector > Find AnKing cards for a PDF... reads a PDF (lecture slides,
  notes), cuts it into card-sized passages, and finds the Step 1 tagged AnKing cards in your AnKing deck that fit
  it best. The AI in the AI sidebar checks the matches the same way, and **Move to subdeck** moves the kept cards
  into a new AnKing subdeck named after the PDF. PDFs are read with a bundled copy of pypdf (BSD license).
  Matching uses **SapBERT**: the term matcher shortlists AnKing notes for each passage and SapBERT ranks them by
  meaning. SapBERT runs online, so with no internet Find matches doesn't run and says to connect to Wi-Fi.
  Set `sapbert_token` (and optionally `sapbert_url`) in the add-on's config.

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
