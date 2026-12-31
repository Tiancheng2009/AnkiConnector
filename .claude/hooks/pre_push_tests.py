"""PreToolUse hook: before Claude runs `git push` in this repo, run the test suites the push needs and refuse the push
if any of them fails.

"The suites the push needs" are the ones scripts/select_tests.py picks (the same pick the Daily tests workflow makes
for a pushed branch) for every file the branch changes compared with origin/main, committed or not. So a late edit
(say, README wording after the suites last ran) can't reach GitHub with a suite that checks it failing.

- Not a push, or nothing a suite tests changed: the command runs as usual.
- A pass is remembered for the exact tree that passed (HEAD plus uncommitted changes, in .git/), so pushing that same
  tree again doesn't rerun the suites.
- A suite that fails (or doesn't finish within SUITE_TIMEOUT) refuses the push; the reason names each one with the end
  of its output. Fix it and push again.
- Escape hatch, for a suite that can't pass in this container and fails the same way on main: put SKIP_PUSH_TESTS=1
  in the push command, and say so to the user. CLAUDE.md says when that is allowed.
"""
import hashlib
import json
import os
import re
import subprocess
import sys

SUITE_TIMEOUT = 900          # seconds per suite
TAIL_LINES = 15              # lines of a failing suite's output shown in the reason
CACHE = "claude-push-tests.json"
# `git push`, `git -C dir push`, `cd x && git push origin b`; not `git commit -m "push"` or `git stash push`... as
# a word after the subcommand.
PUSH = re.compile(r"(?:^|[\s;&|(])git(?:\s+-[cC]\s+\S+|\s+--?[\w-]+(?:=\S+)?)*\s+push\b")


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True).stdout


def changed_files(root):
    """Files the branch changes compared with origin/main (committed, staged, unstaged or new), or None if unknown."""
    base = git(root, "merge-base", "origin/main", "HEAD").strip()
    if not base:
        return None
    files = set(git(root, "diff", "--name-only", base, "HEAD").split())
    files |= set(git(root, "diff", "--name-only", "HEAD").split())
    files |= set(git(root, "ls-files", "--others", "--exclude-standard").split())
    return sorted(files)


def tree_key(root):
    """HEAD plus every uncommitted change, so a pass is only reused for exactly the tree that passed."""
    h = hashlib.sha256(git(root, "rev-parse", "HEAD").encode())
    h.update(git(root, "diff", "HEAD").encode())
    for path in sorted(git(root, "ls-files", "--others", "--exclude-standard").split()):
        try:
            with open(os.path.join(root, path), "rb") as f:
                h.update(path.encode() + b"\0" + f.read())
        except OSError:
            pass
    return h.hexdigest()


def cache_path(root):
    git_dir = git(root, "rev-parse", "--absolute-git-dir").strip()
    return os.path.join(git_dir, CACHE) if git_dir else None


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))
    sys.exit(0)


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    command = (event.get("tool_input") or {}).get("command") or ""
    if event.get("tool_name") != "Bash" or not PUSH.search(command) or "SKIP_PUSH_TESTS=1" in command:
        return
    root = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()
    if not os.path.isfile(os.path.join(root, "scripts", "select_tests.py")):
        return
    files = changed_files(root)
    if not files:
        return
    picked = subprocess.run([sys.executable, os.path.join("scripts", "select_tests.py"), "--files", *files],
                            cwd=root, capture_output=True, text=True).stdout.split()
    if not picked or picked == ["NONE"] or picked == ["ALL"]:
        return                       # nothing a suite tests (ALL only when the changes can't be worked out)
    key, cache = tree_key(root), cache_path(root)
    try:
        with open(cache, encoding="utf-8") as f:
            if json.load(f).get("passed") == key:
                return
    except (OSError, ValueError, TypeError):
        pass
    env = {**os.environ, "QT_QPA_PLATFORM": os.environ.get("QT_QPA_PLATFORM", "offscreen")}
    failed = []
    for suite in picked:
        path = os.path.join(root, "tests", suite + ".py")
        if not os.path.isfile(path):
            continue
        try:
            run = subprocess.run([sys.executable, path], cwd=root, capture_output=True, text=True, env=env,
                                 timeout=SUITE_TIMEOUT)
            if run.returncode:
                out = (run.stdout + run.stderr).strip().splitlines()
                fails = [line for line in out if line.lstrip().startswith("FAIL")]
                failed.append((suite, f"exit {run.returncode}", (fails or out)[-TAIL_LINES:]))
        except subprocess.TimeoutExpired:
            failed.append((suite, f"didn't finish in {SUITE_TIMEOUT}s", []))
    if failed:
        lines = [f"Push refused: {len(failed)} of the {len(picked)} test suites this push needs failed "
                 "(.claude/hooks/pre_push_tests.py runs the suites scripts/select_tests.py picks for what the branch "
                 "changed, as the Daily tests workflow will):"]
        for suite, why, tail in failed:
            lines.append(f"- tests/{suite}.py ({why})")
            lines += [f"    {t}" for t in tail]
        lines.append("Fix them and push again. Only if a suite can't pass in this container and fails the same way on "
                     "main, push with SKIP_PUSH_TESTS=1 in the command and tell the user which suite and why.")
        deny("\n".join(lines))
    try:
        with open(cache, "w", encoding="utf-8") as f:
            json.dump({"passed": key}, f)
    except (OSError, TypeError):
        pass


if __name__ == "__main__":
    main()
