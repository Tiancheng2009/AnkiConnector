"""The monthly code cleanup's lock: while it is held, every other scheduled job waits.

    python scripts/cleanup_lock.py status            is the lock held right now?
    python scripts/cleanup_lock.py wait [--max-wait-minutes 330] [--poll-seconds 300]
                                                     wait until it is free (what the scheduled workflows run first)
    python scripts/cleanup_lock.py busy              list GitHub Actions runs still queued or running
    python scripts/cleanup_lock.py take              take the lock (the monthly cleanup, before it starts)
    python scripts/cleanup_lock.py release           release it (the monthly cleanup, always, before it ends)

The lock is the newest commit on the branch `codeCleaner-running`: its date says when it was taken, and a message that
starts with RELEASED_MESSAGE says it is free again. The monthly cleanup (a scheduled Claude task) can push but can't
delete branches, so the branch stays between runs: take and release each add an empty commit to it, and nobody has to
delete it. That the branch exists says nothing; ask `status`.

A lock older than STALE_HOURS is ignored (a cleanup that crashed must not block everything forever).

Exit codes:
    status   0 free (or stale)   1 held   3 GitHub's API could not be read
    wait     0 free, stale, or gave up after --max-wait-minutes (with a warning; the job goes ahead)
             3 GitHub's API could not be read (the job goes ahead: a broken lock check must not stop the tests)
    busy     0 nothing running   1 something is queued or running (listed)   3 API error
    take     0 taken             1 another cleanup holds it                  3 git could not fetch or push
    release  0 free now          3 git could not fetch or push

status, wait and busy only read, and need no token (GITHUB_TOKEN is sent if set, for a higher rate limit). take and
release push with this checkout's git and leave its branch and files alone. Standard library only."""
import argparse, datetime as dt, json, os, subprocess, sys, time, urllib.error, urllib.request

LOCK_BRANCH = "codeCleaner-running"
CLEANUP_BRANCH = "codeCleaner"   # what the lock branch starts from the first time
TAKEN_MESSAGE = "codeCleaner lock: monthly cleanup running"
RELEASED_MESSAGE = "codeCleaner lock RELEASED"
STALE_HOURS = 6
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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
    if (commit.get("message") or "").startswith(RELEASED_MESSAGE):
        return "free", None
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


def git(*args, cwd=ROOT, env=None):
    """git's output; raises OSError with what git said when it fails."""
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env={**os.environ, **(env or {})})
    if r.returncode:
        raise OSError(" / ".join((r.stderr or r.stdout).split("\n")).strip(" /")[:300] or f"git {args[0]} failed")
    return r.stdout.strip()


def lock_tip(cwd=ROOT):
    """(newest commit on the lock branch, lock_state's JSON for it), or (None, None) when there is no such branch."""
    if not git("ls-remote", "origin", f"refs/heads/{LOCK_BRANCH}", cwd=cwd):
        return None, None
    git("fetch", "-q", "origin", LOCK_BRANCH, cwd=cwd)
    sha, when, message = git("log", "-1", "--format=%H%n%cI%n%s", "FETCH_HEAD", cwd=cwd).split("\n", 2)
    return sha, {"commit": {"commit": {"committer": {"date": when}, "message": message}}}


def push_lock(parent, message, when, cwd=ROOT):
    """Add an empty commit on top of parent and push it to the lock branch. Never forced: if someone else took the lock
    meanwhile, the push is refused."""
    date = when.strftime("%Y-%m-%dT%H:%M:%SZ")
    who = {"GIT_AUTHOR_NAME": "Claude", "GIT_AUTHOR_EMAIL": "noreply@anthropic.com", "GIT_AUTHOR_DATE": date,
           "GIT_COMMITTER_NAME": "Claude", "GIT_COMMITTER_EMAIL": "noreply@anthropic.com", "GIT_COMMITTER_DATE": date}
    commit = git("commit-tree", parent + "^{tree}", "-p", parent, "-m", message, cwd=cwd, env=who)
    git("push", "-q", "origin", f"{commit}:refs/heads/{LOCK_BRANCH}", cwd=cwd)


def change_lock(command, cwd=ROOT, tries=4):
    """take or release. Returns the exit code."""
    for n in range(1, tries + 1):
        try:
            now = dt.datetime.now(dt.timezone.utc)
            tip, branch = lock_tip(cwd)
            state, age = lock_state(branch, now)
            if command == "take":
                if state == "held":
                    print(f"Another cleanup holds the lock (taken {age} ago).")
                    return 1
                if tip is None:
                    git("fetch", "-q", "origin", CLEANUP_BRANCH, cwd=cwd)
                    tip = git("rev-parse", "FETCH_HEAD", cwd=cwd)
                push_lock(tip, TAKEN_MESSAGE, now, cwd)
                print("Cleanup lock taken.")
            elif state == "free":
                print("The cleanup lock is already free.")
            else:
                # Dated in the past too, so a branch whose copy of this script doesn't know the message sees it as stale.
                push_lock(tip, RELEASED_MESSAGE, now - dt.timedelta(hours=2 * STALE_HOURS), cwd)
                print("Cleanup lock released.")
            return 0
        except OSError as e:
            print(f"::warning::Could not {command} the cleanup lock ({e}), try {n} of {tries}.")
            if n < tries:
                time.sleep(2 ** n)
    return 3


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["status", "wait", "busy", "take", "release"])
    ap.add_argument("--max-wait-minutes", type=float, default=330)
    ap.add_argument("--poll-seconds", type=float, default=300)
    a = ap.parse_args(argv)
    if a.command in ("take", "release"):
        return change_lock(a.command)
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
