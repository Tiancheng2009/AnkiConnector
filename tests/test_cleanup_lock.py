"""scripts/cleanup_lock.py, offline: the monthly code cleanup's lock, and that every scheduled workflow waits for it.
Run from the repo root."""
import datetime as dt, glob, importlib.util, os, re, subprocess, sys, tempfile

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

released = branch(0.1); released["commit"]["commit"]["message"] = cl.RELEASED_MESSAGE + ": done"
check("a released lock is free, however new", cl.lock_state(released, NOW) == ("free", None))

print("take and release, on a real repo, without ever deleting the branch")
tmp = tempfile.mkdtemp(); work = os.path.join(tmp, "work"); other = os.path.join(tmp, "other")
subprocess.run(["git", "init", "-q", "--bare", "origin.git"], cwd=tmp, check=True)
# The server refuses what the cleanup's session can't do: deleting a branch, and forced pushes.
for key in ("receive.denyDeletes", "receive.denyNonFastForwards"):
    subprocess.run(["git", "config", key, "true"], cwd=os.path.join(tmp, "origin.git"), check=True)
subprocess.run(["git", "clone", "-q", "origin.git", "work"], cwd=tmp, check=True, capture_output=True)
cl.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "base", cwd=work)
cl.git("push", "-q", "origin", f"HEAD:refs/heads/{cl.CLEANUP_BRANCH}", cwd=work)
subprocess.run(["git", "clone", "-q", "-b", cl.CLEANUP_BRANCH, "origin.git", "other"], cwd=tmp, check=True)
head = cl.git("rev-parse", "HEAD", cwd=work)
state = lambda: cl.lock_state(cl.lock_tip(work)[1], dt.datetime.now(dt.timezone.utc))[0]
change = lambda what, cwd=work: cl.change_lock(what, cwd, tries=1)
check("releasing a lock that was never taken is fine", change("release") == 0 and cl.lock_tip(work) == (None, None))
check("the first take makes the branch", change("take") == 0 and state() == "held")
check("a second cleanup can't take it", change("take", other) == 1)
check("release frees it", change("release") == 0 and state() == "free")
check("... releasing again adds nothing", (tip := cl.lock_tip(work)[0]) and change("release") == 0 and cl.lock_tip(work)[0] == tip)
when = cl.parse_time(cl.git("log", "-1", "--format=%cI", tip, cwd=work))
check("... and a script that doesn't know the release message sees it as stale",
      dt.datetime.now(dt.timezone.utc) - when > dt.timedelta(hours=cl.STALE_HOURS))
check("the next month takes and releases it again", change("take", other) == 0 and state() == "held"
      and change("release", other) == 0 and state() == "free")
cl.push_lock(cl.lock_tip(work)[0], cl.TAKEN_MESSAGE, dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=cl.STALE_HOURS + 1), work)
check("a lock left by a crashed cleanup can be taken", state() == "stale" and change("take") == 0 and state() == "held")
try:
    cl.push_lock(head, cl.TAKEN_MESSAGE, dt.datetime.now(dt.timezone.utc), other); raced = False
except OSError:
    raced = True
check("of two cleanups taking it at once, the slower push is refused", raced)
check("the checkout itself is left alone", cl.git("rev-parse", "HEAD", cwd=work) == head and not cl.git("status", "--porcelain", cwd=work))
subprocess.run(["git", "remote", "set-url", "origin", os.path.join(tmp, "gone")], cwd=other, check=True)
check("no access is exit 3, not a crash", change("release", other) == 3)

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
