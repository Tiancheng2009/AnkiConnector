"""AnKing finder feedback: the per-try log, the weekly (Sunday) upload, and the Sunday processing. Pure Python, no Anki.
Run from the repo root."""
import datetime, importlib.util, json, os, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m
fb = load("anking_feedback", "anking_feedback.py")
pf = load("process_feedback", "scripts/process_feedback.py")

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

tmp = tempfile.mkdtemp(); LOG = os.path.join(tmp, "uf", "log.jsonl"); STATE = os.path.join(tmp, "uf", "state.json")
SUN = datetime.datetime(2026, 12, 6, 10, 0).timestamp()      # a Sunday
WED = datetime.datetime(2026, 12, 9, 10, 0).timestamp()
SUN2 = datetime.datetime(2026, 12, 13, 10, 0).timestamp()
check("test dates are Sunday / Wednesday", datetime.datetime.fromtimestamp(SUN).weekday() == 6
      and datetime.datetime.fromtimestamp(WED).weekday() == 2)

def found():
    mk = lambda n, s, sb, mc: {"note_id": n, "score": s, "sapbert": sb, "medcpt": mc}
    return {"engine": "sapbert", "min_score": 0.15, "subdeck_min_score": 0.5,
            "results": [{"matches": [mk(1, 0.9, 0.8, 2.0), mk(2, 0.2, 0.6, -1.0), mk(3, 0.05, 0.5, -3.0)]},
                        {"matches": [mk(4, 0.7, 0.7, 1.0)]}],
            "selection": {"per_card": [[1, 2], [4]]}}
texts = ["<b>Card</b> one  text", "card two"]; lookup = {1: "<i>A1</i>", 2: "A2", 3: "A3", 4: "A4"}

rec = fb.build_record(found(), texts, lookup, kept={1, 4}, now=1000)
m = rec["cards"][0]["matches"]
check("record keeps text with the HTML stripped", rec["cards"][0]["text"] == "Card one text" and m[0]["text"] == "A1")
check("ticked shown match is kept=True, unticked shown is False", m[0]["kept"] is True and m[1]["kept"] is False)
check("a match hidden by the cutoffs is shown=False with no judgement", m[2]["shown"] is False and m[2]["kept"] is None)
check("record carries chance, sapbert, medcpt, cutoffs, judged",
      m[0]["chance"] == 0.9 and m[0]["sapbert"] == 0.8 and m[0]["medcpt"] == 2.0 and rec["new_cutoff"] == 0.15 and rec["judged"])
un = fb.build_record(found(), texts, lookup, kept=None, now=1000)
check("leaving without moving is recorded as not judged", not un["judged"] and all(x["kept"] is None for c in un["cards"] for x in c["matches"]))
check("long text is cut", len(fb.build_record(found(), ["x" * 5000], lookup, None)["cards"][0]["text"]) == fb.TEXT_LIMIT)

check("nothing to send, nothing due", not fb.due(SUN, STATE, LOG))
fb.append(rec, LOG); fb.append(un, LOG)
check("log has one line per try", len(open(LOG).read().splitlines()) == 2)
check("not due on a Wednesday the first time", not fb.due(WED, STATE, LOG))
check("due on a Sunday", fb.due(SUN, STATE, LOG))

sent = []
check("upload sends the log", fb.maybe_upload(sent.append, SUN, STATE, LOG) and len("".join(sent).splitlines()) == 2)
check("log emptied after a good upload", open(LOG).read() == "")
fb.append(rec, LOG)
check("not due again the same Sunday", not fb.due(SUN + 3600, STATE, LOG))
check("not due midweek", not fb.due(WED, STATE, LOG))
check("due the next Sunday", fb.due(SUN2, STATE, LOG))
check("a missed Sunday is made up for after 7 days", fb.due(SUN + 8 * 86400 + 3600 * 0, STATE, LOG))

def boom(_):
    raise RuntimeError("relay down")
check("a failed upload doesn't raise", fb.maybe_upload(boom, SUN2, STATE, LOG) is False)
check("a failed upload keeps the log and the date", len(open(LOG).read().splitlines()) == 1
      and json.load(open(STATE))["last_upload"] == int(SUN))

calls = []
def flaky(body):
    calls.append(body)
    if len(calls) == 2: raise RuntimeError("second chunk fails")
big = [json.dumps({"v": 1, "pad": "x" * 30000}) + "\n" for _ in range(5)]
open(LOG, "w").write("".join(big))
check("chunks stay under the limit", all(sum(len(l.encode()) for l in c) <= fb.CHUNK_BYTES for c in fb.chunks(big)) and len(fb.chunks(big)) == 3)
try: fb.upload(flaky, SUN2, STATE, LOG)
except RuntimeError: pass
check("a chunk failing keeps the whole log for next time", len(open(LOG).read().splitlines()) == 5)
check("an oversized line is dropped, not sent", fb.chunks(["x" * (fb.CHUNK_BYTES + 1) + "\n"]) == [])

# ---- Sunday processing
def make_try(judged, rows):
    return {"v": 1, "t": 1, "judged": judged, "engine": "sapbert",
            "cards": [{"text": "SECRET CARD TEXT", "matches": [
                {"note_id": i, "chance": c, "sapbert": 0.5, "medcpt": 0.0, "shown": True, "kept": k, "text": "SECRET ANKING TEXT"}
                for i, (c, k) in enumerate(rows)]}]}
rows = [(0.9, True)] * 100 + [(0.6, True)] * 60 + [(0.6, False)] * 20 + [(0.2, False)] * 80 + [(0.2, True)] * 20
tries = pf.parse("\n".join(json.dumps(t) for t in [make_try(True, rows), make_try(False, rows)]) + "\nnot json\n")
check("parse skips damaged lines", len(tries) == 2)
check("unjudged tries don't count", len(pf.judged_pairs(tries)) == len(rows))
rep = pf.report(tries)
check("precision is the share left ticked", abs(rep["precision"] - 180 / 280) < 1e-3)
check("band numbers add up", sum(b["shown"] for b in rep["bands"]) == len(rows))
check("suggests the lowest cutoff reaching the target", rep["suggested_new_cutoff"] == 0.6)
check("too little data: no suggestion", pf.report([make_try(True, rows[:20])])["suggested_new_cutoff"] is None)
md = pf.markdown(rep)
check("the report holds no card text", "SECRET" not in md and "SECRET" not in json.dumps(rep))
lab = pf.labelled(tries)
check("fit input has labels but no text", len(lab) == 1 and lab[0]["matches"][0]["same"] is True and "SECRET" not in json.dumps(lab))

print(f"\n{ok} passed, {fail} failed"); sys.exit(1 if fail else 0)
