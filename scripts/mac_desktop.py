"""Run the macOS deck suites without a failure email when GitHub has no Mac to give.

    python scripts/mac_desktop.py --refs '["main", "beta-dev"]' --suites ALL --workflow-ref main --tag 123

Used by the Daily tests workflow's "desktop-mac" job. GitHub is short of macOS arm64 runners: now and then it can't
hand a job to one and cancels it after ~15 minutes ("The job was not acquired by Runner of type hosted even after
multiple attempts"). In the Daily tests run itself that failed the whole run and emailed a failure, although no test
ran. So the macOS suites run in their own workflow (.github/workflows/desktop-mac.yml), started here with the workflow
token: that run belongs to github-actions[bot] and emails nobody. This script waits for it and judges each branch:

    passed      the suites ran and passed
    failed      a job got a Mac and failed (a test failed, or it timed out): exit 1, so Daily tests fails and emails
    no-runner   GitHub never gave the job a Mac (no runner, no steps): tried once more, then only a warning, exit 0

Trouble reaching GitHub's API is a warning too, not a test failure. Needs GITHUB_TOKEN with actions: write."""
import argparse, json, os, sys, time, urllib.error, urllib.request

REPO = os.environ.get("GITHUB_REPOSITORY", "tiancheng2009/ankiconnector")
API = f"https://api.github.com/repos/{REPO}"
WORKFLOW = "desktop-mac.yml"
JOB = "desktop (macos-latest, {ref})"


def call(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Accept": "application/vnd.github+json",
                                          "Authorization": f"Bearer {os.environ.get('GITHUB_TOKEN', '')}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def verdict(job):
    """passed / failed / no-runner / running for one job of the macOS run, as the jobs API gives it."""
    if job is None:
        return "no-runner"  # the matrix never made the job (should not happen): nothing ran
    if job.get("status") != "completed":
        return "running"
    if job.get("conclusion") in ("success", "skipped"):
        return "passed"
    # GitHub cancels a job it could not place: it has no runner and no steps. A job that ran has both.
    if not job.get("runner_name") or not job.get("steps"):
        return "no-runner"
    return "failed"


def judge(jobs, refs):
    """{ref: verdict} for the jobs of one macOS run."""
    by_name = {j["name"]: j for j in jobs}
    return {ref: verdict(by_name.get(JOB.format(ref=ref))) for ref in refs}


def find_run(runs, title):
    """The macOS run this script started, by its run-name (it carries the tag)."""
    hits = [r for r in runs if r.get("display_title") == title or r.get("name") == title]
    return max(hits, key=lambda r: r["id"]) if hits else None


def one_round(refs, suites, workflow_ref, tag, wait_min, poll=30, merge_main=False):
    """Start the macOS workflow for `refs` and wait for it. Returns ({ref: verdict}, run url). With merge_main (a push),
    the macOS job merges origin/main into the branch before testing (scripts/merge_main.py)."""
    inputs = {"refs": json.dumps(refs), "suites": suites, "tag": tag}
    if merge_main:
        inputs["merge_main"] = "true"
    call("POST", f"/actions/workflows/{WORKFLOW}/dispatches", {"ref": workflow_ref, "inputs": inputs})
    title = f"Desktop tests (macOS) {tag}"
    deadline = time.time() + wait_min * 60
    run = None
    while time.time() < deadline:
        time.sleep(poll)
        if run is None:
            runs = call("GET", f"/actions/workflows/{WORKFLOW}/runs?event=workflow_dispatch&per_page=30")
            run = find_run(runs.get("workflow_runs", []), title)
            if run is None:
                continue
            print(f"macOS run: {run['html_url']}", flush=True)
        run = call("GET", f"/actions/runs/{run['id']}")
        if run.get("status") == "completed":
            jobs = call("GET", f"/actions/runs/{run['id']}/jobs?per_page=100").get("jobs", [])
            return judge(jobs, refs), run["html_url"]
    return {ref: "timed-out" for ref in refs}, run["html_url"] if run else "(the run was never found)"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--refs", required=True, help="JSON list of branches to test")
    ap.add_argument("--suites", default="ALL")
    ap.add_argument("--workflow-ref", required=True, help="branch whose desktop-mac.yml to run")
    ap.add_argument("--tag", required=True, help="unique per Daily tests run, e.g. its run id")
    ap.add_argument("--tries", type=int, default=2, help="rounds for jobs that got no Mac")
    ap.add_argument("--wait-minutes", type=float, default=60, help="per round")
    ap.add_argument("--merge-main", action="store_true",
                    help="a push: test each branch merged with origin/main (scripts/merge_main.py)")
    a = ap.parse_args(argv)
    todo = json.loads(a.refs)
    final, urls = {}, []
    for n in range(1, a.tries + 1):
        if not todo:
            break
        try:
            got, url = one_round(todo, a.suites, a.workflow_ref, f"{a.tag}-{n}", a.wait_minutes, merge_main=a.merge_main)
        except urllib.error.HTTPError as e:
            if e.code == 404 and a.workflow_ref == "main":
                # main has desktop-mac.yml (it came with this script), so GitHub not finding it is a broken setup
                # that would otherwise stop the macOS tests for good with only a warning.
                print(f"::error title=macOS tests not started::GitHub can't find {WORKFLOW} on main ({e}).")
                return 1
            print(f"::warning title=macOS tests not run::Could not start or read the macOS run ({e}). "
                  + ("GitHub only starts a workflow it knows from main; this one arrives there with the merge. "
                     if e.code == 404 else "") + "Not a test failure.")
            break
        except (OSError, ValueError, KeyError) as e:
            print(f"::warning title=macOS tests not run::Could not start or read the macOS run ({e}). "
                  "Not a test failure.")
            break  # judge what earlier rounds found: a failure there must still fail
        urls.append(url)
        final.update(got)
        for ref, v in got.items():
            print(f"try {n}: {ref}: {v}")
        todo = [ref for ref, v in got.items() if v == "no-runner"]
    failed = [ref for ref, v in final.items() if v == "failed"]
    missed = [ref for ref, v in final.items() if v == "no-runner"]
    unfinished = [ref for ref, v in final.items() if v in ("timed-out", "running")]
    if missed:
        print(f"::warning title=macOS tests not run::GitHub gave no macOS runner for {', '.join(missed)} "
              f"({a.tries} tries). No test ran there; this is GitHub capacity, not a test failure. {' '.join(urls)}")
    if unfinished:
        print(f"::warning title=macOS tests unfinished::The macOS run for {', '.join(unfinished)} didn't finish within "
              f"{a.wait_minutes:g} min; its result is in {' '.join(urls)}")
    if failed:
        print(f"::error title=macOS tests failed::{', '.join(failed)} failed on macOS: {' '.join(urls)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
