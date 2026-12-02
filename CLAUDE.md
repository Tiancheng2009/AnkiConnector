# Instructions for Claude

## Where to push

These rules replace the default per-session `claude/...` branch.

- **Never push to `main`.** Not directly, and not as a "fast-forward" — no exceptions unless the user says so in that session.
- "Main should have these updates" (or similar) is **not** permission to push to `main`. It means: push the work to
  its feature branch and get it ready for the user to pull into `main` themselves (offer a PR from that branch).
  Only an explicit "push to main" counts.
- Work on the AnKing deck matching (the "Find matching AnKing cards" finder, `anking_finder.py`, AnKing tests): push to **`matchAnKingDeck`**.
- Work on the AI sidebar (`sidebar*`, sidebar tests): push to **`AISideBar`**.
- Anything else, when the user doesn't name a branch: push to **`beta-dev`**.
- If the user names a branch, use that one.

Before pushing, fetch the target branch and build on top of it (rebase or merge your commits onto it) so you never overwrite someone else's work. Don't force-push these branches.

## Tests travel with the feature

Development happens off `main`, but a feature's tests move with it:

- Put a feature's tests (`tests/test_*.py`) and any change to its scheduled test workflow in the same branch, and
  ideally the same commits, as the feature itself. Never add them to `main` or another branch ahead of the feature.
- When the feature is merged into `main`, its tests and scheduled tests arrive with it, not before and not after.
- Scheduled runs that check `main` must only run the tests that are on `main`, so they never test a feature `main`
  doesn't have yet.

## Features need tests in the daily run

Whenever a feature is added or modified, run the `feature-test-writer` agent (`.claude/agents/feature-test-writer.md`)
before committing or pushing it. It writes or updates `tests/test_*.py` for the change, runs them, and makes sure the Daily
tests workflow runs (and, where needed, demands) them. This agent lives on every feature branch that is not `main` and
not named `claude/...`; it must not be added to `main`.

When you hit an issue during any development and would ask the user to test something out, test and solve it yourself
instead: reproduce it, try fixes, and prove the fix with a test. Ask the user only for what can't be tested here (their
real collection, accounts or computer), and then say what you tried and give one specific thing to check.
