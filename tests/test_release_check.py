"""The Release workflow won't publish a version whose downloadable instructions weren't updated for it
(scripts/check_release_instructions.py), and it re-runs once that update reaches main. No Anki needed.
Run from the repo root."""
import json, os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "check_release_instructions.py")
ok = fail = 0
def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  ok   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {str(detail)[:600]}")

def checkout(version, marker):
    """A fake checkout with manifest.json at `version` and the marker file holding `marker` (None: no file)."""
    d = tempfile.mkdtemp()
    json.dump({"package": "claude_anki_mcp", "name": "AIConnector", "human_version": version},
              open(os.path.join(d, "manifest.json"), "w"))
    if marker is not None:
        os.makedirs(os.path.join(d, ".claude"))
        open(os.path.join(d, ".claude", "release-instructions-version"), "w").write(marker)
    return d

def run(root):
    r = subprocess.run([sys.executable, SCRIPT, "--root", root], capture_output=True, text=True)
    return r.returncode, r.stdout.strip()

print("== the check")
code, out = run(checkout("0.3.0", "0.3.0\n"))
check("instructions updated for this version: passes", code == 0 and "updated for 0.3.0" in out, out)
code, out = run(checkout("0.3.0", "0.2.0\n"))
check("version bumped without updating the instructions: fails with a GitHub error saying what to do",
      code == 1 and out.startswith("::error::") and "0.3.0" in out and "0.2.0" in out
      and "release-instructions-updater" in out, out)
code, out = run(checkout("0.3.0", None))
check("no marker file at all: fails", code == 1 and "no version" in out, out)
code, out = run(checkout("0.3.0", ""))
check("empty marker file: fails", code == 1, out)
d = tempfile.mkdtemp()
code, out = run(d)
check("no manifest.json: fails rather than letting a release through", code == 1 and "manifest.json" in out, out)
code, out = run(ROOT)
check("this repository right now: the marker matches the version (main can always release)", code == 0, out)

print("== the Release workflow uses it")
wf = open(os.path.join(ROOT, ".github", "workflows", "release.yml"), encoding="utf-8").read()
steps = re.split(r"\n      - ", wf)
idx = {name: i for i, s in enumerate(steps) for name in ("check_release_instructions.py", "Build .ankiaddon", "Publish the release",
                                                       "Run tests", "Read the version") if name in s}
check("there is a check step", "check_release_instructions.py" in idx, list(idx))
gate = steps[idx.get("check_release_instructions.py", 0)]
check("it runs whenever a new version would be published (and only then)", "steps.version.outputs.new == 'true'" in gate, gate)
check("before the tests, the build and the release",
      idx.get("Read the version", 99) < idx.get("check_release_instructions.py", -1)
      < min(idx.get("Run tests", 0), idx.get("Build .ankiaddon", 0), idx.get("Publish the release", 0)), idx)
check("merging the instructions update into main starts the release again",
      ".claude/release-instructions-version" in re.search(r"paths:\s*\[([^\]]*)\]", wf).group(1))
agent = open(os.path.join(ROOT, ".claude", "agents", "release-instructions-updater.md"), encoding="utf-8").read()
check("the agent is the one that writes the marker", ".claude/release-instructions-version" in agent)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
