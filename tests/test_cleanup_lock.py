"""scripts/cleanup_lock.py, offline: the monthly code cleanup's lock, and that every scheduled workflow waits for it.
Run from the repo root."""
import datetime as dt, glob, importlib.util, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("cl", os.path.join(ROOT, "scripts", "cleanup_lock.py"))
cl = importlib.util.module_from_spec(spec); spec.loader.exec_module(cl)

ok = fail = 0
def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  ok   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {str(detail)[:400]}")


NOW = dt.datetime(2026, 12, 31, 1, 0, tzinfo=dt.timezone.utc)
def branch(hours_ago):
    when = (NOW - dt.timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"name": cl.LOCK_BRANCH, "commit": {"commit": {"committer": {"date": when}, "author": {"date": when}}}}

print("lock state")
check("no lock branch means free", cl.lock_state(None, NOW)[0] == "free")
check("a fresh lock is held", cl.lock_state(branch(0.5), NOW)[0] == "held")
check("a lock just under the stale limit is still held", cl.lock_state(branch(cl.STALE_HOURS - 0.1), NOW)[0] == "held")
check("an old lock (crashed cleanup) is stale, not held", cl.lock_state(branch(cl.STALE_HOURS + 1), NOW)[0] == "stale")
check("a lock without a date is treated as held", cl.lock_state({"commit": {}}, NOW)[0] == "held")

print("busy runs")
runs = [{"id": 1, "status": "completed"}, {"id": 2, "status": "in_progress"}, {"id": 3, "status": "queued"}]
check("finished runs aren't busy", [r["id"] for r in cl.busy_runs(runs)] == [2, 3])
check("a job's own run isn't counted", [r["id"] for r in cl.busy_runs(runs, "2")] == [3])

print("wait never blocks forever and never fails the job")
orig_check, orig_sleep = cl.check_lock, cl.time.sleep
try:
    cl.check_lock = lambda now=None: ("held", dt.timedelta(minutes=5))
    cl.time.sleep = lambda s: None
    check("gives up (exit 0) after --max-wait-minutes", cl.main(["wait", "--max-wait-minutes", "0"]) == 0)
    states = iter([("held", dt.timedelta(minutes=1)), ("free", None)])
    cl.check_lock = lambda now=None: next(states)
    check("goes ahead once the lock is released", cl.main(["wait", "--poll-seconds", "0"]) == 0)
    def broken(now=None):
        raise cl.urllib.error.URLError("offline")
    cl.check_lock = broken
    check("an unreadable lock doesn't stop the job", cl.main(["wait"]) == 0)
    check("status reports an API error as exit 3", cl.main(["status"]) == 3)
    cl.check_lock = lambda now=None: ("held", None)
    check("status exits 1 while held", cl.main(["status"]) == 1)
finally:
    cl.check_lock, cl.time.sleep = orig_check, orig_sleep

print("every scheduled workflow waits for the lock before its first job")
for path in sorted(glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml"))):
    text = open(path, encoding="utf-8").read()
    if not re.search(r"^\s+schedule:", text, re.M):
        continue
    name = os.path.basename(path)
    has_job = re.search(r"^  cleanup-lock:\n", text, re.M) and "scripts/cleanup_lock.py wait" in text
    check(f"{name} has the cleanup-lock job", bool(has_job))
    jobs = text[text.index("\njobs:"):]
    # A job with no `needs:` starts as soon as the run does, so every such job (other than the lock job itself) must
    # be made to need cleanup-lock; jobs that need another job wait through it.
    starters = []
    for m in re.finditer(r"^  ([\w-]+):\n", jobs, re.M):
        if m.group(1) == "cleanup-lock":
            continue
        nxt = re.search(r"^  [\w-]+:\n", jobs[m.end():], re.M)
        body = jobs[m.end():m.end() + nxt.start()] if nxt else jobs[m.end():]
        if not re.search(r"^    needs:", body, re.M):
            starters.append(m.group(1))
    check(f"{name}: no job starts without waiting for the lock", not starters, starters)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
