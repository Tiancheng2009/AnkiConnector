"""scripts/preflight.py, offline: how it judges what it measures, what it writes for the workflow, and that it never
fails the run. The real browser probe runs too when Anki's GUI is installed. Run from the repo root."""
import importlib.util, json, os, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("preflight", os.path.join(ROOT, "scripts", "preflight.py"))
pf = importlib.util.module_from_spec(spec); spec.loader.exec_module(pf)

ok = fail = 0
def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1; print(f"  ok   {name}")
    else:
        fail += 1; print(f"  FAIL {name} {str(detail)[:400]}")


print("network")
check("a host that answers quickly is fine", pf.judge_host("https://x/", "why", 200, 0.3, "")["ok"])
check("any HTTP answer counts (AI sites answer bots with 403)", pf.judge_host("https://x/", "why", 403, 0.3, "")["ok"])
r = pf.judge_host("https://pypi.org/", "pip installs", None, 10.0, "timed out")
check("no answer is flagged, with what needs that host", not r["ok"] and "pip installs" in r["detail"], r)
check("a slow answer is flagged", not pf.judge_host("https://x/", "why", 200, pf.SLOW_HOST_S + 1, "")["ok"])
check("every AI site the sidebar offers is checked",
      all(any(u.startswith(f"https://{h}") for u in pf.AI_SITES) for h in ("chatgpt.com", "claude.ai", "gemini.google.com")))

print("GitHub status")
fine = {"components": [{"name": n, "status": "operational"} for n in pf.GITHUB_COMPONENTS]}
check("all operational is fine", all(r["ok"] for r in pf.judge_github({"status": {"indicator": "none"}}, fine)))
broken = {"components": [{"name": "Actions", "status": "major_outage"}]}
res = pf.judge_github({"status": {"indicator": "major", "description": "Major outage"}}, broken)
check("a GitHub incident is flagged, by component", [r["name"] for r in res if not r["ok"]][:2] == ["overall", "Actions"], res)
check("an unreadable status page is flagged, not a crash", not pf.judge_github(None, None)[0]["ok"])

print("runner")
check("a normal runner is fine", all(r["ok"] for r in pf.judge_runner(0.5, 0.5, 4, 0.2)))
slow = pf.judge_runner(pf.CPU_JOB_LIMIT_S + 1, 0.5, 4, 3.0)
check("a slow CPU is flagged as a slow runner", not slow[0]["ok"] and "slow runner" in slow[0]["detail"], slow)
check("a slow disk is flagged", not pf.judge_runner(0.5, pf.DISK_WRITE_LIMIT_S + 1, 4, 0)[1]["ok"])
check("the real CPU and disk jobs run", pf.cpu_job() > 0 and pf.disk_job(tempfile.gettempdir()) > 0)

print("browser")
check("quick start and release are fine",
      all(r["ok"] for r in pf.judge_browser({"loaded": True, "start_s": 2.0, "release_s": 0.5})))
res = pf.judge_browser({"loaded": True, "start_s": 2.0, "release_s": None})
check("files still busy after 30 s are flagged (what broke sign out)", not res[1]["ok"] and "sign-out" in res[1]["detail"], res)
check("slow release is flagged", not pf.judge_browser({"loaded": True, "start_s": 1, "release_s": 20})[1]["ok"])
check("a page that never loads is flagged", not pf.judge_browser({"loaded": False, "start_s": 60, "release_s": 1})[0]["ok"])
check("a probe that couldn't run is flagged with why", "no libEGL" in pf.judge_browser(None, "no libEGL")[0]["detail"])
try:
    import aqt  # noqa: F401
    have_gui = True
except Exception:  # noqa: BLE001
    have_gui = False
if have_gui:
    res = pf.check_browser()
    check("the real browser probe runs and reports both timings", len(res) == 2 and res[0]["ok"], res)
else:
    print("  (Anki's GUI isn't installed: real browser probe not run)")

print("upstream")
with open(pf.WORKFLOW, encoding="utf-8") as f:
    pins = pf.pinned_versions(f.read())
check("pins are read from the workflow and test_remote.py",
      {"anki", "aqt", "playwright", "wrangler"} <= set(pins) and all(pins.values()), pins)
check("versions compare as numbers", pf.version_key("26.10.0") > pf.version_key("26.9.4"))
res = {r["name"]: r for r in pf.judge_upstream({"anki": "26.9.3", "playwright": "1.64.0", "wrangler": "4.1.0"},
                                               {"anki": "26.9.4", "playwright": "1.64.0", "wrangler": "4.2.0"},
                                               {"anki": 1.0})}
check("a fresh Anki release is flagged, with the update-box hint",
      not res["anki"]["ok"] and "update box" in res["anki"]["detail"], res["anki"])
check("the pinned version being newest is fine", res["playwright"]["ok"])
check("an older newer release is shown but not flagged", res["wrangler"]["ok"] and "4.2.0" in res["wrangler"]["value"])
check("a release a week old isn't flagged",
      pf.judge_upstream({"anki": "1.0"}, {"anki": "1.1"}, {"anki": 7.0})[0]["ok"])

print("report")
good = [pf.result("runner", "a", True, "1s")]
bad = good + [pf.result("network", "https://x/", False, "9s", "slow; needed for: y")]
check("all clear says so", "everything normal" in pf.digest(good))
check("the digest names each problem, without the long why", "network: https://x/ 9s - slow" in pf.digest(bad)
      and "needed for" not in pf.digest(bad), pf.digest(bad))
check("annotation text is one line", "\n" not in pf.one_line("a\nb\r\nc") and "%25" in pf.one_line("50%"))

with tempfile.TemporaryDirectory() as d:
    out, summary, js = (os.path.join(d, n) for n in ("out", "summary", "r.json"))
    env_before = dict(os.environ)
    os.environ.update(GITHUB_OUTPUT=out, GITHUB_STEP_SUMMARY=summary)
    real = dict(pf.CHECKS)
    pf.CHECKS.clear()
    pf.CHECKS.update(runner=lambda: bad, boom=lambda: 1 / 0)
    try:
        code = pf.main(["--json", js])
    finally:
        pf.CHECKS.clear(); pf.CHECKS.update(real)
        os.environ.clear(); os.environ.update(env_before)
    notes = open(out).read()
    check("it never fails the run, even when a check crashes", code == 0)
    check("a crashing check is reported, not fatal", "boom: check itself" in notes, notes)
    check("the step output carries a one-line digest", notes.startswith("notes=Pre-flight found:") and notes.count("\n") == 1)
    check("the run summary gets the table", "## Pre-flight" in open(summary).read())
    check("--json writes every result", len(json.load(open(js))) == 3)
    check("--skip skips", pf.main(["--skip", ",".join(pf.CHECKS)]) == 0)

print("waiting for a healthy environment (--wait-healthy)")
def run_main(checks, *argv):
    """main() with fake checks and a fake clock; returns (exit code, notes line, minutes slept, calls per check)."""
    calls, slept = {}, []
    def counted(name, seq):
        def fn():
            calls[name] = calls.get(name, 0) + 1
            return seq[min(calls[name], len(seq)) - 1]
        return fn
    real, real_sleep, env_before = dict(pf.CHECKS), pf.SLEEP, dict(os.environ)
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "out")
        os.environ["GITHUB_OUTPUT"] = out
        os.environ.pop("GITHUB_STEP_SUMMARY", None)
        pf.CHECKS.clear(); pf.CHECKS.update({n: counted(n, seq) for n, seq in checks.items()})
        pf.SLEEP = lambda s: slept.append(s / 60)
        try:
            code = pf.main(list(argv))
        finally:
            pf.CHECKS.clear(); pf.CHECKS.update(real); pf.SLEEP = real_sleep
            os.environ.clear(); os.environ.update(env_before)
        return code, open(out).read(), sum(slept), calls

ok_net = [pf.result("network", "h", True, "0.1s")]
bad_net = [pf.result("network", "h", False, "10s", "no answer")]
ok_up = [pf.result("upstream", "anki", True, "1")]
bad_up = [pf.result("upstream", "anki", False, "1 -> 2", "NEW")]
code, notes, slept, calls = run_main({"network": [bad_net, bad_net, ok_net], "upstream": [ok_up]},
                                     "--wait-healthy", "30", "--every", "5")
check("a network problem that clears: waits, re-checks, then goes ahead", code == 0 and slept == 10
      and calls == {"network": 3, "upstream": 1} and "healthy now" in notes and "everything normal" in notes,
      (slept, calls, notes))
code, notes, slept, calls = run_main({"network": [bad_net]}, "--wait-healthy", "12", "--every", "5")
check("a problem that stays: waits no longer than asked, then goes ahead and says so",
      code == 0 and slept == 12 and "still not healthy" in notes and "network" in notes, (slept, notes))
code, notes, slept, calls = run_main({"network": [ok_net], "upstream": [bad_up]}, "--wait-healthy", "30")
check("a fresh release isn't waited for (waiting won't change it)", slept == 0 and calls["upstream"] == 1, (slept, calls))
code, notes, slept, calls = run_main({"network": [bad_net]})
check("without --wait-healthy it never waits", slept == 0 and calls["network"] == 1)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
