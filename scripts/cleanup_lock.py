"""The monthly code cleanup's lock: while it is held, every other scheduled job waits.

    python scripts/cleanup_lock.py status            is the lock held right now?
    python scripts/cleanup_lock.py wait [--max-wait-minutes 330] [--poll-seconds 300]
                                                     wait until it is free (what the scheduled workflows run first)
    python scripts/cleanup_lock.py busy              list GitHub Actions runs still queued or running

The lock is the branch `codeCleaner-running`. The monthly cleanup (a scheduled Claude task) creates it before it
starts, with a fresh commit whose date says when it was taken, and deletes it when its pull request is open:

    git commit --allow-empty -m "codeCleaner lock" && git push origin HEAD:refs/heads/codeCleaner-running   (detached)
    git push origin --delete codeCleaner-running

A lock older than STALE_HOURS is ignored (a cleanup that crashed must not block everything forever).

Exit codes:
    status   0 free (or stale)   1 held   3 GitHub's API could not be read
    wait     0 free, stale, or gave up after --max-wait-minutes (with a warning; the job goes ahead)
             3 GitHub's API could not be read (the job goes ahead: a broken lock check must not stop the tests)
    busy     0 nothing running   1 something is queued or running (listed)   3 API error

Read-only, no token needed (it sends GITHUB_TOKEN if set, for a higher rate limit). Standard library only."""
import argparse, datetime as dt, json, os, sys, time, urllib.error, urllib.request

LOCK_BRANCH = "codeCleaner-running"
STALE_HOURS = 6
REPO = os.environ.get("GITHUB_REPOSITORY", "Tiancheng2009/AnkiConnector")
API = "https://api.github.com"


def get(path):
    """GET a GitHub API path. Returns the parsed JSON, or None for a 404."""
    req = urllib.request.Request(API + path, headers={"Accept": "application/vnd.github+json"})
    if os.environ.get("GITHUB_TOKEN"):
        req.add_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def parse_time(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def lock_state(branch, now, stale_hours=STALE_HOURS):
    """("free"|"held"|"stale", age) from the branch API's JSON (None when the branch doesn't exist)."""
    if branch is None:
        return "free", None
    commit = (branch.get("commit") or {}).get("commit") or {}
    when = (commit.get("committer") or commit.get("author") or {}).get("date")
    if not when:
        return "held", None  # no date to judge by: assume it's real
    age = now - parse_time(when)
    return ("stale" if age > dt.timedelta(hours=stale_hours) else "held"), age


def busy_runs(runs, own_run_id=None):
    """The runs that are still queued, waiting or running, other than this job's own run."""
    return [r for r in runs if r.get("status") != "completed" and str(r.get("id")) != str(own_run_id or "")]


def check_lock(now=None):
    return lock_state(get(f"/repos/{REPO}/branches/{LOCK_BRANCH}"), now or dt.datetime.now(dt.timezone.utc))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["status", "wait", "busy"])
    ap.add_argument("--max-wait-minutes", type=float, default=330)
    ap.add_argument("--poll-seconds", type=float, default=300)
    a = ap.parse_args(argv)
    try:
        if a.command == "busy":
            runs = []
            for status in ("in_progress", "queued", "waiting", "pending", "requested"):
                runs += (get(f"/repos/{REPO}/actions/runs?status={status}&per_page=100") or {}).get("workflow_runs", [])
            busy = busy_runs(runs, os.environ.get("GITHUB_RUN_ID"))
            for r in busy:
                print(f"{r.get('status')}: {r.get('name')} on {r.get('head_branch')} ({r.get('html_url')})")
            print(f"{len(busy)} run(s) queued or running." if busy else "Nothing queued or running.")
            return 1 if busy else 0

        state, age = check_lock()
        if a.command == "status":
            print(f"Cleanup lock: {state}" + (f" (taken {age} ago)" if age else ""))
            return 1 if state == "held" else 0

        deadline = time.monotonic() + a.max_wait_minutes * 60
        while state == "held":
            if time.monotonic() >= deadline:
                print(f"::warning::The monthly code cleanup still holds its lock after {a.max_wait_minutes:g} min;"
                      " going ahead anyway.")
                return 0
            print(f"The monthly code cleanup is running (lock taken {age} ago); waiting {a.poll_seconds:g}s.",
                  flush=True)
            time.sleep(a.poll_seconds)
            state, age = check_lock()
        if state == "stale":
            print(f"::warning::Ignoring a stale cleanup lock (taken {age} ago, over {STALE_HOURS}h).")
        else:
            print("Cleanup lock is free: going ahead.")
        return 0
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"::warning::Could not read the cleanup lock from GitHub ({e}).")
        return 0 if a.command == "wait" else 3


if __name__ == "__main__":
    sys.exit(main())
