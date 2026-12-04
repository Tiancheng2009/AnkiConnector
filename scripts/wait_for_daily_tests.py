"""Waits for the Daily tests run of one commit on GitHub and says how it ended. Used by the workflow-fixer agent
(.claude/agents/workflow-fixer.md) to confirm a fix on GitHub's own runner, not just locally.

    python scripts/wait_for_daily_tests.py --sha <commit> [--branch <branch>] [--minutes 9]

Pushes to claude/... branches start Daily tests by themselves, so this only reads: it needs no token and no write
access (it sends GITHUB_TOKEN if one is set, for a higher rate limit). It stops after --minutes (default 9, so one
call fits inside a 10-minute command limit); run it again to keep waiting.

Exit codes: 0 the run passed, 1 it failed (the failed jobs are printed), 2 no finished run yet (still running, or
not started), 3 GitHub's API could not be read."""
import argparse, json, os, subprocess, sys, time

REPO = "tiancheng2009/ankiconnector"
API = f"https://api.github.com/repos/{REPO}"


def get(path):
    cmd = ["curl", "-sS", "--max-time", "30", "-H", "Accept: application/vnd.github+json"]
    if os.environ.get("GITHUB_TOKEN"):
        cmd += ["-H", f"Authorization: Bearer {os.environ['GITHUB_TOKEN']}"]
    r = subprocess.run(cmd + [API + path], capture_output=True, text=True)
    if r.returncode:
        raise OSError(r.stderr.strip() or f"curl exit {r.returncode}")
    data = json.loads(r.stdout)
    if isinstance(data, dict) and "message" in data and "workflow_runs" not in data and "jobs" not in data:
        raise OSError(data["message"])
    return data


def runs_for(sha, branch):
    q = f"/actions/workflows/daily-tests.yml/runs?head_sha={sha}&per_page=20"
    if branch:
        q += f"&branch={branch}"
    return get(q).get("workflow_runs", [])


def tests_ran(run):
    """A run counts only if its test job ran (scheduled runs can skip it and still say success)."""
    jobs = get(f"/actions/runs/{run['id']}/jobs").get("jobs", [])
    test = [j for j in jobs if is_test_job(j)]
    if any(j.get("conclusion") != "skipped" for j in test):
        return True, jobs
    # A push whose changes need no suite: the select job ran and the test job was skipped on purpose. That push is
    # done (nothing to test), unlike a scheduled run that skipped because it wasn't 04:00 in Chicago.
    return run.get("event") == "push" and any(j["name"] == "select" and j.get("conclusion") == "success"
                                              for j in jobs), jobs


def is_test_job(job, ref=None):
    """The test job: "test", or one of the matrix jobs "test (main)", "test (beta-dev)"... (for `ref` if given)."""
    name = job["name"]
    if ref is not None and name.startswith("test ("):
        return name == f"test ({ref})"
    return name == "test" or name.startswith("test (")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sha", required=True)
    p.add_argument("--branch", default="")
    p.add_argument("--minutes", type=float, default=9)
    p.add_argument("--every", type=float, default=30, help="seconds between checks")
    a = p.parse_args()
    deadline = time.time() + a.minutes * 60
    errors = 0
    while True:
        try:
            runs = runs_for(a.sha, a.branch)
            errors = 0
        except (OSError, ValueError) as e:
            errors += 1
            print(f"could not read GitHub's API: {e}", flush=True)
            if errors >= 3:
                return 3
            runs = None
        # The newest run of this commit that runs (or ran) its tests; skipped scheduled runs don't count.
        run = jobs = None
        for r in sorted(runs or [], key=lambda r: r["created_at"], reverse=True):
            if r["status"] != "completed":
                run = r
                break
            ran, r_jobs = tests_ran(r)
            if ran or r["conclusion"] != "success":
                run, jobs = r, r_jobs
                break
        if run and run["status"] == "completed":
            if run["conclusion"] == "success":
                print(f"PASSED: {run['html_url']}")
                return 0
            failed = [f"{j['name']} (job id {j['id']})" for j in jobs if j.get("conclusion") == "failure"]
            print(f"FAILED ({run['conclusion']}): {run['html_url']}\nfailed jobs: {', '.join(failed) or '-'}")
            return 1
        if run:
            print(f"{run['status']}: {run['html_url']}", flush=True)
        elif runs is not None:
            print(f"no Daily tests run for {a.sha[:12]} yet", flush=True)
        if time.time() + a.every > deadline:
            print("no finished run yet; run this again to keep waiting")
            return 2
        time.sleep(a.every)


if __name__ == "__main__":
    sys.exit(main())
