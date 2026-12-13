"""Checks that the Playwright pinned in the GitHub Actions workflows still works on the runner GitHub is using now.

Run by the "Playwright compatibility" workflow every Sunday, on the same runner image and Python the other workflows use
(ubuntu-latest, Python 3.13), so a runner image change that breaks Playwright shows up as a red run, not as a buried
"Chromium didn't install" warning (the other workflows deliberately carry on when the install fails).

Checks:
  pins     every `playwright==X.Y.Z` in .github/workflows/ is the same version (one pin, or the workflows drift)
  install  `pip install playwright==<pin>` and `python -m playwright install --with-deps chromium` both succeed
           (here without the `|| echo` the other workflows use, so a failure is a failure)
  launch   the installed Chromium starts headless and renders a page (the thing the sidebar site check and
           tests/test_site_check.py need)
  newest   the newest Playwright on PyPI, for information (an older pin is not a failure)

    python scripts/playwright_compat.py [--pins-only] [--no-install] [--json out.json]

Exit 0 when compatible, 1 when not. The last line is `VERDICT: COMPATIBLE` or
`HANDOFF: workflow-fixer "<Workflow>" — <reason>`: the playwright-compat-checker agent and the workflow-fixer agent
(.claude/agents/) take it from there. Read-only: it changes no file in the repo."""
import argparse, glob, json, os, platform, re, subprocess, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PIN = re.compile(r"\bplaywright==([0-9][0-9.]*)")
# Which workflow to hand to workflow-fixer when the pin itself is fine but the runner broke it: the one whose failure
# hurts most (the daily tests run every suite; the site watcher falls back to Google Chrome).
HANDOFF_ORDER = ("daily-tests.yml", "biweekly-merge-sidebar.yml", "watch-sidebar-sites.yml")


def workflow_name(path):
    """The `name:` of a workflow file, as the Actions tab and workflow-fixer know it."""
    try:
        m = re.search(r"(?m)^name:\s*(.+?)\s*$", open(path, encoding="utf-8").read())
        return m.group(1).strip("\"'") if m else os.path.basename(path)
    except OSError:
        return os.path.basename(path)


def find_pins(workflow_dir=None):
    """{workflow file name: [pinned versions]} for every workflow that pins Playwright."""
    workflow_dir = workflow_dir or os.path.join(ROOT, ".github", "workflows")
    out = {}
    for p in sorted(glob.glob(os.path.join(workflow_dir, "*.yml")) + glob.glob(os.path.join(workflow_dir, "*.yaml"))):
        versions = PIN.findall(open(p, encoding="utf-8").read())
        if versions:
            out[os.path.basename(p)] = versions
    return out


def judge_pins(pins):
    """-> (the one pinned version or None, list of problems)."""
    if not pins:
        return None, ["no workflow pins playwright==X.Y.Z"]
    versions = sorted({v for vs in pins.values() for v in vs})
    if len(versions) > 1:
        detail = ", ".join(f"{f}: {'/'.join(sorted(set(vs)))}" for f, vs in pins.items())
        return None, [f"the workflows pin different Playwright versions ({detail})"]
    return versions[0], []


def pick_handoff(pins, problem_workflow=None):
    if problem_workflow:
        return problem_workflow
    for f in HANDOFF_ORDER:
        if f in pins:
            return f
    return next(iter(pins), "daily-tests.yml")


def run(cmd, timeout=900):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr)
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"
    except OSError as e:
        return 127, str(e)


# Log lines that mean the install "worked" but Playwright isn't really supported on this image.
WARNING_SIGNS = ("BEWARE: your OS is not officially supported by Playwright",
                 "Host system is missing dependencies",
                 "No matching distribution found for playwright")


def gist(out, n=2):
    """The lines of a tool's output that say what went wrong (not the stack trace under them)."""
    lines = [l.strip() for l in out.strip().splitlines() if l.strip()]
    wanted = [l for l in lines if re.search(r"error|failed|not supported|missing|denied|timed out", l, re.I)
              and not l.startswith("at ")]
    return " | ".join((wanted or lines)[:n] if wanted else lines[-n:])[:400]


def install(pin):
    """-> list of problems."""
    problems = []
    code, out = run([sys.executable, "-m", "pip", "install", "-q", f"playwright=={pin}"])
    if code:
        return [f"pip install playwright=={pin} failed on this runner: {gist(out)}"]
    code, out = run([sys.executable, "-m", "playwright", "install", "--with-deps", "chromium"])
    if code:
        problems.append("`playwright install --with-deps chromium` failed: " + gist(out))
    problems += [f"install log says: {s}" for s in WARNING_SIGNS if s in out]
    return problems


LAUNCH = r"""
import json, os, sys
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    # PLAYWRIGHT_COMPAT_CHROMIUM: a Chromium to use instead of Playwright's own (local checks only; never set on CI).
    b = p.chromium.launch(executable_path=os.environ.get("PLAYWRIGHT_COMPAT_CHROMIUM") or None)
    page = b.new_page()
    page.set_content("<p id=x>ok</p>")
    print(json.dumps({"text": page.inner_text("#x"), "version": b.version}))
    b.close()
"""


def launch():
    """-> (browser version or None, list of problems)."""
    code, out = run([sys.executable, "-c", LAUNCH], timeout=180)
    lines = [l for l in out.splitlines() if l.startswith("{")]
    if code or not lines:
        return None, ["Playwright's Chromium didn't start: " + gist(out)]
    info = json.loads(lines[-1])
    if info.get("text") != "ok":
        return info.get("version"), [f"Chromium started but didn't render the page (got {info.get('text')!r})"]
    return info.get("version"), []


def newest_on_pypi():
    try:
        with urllib.request.urlopen("https://pypi.org/pypi/playwright/json", timeout=20) as r:
            return json.load(r)["info"]["version"]
    except Exception:  # information only
        return None


def runner():
    """What GitHub is running: image (ImageOS / ImageVersion are set on GitHub's runners), OS, Python."""
    return {"image": os.environ.get("ImageOS", "") + (" " + os.environ["ImageVersion"]
                                                       if os.environ.get("ImageVersion") else ""),
            "os": platform.platform(), "python": platform.python_version()}


def verdict_line(problems, handoff_file, pins_dir=None):
    if not problems:
        return "VERDICT: COMPATIBLE"
    wf = workflow_name(os.path.join(pins_dir or os.path.join(ROOT, ".github", "workflows"), handoff_file))
    return f'HANDOFF: workflow-fixer "{wf}" — {problems[0]}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pins-only", action="store_true", help="only check that the workflows agree on one pin")
    ap.add_argument("--no-install", action="store_true", help="use the Playwright already installed")
    ap.add_argument("--json", help="also write the findings here")
    a = ap.parse_args()

    pins = find_pins()
    pin, problems = judge_pins(pins)
    report = {"pins": pins, "pin": pin, "runner": runner(), "problems": problems}
    print("Pins: " + (", ".join(f"{f} {'/'.join(sorted(set(v)))}" for f, v in pins.items()) or "none"))
    print("Runner: " + json.dumps(report["runner"]))
    if pin and not a.pins_only:
        if not a.no_install:
            problems += install(pin)
        if not problems:
            report["chromium"], more = launch()
            problems += more
            print(f"Chromium: {report.get('chromium') or 'did not start'}")
        report["newest"] = newest_on_pypi()
        if report["newest"]:
            print(f"Newest Playwright on PyPI: {report['newest']} (pinned {pin})")
    for p in problems:
        print(f"::error title=Playwright compatibility::{p}")
    line = verdict_line(problems, pick_handoff(pins))
    report["verdict"] = line
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
    print(line)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
