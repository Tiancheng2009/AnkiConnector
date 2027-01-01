"""Find matching AnKing cards: what happened on each try, kept so the match chance can be tuned on real use.

Each Find that reaches the Move to subdeck step (or is left/re-run before it) is written as one line to
user_files/anking_feedback.jsonl: for every card the matches the service returned (match chance, SapBERT and MedCPT
scores, rank), the card's text and each AnKing note's text (shortened), whether the match was shown at the cutoffs in
force, and whether it was left ticked (kept) or unticked when the user moved. A ticked match is the closest thing to a
"this is the same fact" label; an unticked one is a wrong match.

Once a week (Sundays, or the first time the window opens after a missed Sunday) the log is sent to the user's own
relay (relay/src/index.js, POST /agent/anking-feedback), in chunks, and the local copy is deleted only after every
chunk is accepted. A Sunday GitHub Action (.github/workflows/anking-weekly-fit.yml, scripts/process_feedback.py)
collects the batches from the relay, reports how precise the matches were and what cutoff would have hit the target,
refits the weights, and deletes the batches. Card text is never committed anywhere.

Pure Python (no Qt), so tests can use it without Anki.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import time
from typing import Any, Callable

FEEDBACK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_files", "anking_feedback.jsonl")
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_files", "anking_feedback_state.json")
TEXT_LIMIT = 600          # characters kept of each card / AnKing note
CHUNK_BYTES = 80_000      # one upload; the relay stores each in one Durable Object value (128 KiB limit)
MAX_LOG_BYTES = 20_000_000  # the oldest tries are dropped past this, so the log can't fill the disk
RESEND_AFTER_DAYS = 7     # a missed Sunday is made up for once the last upload is this old


def _plain(text: str, limit: int = TEXT_LIMIT) -> str:
    text = re.sub(r"<[^>]*>", " ", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def build_record(found: dict, texts: list[str], lookup: dict[int, str], kept: set[int] | None,
                 now: float | None = None) -> dict:
    """One try. found = the results window's found dict (engine, results, selection, cutoffs); kept = the AnKing note
    ids left ticked when Move was clicked, or None when the user left without moving (no judgement made)."""
    shown = {n for per in found.get("selection", {}).get("per_card", []) for n in per}
    cards = []
    for text, r in zip(texts, found.get("results", [])):
        matches = []
        for m in r.get("matches", []):
            nid = m["note_id"]
            row = {"note_id": nid, "chance": m.get("score"), "sapbert": m.get("sapbert"), "medcpt": m.get("medcpt"),
                   "shown": nid in shown, "kept": None if kept is None or nid not in shown else nid in kept,
                   "text": _plain(lookup.get(nid, ""))}
            matches.append({k: v for k, v in row.items() if v is not None or k == "kept"})
        cards.append({"text": _plain(text), "matches": matches})
    return {"v": 1, "t": int(now if now is not None else time.time()), "engine": found.get("engine"),
            "new_cutoff": found.get("min_score"), "subdeck_cutoff": found.get("subdeck_min_score"),
            "judged": kept is not None, "cards": cards}


def append(record: dict, path: str | None = None) -> None:
    """Add one try to the log (the oldest are dropped when it passes MAX_LOG_BYTES)."""
    path = path or FEEDBACK_FILE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, separators=(",", ":"), ensure_ascii=False) + "\n")
    if os.path.getsize(path) > MAX_LOG_BYTES:
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
        sizes = [len(x.encode()) for x in lines]
        size, drop = sum(sizes), 0
        while drop < len(lines) and size > MAX_LOG_BYTES * 0.8:
            size -= sizes[drop]
            drop += 1
        _write_lines(path, lines[drop:])


def _write_lines(path: str, lines: list[str]) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.writelines(lines)
    os.replace(tmp, path)


def chunks(lines: list[str], limit: int = CHUNK_BYTES) -> list[list[str]]:
    """Group log lines into uploads of at most `limit` bytes (a line larger than that is dropped: it can't be sent)."""
    out, cur, size = [], [], 0
    for line in lines:
        n = len(line.encode())
        if n > limit:
            continue
        if cur and size + n > limit:
            out.append(cur); cur, size = [], 0
        cur.append(line); size += n
    if cur:
        out.append(cur)
    return out


def _load_state(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def due(now: float | None = None, state_path: str | None = None, log_path: str | None = None) -> bool:
    """Is a weekly upload due? There must be something to send, and it is a Sunday not yet sent for, or the last
    upload is RESEND_AFTER_DAYS old (a missed Sunday is made up for)."""
    log_path = log_path or FEEDBACK_FILE
    if not os.path.exists(log_path) or os.path.getsize(log_path) == 0:
        return False
    now = time.time() if now is None else now
    last = float(_load_state(state_path or STATE_FILE).get("last_upload") or 0)
    today = datetime.datetime.fromtimestamp(now)
    if today.weekday() == 6 and datetime.datetime.fromtimestamp(last).date() != today.date():
        return True
    return last > 0 and now - last >= RESEND_AFTER_DAYS * 86400


def upload(post: Callable[[str], None], now: float | None = None, state_path: str | None = None,
           log_path: str | None = None) -> int:
    """Send the whole log through post(body) one chunk at a time. The log is emptied (and the date recorded) only
    when every chunk was accepted, so a failure resends everything next time. Returns the chunks sent; post raises
    on failure, which is passed on."""
    log_path = log_path or FEEDBACK_FILE
    with open(log_path, encoding="utf-8") as f:
        lines = [x for x in f.readlines() if x.strip()]
    parts = chunks(lines)
    for part in parts:
        post("".join(part))
    _write_lines(log_path, [])
    state_path = state_path or STATE_FILE
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump({"last_upload": int(time.time() if now is None else now)}, f)
    return len(parts)


def maybe_upload(post: Callable[[str], None], now: float | None = None, state_path: str | None = None,
                 log_path: str | None = None) -> bool:
    """upload() when due(); never raises (feedback must not break the window). True when something was sent."""
    try:
        if not due(now, state_path, log_path):
            return False
        upload(post, now, state_path, log_path)
        return True
    except Exception:  # noqa: BLE001
        return False
