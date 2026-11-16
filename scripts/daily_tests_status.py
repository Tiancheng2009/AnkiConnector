"""Where a branch's Daily tests stand right now: the check a scheduled run does first, before it relies on them.

    python scripts/daily_tests_status.py [--branch main] [--within-hours 20] [--json]

GitHub starts the scheduled Daily tests run hours late (measured over 2 weeks: the 04:00-Chicago run started 6 to
10.5 hours late, 15:50-20:30 UTC), and one of its two scheduled runs skips its tests but still says "success". So a
run that just reads "the latest Daily tests run" often gets yesterday's result, or a run that tested nothing. This
looks only at runs whose tests actually ran (or that failed), and says:

    exit 0  PASSED   the newest such run, from the last --within-hours, passed
    exit 1  FAILED   it failed. Also prints what the run's pre-flight flagged (network, GitHub, runner or browser
                     problems mean: suspect the environment first) and the error annotations of the failed jobs
    exit 2  WAIT     a run is still going, or there is no run from the last --within-hours yet (today's hasn't
                     happened): check again later, don't act on the older result. The older result is printed.
    exit 3  ERROR    GitHub's API could not be read

Read-only, no token needed (it sends GITHUB_TOKEN if set, for a higher rate limit)."""
import argparse, datetime as dt, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wait_for_daily_tests import get, is_test_job, tests_ran  # noqa: E402

ENVIRONMENT = ("network", "github", "runner", "browser")


def parse_time(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def outcome(run, ref):
    """success/failure for `ref`: a scheduled run tests main and beta-dev in matrix jobs "test (main)" and
    "test (beta-dev)", so judge only the ref's own job when there is one; otherwise the whole run."""
    own = [j for j in run.get("jobs") or [] if j["name"] == f"test ({ref})"]
    if own:
        return own[0].get("conclusion")
    return run["conclusion"]


def pick(runs, ran_of, now, within_hours, ref=None):
    """(state, run, older): state is passed/failed/running/stale/none. ran_of(run) -> (tests_ran, jobs)."""
    older = None
    for r in sorted(runs, key=lambda r: r["created_at"], reverse=True):
        if r["status"] != "completed":
            return "running", r, None
        ran, jobs = ran_of(r)
        if not ran and r["conclusion"] == "success":
            continue  # the scheduled twin that skips its tests
        r = dict(r, jobs=jobs)
        if now - parse_time(r["created_at"]) > dt.timedelta(hours=within_hours):
            older = r
            break
        return ("passed" if outcome(r, ref or r.get("head_branch")) == "success" else "failed"), r, None
    return ("stale" if older else "none"), None, older


def hints(jobs, annotations_of, ref=None):
    """Pre-flight's warnings (environment) and the failed jobs' errors, from the run's annotations (for a matrix run,
    only the ref's own test job's errors)."""
    env, errors = [], []
    for j in jobs or []:
        if is_test_job(j) and not is_test_job(j, ref):
            continue
        for a in annotations_of(j["id"]):
            title, msg = a.get("title") or "", (a.get("message") or "").strip()
            if j["name"] == "preflight" and a.get("annotation_level") == "warning":
                cat = title[title.find("(") + 1:title.find(")")] if "(" in title else ""
                env.append({"category": cat, "message": msg, "environment": cat in ENVIRONMENT})
            elif a.get("annotation_level") == "failure":
                errors.append(f"{j['name']}: {title + ': ' if title else ''}{msg}"[:300])
    return env, errors


def report(state, run, older, env=(), errors=()):
    jobs = (run or {}).get("jobs") or []
    out = {"state": state, "run": None, "older": None, "preflight": list(env), "errors": list(errors),
           "preflight_ran": any(j["name"] == "preflight" and j.get("conclusion") not in (None, "skipped")
                                for j in jobs),
           "environment_suspect": any(e["environment"] for e in env)}
    for key, r in (("run", run), ("older", older)):
        if r:
            out[key] = {"url": r["html_url"], "created_at": r["created_at"], "status": r["status"],
                        "conclusion": r.get("conclusion"), "event": r.get("event"), "sha": r.get("head_sha")}
    return out


def text(out):
    lines = []
    head = {"passed": "PASSED", "failed": "FAILED", "running": "WAIT: still running",
            "stale": "WAIT: no run from the last hours yet (today's hasn't happened)", "none": "WAIT: no run yet"}
    r = out["run"] or {}
    lines.append(f"{head[out['state']]} {r.get('url', '')} {r.get('created_at', '')}".rstrip())
    if out["older"]:
        o = out["older"]
        lines.append(f"  older run (don't act on it): {o['conclusion']} {o['url']} {o['created_at']}")
    for e in out["preflight"]:
        lines.append(f"  pre-flight {'(environment) ' if e['environment'] else ''}{e['category']}: {e['message']}")
    for e in out["errors"]:
        lines.append(f"  error {e}")
    if out["state"] == "failed":
        if out["environment_suspect"]:
            lines.append("  suspect: the ENVIRONMENT first (pre-flight flagged it); re-run before changing code")
        elif out["preflight_ran"]:
            lines.append("  suspect: the code (pre-flight saw nothing wrong with the environment)")
        else:
            lines.append("  suspect: unknown (this run had no pre-flight); reproduce before changing code")
    return "\n".join(lines)


EXIT = {"passed": 0, "failed": 1, "running": 2, "stale": 2, "none": 2}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--branch", default="main")
    ap.add_argument("--ref", help="for a run that tests several branches (test (main), test (beta-dev)), the one to "
                                  "judge; default: --branch")
    ap.add_argument("--within-hours", type=float, default=20)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        runs = get(f"/actions/workflows/daily-tests.yml/runs?branch={a.branch}&per_page=30").get("workflow_runs", [])
        ref = a.ref or a.branch
        state, run, older = pick(runs, tests_ran, dt.datetime.now(dt.timezone.utc), a.within_hours, ref)
        env, errors = (hints(run["jobs"], lambda jid: get(f"/check-runs/{jid}/annotations"), ref)
                       if state == "failed" else ((), ()))
    except (OSError, ValueError, KeyError) as e:
        print(f"ERROR: could not read GitHub's API: {e}")
        return 3
    out = report(state, run, older, env, errors)
    print(json.dumps(out, indent=1) if a.json else text(out))
    return EXIT[state]


if __name__ == "__main__":
    sys.exit(main())
