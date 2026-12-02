# Instructions for Claude

## Features need tests in the daily run

Whenever a feature is added or modified, run the `feature-test-writer` agent (`.claude/agents/feature-test-writer.md`)
before committing or pushing it. It writes or updates `tests/test_*.py` for the change, runs them, and makes sure the Daily
tests workflow runs (and, where needed, demands) them. This agent lives on every feature branch that is not `main` and
not named `claude/...`; it must not be added to `main`.
