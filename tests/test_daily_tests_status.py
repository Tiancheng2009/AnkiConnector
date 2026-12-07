"""scripts/daily_tests_status.py, offline: which Daily tests run a scheduled run should rely on, and what it is told
when the run failed. Run from the repo root."""
import datetime as dt, importlib.util, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
spec = importlib.util.spec_from_file_location("dts", os.path.join(ROOT, "scripts", "daily_tests_status.py"))
dts = importlib.util.module_from_spec(spec); spec.loader.exec_module(dts)

ok = fail = 0
def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  ok   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {str(detail)[:400]}")


NOW = dt.datetime(2026, 11, 16, 12, 0, tzinfo=dt.timezone.utc)
def run(i, hours_ago, status="completed", conclusion="success", tests="success"):
    created = (NOW - dt.timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"id": i, "created_at": created, "status": status, "conclusion": conclusion, "html_url": f"u/{i}",
            "event": "schedule", "head_sha": f"s{i}", "_tests": tests}
def ran_of(r):
    jobs = [{"id": r["id"] * 10, "name": "preflight", "conclusion": "success"},
            {"id": r["id"] * 10 + 1, "name": "test", "conclusion": r["_tests"]}]
    return r["_tests"] != "skipped", jobs

print("which run counts")
state, r, older = dts.pick([run(1, 2), run(2, 26)], ran_of, NOW, 20)
check("today's finished run is the one used", state == "passed" and r["id"] == 1)
state, r, older = dts.pick([run(1, 1, tests="skipped"), run(2, 2, conclusion="failure", tests="failure")], ran_of, NOW, 20)
check("the scheduled twin that skips its tests (but says success) is ignored", state == "failed" and r["id"] == 2, state)
state, r, older = dts.pick([run(1, 0.1, status="in_progress", conclusion=None), run(2, 25)], ran_of, NOW, 20)
check("a run still going means wait, not use yesterday's", state == "running" and r["id"] == 1)
state, r, older = dts.pick([run(1, 0.5, tests="skipped"), run(2, 23, conclusion="failure", tests="failure")],
                           ran_of, NOW, 20)
check("GitHub hasn't started today's real run yet: wait, and show yesterday's only as older",
      state == "stale" and r is None and older["id"] == 2 and dts.EXIT[state] == 2, (state, older))
check("no runs at all means wait", dts.pick([], ran_of, NOW, 20)[0] == "none")
check("exit codes: passed 0, failed 1, otherwise wait 2",
      (dts.EXIT["passed"], dts.EXIT["failed"], dts.EXIT["running"], dts.EXIT["stale"]) == (0, 1, 2, 2))

print("what a failure says")
annotations = {
    10: [{"annotation_level": "warning", "title": "Pre-flight (runner)", "message": "CPU job 9s: slow runner"},
         {"annotation_level": "warning", "title": "Pre-flight (upstream)", "message": "playwright NEW"}],
    11: [{"annotation_level": "failure", "title": "", "message": "tests/test_real_anki.py failed"}],
}
jobs = ran_of(run(1, 1, conclusion="failure", tests="failure"))[1]
env, errors = dts.hints(jobs, lambda jid: annotations.get(jid, []))
check("pre-flight's warnings are read, by category", [e["category"] for e in env] == ["runner", "upstream"], env)
check("a runner/network/GitHub/browser warning counts as an environment problem; a release doesn't",
      [e["environment"] for e in env] == [True, False])
check("the failed jobs' errors are read", errors == ["test: tests/test_real_anki.py failed"], errors)
r = dict(run(1, 1, conclusion="failure", tests="failure"), jobs=jobs)
out = dts.report("failed", r, None, env, errors)
check("environment suspected first when pre-flight flagged the environment", out["environment_suspect"]
      and "ENVIRONMENT" in dts.text(out), dts.text(out))
out = dts.report("failed", r, None, [e for e in env if not e["environment"]], errors)
check("the code suspected when pre-flight ran and saw no environment problem",
      not out["environment_suspect"] and "the code" in dts.text(out), dts.text(out))
old_jobs = [{"id": 5, "name": "test", "conclusion": "failure"}]
out = dts.report("failed", dict(r, jobs=old_jobs), None, [], errors)
check("a run from before pre-flight existed says it can't tell", "no pre-flight" in dts.text(out), dts.text(out))
older = dict(run(2, 23, conclusion="failure"), jobs=[])
check("a stale result is shown as older, not as the answer", "don't act on it" in dts.text(dts.report("stale", None, older)))
check("--json output is JSON", json.loads(json.dumps(dts.report("passed", dict(r, jobs=[]), None)))["state"] == "passed")

print("matrix runs (a scheduled run tests main and beta-dev as test (main) and test (beta-dev))")
from wait_for_daily_tests import is_test_job, tests_ran
def matrix(i, hours_ago, main="success", beta="success", conclusion=None):
    r = run(i, hours_ago, conclusion=conclusion or ("success" if main == beta == "success" else "failure"))
    jobs = [{"id": i * 10, "name": "preflight", "conclusion": "success"},
            {"id": i * 10 + 1, "name": "test (main)", "conclusion": main},
            {"id": i * 10 + 2, "name": "test (beta-dev)", "conclusion": beta}]
    return r, jobs
r1, j1 = matrix(1, 2, main="success", beta="failure")
state, r, _ = dts.pick([r1], lambda r: (True, j1), NOW, 20, "main")
check("main is judged by test (main): passes even when beta-dev's job failed", state == "passed", state)
state, r, _ = dts.pick([r1], lambda r: (True, j1), NOW, 20, "beta-dev")
check("and beta-dev by test (beta-dev)", state == "failed", state)
r2, j2 = matrix(2, 2, main="failure", beta="success")
check("main failing in a matrix run is a failure for main", dts.pick([r2], lambda r: (True, j2), NOW, 20, "main")[0] == "failed")
ann = {21: [{"annotation_level": "failure", "title": "", "message": "main broke"}],
       22: [{"annotation_level": "failure", "title": "", "message": "beta broke"}]}
check("only the judged branch's errors are listed", dts.hints(j2, lambda jid: ann.get(jid, []), "main")[1]
      == ["test (main): main broke"], dts.hints(j2, lambda jid: ann.get(jid, []), "main"))
check("matrix test jobs count as the test job (wait_for_daily_tests.py)",
      is_test_job({"name": "test (main)"}) and is_test_job({"name": "test"}) and not is_test_job({"name": "preflight"})
      and is_test_job({"name": "test (main)"}, "main") and not is_test_job({"name": "test (beta-dev)"}, "main"))
fake_get = lambda jobs: (lambda path: {"jobs": jobs})
import wait_for_daily_tests as wfd
real_get = wfd.get
try:
    wfd.get = fake_get([{"name": "test (main)", "conclusion": "success"}, {"name": "test (beta-dev)", "conclusion": "skipped"}])
    ran_matrix = wfd.tests_ran({"id": 1})[0]
    wfd.get = fake_get([{"name": "test (main)", "conclusion": "skipped"}])
    skipped_matrix = wfd.tests_ran({"id": 1})[0]
    wfd.get = fake_get([{"name": "when", "conclusion": "success"}, {"name": "select", "conclusion": "success"},
                        {"name": "test (x)", "conclusion": "skipped"}])
    push_none = wfd.tests_ran({"id": 1, "event": "push"})[0]
    sched_skip = wfd.tests_ran({"id": 1, "event": "schedule"})[0]
finally:
    wfd.get = real_get
check("a matrix run whose tests ran isn't mistaken for the skipped twin", ran_matrix and not skipped_matrix)
check("a push that needed no suite counts as finished, not as still waiting (select ran, test skipped)", push_none)
check("... but a scheduled run that skipped its test job still doesn't count", not sched_skip)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
