"""The Sunday auto-merge schedules (weekly-merge.yml, biweekly-merge-anking.yml, biweekly-merge-sidebar.yml).

GitHub cron is UTC only, so each workflow has two crons (EDT and EST) and its "when" job lets only the one that is the
intended New York time that day go ahead. Checks, for every winter/summer day in 2026-2030 including the clock-change
Sundays: exactly one of the two crons matches the intended New York time; the "case" labels in each "when" job are the
crons themselves; the merges are after 03:00 New York time (so a clock change at 02:00 can't make both or neither
match) and at least 60 minutes apart, in the order weekly, AnKing, sidebar (the shared queue keeps only one waiting run).
Run from the repo root."""
import datetime as dt
import os
import re
import sys
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok   {name}")
    else:
        failed += 1
        print(f"  FAIL {name} {str(detail)[:400]}")


NY = ZoneInfo("America/New_York")
FILES = {"weekly-merge": "weekly-merge.yml", "anking": "biweekly-merge-anking.yml", "sidebar": "biweekly-merge-sidebar.yml"}
WANT = {}   # name -> minutes after midnight, New York
for name, f in FILES.items():
    text = open(os.path.join(ROOT, ".github", "workflows", f), encoding="utf-8").read()
    crons = re.findall(r'^\s*- cron: "(\d+) (\d+) \* \* 0"', text, re.M)
    check(f"{name}: two Sunday crons (EDT and EST)", len(crons) == 2, crons)
    (m1, h1), (m2, h2) = crons
    check(f"{name}: the two crons are the same minute, an hour apart", m1 == m2 and int(h2) == int(h1) + 1, crons)
    label = " ".join(re.findall(r'"(\d+ \d+ \* \* 0\|-0[45]00)"', text))
    check(f"{name}: the 'when' job's labels are exactly those crons (EDT -0400, EST -0500)",
          label == f"{m1} {h1} * * 0|-0400 {m2} {h2} * * 0|-0500", label)
    wanted = int(h1) * 60 + int(m1)   # UTC minutes of the EDT cron
    ny_min = (wanted - 240) % 1440
    WANT[name] = ny_min
    say = re.search(r"merge.*?at (\d\d):(\d\d) New York", text, re.S | re.I) or re.search(r"at (\d\d):(\d\d) New York", text)
    check(f"{name}: the header says the New York time the crons mean ({ny_min // 60:02d}:{ny_min % 60:02d})",
          say and int(say.group(1)) * 60 + int(say.group(2)) == ny_min, say and say.group(0))
    # every Sunday of 2026-2030: exactly one cron lands on the intended New York time, and the run-time offset agrees
    day, bad = dt.date(2026, 1, 4), []
    while day.year < 2031:
        hits = 0
        for cron_h, off in ((int(h1), "-0400"), (int(h2), "-0500")):
            when = dt.datetime(day.year, day.month, day.day, cron_h, int(m1), tzinfo=dt.timezone.utc)
            local = when.astimezone(NY)
            if local.strftime("%z") == off and local.hour * 60 + local.minute == ny_min:
                hits += 1
        if hits != 1:
            bad.append((str(day), hits))
        day += dt.timedelta(days=7)
    check(f"{name}: every Sunday 2026-2030 (clock changes too) exactly one cron is the intended New York time", not bad, bad[:5])
    check(f"{name}: after 03:00 New York time (clear of the 02:00 clock change)", ny_min >= 180, ny_min)

w, a, s = WANT["weekly-merge"], WANT["anking"], WANT["sidebar"]
check("order: weekly, then AnKing, then sidebar", w < a < s, (w, a, s))
check("at least 60 minutes between merges (one waiting run per queue)", a - w >= 60 and s - a >= 60, (w, a, s))
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
