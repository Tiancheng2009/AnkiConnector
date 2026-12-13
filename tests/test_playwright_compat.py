"""scripts/playwright_compat.py and the weekly "Playwright compatibility" workflow: the pinned Playwright must still
install and start Chromium on GitHub's current runner, and the workflows must agree on one pin. On a problem the last
line is a HANDOFF for the workflow-fixer agent (.claude/agents/playwright-compat-checker.md)."""
import glob, json, os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import playwright_compat as pc

passed = failed = 0
def check(name, ok, detail=""):
    global passed, failed
    print(("  ok   " if ok else "FAIL ") + name + ("" if ok else f"  {str(detail)[:300]}"))
    passed += bool(ok); failed += (not ok)

# --- pins
pins = pc.find_pins()
check("finds the Playwright pins in the workflows (daily tests at least)", "daily-tests.yml" in pins, pins)
pin, problems = pc.judge_pins(pins)
check("the repo's workflows agree on one pin", pin and not problems, (pin, problems))
check("this check's own workflow doesn't pin a second version", "playwright-compat.yml" not in pins, pins)

pin, problems = pc.judge_pins({"a.yml": ["1.64.0"], "b.yml": ["1.65.0"]})
check("different pins across workflows are a problem", pin is None and "different" in problems[0], problems)
pin, problems = pc.judge_pins({"a.yml": ["1.64.0", "1.64.0"], "b.yml": ["1.64.0"]})
check("the same pin twice is fine", pin == "1.64.0" and not problems, problems)
check("no pin at all is a problem", pc.judge_pins({})[1])

with tempfile.TemporaryDirectory() as d:
    open(os.path.join(d, "x.yml"), "w").write("name: X flow\njobs: {}\n# pip install playwright==1.2.3\n")
    open(os.path.join(d, "y.yml"), "w").write("name: Y\n# no pin here\n")
    found = pc.find_pins(d)
    check("find_pins reads every workflow and skips ones without a pin", found == {"x.yml": ["1.2.3"]}, found)
    check("the HANDOFF names the workflow as GitHub shows it",
          pc.verdict_line(["boom"], "x.yml", d) == 'HANDOFF: workflow-fixer "X flow" — boom',
          pc.verdict_line(["boom"], "x.yml", d))

# --- verdict and handoff
check("no problems -> VERDICT: COMPATIBLE", pc.verdict_line([], "daily-tests.yml") == "VERDICT: COMPATIBLE")
check("a broken runner is handed off on the daily tests first",
      pc.pick_handoff({"watch-sidebar-sites.yml": [], "daily-tests.yml": []}) == "daily-tests.yml")
line = pc.verdict_line(["Chromium didn't start"], "daily-tests.yml")
check("the HANDOFF line is the format the agent and CLAUDE.md expect",
      re.fullmatch(r'HANDOFF: workflow-fixer "[^"]+" — .+', line), line)
check("an error is summed up by its error line, not the stack trace under it",
      pc.gist("Downloading...\nError: Failed to download Chrome\n    at foo (x.js:1)\n    at bar (y.js:2)")
      == "Error: Failed to download Chrome")

# --- install and launch turn failures into problems (fake commands, no network)
def fake_run(results):
    calls = []
    def run(cmd, timeout=900):
        calls.append(cmd)
        return results[len(calls) - 1]
    return run, calls

real_run = pc.run
try:
    pc.run, calls = fake_run([(1, "ERROR: No matching distribution found for playwright==9.9.9")])
    probs = pc.install("9.9.9")
    check("a failing pip install is a problem and stops before the browser install",
          len(probs) == 1 and "pip install playwright==9.9.9 failed" in probs[0] and len(calls) == 1, (probs, calls))
    pc.run, calls = fake_run([(0, ""), (1, "Downloading...\nError: Failed to install browsers")])
    probs = pc.install("1.2.3")
    check("a failing `playwright install --with-deps chromium` is a problem (not softened)",
          probs and "--with-deps chromium` failed" in probs[0] and calls[1][-3:] == ["install", "--with-deps", "chromium"],
          (probs, calls))
    pc.run, _ = fake_run([(0, ""), (0, "BEWARE: your OS is not officially supported by Playwright")])
    probs = pc.install("1.2.3")
    check("an install that exits 0 but warns the OS isn't supported is still a problem",
          any("not officially supported" in p for p in probs), probs)
    pc.run, _ = fake_run([(0, ""), (0, "Chromium downloaded")])
    check("a clean install has no problems", pc.install("1.2.3") == [])
    pc.run, _ = fake_run([(1, "Traceback...\nbrowserType.launch: Executable doesn't exist, missing chrome")])
    v, probs = pc.launch()
    check("a Chromium that won't start is a problem", v is None and "didn't start" in probs[0], probs)
    pc.run, _ = fake_run([(0, '{"text": "", "version": "140.0"}')])
    v, probs = pc.launch()
    check("a Chromium that starts but renders nothing is a problem", v == "140.0" and "didn't render" in probs[0], probs)
    pc.run, _ = fake_run([(0, 'noise\n{"text": "ok", "version": "140.0"}')])
    check("a Chromium that renders the page passes", pc.launch() == ("140.0", []))
finally:
    pc.run = real_run

# --- the command
r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "playwright_compat.py"), "--pins-only"],
                   capture_output=True, text=True, cwd=ROOT)
check("--pins-only passes on this repo and ends with the verdict",
      r.returncode == 0 and r.stdout.strip().splitlines()[-1] == "VERDICT: COMPATIBLE", r.stdout + r.stderr)

# --- Chromium really starts (only where Playwright is installed, as in the Daily tests job)
try:
    import playwright  # noqa: F401
    have = True
except ImportError:
    have = False
if have:
    env = dict(os.environ)
    local = sorted(glob.glob("/opt/pw-browsers/chromium-*/**/chrome", recursive=True))
    if local and not os.environ.get("GITHUB_ACTIONS"):
        env["PLAYWRIGHT_COMPAT_CHROMIUM"] = local[-1]   # the cloud container's browser; CI uses Playwright's own
    old = os.environ.copy(); os.environ.update(env)
    try:
        version, problems = pc.launch()
    finally:
        os.environ.clear(); os.environ.update(old)
    check("the installed Chromium starts and renders a page", version and not problems, problems)
else:
    print("  SKIP the Chromium start check: Playwright isn't installed here")

# --- the workflow
wf = open(os.path.join(ROOT, ".github", "workflows", "playwright-compat.yml"), encoding="utf-8").read()
check("the check runs every Sunday and on demand", 'cron: "41 11 * * 0"' in wf and "workflow_dispatch:" in wf)
check("it never runs on a push (so it never shows as a skipped check)", "\n  push:" not in wf and "pull_request" not in wf)
check("it runs the script on the same runner and Python as the Playwright workflows",
      "runs-on: ubuntu-latest" in wf and 'python-version: "3.13"' in wf and "scripts/playwright_compat.py" in wf)
check("its install isn't softened with `|| echo` (a failure must be red)", "|| echo" not in wf)
for f in pins:
    other = open(os.path.join(ROOT, ".github", "workflows", f), encoding="utf-8").read()
    py = re.findall(r'python-version:\s*"([^"]+)"', other)
    check(f"{f} uses the Python the check runs on", not py or set(py) == {"3.13"}, py)

agent = open(os.path.join(ROOT, ".claude", "agents", "playwright-compat-checker.md"), encoding="utf-8").read()
check("the agent starts from the weekly check and hands off to workflow-fixer",
      "playwright-compat.yml" in agent and "HANDOFF: workflow-fixer" in agent)
check("the agent only uses tools this repo's sessions have (gh api, not mcp__github)", "mcp__github" not in agent)
claude_md = open(os.path.join(ROOT, "CLAUDE.md"), encoding="utf-8").read()
check("CLAUDE.md says to run workflow-fixer on a HANDOFF", "playwright-compat-checker" in claude_md
      and "HANDOFF: workflow-fixer" in claude_md)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
