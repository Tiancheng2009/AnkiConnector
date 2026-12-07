"""scripts/changed_vs_main.py and the workflows that use it: a path-filtered workflow runs on a branch push only when what
the branch changed compared with main touches its paths. A push that merges main in (bringing SapBERT, Playwright or
packaging changes that main already had) no longer starts the SapBERT image check, Playwright compatibility or Head
gestures. Checked with real git repositories and the real workflow files. Run from the repo root."""
import ast
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "changed_vs_main.py")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import changed_vs_main as cvm  # noqa: E402

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  ok   {name}")
    else:
        failed += 1
        print(f"  FAIL {name} {str(detail)[:600]}")


# The gated workflows (named in full, so a change to any of them runs this suite) and the jobs the gate holds back.
FILES = {"sapbert-image-check": ".github/workflows/sapbert-image-check.yml",
         "playwright-compat": ".github/workflows/playwright-compat.yml",
         "head-gestures": ".github/workflows/head-gestures.yml"}
GATED = {"sapbert-image-check": ["check"], "playwright-compat": ["check"], "head-gestures": ["test"]}
WF = {n: os.path.join(ROOT, f) for n, f in FILES.items()}
TEXT = {n: open(p, encoding="utf-8").read() for n, p in WF.items()}


def jobs(text):
    """{job: its block of text} under `jobs:` (plain text, no YAML package: the daily runner doesn't install one)."""
    part = text[text.index("\njobs:"):]
    heads = list(re.finditer(r"^  ([\w-]+):\n", part, re.M))
    return {m.group(1): part[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(part)]
            for i, m in enumerate(heads)}


def needs(block):
    m = re.search(r"^    needs:\s*(.+)$", block, re.M)
    return re.findall(r"[\w-]+", m.group(1)) if m else []


def condition(block):
    m = re.search(r"^    if:\s*(.+)$", block, re.M)
    return m.group(1).strip() if m else None


print("reading each workflow's own paths list")
for name, text in TEXT.items():
    listed = ast.literal_eval("[" + re.search(r"^    paths:\s*\[(.*?)\]", text, re.S | re.M).group(1) + "]")
    check(f"{name}: the paths read are exactly the workflow's on.push.paths", cvm.push_paths(text) == listed,
          (cvm.push_paths(text), listed))
    check(f"{name}: its own file is in its paths (editing the workflow runs it)", FILES[name] in listed, listed)
check("a workflow with no push paths gives an empty list", cvm.push_paths("on:\n  schedule:\n    - cron: '1 1 * * *'\n"
                                                                          "jobs:\n  a:\n") == [])

print("GitHub's path globs")
cases = [("sapbert_server/**", "sapbert_server/app.py", True), ("sapbert_server/**", "sapbert_server/worker/route.js", True),
         ("sapbert_server/**", "sapbert_client.py", False), ("head_gestures*", "head_gestures.py", True),
         ("head_gestures*", "head_gestures_bundle/x.mjs", False), ("head_gestures_bundle/**", "head_gestures_bundle/x.mjs", True),
         ("scripts/package.py", "scripts/package.py", True), ("scripts/package.py", "scripts/package_py", False),
         ("tests/test_site_check.py", "tests/test_site_check.pyc", False), ("**/x.md", "x.md", True),
         ("**/x.md", "a/b/x.md", True), ("a?.py", "ab.py", True), ("a?.py", "a/.py", False)]
for pattern, path, want in cases:
    check(f"{pattern!r} {'matches' if want else 'does not match'} {path!r}", bool(cvm.matches([path], [pattern])) == want)

print("when it decides without comparing")
sap = TEXT["sapbert-image-check"]
for event, ref in (("schedule", "refs/heads/AISideBar"), ("workflow_dispatch", "refs/heads/beta-dev"),
                   ("push", "refs/heads/main")):
    run, why = cvm.decide(sap, event, ref, [])
    check(f"{event} on {ref.rsplit('/', 1)[1]}: runs as before", run, why)
check("can't compare with main: runs (a skipped check is worse than an extra one)",
      cvm.decide(sap, "push", "refs/heads/x", None)[0])
check("no paths list: runs", cvm.decide("on:\n  push:\njobs:\n", "push", "refs/heads/x", ["a.py"])[0])


def git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True,
                       env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                                GIT_COMMITTER_EMAIL="t@t"))
    assert r.returncode == 0, r.stderr
    return r.stdout


def write(repo, path, body="x\n"):
    full = os.path.join(repo, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as fh:
        fh.write(body)


def decide_in(repo, name, ref="refs/heads/feature"):
    """Run the real script in the repo the way the workflow does: event push, the branch's ref."""
    env = dict(os.environ, GITHUB_EVENT_NAME="push", GITHUB_REF=ref)
    r = subprocess.run([sys.executable, SCRIPT, WF[name]], cwd=repo, capture_output=True, text=True, env=env)
    return r.stdout.strip(), r.stderr.strip(), r.returncode


print("in a real repository: a branch, then main gains SapBERT, Playwright and packaging changes, merged in")
with tempfile.TemporaryDirectory() as d:
    origin, repo = os.path.join(d, "origin.git"), os.path.join(d, "work")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)
    write(repo, "sidebar.py"); write(repo, "sapbert_server/app.py"); write(repo, "scripts/package.py")
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "start")
    git(repo, "remote", "add", "origin", origin); git(repo, "push", "-q", "origin", "main")
    git(repo, "checkout", "-qb", "feature")
    write(repo, "sidebar.py", "the branch's own work\n"); git(repo, "commit", "-qam", "sidebar work")
    git(repo, "checkout", "-q", "main")
    write(repo, "sapbert_server/app.py", "main's change\n"); write(repo, "scripts/package.py", "main's change\n")
    write(repo, "scripts/playwright_compat.py", "main's new file\n")
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "main moves on"); git(repo, "push", "-q", "origin", "main")
    git(repo, "checkout", "-q", "feature"); git(repo, "fetch", "-q", "origin")
    git(repo, "merge", "-q", "--no-edit", "origin/main")
    for name in GATED:
        out, why, code = decide_in(repo, name)
        check(f"merge from main only: {name} is skipped", code == 0 and out == "run=false", (out, why))
    check("the reason says a merge from main doesn't count", "merge from main" in decide_in(repo, "head-gestures")[1])
    out, _, _ = decide_in(repo, "head-gestures", "refs/heads/main")
    check("the same files pushed to main: Head gestures runs as before (main isn't compared with itself)", out == "run=true")

    write(repo, "sapbert_server/app.py", "the branch changes the service\n"); git(repo, "commit", "-qam", "sapbert work")
    out, why, _ = decide_in(repo, "sapbert-image-check")
    check("the branch itself changes sapbert_server/: the SapBERT image check runs", out == "run=true", (out, why))
    check("... and says which file", "sapbert_server/app.py" in why, why)
    check("... while Playwright compatibility and Head gestures still don't",
          decide_in(repo, "playwright-compat")[0] == decide_in(repo, "head-gestures")[0] == "run=false")

    write(repo, ".github/workflows/head-gestures.yml", "changed\n"); git(repo, "add", "-A")
    git(repo, "commit", "-qm", "edit the workflow")
    check("the branch edits a workflow's own file: that workflow runs", decide_in(repo, "head-gestures")[0] == "run=true")

    git(repo, "remote", "remove", "origin")
    out, why, _ = decide_in(repo, "playwright-compat")
    check("no main to compare with: runs", out == "run=true", (out, why))

print("the workflows: the gate job, and every other job waits for it")
for name, held in GATED.items():
    js = jobs(TEXT[name])
    gate = js.get("changed", "")
    check(f"{name}: a 'changed' job runs this script on its own file",
          f'scripts/changed_vs_main.py "{FILES[name]}"' in gate, gate)
    check(f"{name}: it fetches main with full history (the shared commit is needed)",
          "fetch-depth: 0" in gate and "git fetch -q origin main" in gate)
    check(f"{name}: if the script fails it falls back to running", "|| out=run=true" in gate, gate)
    check(f"{name}: the gate's answer is the job's output", "run: ${{ steps.changed.outputs.run }}" in gate)
    for job in held:
        check(f"{name}: {job} waits for the gate and runs only on run == 'true'",
              "changed" in needs(js.get(job, "")) and condition(js.get(job, "")) == "needs.changed.outputs.run == 'true'",
              (needs(js.get(job, "")), condition(js.get(job, ""))))
    check(f"{name}: no job left ungated (the cleanup lock aside, which only waits)",
          set(js) - {"cleanup-lock"} == {"changed", *held}, sorted(js))
_pw = jobs(TEXT["playwright-compat"])
check("Playwright compatibility: the gate and the check both wait for the monthly cleanup lock",
      needs(_pw.get("changed", "")) == ["cleanup-lock"] and "cleanup-lock" in needs(_pw.get("check", "")), sorted(_pw))
check("the script needs no packages (it runs before any setup step)",
      not re.search(r"^\s*(import|from)\s+(?!os\b|re\b|subprocess\b|sys\b)", open(SCRIPT).read(), re.M))

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
