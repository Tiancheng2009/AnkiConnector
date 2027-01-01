"""The pre-push hook (.claude/hooks/pre_push_tests.py, a PreToolUse hook in .claude/settings.json): before Claude runs
`git push`, it runs the suites scripts/select_tests.py picks for what the branch changed and refuses the push if one
fails, so a late edit (README wording after the suites ran) can't reach GitHub with a failing suite. Checked in a
throwaway git repo with a stand-in select_tests.py and a stand-in suite. Run from the repo root."""
import json, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, ".claude", "hooks", "pre_push_tests.py")
ok = fail = 0
def check(label, cond, extra=""):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label + (f"  [{extra}]" if not cond and extra != "" else ""))

repo = tempfile.mkdtemp()
def sh(*args):
    return subprocess.run(args, cwd=repo, capture_output=True, text=True, check=True).stdout
def write(path, text):
    os.makedirs(os.path.dirname(os.path.join(repo, path)) or repo, exist_ok=True)
    open(os.path.join(repo, path), "w").write(text)
sh("git", "init", "-q", "-b", "work"); sh("git", "config", "user.email", "t@example.com"); sh("git", "config", "user.name", "t")
# Stand-in selector: README.md -> test_words, feature.py -> test_feature, anything else -> NONE.
write("scripts/select_tests.py", '''import sys
files = sys.argv[sys.argv.index("--files") + 1:]
picked = sorted({{"README.md": "test_words", "feature.py": "test_feature"}[f] for f in files
                 if f in ("README.md", "feature.py")})
print(" ".join(picked) or "NONE")
''')
write("tests/test_words.py", 'import sys\nok = "new words" in open("README.md").read()\n'
      'print(("PASS" if ok else "FAIL") + " README has the new words")\nsys.exit(0 if ok else 1)\n')
write("tests/test_feature.py", "print('PASS feature')\n")
write("README.md", "old words\n"); write("other.txt", "x\n")
sh("git", "add", "-A"); sh("git", "commit", "-q", "-m", "base"); sh("git", "update-ref", "refs/remotes/origin/main", "HEAD")

def hook(command, tool="Bash"):
    run = subprocess.run([sys.executable, HOOK], input=json.dumps({"tool_name": tool, "tool_input": {"command": command}}),
                         capture_output=True, text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": repo}, timeout=120)
    out = run.stdout.strip()
    return (json.loads(out)["hookSpecificOutput"] if out else None), run.returncode
denied = lambda r: r[0] is not None and r[0].get("permissionDecision") == "deny"

print("== which commands count as a push")
write("README.md", "old words, still\n"); sh("git", "commit", "-qam", "readme edit without the new words")
for cmd in ("git push -u origin work", "cd /x && git push origin work", "git -C /x push", "git --no-pager push",
            "git fetch -q origin work && git merge -q FETCH_HEAD && git push origin work 2>&1 | tail -1"):
    check(f"{cmd!r} is checked (and refused: the README suite fails)", denied(hook(cmd)), hook(cmd))
for cmd in ("git status", "git commit -m 'push it'", "git log --grep=push"):
    r = hook(cmd)
    check(f"{cmd!r} is not a push: allowed, nothing run", r == (None, 0), r)
check("only Bash is checked", hook("git push", tool="Read") == (None, 0))

print("== a failing suite refuses the push, with the reason")
r = hook("git push origin work")
reason = (r[0] or {}).get("permissionDecisionReason", "")
check("refused", denied(r))
check("the reason names the failing suite and shows its FAIL line",
      "tests/test_words.py" in reason and "FAIL README has the new words" in reason, reason)
check("the reason says how to proceed (fix, or SKIP_PUSH_TESTS=1 only if it fails on main too)",
      "Fix them and push again" in reason and "SKIP_PUSH_TESTS=1" in reason and "main" in reason)
check("SKIP_PUSH_TESTS=1 in the command lets it through", hook("SKIP_PUSH_TESTS=1 git push origin work") == (None, 0))

print("== an uncommitted edit counts too")
write("README.md", "new words\n")
check("the fixed README (not committed yet) passes: allowed", hook("git push origin work") == (None, 0))
cache = os.path.join(repo, ".git", "claude-push-tests.json")
check("the pass is remembered in .git/ (not in the working tree)", os.path.isfile(cache)
      and "claude-push-tests" not in sh("git", "status", "--porcelain"))
write("tests/test_words.py", "import sys\nsys.exit(1)\n")   # the suite itself now fails: a new tree, so it reruns
check("a different tree reruns the suites (no stale pass)", denied(hook("git push origin work")))
sh("git", "checkout", "-q", "tests/test_words.py")
check("the tree that passed is not rerun", hook("git push origin work") == (None, 0))

print("== nothing a suite tests: allowed without running anything")
sh("git", "checkout", "-q", "README.md"); sh("git", "reset", "-q", "--hard", "origin/main")
write("other.txt", "changed\n"); sh("git", "commit", "-qam", "untested file")
check("a change no suite picks is allowed", hook("git push origin work") == (None, 0))
sh("git", "update-ref", "-d", "refs/remotes/origin/main")
check("no origin/main to compare with: allowed (nothing can be picked)", hook("git push origin work") == (None, 0))

print("== more push forms, and commands that only mention push")
sh("git", "update-ref", "refs/remotes/origin/main", "HEAD~1")    # the branch changes other.txt again
write("README.md", "old words, still\n")                          # uncommitted: test_words is picked and fails
for cmd in ("git -c http.extraHeader=x push origin work", "git push", "(git push origin work)", "true; git push"):
    check(f"{cmd!r} is checked (and refused)", denied(hook(cmd)))
for cmd in ("git stash push -m wip", "git pushx", "git commit -qm 'git-push docs'", "echo pushed"):
    r = hook(cmd)
    check(f"{cmd!r} is not a push: allowed", r == (None, 0), r)

print("== staged and new files count, not just commits")
sh("git", "checkout", "-q", "README.md")
write("README.md", "old words, staged\n"); sh("git", "add", "README.md")
check("a staged README edit runs the README suite (refused)", denied(hook("git push origin work")))
sh("git", "reset", "-q", "README.md"); sh("git", "checkout", "-q", "README.md")
write("tests/test_feature.py", "import sys\nsys.exit(3)\n"); write("feature.py", "x = 1\n")   # feature.py is new, untracked
r = hook("git push origin work")
check("a new, untracked file runs its suite (refused when it fails)", denied(r) and "tests/test_feature.py (exit 3)" in
      r[0].get("permissionDecisionReason", ""), r)
check("a suite with no FAIL line still shows the end of its output (here, nothing) and its exit code",
      "exit 3" in (r[0] or {}).get("permissionDecisionReason", ""))
os.remove(os.path.join(repo, "feature.py")); sh("git", "checkout", "-q", "tests/test_feature.py")

print("== the selector's answer is respected")
write("feature.py", "x = 1\n")
write("scripts/select_tests.py", "print('test_missing_suite')\n")
check("a picked suite that doesn't exist on the branch is skipped: allowed", hook("git push origin work") == (None, 0))
write("scripts/select_tests.py", "print('ALL')\n")
check("ALL (changes couldn't be placed) runs nothing here: allowed", hook("git push origin work") == (None, 0))
sh("git", "checkout", "-q", "scripts/select_tests.py")
os.remove(os.path.join(repo, "scripts", "select_tests.py"))
check("a repo without scripts/select_tests.py: allowed", hook("git push origin work") == (None, 0))
sh("git", "checkout", "-q", "scripts/select_tests.py"); os.remove(os.path.join(repo, "feature.py"))

print("== bad input and a broken cache")
run = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True,
                     env={**os.environ, "CLAUDE_PROJECT_DIR": repo}, timeout=60)
check("input that isn't JSON: allowed, no crash", run.returncode == 0 and run.stdout.strip() == "", run.stderr)
write("README.md", "new words\n")
open(cache, "w").write("{not json")
check("a corrupt cache file is ignored (suites run; they pass: allowed)", hook("git push origin work") == (None, 0))
check("... and is replaced by a good one", json.load(open(cache)).get("passed"))
open(cache, "w").write(json.dumps({"passed": "someone-elses-tree"}))
write("tests/test_words.py", "import sys\nsys.exit(1)\n")
check("a cached pass for another tree doesn't let a failing tree through", denied(hook("git push origin work")))
sh("git", "checkout", "-q", "tests/test_words.py")

print("== a suite that hangs refuses the push")
import importlib.util, io, contextlib
spec = importlib.util.spec_from_file_location("pre_push_tests", HOOK)
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
mod.SUITE_TIMEOUT = 1
write("tests/test_words.py", "import time\ntime.sleep(30)\n")
old_env, old_stdin = os.environ.get("CLAUDE_PROJECT_DIR"), sys.stdin
os.environ["CLAUDE_PROJECT_DIR"] = repo
sys.stdin = io.StringIO(json.dumps({"tool_name": "Bash", "tool_input": {"command": "git push"}}))
buf = io.StringIO()
try:
    with contextlib.redirect_stdout(buf):
        mod.main()
except SystemExit:
    pass
finally:
    sys.stdin = old_stdin
    if old_env is None: os.environ.pop("CLAUDE_PROJECT_DIR", None)
    else: os.environ["CLAUDE_PROJECT_DIR"] = old_env
out = json.loads(buf.getvalue() or "{}").get("hookSpecificOutput", {})
check("a suite past SUITE_TIMEOUT refuses the push and says it didn't finish",
      out.get("permissionDecision") == "deny" and "didn't finish in 1s" in out.get("permissionDecisionReason", ""), out)
sh("git", "checkout", "-q", "tests/test_words.py"); sh("git", "checkout", "-q", "README.md")

print("== wired into the repo")
settings = json.load(open(os.path.join(ROOT, ".claude", "settings.json")))
entries = settings.get("hooks", {}).get("PreToolUse", [])
check(".claude/settings.json runs the hook before every Bash command, with time for the suites",
      any(e.get("matcher") == "Bash" and any("pre_push_tests.py" in h.get("command", "") and h.get("timeout", 0) >= 1800
                                              for h in e.get("hooks", [])) for e in entries), entries)
# The hook reads the real selector's stdout: suite names separated by spaces, or NONE (the "untested" list goes to
# stderr, so it must never land in what the hook reads as suite names).
def real_pick(*files):
    run = subprocess.run([sys.executable, os.path.join("scripts", "select_tests.py"), "--files", *files],
                         cwd=ROOT, capture_output=True, text=True, timeout=120)
    return run.returncode, run.stdout.split()
rc, words = real_pick("zz_nothing_names_" + "this.xyz")
check("the real selector answers NONE on stdout for a file no suite names (what the hook treats as 'allow')",
      rc == 0 and words == ["NONE"], (rc, words))
rc, words = real_pick("README.md")
check("the real selector's stdout for a README change is only names of suites that exist in tests/",
      rc == 0 and words and all(os.path.isfile(os.path.join(ROOT, "tests", w + ".py")) for w in words), (rc, words))
check("CLAUDE.md says when SKIP_PUSH_TESTS=1 is allowed",
      "SKIP_PUSH_TESTS=1" in open(os.path.join(ROOT, "CLAUDE.md"), encoding="utf-8").read())

shutil.rmtree(repo, ignore_errors=True)
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
