"""scripts/mac_desktop.py and its workflows, offline: GitHub having no macOS runner to give is a warning (no failure
email), while a macOS suite that ran and failed still fails Daily tests. Run from the repo root."""
import importlib.util, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("md", os.path.join(ROOT, "scripts", "mac_desktop.py"))
md = importlib.util.module_from_spec(spec); spec.loader.exec_module(md)

ok = fail = 0
def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  ok   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {str(detail)[:400]}")


# Job shapes as GitHub's jobs API gave them for the Daily tests runs of 2026-12-17/18.
NOT_ACQUIRED = {"name": "desktop (macos-latest, beta-dev)", "status": "completed", "conclusion": "cancelled",
                "runner_name": None, "steps": []}
PASSED = {"name": "desktop (macos-latest, main)", "status": "completed", "conclusion": "success",
          "runner_name": "GitHub Actions 1000001888", "steps": [{"name": "Run the desktop suites"}]}
TEST_FAILED = dict(PASSED, conclusion="failure")
TIMED_OUT = dict(PASSED, conclusion="cancelled")  # got a Mac, then hit timeout-minutes: something hung

print("one job")
check("no runner and no steps: GitHub never placed it", md.verdict(NOT_ACQUIRED) == "no-runner")
check("a failure with no runner is also 'no-runner'",
      md.verdict(dict(NOT_ACQUIRED, conclusion="failure")) == "no-runner")
check("passed", md.verdict(PASSED) == "passed")
check("a suite failed on a real Mac", md.verdict(TEST_FAILED) == "failed")
check("cancelled after it got a Mac (timed out) is a failure, not capacity", md.verdict(TIMED_OUT) == "failed")
check("still going", md.verdict(dict(PASSED, status="in_progress", conclusion=None)) == "running")
check("a job missing from the run counts as not run", md.verdict(None) == "no-runner")
check("judged per branch by its job name",
      md.judge([NOT_ACQUIRED, PASSED], ["main", "beta-dev"]) == {"main": "passed", "beta-dev": "no-runner"})

print("finding the run it started")
runs = [{"id": 5, "display_title": "Desktop tests (macOS) 9-1-1"}, {"id": 7, "display_title": "Desktop tests (macOS) 9-1-2"}]
check("by the tag in its run-name", md.find_run(runs, "Desktop tests (macOS) 9-1-2")["id"] == 7)
check("not another run's", md.find_run(runs, "Desktop tests (macOS) 8-1-1") is None)

print("one round against a fake GitHub API")
def fake_api(run_after=1, done_after=2, jobs=(PASSED, NOT_ACQUIRED)):
    log, polls = [], [0]
    def call(method, path, body=None):
        log.append((method, path, body))
        if method == "POST":
            return {}  # the dispatch API answers 204, no body
        if "/runs?" in path:
            polls[0] += 1
            other = {"id": 1, "display_title": "Desktop tests (macOS) someone-else", "html_url": "https://x/1"}
            mine = {"id": 9, "display_title": "Desktop tests (macOS) 42-1-1", "html_url": "https://x/9"}
            return {"workflow_runs": [other] + ([mine] if polls[0] >= run_after else [])}
        if path.endswith("/jobs?per_page=100"):
            return {"jobs": list(jobs)}
        polls[0] += 1
        return {"id": 9, "html_url": "https://x/9", "status": "completed" if polls[0] >= done_after + run_after else "queued"}
    md.call = call
    return log
log = fake_api(run_after=2)
got, url = md.one_round(["main", "beta-dev"], "ALL", "main", "42-1-1", wait_min=1, poll=0)
check("dispatches desktop-mac.yml on the given ref with refs, suites and tag",
      log[0] == ("POST", "/actions/workflows/desktop-mac.yml/dispatches",
                 {"ref": "main", "inputs": {"refs": '["main", "beta-dev"]', "suites": "ALL", "tag": "42-1-1"}}), log[0])
check("waits for its own run to appear, then judges its jobs",
      got == {"main": "passed", "beta-dev": "no-runner"} and url == "https://x/9", (got, url))
log = fake_api(run_after=10 ** 9)
got, url = md.one_round(["main"], "ALL", "main", "42-1-1", wait_min=0.0005, poll=0)
check("its run never shows up: 'timed-out' (a warning), not a failure",
      got == {"main": "timed-out"} and "never found" in url, (got, url))

print("rounds and exit codes")
merges = []
def fake(results):
    calls = []
    def one_round(refs, suites, workflow_ref, tag, wait_min, poll=30, merge_main=False):
        calls.append((list(refs), tag))
        merges.append(merge_main)
        got = results[len(calls) - 1]
        return {r: got[r] for r in refs}, f"https://x/{tag}"
    md.one_round = one_round
    return calls

ARGS = ["--refs", '["main", "beta-dev"]', "--workflow-ref", "main", "--tag", "42-1"]
calls = fake([{"main": "passed", "beta-dev": "passed"}])
check("all passed: exit 0, one round", md.main(ARGS) == 0 and len(calls) == 1)
calls = fake([{"main": "passed", "beta-dev": "no-runner"}, {"beta-dev": "passed"}])
check("no Mac for one branch: only it is tried again, then passes", md.main(ARGS) == 0 and calls[1] == (["beta-dev"], "42-1-2"),
      calls)
calls = fake([{"main": "no-runner", "beta-dev": "no-runner"}, {"main": "no-runner", "beta-dev": "no-runner"}])
check("no Mac twice: a warning, exit 0 (no failure email)", md.main(ARGS) == 0 and len(calls) == 2)
calls = fake([{"main": "failed", "beta-dev": "no-runner"}, {"beta-dev": "no-runner"}])
check("a real macOS test failure still fails (exit 1)", md.main(ARGS) == 1)
calls = fake([{"main": "passed", "beta-dev": "no-runner"}, {"beta-dev": "failed"}])
check("... also when it shows up on the second try", md.main(ARGS) == 1)
calls = fake([{"main": "timed-out", "beta-dev": "passed"}])
check("the macOS run didn't finish in time: warning, not a failure", md.main(ARGS) == 0 and len(calls) == 1)
merges.clear()
calls = fake([{"main": "passed", "beta-dev": "passed"}])
md.main(ARGS)
check("without --merge-main (scheduled runs) the macOS job isn't asked to merge main", merges == [False], merges)
merges.clear()
calls = fake([{"DeckFeatures": "no-runner"}, {"DeckFeatures": "passed"}])
md.main(["--refs", '["DeckFeatures"]', "--workflow-ref", "DeckFeatures", "--tag", "42-1", "--merge-main"])
check("--merge-main (a push) asks every round, retries included, to merge main", merges == [True, True], merges)
def broken(*a, **k):
    raise OSError("HTTP 502")
md.one_round = broken
check("GitHub's API unreachable: warning, not a failure", md.main(ARGS) == 0)
def fails_then_breaks(refs, suites, workflow_ref, tag, wait_min, poll=30, merge_main=False):
    if tag.endswith("-1"):
        return {"main": "failed", "beta-dev": "no-runner"}, "https://x/1"
    raise OSError("HTTP 502")
md.one_round = fails_then_breaks
check("a real failure in the first try isn't lost when the retry can't reach GitHub", md.main(ARGS) == 1)
import urllib.error
def not_found(*a, **k):
    raise urllib.error.HTTPError("u", 404, "Not Found", {}, None)
md.one_round = not_found
check("main can't find desktop-mac.yml: a broken setup, so it fails (not a silent warning)", md.main(ARGS) == 1)
check("a branch before the merge (GitHub only knows workflows from main): a warning",
      md.main(["--refs", '["beta-dev"]', "--workflow-ref", "beta-dev", "--tag", "42-1"]) == 0)

print("workflows")
daily = open(os.path.join(ROOT, ".github", "workflows", "daily-tests.yml"), encoding="utf-8").read()
mac = open(os.path.join(ROOT, ".github", "workflows", "desktop-mac.yml"), encoding="utf-8").read()
check("Daily tests no longer runs a macOS job itself (an unplaced job would fail the run)",
      "runs-on: macos" not in daily and not re.search(r"os: \[[^\]]*macos", daily))
check("Windows still runs in Daily tests", "os: [windows-latest]" in daily)
check("Daily tests has the desktop-mac job, started under the same condition as the desktop job",
      "  desktop-mac:" in daily and daily.count("needs.select.outputs.desktop == 'true'") >= 2)
check("it may start workflows (actions: write) and calls this script",
      "actions: write" in daily and "scripts/mac_desktop.py --refs" in daily)
check("its timeout covers two rounds", int(re.search(r"desktop-mac:.*?timeout-minutes: (\d+)", daily, re.S).group(1)) >= 2 * 60)
triggers = re.findall(r"^  (\w+):", re.search(r"^on:\n((?:  .*\n|\n)*)", mac, re.M).group(1), re.M)
check("the macOS workflow only starts when dispatched (no push or schedule of its own)",
      triggers == ["workflow_dispatch"], triggers)
check("its run-name carries the tag the script looks for",
      "run-name: Desktop tests (macOS) ${{ inputs.tag }}" in mac and md.WORKFLOW == "desktop-mac.yml")
check("its job name is the one the script judges", "name: desktop (macos-latest, ${{ matrix.ref }})" in mac
      and md.JOB == "desktop (macos-latest, {ref})")
check("it runs on macOS with the job timeout the script's wait allows for",
      "runs-on: macos-latest" in mac and "timeout-minutes: 30" in mac)
pins = lambda s: re.findall(r"pip install anki==\S+ aqt==\S+[^\n]*", s)
check("macOS installs the same Anki as the Windows job", pins(mac) and pins(mac)[0] in daily, pins(mac))
pick = lambda s: re.findall(r'case "\$want" in ALL\).*', s)
check("macOS picks the push's suites exactly as the Windows job does", pick(mac) and pick(mac)[0] in daily, pick(mac))
for suite in ("tests/test_deck_actions.py", "tests/test_real_anki_decks.py"):
    check(f"both run {suite}", suite in mac and suite in daily)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
