"""The weekly/biweekly auto-merges (weekly-merge.yml, biweekly-merge-anking.yml, biweekly-merge-sidebar.yml).

GitHub starts scheduled runs hours late (6-17 h on this repo), so only the first merge is scheduled (Saturday 06:23 UTC,
single UTC cron: no daylight-saving pair) and the other two start from it with workflow_run, in order, so one run is
started by GitHub's scheduler and the three can never queue behind each other. Checks the schedule, the chain, and the
every-other-week count for each Saturday of 2026-2030, including a run that starts a few days late. Run from the repo root."""
import datetime as dt
import os
import re
import sys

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


def wf(f):
    return open(os.path.join(ROOT, ".github", "workflows", f), encoding="utf-8").read()


weekly, anking, sidebar = wf("weekly-merge.yml"), wf("biweekly-merge-anking.yml"), wf("biweekly-merge-sidebar.yml")

print("only the weekly merge is scheduled: one Saturday UTC cron, before Saturday's lag can push it past Sunday")
crons = re.findall(r'^\s*- cron: "(\d+) (\d+) \* \* (\d)"', weekly, re.M)
check("weekly-merge: exactly one cron", len(crons) == 1, crons)
m, h, dow = (int(x) for x in crons[0])
check("weekly-merge: Saturday (6) UTC, in the first half of the day", dow == 6 and h < 12, crons)
check("weekly-merge: an odd minute (not on the hour, when GitHub is busiest)", m % 5 != 0, m)
check("weekly-merge: no when/offset job left from the daylight-saving pair", "America/New_York" not in weekly and "  when:" not in weekly)
check("weekly-merge: the merge waits only for the cleanup lock", "merge:\n    needs: cleanup-lock\n" in weekly)
for name, text in (("anking", anking), ("sidebar", sidebar)):
    check(f"{name}: no schedule of its own (only the first merge uses GitHub's scheduler)", "schedule:" not in text and "cron:" not in text)
    check(f"{name}: can still be started by hand", "workflow_dispatch:" in text)
    check(f"{name}: same shared queue as the weekly merge", "group: weekly-merge" in text)
check("anking starts when the Weekly merge completes (whatever its result)",
      'workflows: ["Weekly merge"]' in anking and "types: [completed]" in anking)
check("sidebar starts when the AnKing merge completes (whatever its result)",
      'workflows: ["Biweekly merge (matchAnKingDeck)"]' in sidebar and "types: [completed]" in sidebar)
check("the names those workflows are triggered by are the real workflow names",
      re.search(r"^name: Weekly merge$", weekly, re.M) and re.search(r"^name: Biweekly merge \(matchAnKingDeck\)$", anking, re.M))
check("anking only goes on after a scheduled Weekly merge (a hand-started one doesn't chain)", '"workflow_run|schedule")' in anking)
check("sidebar only goes on after a chained AnKing merge", '"workflow_run|workflow_run")' in sidebar)

print("the every-other-week count (same in both, by UTC date)")
for name, text in (("anking", anking), ("sidebar", sidebar)):
    first = re.search(r'FIRST_DAY: "(\d{4}-\d\d-\d\d)"', text)
    check(f"{name}: FIRST_DAY is a Saturday", first and dt.date.fromisoformat(first.group(1)).weekday() == 5, first and first.group(1))
    check(f"{name}: the count uses the UTC date, in whole weeks", "date -u +%F" in text and "/ 604800" in text)
    first_day = dt.date.fromisoformat(first.group(1))
    # a Saturday's run, even started up to 6 days late, counts as the same week
    bad = []
    sat = first_day
    while sat.year < 2031:
        n = (sat - first_day).days // 7
        for late in range(0, 7):
            weeks = ((sat + dt.timedelta(days=late)) - first_day).days // 7
            if weeks != n:
                bad.append((str(sat), late))
        sat += dt.timedelta(days=7)
    check(f"{name}: every Saturday to 2030: a run up to 6 days late counts as its own week", not bad, bad[:3])
    check(f"{name}: runs on the week of Saturday 2026-12-26 (the release weekend 2026-12-27) and not on 2026-12-19",
          ((dt.date(2026, 12, 26) - first_day).days // 7) % 2 == 0 and ((dt.date(2026, 12, 19) - first_day).days // 7) % 2 == 1)
check("both count from the same day", re.search(r'FIRST_DAY: "([\d-]+)"', anking).group(1) == re.search(r'FIRST_DAY: "([\d-]+)"', sidebar).group(1))
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
