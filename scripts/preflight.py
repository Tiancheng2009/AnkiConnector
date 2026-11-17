"""Pre-flight for Daily tests: checks the things around the tests before the tests run, so that when a suite fails
you can tell at a glance whether the code broke or the world around it did.

    python scripts/preflight.py [--skip browser,network,...] [--json preflight.json]

Checks (each one is timed, and none of them needs a secret):

- network   Every host the tests and the add-on reach: PyPI, npm (wrangler), GitHub, AnkiWeb (Anki's update check),
            Playwright's download host, and the three AI sites. Any HTTP answer counts as reachable (the AI sites
            often answer bots with 403); no answer, or a slow one, is flagged.
- github    GitHub's own status page: Actions, API, Git and Packages. A GitHub incident explains odd failures
            (checkout, artifact or API errors) that no code change can fix.
- runner    How fast this machine is today: a fixed CPU job and a disk write, against limits a normal GitHub runner
            stays well under. A slow runner breaks timing-sensitive checks (e.g. Daily tests #32: Chromium was still
            writing its files seconds after the sidebar closed).
- browser   Qt WebEngine (the add-on's browser): how long it takes to start and load a page, and how long its files
            stay busy after it closes (what "Sign out of AI sidebar" has to wait for).
- upstream  Whether a newer Anki, aqt, Playwright or wrangler than the pinned one is out. A new Anki makes Anki's
            update box pop up (that once took the focus from the sidebar and failed 11 checks).

With --wait-healthy N it also waits (re-checking every --every minutes, up to N) while a network, GitHub, runner or
browser check flags a problem, so a scheduled run doesn't start its tests in a broken environment and fail for
nothing. It never blocks the tests for longer than N, and it never fails the workflow: it reports. Each problem becomes a ::warning annotation, the full table goes to the
run's summary page, and a one-line digest goes to the step output `notes` (Daily tests repeats it next to any test
failure). Exit code is 0 unless the script itself is broken."""
from __future__ import annotations

import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "daily-tests.yml")

# Hosts the tests or the add-on reach, and why. The AI sites' URLs come from sidebar_sites.py.
HOSTS = {
    "https://pypi.org/simple/anki/": "pip installs Anki and Playwright",
    "https://files.pythonhosted.org/": "pip downloads",
    "https://registry.npmjs.org/wrangler": "test_remote.py starts the relay with npx wrangler",
    "https://api.github.com/": "checkout, wait_for_daily_tests.py, the fixer agent",
    "https://ankiweb.net/": "Anki's own update and add-on checks",
    "https://cdn.playwright.dev/": "playwright install chromium",
}
AI_SITES = {"https://chatgpt.com/": "AI sidebar: ChatGPT", "https://claude.ai/new": "AI sidebar: Claude",
            "https://gemini.google.com/app": "AI sidebar: Gemini"}

# Limits a normal GitHub runner stays well under (it typically does each in a fraction of these).
SLOW_HOST_S = 5.0
CPU_JOB_LIMIT_S = 6.0          # sha256 over 512 MB
DISK_WRITE_LIMIT_S = 6.0       # 256 MB written and fsynced
BROWSER_START_LIMIT_S = 15.0   # Qt WebEngine up and a page loaded
BROWSER_RELEASE_LIMIT_S = 10.0  # files free after the browser closes (sign out retries for 30 s)
GITHUB_COMPONENTS = ("Actions", "API Requests", "Git Operations", "Packages")


def result(category, name, ok, value="", detail=""):
    return {"category": category, "name": name, "ok": bool(ok), "value": value, "detail": detail}


# ---------------------------------------------------------------- network

def fetch(url, timeout=10.0, method="GET"):
    """(status or None, seconds, error). Any HTTP status means the host answered."""
    req = urllib.request.Request(url, method=method, headers={"User-Agent": "ankiconnector-preflight"})
    start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read(65536)
            return r.status, time.monotonic() - start, ""
    except urllib.error.HTTPError as e:
        return e.code, time.monotonic() - start, ""
    except Exception as e:  # noqa: BLE001 - every failure is a finding
        return None, time.monotonic() - start, f"{type(e).__name__}: {e}"[:200]


def judge_host(url, why, status, seconds, error):
    if status is None:
        return result("network", url, False, f"{seconds:.1f}s", f"no answer ({error}); needed for: {why}")
    if seconds > SLOW_HOST_S:
        return result("network", url, False, f"{seconds:.1f}s", f"slow (HTTP {status}); needed for: {why}")
    return result("network", url, True, f"{seconds:.1f}s", f"HTTP {status}")


def check_network():
    return [judge_host(url, why, *fetch(url)) for url, why in {**HOSTS, **AI_SITES}.items()]


# ---------------------------------------------------------------- GitHub status

def judge_github(status_json, components_json):
    out = []
    if status_json is None:
        return [result("github", "githubstatus.com", False, "", "status page did not answer")]
    indicator = (status_json.get("status") or {}).get("indicator", "unknown")
    desc = (status_json.get("status") or {}).get("description", "")
    out.append(result("github", "overall", indicator == "none", indicator, desc))
    by_name = {c.get("name"): c.get("status") for c in (components_json or {}).get("components", [])}
    for name in GITHUB_COMPONENTS:
        st = by_name.get(name, "unknown")
        out.append(result("github", name, st == "operational", st, "" if st == "operational" else "GitHub incident"))
    return out


def check_github():
    def get(path):
        try:
            with urllib.request.urlopen(f"https://www.githubstatus.com/api/v2/{path}", timeout=10) as r:
                return json.loads(r.read())
        except Exception:  # noqa: BLE001
            return None
    return judge_github(get("status.json"), get("components.json"))


# ---------------------------------------------------------------- runner speed

def cpu_job():
    start = time.monotonic()
    h, block = hashlib.sha256(), b"\x5a" * (1 << 20)
    for _ in range(512):
        h.update(block)
    return time.monotonic() - start


def disk_job(folder):
    path = os.path.join(folder, "preflight-disk-check.bin")
    block = os.urandom(1 << 20)
    start = time.monotonic()
    with open(path, "wb") as f:
        for _ in range(256):
            f.write(block)
        f.flush(); os.fsync(f.fileno())
    took = time.monotonic() - start
    os.remove(path)
    return took


def judge_runner(cpu_s, disk_s, cpus, load1):
    image = f"{os.environ.get('ImageOS', '?')} {os.environ.get('ImageVersion', '')}".strip()
    return [
        result("runner", "CPU job (sha256, 512 MB)", cpu_s <= CPU_JOB_LIMIT_S, f"{cpu_s:.2f}s",
               "" if cpu_s <= CPU_JOB_LIMIT_S else f"slow runner: over {CPU_JOB_LIMIT_S:.0f}s; timing checks may fail"),
        result("runner", "disk write (256 MB, fsync)", disk_s <= DISK_WRITE_LIMIT_S, f"{disk_s:.2f}s",
               "" if disk_s <= DISK_WRITE_LIMIT_S else f"slow disk: over {DISK_WRITE_LIMIT_S:.0f}s"),
        result("runner", "CPUs / load", cpus >= 2, f"{cpus} / {load1:.1f}", f"image {image}"),
    ]


def check_runner():
    try:
        load1 = os.getloadavg()[0]
    except OSError:
        load1 = 0.0
    with tempfile.TemporaryDirectory() as d:
        return judge_runner(cpu_job(), disk_job(d), os.cpu_count() or 1, load1)


# ---------------------------------------------------------------- browser (Qt WebEngine)

BROWSER_PROBE = r"""
import json, os, shutil, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
t0 = time.monotonic()
from aqt.qt import QApplication, QCoreApplication, QEvent, QTimer, QUrl
from aqt.qt import QWebEngineProfile, QWebEngineView
app = QApplication(["preflight"])
folder = sys.argv[1]
profile = QWebEngineProfile("Preflight", None)
profile.setPersistentStoragePath(folder)
profile.setCachePath(os.path.join(folder, "cache"))
view = QWebEngineView()
from aqt.qt import QWebEnginePage
view.setPage(QWebEnginePage(profile, view))
done = {}
view.loadFinished.connect(lambda ok: done.setdefault("ok", ok))
view.setHtml("<script>localStorage.setItem('k','v');document.title='ready'</script>",
             QUrl("https://preflight.invalid/"))
end = time.monotonic() + 60
while "ok" not in done and time.monotonic() < end:
    app.processEvents(); time.sleep(0.01)
start_s = time.monotonic() - t0
for _ in range(50):
    app.processEvents(); time.sleep(0.01)  # let it write its files, as a real session would
t1 = time.monotonic()
view.deleteLater(); profile.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
release_s = None
while time.monotonic() - t1 < 30:
    app.processEvents()
    try:
        shutil.rmtree(folder)
    except FileNotFoundError:
        pass
    except OSError:
        time.sleep(0.1); continue
    stable = True
    for _ in range(10):  # gone, and still gone a second later
        app.processEvents(); time.sleep(0.1)
        if os.path.exists(folder):
            stable = False; break
    if stable:
        release_s = time.monotonic() - t1 - 1.0
        break
print(json.dumps({"loaded": bool(done.get("ok")), "start_s": start_s, "release_s": release_s}))
"""


def judge_browser(probe, error=""):
    if probe is None:
        return [result("browser", "Qt WebEngine starts", False, "", error or "probe did not run")]
    start_s, release_s = probe.get("start_s", 0.0), probe.get("release_s")
    out = [result("browser", "Qt WebEngine starts and loads a page",
                  probe.get("loaded") and start_s <= BROWSER_START_LIMIT_S, f"{start_s:.1f}s",
                  "" if probe.get("loaded") and start_s <= BROWSER_START_LIMIT_S else
                  ("page did not load" if not probe.get("loaded") else f"slow browser: over {BROWSER_START_LIMIT_S:.0f}s"))]
    if release_s is None:
        out.append(result("browser", "files free after it closes", False, ">30s",
                          "Chromium kept its files busy for 30 s: sign-out checks will fail"))
    else:
        out.append(result("browser", "files free after it closes", release_s <= BROWSER_RELEASE_LIMIT_S,
                          f"{release_s:.1f}s", "" if release_s <= BROWSER_RELEASE_LIMIT_S else
                          f"slow browser shutdown: over {BROWSER_RELEASE_LIMIT_S:.0f}s"))
    return out


def check_browser():
    with tempfile.TemporaryDirectory() as d:
        try:
            r = subprocess.run([sys.executable, "-c", BROWSER_PROBE, os.path.join(d, "profile")], capture_output=True,
                               text=True, timeout=120)
        except subprocess.TimeoutExpired:
            return judge_browser(None, "hung for 2 minutes")
        lines = [l for l in r.stdout.splitlines() if l.startswith("{")]
        if r.returncode or not lines:
            return judge_browser(None, (r.stderr.strip().splitlines() or ["no output"])[-1][:200])
        return judge_browser(json.loads(lines[-1]))


# ---------------------------------------------------------------- upstream versions

def pinned_versions(workflow_text):
    """{"anki": "26.9.3", "aqt": ..., "playwright": ..., "wrangler": ...} from the workflow and test_remote.py."""
    pins = dict(re.findall(r"\b(anki|aqt|playwright)==([0-9][0-9.]*)", workflow_text))
    try:
        with open(os.path.join(ROOT, "tests", "test_remote.py"), encoding="utf-8") as f:
            m = re.search(r"wrangler@([0-9][0-9.]*)", f.read())
        if m:
            pins["wrangler"] = m.group(1)
    except OSError:
        pass
    return pins


def version_key(v):
    return tuple(int(x) for x in re.findall(r"\d+", v))


FRESH_DAYS = 3  # a release this new is the likeliest cause of a surprise; older ones are shown, not flagged


def judge_upstream(pins, latest, age_days=None):
    """latest: {name: newest version}; age_days: {name: days since the newest was released} where known."""
    age_days = age_days or {}
    out = []
    for name, pinned in sorted(pins.items()):
        new = latest.get(name)
        if not new:
            out.append(result("upstream", name, True, pinned, "couldn't read the newest version"))
        elif version_key(new) > version_key(pinned):
            age = age_days.get(name)
            fresh = age is not None and age <= FRESH_DAYS
            why = "; Anki shows its update box unless update checks are off" if name in ("anki", "aqt") else ""
            when = f"released {age:.0f} day(s) ago" if age is not None else "newer version out"
            out.append(result("upstream", name, not fresh, f"{pinned} -> {new}",
                              (f"NEW: {when}{why}" if fresh else f"{when} (pinned stays)")))
        else:
            out.append(result("upstream", name, True, pinned, "newest"))
    return out


def check_upstream():
    with open(WORKFLOW, encoding="utf-8") as f:
        pins = pinned_versions(f.read())
    latest, age = {}, {}
    for name in pins:
        url = (f"https://registry.npmjs.org/{name}/latest" if name == "wrangler" else f"https://pypi.org/pypi/{name}/json")
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                data = json.loads(r.read())
            if name == "wrangler":
                latest[name] = data["version"]
            else:
                latest[name] = data["info"]["version"]
                files = data.get("releases", {}).get(latest[name]) or []
                if files:
                    from datetime import datetime, timezone
                    up = datetime.fromisoformat(files[0]["upload_time_iso_8601"].replace("Z", "+00:00"))
                    age[name] = (datetime.now(timezone.utc) - up).total_seconds() / 86400
        except Exception:  # noqa: BLE001
            pass
    return judge_upstream(pins, latest, age)


# ---------------------------------------------------------------- report

CHECKS = {"github": check_github, "network": check_network, "runner": check_runner, "browser": check_browser,
          "upstream": check_upstream}


def digest(results):
    """One line for the step output: what's off, or that everything is normal."""
    bad = [r for r in results if not r["ok"]]
    if not bad:
        return "Pre-flight: everything normal (network, GitHub, runner speed, browser, versions)."
    parts = [f"{r['category']}: {r['name']} {r['value']} - {r['detail'].split('; needed for')[0][:120]}".replace("  ", " ")
             for r in bad]
    return "Pre-flight found: " + "; ".join(parts)


def markdown(results):
    rows = ["| | Check | Value | Note |", "|---|---|---|---|"]
    for r in results:
        rows.append(f"| {'✅' if r['ok'] else '⚠️'} | {r['category']}: {r['name']} | {r['value']} | "
                    f"{r['detail'].replace('|', '/')} |")
    return "## Pre-flight\n\n" + digest(results) + "\n\n" + "\n".join(rows) + "\n"


def one_line(text):
    """Safe for a ::warning:: annotation and a $GITHUB_OUTPUT line."""
    return re.sub(r"[\r\n]+", " ", text).replace("%", "%25")


TRANSIENT = ("github", "network", "runner", "browser")  # problems that can clear up by waiting
SLEEP = time.sleep


def run_checks(names, skip):
    results = []
    for name, fn in CHECKS.items():
        if name in skip or name not in names:
            continue
        start = time.monotonic()
        try:
            got = fn()
        except Exception as e:  # noqa: BLE001 - a broken check is reported, never fatal
            got = [result(name, "check itself", False, "", f"{type(e).__name__}: {e}"[:200])]
        results += got
        print(f"[{name}] {time.monotonic() - start:.1f}s")
        for r in got:
            print(f"  {'ok  ' if r['ok'] else 'WARN'} {r['name']}: {r['value']} {r['detail']}".rstrip())
    return results


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip", default="", help="comma-separated checks to skip: " + ",".join(CHECKS))
    ap.add_argument("--json", help="also write all results here")
    ap.add_argument("--wait-healthy", type=float, default=0, metavar="MINUTES",
                    help="while a network, GitHub, runner or browser check flags a problem, wait and check those "
                         "again, for up to this many minutes, so the tests don't start in a broken environment")
    ap.add_argument("--every", type=float, default=5, metavar="MINUTES", help="how often to re-check while waiting")
    args = ap.parse_args(argv)
    skip = {s.strip() for s in args.skip.split(",") if s.strip()}
    results = run_checks(set(CHECKS), skip)
    waited = 0.0
    while args.wait_healthy and waited < args.wait_healthy:
        bad = sorted({r["category"] for r in results if not r["ok"] and r["category"] in TRANSIENT})
        if not bad:
            break
        step = min(args.every, args.wait_healthy - waited)
        print(f"::notice title=Pre-flight::Environment problem ({', '.join(bad)}): waiting {step:g} min, then "
              f"checking again before the tests run ({waited:g} of {args.wait_healthy:g} min waited so far)",
              flush=True)
        SLEEP(step * 60)
        waited += step
        results = [r for r in results if r["category"] not in bad] + run_checks(set(bad), skip)
    line = digest(results)
    if waited:
        still = any(not r["ok"] and r["category"] in TRANSIENT for r in results)
        line += f" (waited {waited:g} min for the environment; {'still not healthy' if still else 'healthy now'})"
    print("\n" + line)
    for r in results:
        if not r["ok"]:
            print(f"::warning title=Pre-flight ({r['category']})::{one_line(r['name'] + ' ' + r['value'] + ': ' + r['detail'])}")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(markdown(results))
            if waited:
                f.write(f"\nWaited {waited:g} min for the environment before the tests.\n")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"notes={one_line(line)}\n")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
