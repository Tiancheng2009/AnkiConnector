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

## Version changes update the downloadable instructions

Whenever the version changes (`python scripts/package.py --set-version X.Y.Z`, or any edit to `human_version` in
`manifest.json`), run the `release-instructions-updater` agent before committing or pushing the bump. It brings the
release's Download text (`RELEASE_NOTES` in `scripts/package.py`), the short quick start (`QUICK_START`, for busy med
students), the README's Install section, the `.mcpb` README and the CHANGELOG section in line with the new version.
Every release carries two PDFs, both with a clickable contents list: the quick start (two pages, no pictures) and the
full guide (which also describes every feature; `tests/test_release_pdf.py` fails when a menu item or tool isn't covered), written step by step for beginners with an annotated screenshot for each step (retaken in `docs/install/` by `scripts/make_install_screenshots.py`), then records the version in
`.claude/release-instructions-version`. This runs by itself: a Stop hook (`.claude/settings.json`) has Claude run the
agent before a session ends whenever `manifest.json`'s version and that file disagree, and a daily scheduled Claude
session does the same for bumps made outside Claude. The Release workflow enforces it too: it won't publish a new
version until that file matches `manifest.json` (`scripts/check_release_instructions.py`). Don't edit that file by
hand.

## Features need tests in the daily run

Whenever a feature is added or modified, run the `feature-test-writer` agent (`.claude/agents/feature-test-writer.md`)
before committing or pushing it. It writes or updates `tests/test_*.py` for the change, runs them, and makes sure the Daily
tests workflow runs (and, where needed, demands) them. On `main` the agent does nothing: it checks the branch first and
stops if it is `main`, so having its file (and this section) on `main` is harmless and PRs from feature branches don't need
to leave it out.

When you hit an issue during any development and would ask the user to test something out, test and solve it yourself
instead: reproduce it, try fixes, and prove the fix with a test. Ask the user only for what can't be tested here (their
real collection, accounts or computer), and then say what you tried and give one specific thing to check.

## Pushes run the relevant tests first

Before Claude runs `git push`, a PreToolUse hook (`.claude/hooks/pre_push_tests.py`, set in `.claude/settings.json`)
runs the suites `scripts/select_tests.py` picks for everything the branch changes compared with `main`, committed or
not, and refuses the push if one fails. Documentation counts: a README or CLAUDE.md change runs the suites that check
its words. Fix the failure and push again; don't work around the hook. Only when a suite can't pass in this container
and is shown to fail the same way on `main` may the push carry `SKIP_PUSH_TESTS=1` in its command, and then tell the
user which suite and why.

## Pull requests into main run only the relevant tests

Any branch with a pull request into `main` triggers only the tests relevant to what it changed, never every suite. The
Daily tests workflow's push runs pick them with `scripts/select_tests.py` (a changed workflow or script runs the suites
that test it; a changed file no suite tests runs nothing and is listed as "untested"). Don't add a rule that turns a
push into "run everything" (no `.github/` or unknown-file catch-alls); if something isn't covered, write the suite that
names it. Only scheduled and manual runs run everything.

## Cloudflare: test locally, then a Preview, deploy only what passed

Cloudflare bills a Preview the same as production (its requests and Durable Object use count toward the account), so
test locally by default and use Cloudflare only when local testing can't show it (real memory, message-size or network
limits):

- SapBERT service (`sapbert_server/`): `python scripts/sapbert_local_check.py` builds the image and checks it in Docker
  at `wrangler.toml`'s size. The **SapBERT image check** workflow runs it on pushes; **Deploy SapBERT** runs it first.
- Relay (`relay/`): `tests/test_remote.py`, `tests/test_sapbert_relay.py` and `tests/test_relay_feedback.py` run it with `wrangler dev`; **Deploy
  relay** runs them before deploying.
- Relay on Cloudflare without touching production: the manual **Preview relay** workflow
  (`.github/workflows/preview-relay.yml`). It runs the local suite first, then makes a Cloudflare Preview
  (`wrangler preview`, configured by the `[previews]` block in `relay/wrangler.toml`), which has its own URL and its
  own empty Durable Objects, runs `tests/test_remote.py` against it and deletes it. Suggest it when a relay change
  depends on Cloudflare's real limits; it runs only when the user starts it (or asks you to). Keep it that way: never
  on push or on a schedule.
- Don't use version URLs (`wrangler versions upload`) or `wrangler dev --remote` for the relay: Durable Object Workers
  get no version URLs (and they'd share production's Durable Objects), and `--remote` isn't documented to work with
  Durable Objects. Don't add `[env.*]` staging Workers.
- Deploy to production only when the user asks, after the local checks pass.

## The monthly cleanup's lock: never delete a branch

The scheduled monthly cleanup must finish without anyone's help, and its sessions can't delete branches (GitHub answers
403). So whatever a task's prompt says about creating, deleting or checking the branch `codeCleaner-running`, do this
instead:

- Take the lock: `python3 scripts/cleanup_lock.py take` (exit 1: another cleanup is running, so stop).
- Release it, always, before ending: `python3 scripts/cleanup_lock.py release`. Exit 0 means released; the branch stays,
  so don't check that it is gone and don't ask the user to delete it.
- Any other scheduled task that waits for the cleanup: ask `python3 scripts/cleanup_lock.py status` (exit 1: held, so
  postpone). That the branch exists means nothing.
- If `list_triggers` isn't available, don't stop or ask: go ahead and say in the summary that other scheduled Claude
  tasks couldn't be checked (they postpone themselves while the lock is held).

## Playwright ↔ GitHub Actions compatibility

The **Playwright compatibility** workflow (`.github/workflows/playwright-compat.yml`, `scripts/playwright_compat.py`)
checks every Sunday that the pinned Playwright still installs and starts Chromium on GitHub's current runner.

- When that workflow is red, a change touches Playwright (a `playwright==` pin in `.github/workflows/`,
  `scripts/watch_sidebar_sites.py`, `tests/test_site_check.py`), or a workflow run warns that Playwright's Chromium
  didn't install, run the `playwright-compat-checker` agent.
- If its report ends with `HANDOFF: workflow-fixer "<Workflow>" — <reason>`, immediately run the `workflow-fixer`
  agent with that workflow name and the reason/evidence from the report. After workflow-fixer pushes, run
  `playwright-compat-checker` once more to confirm `VERDICT: COMPATIBLE`.
- Keep every workflow on the same `playwright==` pin; the weekly check fails when they differ.
