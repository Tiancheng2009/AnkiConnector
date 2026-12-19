"""scripts/merge_main.py: a pushed branch is tested merged with the latest main, so a branch that started before a change
on main can't pass its own tests and then break main once merged (what happened with DeckFeatures: a fourth deck-list
button, while main had gained a README check for every button's symbol).

Checks: the merge itself (behind, up to date, conflict, no main), the replay of the real DeckFeatures case (when this
checkout has the history), and that Daily tests and the macOS workflow call it on pushes only."""
import os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import merge_main as mm  # noqa: E402
import mac_desktop as md  # noqa: E402

ok = fail = 0


def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1
        print(f"PASS {name}")
    else:
        fail += 1
        print(f"FAIL {name} {detail}")


def git(cwd, *args):
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "init.defaultBranch=main",
                        *args], cwd=cwd, capture_output=True, text=True)
    return r.stdout.strip()


def write(cwd, name, text):
    with open(os.path.join(cwd, name), "w", encoding="utf-8") as f:
        f.write(text)


def read(cwd, name):
    p = os.path.join(cwd, name)
    return open(p, encoding="utf-8").read() if os.path.exists(p) else None


def repo(tmp):
    """A remote with main, a clone where `feature` started from main's first commit, then main moved on."""
    origin = os.path.join(tmp, "origin")
    os.makedirs(origin)
    git(origin, "init", "-q")
    write(origin, "buttons.py", "BUTTONS = ['copy', 'suspend', 'unsuspend']\n")
    write(origin, "README.md", "# Buttons\n")
    git(origin, "add", "-A")
    git(origin, "commit", "-qm", "start")
    git(origin, "branch", "feature")
    clone = os.path.join(tmp, "clone")
    git(tmp, "clone", "-q", origin, clone)
    git(clone, "checkout", "-q", "feature")
    return origin, clone


with tempfile.TemporaryDirectory() as tmp:
    origin, clone = repo(tmp)
    check("a branch that already contains main is tested as it is", mm.merge_main(cwd=clone) == "up-to-date")
    head = git(clone, "rev-parse", "HEAD")
    check("up to date: nothing is committed", head == git(clone, "rev-parse", "origin/feature"))

with tempfile.TemporaryDirectory() as tmp:
    # The DeckFeatures shape: main gains a check (the README must document every button) after the branch started;
    # the branch adds a button. Alone, the branch has no such check; merged, it has.
    origin, clone = repo(tmp)
    write(origin, "check_readme.py", "# every button documented\n")
    git(origin, "add", "-A")
    git(origin, "commit", "-qm", "README check")
    write(clone, "buttons.py", "BUTTONS = ['copy', 'suspend', 'unsuspend', 'new']\n")
    git(clone, "commit", "-qam", "new button")
    git(clone, "fetch", "-q", "origin")
    branch_head = git(clone, "rev-parse", "HEAD")
    check("a branch behind main gets main merged in", mm.merge_main(cwd=clone) == "merged")
    check("main's newer check is in the tested checkout", read(clone, "check_readme.py") is not None)
    check("the branch's change is kept", "'new'" in read(clone, "buttons.py"))
    check("the merge contains both the branch and main",
          subprocess.run(["git", "merge-base", "--is-ancestor", branch_head, "HEAD"], cwd=clone).returncode == 0
          and subprocess.run(["git", "merge-base", "--is-ancestor", "origin/main", "HEAD"], cwd=clone).returncode == 0)
    check("nothing is pushed: origin's feature branch is unchanged",
          git(origin, "rev-parse", "feature") != git(clone, "rev-parse", "HEAD"))
    check("merging again is a no-op", mm.merge_main(cwd=clone) == "up-to-date")

with tempfile.TemporaryDirectory() as tmp:
    origin, clone = repo(tmp)
    write(origin, "buttons.py", "BUTTONS = ['copy']\n")
    git(origin, "commit", "-qam", "main edits the same line")
    write(clone, "buttons.py", "BUTTONS = ['copy', 'suspend', 'unsuspend', 'new']\n")
    git(clone, "commit", "-qam", "branch edits it too")
    git(clone, "fetch", "-q", "origin")
    head = git(clone, "rev-parse", "HEAD")
    check("a conflict is reported, not left half-merged", mm.merge_main(cwd=clone) == "conflict")
    check("after a conflict the branch is tested as it was",
          git(clone, "rev-parse", "HEAD") == head and git(clone, "status", "--porcelain") == ""
          and "'new'" in read(clone, "buttons.py"))

with tempfile.TemporaryDirectory() as tmp:
    origin, clone = repo(tmp)
    check("no main in the checkout (shallow clone): tested on its own", mm.merge_main("origin/nope", cwd=clone) == "no-main")

with tempfile.TemporaryDirectory() as tmp:
    # The command line, as the workflows run it: a copy of the script inside a checkout uses that checkout.
    import shutil
    origin, clone = repo(tmp)
    write(origin, "check_readme.py", "# every button documented\n")
    git(origin, "add", "-A")
    git(origin, "commit", "-qm", "README check")
    git(clone, "fetch", "-q", "origin")
    os.makedirs(os.path.join(clone, "scripts"))
    shutil.copy(mm.__file__, os.path.join(clone, "scripts", "merge_main.py"))
    r = subprocess.run([sys.executable, "scripts/merge_main.py"], cwd=clone, capture_output=True, text=True)
    check("command line: merges origin/main by default and exits 0",
          r.returncode == 0 and "Merged origin/main" in r.stdout and read(clone, "check_readme.py") is not None,
          r.stdout + r.stderr)
    r = subprocess.run([sys.executable, "scripts/merge_main.py", "--main", "origin/nope"], cwd=clone,
                       capture_output=True, text=True)
    check("command line: --main is used, and a missing main is a warning (exit 0)",
          r.returncode == 0 and "::warning::origin/nope" in r.stdout, r.stdout + r.stderr)
    bare = os.path.join(tmp, "not-git", "scripts")
    os.makedirs(bare)
    shutil.copy(mm.__file__, bare)
    r = subprocess.run([sys.executable, os.path.join(bare, "merge_main.py")], cwd=os.path.dirname(bare),
                       capture_output=True, text=True, env={**os.environ, "GIT_CEILING_DIRECTORIES": tmp})
    check("command line: not a git checkout exits 2", r.returncode == 2, r.stdout + r.stderr)

check("every outcome has a message", set(mm.MESSAGES) == {"up-to-date", "merged", "conflict", "no-main"})
check("a conflict is a warning, not an error (the pull request shows it)", mm.MESSAGES["conflict"].startswith("::warning::"))

# The real case, when this checkout has the history: DeckFeatures (72cbc24) merged with main as it stood just before
# PR #97 (a8af1b4) must fail test_deck_actions' README check, i.e. this would have caught it before the merge.
FEATURE, MAIN_BEFORE = "72cbc24ad1633845cb6fe1bc94713d47953ab776", "a8af1b4"
have = all(subprocess.run(["git", "cat-file", "-e", c + "^{commit}"], cwd=ROOT, capture_output=True).returncode == 0
           for c in (FEATURE, MAIN_BEFORE))
try:
    import anki  # noqa: F401
    have_anki = True
except ImportError:
    have_anki = False
if have and have_anki:
    with tempfile.TemporaryDirectory() as tmp:
        wt = os.path.join(tmp, "wt")
        subprocess.run(["git", "worktree", "add", "-q", "--detach", wt, FEATURE], cwd=ROOT, capture_output=True)
        try:
            run = lambda: subprocess.run([sys.executable, "tests/test_deck_actions.py"], cwd=wt, capture_output=True,
                                         text=True, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
            alone = run()
            check("replay: DeckFeatures alone passed its own tests (why the break slipped through)",
                  alone.returncode == 0, alone.stdout[-300:])
            check("replay: merging main into DeckFeatures works", mm.merge_main(MAIN_BEFORE, cwd=wt) == "merged")
            merged = run()
            check("replay: merged with main, the README check fails before the merge reaches main",
                  merged.returncode != 0 and "FAIL README shows each button's symbol" in merged.stdout,
                  merged.stdout[-300:])
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", wt], cwd=ROOT, capture_output=True)
else:
    print("SKIP replay of the DeckFeatures case (" + ("no anki library" if have else "history not in this checkout") + ")")

# Wiring: pushes are tested merged with main, on Linux, Windows and macOS, and in the select job; scheduled runs aren't.
daily = open(os.path.join(ROOT, ".github", "workflows", "daily-tests.yml"), encoding="utf-8").read()
mac = open(os.path.join(ROOT, ".github", "workflows", "desktop-mac.yml"), encoding="utf-8").read()
step = "if: github.event_name == 'push'\n"
check("daily-tests.yml merges main in the test and desktop jobs, on pushes only",
      daily.count("run: python scripts/merge_main.py") == 2
      and daily.count("Merge main into the branch (not pushed)\n        " + step) == 2)
check("the select job picks suites from the merged checkout", "python scripts/merge_main.py\n" in
      daily.split("  select:", 1)[1].split("\n  preflight:", 1)[0])
check("the macOS job is asked to merge main on pushes only",
      "${{ github.event_name == 'push' && '--merge-main' || '' }}" in daily)
check("desktop-mac.yml has the merge_main input and step, with full history",
      "merge_main:" in mac and "if: inputs.merge_main == 'true'" in mac and "run: python3 scripts/merge_main.py" in mac
      and "fetch-depth: ${{ inputs.merge_main == 'true' && '0' || '1' }}" in mac)
check("test_merge_main is demanded wherever merge_main.py exists", "test_merge_main:scripts/merge_main" in daily)

log = []
md.call = lambda method, path, body=None: log.append((method, path, body)) or {"workflow_runs": []}
md.time.sleep = lambda s: None
md.one_round(["DeckFeatures"], "test_deck_actions", "DeckFeatures", "1-1", wait_min=0, merge_main=True)
check("mac_desktop --merge-main sends merge_main=true", log and log[0][2]["inputs"].get("merge_main") == "true", log)
log.clear()
md.one_round(["main", "beta-dev"], "ALL", "main", "1-1", wait_min=0)
check("scheduled macOS runs don't send merge_main (main and beta-dev tested as they are)",
      log and "merge_main" not in log[0][2]["inputs"], log)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
