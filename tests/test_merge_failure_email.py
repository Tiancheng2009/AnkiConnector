"""The auto-merges (weekly-merge.yml, biweekly-merge-anking.yml, biweekly-merge-sidebar.yml) fail, and so email, only
for a code problem.

Runs each workflow's real "Merge" step script against a throwaway git repo (a bare "origin" with main and the branch):
- a branch that only can't be pushed because it changes .github/workflows/ (the Actions token may not push those) leaves
  the run green, with a warning and a "merge it with a pull request" line in the summary;
- a merge conflict fails the run;
- a clean branch is merged and pushed.
No network, no real tests: the fixture repo has no tests/ folder, so the step's test runs find nothing failing.
Run from the repo root."""
import os
import subprocess
import sys
import re
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {name}")
    else:
        failed += 1
        print(f"  FAIL {name} {str(detail)[-600:]}")


def merge_step(workflow):
    """The workflow's top-level env and the bash of the step that merges (the one that knows about workflow files).
    Read from the YAML text (no PyYAML: the Daily tests runner doesn't install it)."""
    with open(os.path.join(ROOT, ".github", "workflows", workflow), encoding="utf-8") as f:
        lines = f.read().splitlines()
    env_vars, in_env = {}, False
    for line in lines:
        if line == "env:":
            in_env = True
        elif in_env and (m := re.match(r"^  (\w+): (.+)$", line)):
            env_vars[m.group(1)] = m.group(2).strip().strip('"')
        elif in_env and line and not line.startswith(" "):
            in_env = False
    mark = next(i for i, line in enumerate(lines) if "Actions token cannot push" in line)
    start = max(i for i in range(mark) if re.match(r"^\s+run: \|$", lines[i]))
    indent = len(lines[start + 1]) - len(lines[start + 1].lstrip())
    body = []
    for line in lines[start + 1:]:
        if line.strip() and len(line) - len(line.lstrip()) < indent:
            break
        body.append(line[indent:])
    return env_vars, "\n".join(body) + "\n"


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def fixture(tmp, branches, change):
    """A bare origin whose main has one file, plus each branch with `change(work)` applied on top of main."""
    origin, work = os.path.join(tmp, "origin.git"), os.path.join(tmp, "seed")
    git(tmp, "init", "-q", "--bare", "-b", "main", origin)
    git(tmp, "clone", "-q", origin, work)
    for k, v in (("user.name", "t"), ("user.email", "t@example.invalid")):
        git(work, "config", k, v)
    with open(os.path.join(work, "app.txt"), "w") as f:
        f.write("one\n")
    git(work, "add", "-A"); git(work, "commit", "-qm", "main"); git(work, "push", "-q", "origin", "HEAD:main")
    for b in branches:
        git(work, "checkout", "-q", "-B", b, "origin/main")
        change(work)
        git(work, "add", "-A"); git(work, "commit", "-qm", f"change on {b}"); git(work, "push", "-q", "origin", f"HEAD:{b}")
    if change is conflicting:  # main moves on too, so the branch's edit of app.txt conflicts
        git(work, "checkout", "-q", "-B", "main", "origin/main")
        with open(os.path.join(work, "app.txt"), "w") as f:
            f.write("main's edit\n")
        git(work, "commit", "-qam", "main moves"); git(work, "push", "-q", "origin", "HEAD:main")
    run = os.path.join(tmp, "run")
    git(tmp, "clone", "-q", origin, run)
    return origin, run


def workflow_only(work):
    os.makedirs(os.path.join(work, ".github", "workflows"), exist_ok=True)
    with open(os.path.join(work, ".github", "workflows", "x.yml"), "w") as f:
        f.write("name: x\n")


def conflicting(work):
    with open(os.path.join(work, "app.txt"), "w") as f:
        f.write("branch's edit\n")


def clean(work):
    with open(os.path.join(work, "new.txt"), "w") as f:
        f.write("new\n")


def run_step(workflow, change):
    env_vars, script = merge_step(workflow)
    branches = [env_vars["BRANCH"]] if "BRANCH" in env_vars else ["claude/weird-workflows-daily"]
    with tempfile.TemporaryDirectory() as tmp:
        origin, run = fixture(tmp, branches, change)
        summary = os.path.join(tmp, "summary.md")
        env = dict(os.environ, GITHUB_STEP_SUMMARY=summary, RUNNER_TEMP=tmp, **{k: str(v) for k, v in env_vars.items()})
        p = subprocess.run(["bash", "-e", "-c", script], cwd=run, env=env, capture_output=True, text=True)
        out = p.stdout + p.stderr
        text = open(summary).read() if os.path.exists(summary) else ""
        main_log = git(tmp, "--git-dir", origin, "log", "--oneline", "main")
        return p.returncode, out, text, main_log


for wf in ("weekly-merge.yml", "biweekly-merge-anking.yml", "biweekly-merge-sidebar.yml"):
    print(wf)
    code, out, summary, main_log = run_step(wf, workflow_only)
    check(f"{wf}: a branch that only changes workflow files doesn't fail the run (no email)", code == 0, out)
    check(f"{wf}: ...it warns instead", "::warning::" in out, out)
    check(f"{wf}: ...and the summary says to merge it with a pull request", "merge it with a pull request" in summary, summary)
    check(f"{wf}: ...and main isn't touched", "Merge" not in main_log, main_log)

    code, out, summary, main_log = run_step(wf, conflicting)
    check(f"{wf}: a merge conflict (a code problem) still fails the run", code != 0, out)
    check(f"{wf}: ...with an error saying so", "::error::" in out and "conflict" in (out + summary), out)

    code, out, summary, main_log = run_step(wf, clean)
    check(f"{wf}: a clean branch merges, pushes main and stays green", code == 0 and "Merge" in main_log, out + main_log)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
