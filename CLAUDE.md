# Instructions for Claude

## Where to push

These rules replace the default per-session `claude/...` branch.

- **Never push to `main`.** Not directly, and not as a "fast-forward" — no exceptions unless the user says so in that session.
- Work on the AnKing deck matching (the "Find matching AnKing cards" finder, `anking_finder.py`, AnKing tests): push to **`matchAnKingDeck`**.
- Work on the AI sidebar (`sidebar*`, sidebar tests): push to **`AISideBar`**.
- Anything else, when the user doesn't name a branch: push to **`beta-dev`**.
- If the user names a branch, use that one.

Before pushing, fetch the target branch and build on top of it (rebase or merge your commits onto it) so you never overwrite someone else's work. Don't force-push these branches.
