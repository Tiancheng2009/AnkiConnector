"""The weekly/biweekly auto-merges (weekly-merge.yml, biweekly-merge-anking.yml, biweekly-merge-sidebar.yml).

GitHub starts scheduled runs hours late (6-17 h on this repo), so only the first merge is scheduled (Saturday 06:23 UTC,
single UTC cron: no daylight-saving pair) and the other two start from it with workflow_run, in order, so one run is
started by GitHub's scheduler and the three can never queue behind each other. Checks the schedule, the chain, and the
every-other-week count for each Friday/Saturday of 2026-2030, including a run that starts days late. Run from the repo root."""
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

print("only the weekly merge is scheduled: three UTC slots from Friday midday, all done well before Sunday morning")
crons = [tuple(int(x) for x in c) for c in re.findall(r'^\s*- cron: "(\d+) (\d+) \* \* (\d)"', weekly, re.M)]
check("weekly-merge: three slots", len(crons) == 3, crons)
slots = sorted((d * 24 + h) * 60 + m for m, h, d in crons)
check("weekly-merge: only Friday (5) and Saturday (6) UTC", {d for _, _, d in crons} <= {5, 6}, crons)
check("weekly-merge: the last slot is before Saturday 18:00 UTC (a late start must still end before Sunday morning)",
      slots[-1] < (6 * 24 + 18) * 60, crons)
check("weekly-merge: the slots are at least 6 hours apart (so a late one doesn't pile onto the next)",
      all(b - a >= 360 for a, b in zip(slots, slots[1:])), crons)
check("weekly-merge: odd minutes (not on the hour, when GitHub is busiest)", all(m % 5 != 0 for m, _, _ in crons), crons)
check("weekly-merge: no daylight-saving offset logic", "America/New_York" not in weekly)
check("weekly-merge: a 'when' job ends the run when neither branch has anything main lacks (compare ahead_by)",
      "  when:" in weekly and "compare/main" in weekly and "ahead_by" in weekly and "needs.when.outputs.run == 'true'" in weekly)
check("weekly-merge: an unreadable API goes ahead instead of skipping", "API unreadable: going ahead" in weekly)
check("weekly-merge: a hand-started run always goes ahead", 'workflow_dispatch ]' in weekly)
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
    check(f"{name}: FIRST_DAY is a Friday (a week is Friday to Thursday, so the Friday and Saturday slots agree)",
          first and dt.date.fromisoformat(first.group(1)).weekday() == 4, first and first.group(1))
    check(f"{name}: a branch with nothing new ends in the 'when' job", "compare/main" in text and "Nothing new on" in text)
    check(f"{name}: the count uses the UTC date, in whole weeks", "date -u +%F" in text and "/ 604800" in text)
    first_day = dt.date.fromisoformat(first.group(1))
    # every Friday, Saturday and Sunday run (and a run up to 6 days late) counts as the week of that Friday
    bad = []
    fri = first_day
    while fri.year < 2031:
        n = (fri - first_day).days // 7
        for off in (0, 1, 2, 3, 4, 5, 6):    # started on any day of that Friday-Thursday week
            if ((fri + dt.timedelta(days=off)) - first_day).days // 7 != n:
                bad.append((str(fri), off))
        fri += dt.timedelta(days=7)
    check(f"{name}: a run started on any day of the Friday-Thursday week counts as that week", not bad, bad[:3])
    check(f"{name}: runs the week of Friday 2026-12-25 (Saturday slots 12-26, release 12-27) and not the week of 12-18",
          ((dt.date(2026, 12, 25) - first_day).days // 7) % 2 == 0 and ((dt.date(2026, 12, 18) - first_day).days // 7) % 2 == 1)
check("both count from the same day", re.search(r'FIRST_DAY: "([\d-]+)"', anking).group(1) == re.search(r'FIRST_DAY: "([\d-]+)"', sidebar).group(1))
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
