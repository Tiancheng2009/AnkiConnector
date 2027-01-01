"""The gate in .github/workflows/watch-sidebar-sites.yml between the job that visits the chat sites and the one that
opens a pull request: runs the workflow's own script (cut out of the file, not a copy) on proposed sidebar_sites.json
files. The shipped file must pass (it didn't once: the deck sort's model selectors were added to the file and to
sidebar_sites.validate, but not to the workflow, so every daily run failed), a selector fix must be written, and
anything else must be refused. Standard library only. Run from anywhere."""
import copy, json, os, re, shutil, subprocess, sys, tempfile, textwrap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "watch-sidebar-sites.yml")

ok = fail = 0
def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  ok   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {detail}")


step = open(WORKFLOW, encoding="utf-8").read().split("- name: Check the proposed selectors against the add-on's rules", 1)[1]
SCRIPT = textwrap.dedent(re.search(r"python3 -I - <<'PY'\n(.*?)\n *PY\n", step, re.S).group(1))
with open(os.path.join(ROOT, "sidebar_sites.json"), encoding="utf-8") as f:
    SHIPPED = json.load(f)


def gate(change=None):
    """(exit code, output, the sidebar_sites.json left behind) for the shipped file with `change` applied."""
    proposed = copy.deepcopy(SHIPPED)
    if change:
        change(proposed)
    with tempfile.TemporaryDirectory() as d:
        for name in ("sidebar_sites.py", "sidebar_sites.json"):
            shutil.copy(os.path.join(ROOT, name), d)
        path = os.path.join(d, "proposed.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(proposed, f)
        r = subprocess.run([sys.executable, "-I", "-"], input=SCRIPT, text=True, capture_output=True, cwd=d,
                           env={**os.environ, "PROPOSED": path})
        with open(os.path.join(d, "sidebar_sites.json"), encoding="utf-8") as f:
            return r.returncode, r.stdout + r.stderr, json.load(f)


code, out, left = gate()
check("the shipped file passes, unchanged", code == 0 and "No selector changes." in out and left == SHIPPED, out)


def fix(d):
    d["version"] += 1
    d["sites"]["claude"]["submit"].insert(0, "#new-send")
code, out, left = gate(fix)
check("a new selector with the version bumped is written", code == 0 and left["version"] == SHIPPED["version"] + 1
      and left["sites"]["claude"]["submit"][0] == "#new-send", out)
check("the fix keeps Claude's model selectors",
      left["sites"]["claude"].get("model_button") == SHIPPED["sites"]["claude"]["model_button"]
      and left["sites"]["claude"].get("model_option") == SHIPPED["sites"]["claude"]["model_option"])


def refused(name, change, why):
    code, out, left = gate(change)
    check(f"refused: {name}", code != 0 and why in out and left == SHIPPED, out)


refused("an unknown key in a site", lambda d: d["sites"]["claude"].update(script="alert(1)"), "claude: unexpected keys")
refused("an unknown key in the file", lambda d: d.update(script="alert(1)"), "unexpected keys in the proposed file")
refused("a changed address", lambda d: d["sites"]["claude"].update(url="https://evil.example/"), "address or name changed")
refused("model selectors that aren't a list of selectors",
        lambda d: d["sites"]["claude"].update(model_button="alert(1)"), "claude.model_button")
refused("new selectors without a version bump",
        lambda d: d["sites"]["claude"]["submit"].insert(0, "#new-send"), "without bumping the version")

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
