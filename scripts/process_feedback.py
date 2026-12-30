"""Sunday job: turn the week's AnKing finder feedback (anking_feedback.py) into numbers for tuning the match chance.

    python scripts/process_feedback.py --relay https://<relay> --key $FEEDBACK_ADMIN_KEY   # collect from the relay
    python scripts/process_feedback.py --dir some_folder_of_batches                          # or local .jsonl files

Collects the batches (card text included), and writes ONLY aggregate numbers to stdout / the Actions job summary: how many
tries, cards and shown matches; the share of shown matches the user left ticked (precision) overall and per match-chance
band; and the lowest NEW cutoff that would have reached TARGET_PRECISION. The text never leaves the temporary folder
and is never committed. With scikit-learn it also refits the weights (scripts/fit_match_chance.py) on the judged tries.
Collected batches are deleted from the relay (ack) only after they were processed, so a failed run loses nothing.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request

TARGET_PRECISION = 0.80   # share of shown matches that should be left ticked
BANDS = [(0.0, 0.15), (0.15, 0.30), (0.30, 0.50), (0.50, 0.70), (0.70, 0.90), (0.90, 1.01)]
MIN_JUDGED = 200          # fewer judged matches than this and no cutoff is suggested (too little to say)
# Cloudflare's bot protection refuses Python's default "Python-urllib/3.x" with 403 (error 1010) before the relay sees
# the request: the first run with the secrets set (2026-12-07) failed that way. The add-on names itself too (remote.py).
USER_AGENT = "AIConnector-feedback-job"


def _open(req: urllib.request.Request) -> bytes:
    """The relay's answer to req, sent with our own User-Agent. A refusal ends the run with what the relay said and
    what to check (never card text: the relay only sends that with a 200)."""
    req.add_header("User-Agent", USER_AGENT)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        body = e.read()[:300].decode("utf-8", "replace")
        hint = {404: "the key was refused: FEEDBACK_ADMIN_KEY must be the same in GitHub's secrets and on the relay "
                     "(Cloudflare: the worker's Settings > Variables and Secrets)",
                403: "Cloudflare refused the request before it reached the relay (bot protection or a WAF rule)"}
        raise SystemExit(f"The relay answered {e.code} for {req.full_url}: {hint.get(e.code, 'see its answer')}.\n{body}")
    except urllib.error.URLError as e:
        # No answer at all, most often a RELAY_URL whose host doesn't exist (the 2026-12-14 and 12-20 runs failed with
        # "Name or service not known"). GitHub masks the secret in the log, so say whether it is the add-on's relay.
        raise SystemExit(f"Couldn't reach the relay ({e.reason}). {_relay_hint(req.full_url)}")


def _relay_hint(url: str) -> str:
    """What to check when url's host can't be reached, comparing it with the add-on's relay (config.json relay_url)."""
    import urllib.parse
    host = urllib.parse.urlsplit(url).hostname or ""
    try:
        cfg = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json"),
                             encoding="utf-8"))
        known = cfg.get("relay_url", "").rstrip("/")
    except (OSError, ValueError):
        known = ""
    if known and host == urllib.parse.urlsplit(known).hostname:
        return f"RELAY_URL is the add-on's relay ({known}): is it deployed, or is the network down?"
    return ("RELAY_URL's host was not found: set the repository secret RELAY_URL to "
            f"{known or 'https://<your relay>'} (Settings > Secrets and variables > Actions).")


def parse(text: str) -> list[dict]:
    """The tries in newline-delimited JSON; blank or damaged lines are skipped."""
    out = []
    for line in text.splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and rec.get("v") == 1 and isinstance(rec.get("cards"), list):
            out.append(rec)
    return out


def judged_pairs(tries: list[dict]) -> list[dict]:
    """Every shown match of a judged try: {"chance", "kept"}. Unjudged tries (window closed without moving) and
    matches hidden by the cutoffs say nothing about right or wrong."""
    return [{"chance": float(m["chance"]), "kept": bool(m["kept"])}
            for t in tries if t.get("judged") for c in t["cards"] for m in c.get("matches", [])
            if m.get("shown") and m.get("kept") is not None and m.get("chance") is not None]


def report(tries: list[dict], target: float = TARGET_PRECISION) -> dict:
    """Aggregate numbers only (no text): counts, precision overall and per band, and a suggested new cutoff."""
    pairs = judged_pairs(tries)
    kept = sum(p["kept"] for p in pairs)
    bands = []
    for lo, hi in BANDS:
        sel = [p for p in pairs if lo <= p["chance"] < hi]
        bands.append({"from": lo, "to": min(hi, 1.0), "shown": len(sel), "kept": sum(p["kept"] for p in sel)})
    suggested = None
    if len(pairs) >= MIN_JUDGED:
        # Lowest cutoff c where the matches at or above c reach the target precision (scan the distinct chances).
        for c in sorted({p["chance"] for p in pairs}):
            above = [p for p in pairs if p["chance"] >= c]
            if len(above) >= max(30, len(pairs) // 10) and sum(p["kept"] for p in above) / len(above) >= target:
                suggested = round(c, 2)
                break
    return {"tries": len(tries), "judged_tries": sum(1 for t in tries if t.get("judged")),
            "cards": sum(len(t["cards"]) for t in tries), "judged_matches": len(pairs),
            "precision": round(kept / len(pairs), 3) if pairs else None, "bands": bands,
            "target_precision": target, "suggested_new_cutoff": suggested}


def labelled(tries: list[dict]) -> list[dict]:
    """The judged tries in scripts/fit_match_chance.py's format, with no card text: "same" = left ticked."""
    cards = []
    for n, t in enumerate(tries):
        if not t.get("judged"):
            continue
        for k, c in enumerate(t["cards"]):
            ms = [{"note_id": m["note_id"], "score": m.get("sapbert", m.get("chance")), "medcpt": m.get("medcpt"),
                   "same": bool(m.get("kept"))} for m in c.get("matches", []) if m.get("shown") and m.get("kept") is not None]
            if ms:
                cards.append({"set": "tune" if n % 2 == 0 else "test", "deck": f"try{n}", "matches": ms})
    return cards


def markdown(rep: dict) -> str:
    lines = [f"## AnKing finder feedback", "",
             f"{rep['tries']} tries ({rep['judged_tries']} judged), {rep['cards']} cards, {rep['judged_matches']} judged matches.", ""]
    if rep["precision"] is None:
        return "\n".join(lines + ["Nothing judged yet."])
    lines += [f"Left ticked (precision): **{rep['precision']:.1%}**. Target {rep['target_precision']:.0%}.", "",
              "| match chance | shown | left ticked |", "|---|---|---|"]
    for b in rep["bands"]:
        pct = f"{b['kept'] / b['shown']:.0%}" if b["shown"] else "-"
        lines.append(f"| {b['from']:.2f}-{b['to']:.2f} | {b['shown']} | {b['kept']} ({pct}) |")
    sug = rep["suggested_new_cutoff"]
    lines += ["", f"Suggested NEW_CUTOFF: **{sug}**" if sug is not None else
              f"No cutoff suggested (needs {MIN_JUDGED}+ judged matches and a cutoff that reaches the target)."]
    return "\n".join(lines)


def fetch(relay: str, key: str) -> tuple[list[str], list[str]]:
    """(batch texts, keys) the relay holds, up to 40 at a time until none are left."""
    texts, keys = [], []
    while True:
        req = urllib.request.Request(relay.rstrip("/") + "/api/feedback", headers={"authorization": f"Bearer {key}"})
        batches = json.loads(_open(req))["batches"]
        new = [b for b in batches if b["key"] not in keys]
        if not new:
            return texts, keys
        for b in new:
            texts.append(b["body"]); keys.append(b["key"])
        if len(batches) < 40:
            return texts, keys


def ack(relay: str, key: str, keys: list[str]) -> None:
    for i in range(0, len(keys), 100):
        req = urllib.request.Request(relay.rstrip("/") + "/api/feedback/ack", method="POST",
                                     data=json.dumps({"keys": keys[i:i + 100]}).encode(),
                                     headers={"authorization": f"Bearer {key}", "content-type": "application/json"})
        _open(req)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--relay"); ap.add_argument("--key"); ap.add_argument("--dir")
    ap.add_argument("--no-fit", action="store_true")
    a = ap.parse_args()
    keys: list[str] = []
    if a.dir:
        texts = [open(os.path.join(a.dir, f), encoding="utf-8").read() for f in sorted(os.listdir(a.dir)) if f.endswith(".jsonl")]
    elif a.relay and a.key:
        texts, keys = fetch(a.relay, a.key)
    else:
        ap.error("give --relay and --key, or --dir")
    tries = [t for text in texts for t in parse(text)]
    rep = report(tries)
    print(markdown(rep))
    if not a.no_fit and rep["judged_matches"] >= MIN_JUDGED:
        try:
            import subprocess
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "labelled_matches.json")
                json.dump(labelled(tries), open(path, "w"))
                print("\n```\n" + subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "fit_match_chance.py"), path],
                                                 capture_output=True, text=True, timeout=1800).stdout[-6000:] + "\n```")
        except Exception as e:  # noqa: BLE001 - the report above already stands
            print(f"\n(refit skipped: {type(e).__name__})")
    if keys:
        ack(a.relay, a.key, keys)
        print(f"\nDeleted {len(keys)} processed batches from the relay.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
