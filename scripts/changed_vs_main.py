"""Should a path-filtered workflow run for this push? Prints run=true or run=false (for $GITHUB_OUTPUT).

GitHub's `on: push: paths:` filter looks at what one push changed. Merging main into a branch is one push that changes
everything main gained, so every path-filtered workflow ran on it, testing code that was already on main and not part of
the branch's work. This answers the question against main instead, the way the Daily tests pick their suites
(scripts/select_tests.py): does anything the branch changed compared with main (since the commit they share) match the
workflow's own `paths:` list? The list is read from the workflow file, so it stays the one place the paths are written.

    python3 scripts/changed_vs_main.py .github/workflows/sapbert-image-check.yml

Runs (run=true) when it's not a push to a branch other than main (a schedule, a manual run, a push to main: those keep
GitHub's own behaviour), and whenever it can't tell (no main to compare with, no paths list): a skipped check is worse
than an extra one. Plain Python, no packages: it runs before any setup step.
"""
import os
import re
import subprocess
import sys


def push_paths(workflow_text: str) -> list[str]:
    """The `paths:` list under `on: push:` (a flow list, on one line or several)."""
    on = re.search(r"^on:\s*\n(.*?)(?=^\S)", workflow_text, re.S | re.M)
    push = re.search(r"^  push:\s*\n((?:^    .*\n|^\s*\n)*)", on.group(1) if on else "", re.M)
    found = re.search(r"^    paths:\s*\[(.*?)\]", push.group(1) if push else "", re.S | re.M)
    return re.findall(r"""["']([^"']+)["']""", found.group(1)) if found else []


def glob_regex(pattern: str) -> re.Pattern:
    """GitHub's path globs: ** crosses folders, * and ? don't."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z")


def matches(files: list[str], patterns: list[str]) -> list[str]:
    regexes = [glob_regex(p) for p in patterns]
    return [f for f in files if any(r.match(f) for r in regexes)]


def changed_files(base: str = "origin/main") -> list[str] | None:
    """Files the branch changed compared with main, or None when that can't be worked out."""
    git = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True)
    shared = git("merge-base", base, "HEAD")
    if shared.returncode:
        return None
    diff = git("diff", "--name-only", shared.stdout.strip(), "HEAD")
    return None if diff.returncode else [f for f in diff.stdout.splitlines() if f]


def decide(workflow_text: str, event: str, ref: str, files: list[str] | None) -> tuple[bool, str]:
    if event != "push" or ref == "refs/heads/main":
        return True, f"{event or 'not a push'} on {ref or '?'}: runs as usual"
    patterns = push_paths(workflow_text)
    if not patterns:
        return True, "no paths list in the workflow: runs"
    if files is None:
        return True, "couldn't compare with main: runs"
    hit = matches(files, patterns)
    if hit:
        return True, "the branch changed " + ", ".join(hit[:5]) + (" ..." if len(hit) > 5 else "")
    return False, "nothing this branch changed compared with main is in this workflow's paths (a merge from main " \
                  "doesn't count): skipped"


def main() -> int:
    workflow = sys.argv[1]
    with open(workflow, encoding="utf-8") as fh:
        text = fh.read()
    event, ref = os.environ.get("GITHUB_EVENT_NAME", ""), os.environ.get("GITHUB_REF", "")
    files = changed_files() if event == "push" and ref != "refs/heads/main" else []
    run, why = decide(text, event, ref, files)
    print(why, file=sys.stderr)
    print(f"run={'true' if run else 'false'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
