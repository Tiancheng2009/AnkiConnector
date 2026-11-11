"""Copy one card's review history and schedule onto another card, without breaking history, FSRS, sync or undo.

How Anki stores what we copy (checked against Anki 26.9):

- Review history is the `revlog` table: one row per answer (and per manual reschedule / "forget"), keyed by `id`,
  which is the millisecond timestamp of that event. `cid` says which card it belongs to.
- FSRS memory (stability, difficulty) is stored on the card, but it is only a cache: Anki recomputes it from the
  card's revlog and its deck preset's parameters (`col.compute_memory_state`) whenever parameters change. The card
  also caches `desired_retention`, `decay` and `last_review_time` (Check Database back-fills the last from revlog).
- AnkiWeb sync merges revlog rows by id, "insert if new". A changed row (for example a new `cid`) or a deleted row
  never reaches other devices.
- Anki has no API that adds revlog rows to an existing card (.apkg import only brings history for cards it creates),
  so rows are written with SQL. Any SQL write from Python clears Anki's whole undo queue.

Why the existing add-ons go wrong, and what this module does instead:

- Moving history (`UPDATE revlog SET cid`, or swapping card ids) looks right on this computer, but other devices
  keep the history on the old card forever. -> Rows are copied as NEW rows (fresh ids, usn -1), which sync.
- New ids shifted by whole offsets (+1..+128 ms, +1 per collision, ...) can collide or, rarely, cross into another
  second/day, and retries can duplicate history. -> Each new id stays in the same second as the original (so the
  same day for FSRS), the order is kept, collisions are checked up front, and a card that already has history is
  never a target, so running twice can't duplicate anything.
- Copying `cards.data` verbatim, or not at all, leaves FSRS memory that doesn't match the new card's history or
  preset. -> After copying, the target's memory is what Anki's own FSRS computes from that history with the
  target's preset (exactly what Anki's next recompute would give), so nothing jumps later.
- Raw SQL silently wipes undo, and a later API change would leave a single undo step that reverts only half the
  transfer. -> A backup is made first, the person is asked first (in tools.py), every write is checked, any
  failure rolls back, and the undo queue is left empty so Edit > Undo can't half-revert a transfer.
"""

from __future__ import annotations

import contextlib
from typing import Any

MAX_PAIRS = 1000
LEARNING_DUE_CUTOFF = 1_000_000_000  # learning cards are due at a unix time; day-learning/review cards at a day number
REVLOG_COLS = "id, cid, usn, ease, ivl, lastIvl, factor, time, type"
COPIED_FIELDS = ("type", "due", "ivl", "factor", "reps", "lapses", "left", "custom_data", "last_review_time")


class TransferError(Exception):
    pass


def _get(col, cid: Any):
    try:
        return col.get_card(int(cid))
    except Exception as e:  # noqa: BLE001
        raise TransferError(f"Card not found: {cid}") from e


def _revlog(col, cid: int) -> list[list]:
    return [list(r) for r in col.db.all(f"select {REVLOG_COLS} from revlog where cid = ? order by id", cid)]


def _natural_queue(card) -> int:
    """The queue a card's type implies, ignoring suspended/buried."""
    if card.type == 0:
        return 0
    if card.type == 2:
        return 2
    return 1 if card.due >= LEARNING_DUE_CUTOFF else 3


def _fsrs_on(col) -> bool:
    with contextlib.suppress(Exception):
        return bool(col.get_config("fsrs", False))
    return False


def _pairs(a: dict) -> list[tuple[int, int]]:
    raw = a.get("pairs")
    if not isinstance(raw, list) or not raw:
        raise TransferError("pairs must be a non-empty list of {from_card, to_card}.")
    if len(raw) > MAX_PAIRS:
        raise TransferError(f"At most {MAX_PAIRS} pairs per call.")
    out = []
    for p in raw:
        if not isinstance(p, dict) or "from_card" not in p or "to_card" not in p:
            raise TransferError("Each pair needs from_card and to_card (card ids).")
        try:
            out.append((int(p["from_card"]), int(p["to_card"])))
        except (TypeError, ValueError) as e:
            raise TransferError(f"Card ids must be integers: {p}") from e
    return out


def plan(col, a: dict) -> list[dict]:
    """Check every pair and work out every new revlog id. Changes nothing; raises TransferError on any problem,
    so either all pairs are transferred or none are."""
    pairs = _pairs(a)
    seen: dict[int, str] = {}
    for src, dst in pairs:
        if src == dst:
            raise TransferError(f"Card {src} can't be transferred onto itself.")
        for cid, role in ((src, "source"), (dst, "target")):
            if cid in seen:
                raise TransferError(f"Card {cid} is in more than one pair (as {seen[cid]} and {role}). "
                                    "Each card may appear once.")
            seen[cid] = role

    taken: set[int] = set()
    out = []
    for src, dst in pairs:
        s, t = _get(col, src), _get(col, dst)
        for card, role in ((s, "source"), (t, "target")):
            if card.odid:
                raise TransferError(f"The {role} card {card.id} is in a filtered deck. Empty that filtered deck "
                                    "first, so its real schedule is in place.")
        rows = _revlog(col, src)
        if not rows:
            raise TransferError(f"The source card {src} has no review history to transfer.")
        if col.db.scalar("select count() from revlog where cid = ?", dst):
            raise TransferError(f"The target card {dst} already has review history of its own. Merging two "
                                "histories would give FSRS a history that never happened, so it is refused.")
        if t.type != 0 or t.reps:
            raise TransferError(f"The target card {dst} has already been studied; only new cards can receive "
                                "history.")
        new_rows, prev = [], 0
        for row in rows:
            rid = row[0]
            second_end = (rid // 1000) * 1000 + 999
            cand = max(rid, prev + 1)
            while cand <= second_end and (cand in taken or col.db.scalar("select 1 from revlog where id = ?", cand)):
                cand += 1
            if cand > second_end:
                raise TransferError(f"No free review-log id in the same second as review {rid} of card {src}. "
                                    "Nothing was changed.")
            taken.add(cand)
            prev = cand
            new_rows.append([cand, dst, -1] + row[3:])
        out.append({"source": s, "target": t, "rows": rows, "new_rows": new_rows})
    return out


def summary(col, steps: list[dict]) -> list[dict]:
    from . import tools  # card formatting lives there

    return [{"from_card": st["source"].id, "to_card": st["target"].id, "reviews": len(st["rows"]),
             "source": tools._card_dict(col, st["source"]), "target_now": tools._card_dict(col, st["target"])}
            for st in steps]


def _same_history(src_rows: list[list], dst_rows: list[list]) -> bool:
    if len(src_rows) != len(dst_rows):
        return False
    return all(d[0] // 1000 == s[0] // 1000 and d[3:] == s[3:] for s, d in zip(src_rows, dst_rows))


def apply(col, steps: list[dict], source_after: str = "keep") -> list[dict]:
    """Do the transfer planned by plan(). On any failure everything is put back and TransferError is raised."""
    if source_after not in ("keep", "suspend"):
        raise TransferError("source_after must be 'keep' or 'suspend'.")
    fsrs = _fsrs_on(col)
    before = {st["target"].id: col.get_card(st["target"].id) for st in steps}
    before.update({st["source"].id: col.get_card(st["source"].id) for st in steps})
    inserted: list[int] = []
    try:
        # 1. History: new rows, same order, same second as each original, usn -1 so a normal sync uploads them.
        for st in steps:
            for row in st["new_rows"]:
                col.db.execute(f"insert into revlog ({REVLOG_COLS}) values (?,?,?,?,?,?,?,?,?)", *row)
                inserted.append(row[0])
        # 2. Schedule: the source's, through Anki's API (sets mtime and usn, so it syncs). The target keeps its own
        #    deck, flag, position and suspended/buried state.
        targets = []
        for st in steps:
            s, t = st["source"], col.get_card(st["target"].id)
            for f in COPIED_FIELDS:
                setattr(t, f, getattr(s, f))
            t.queue = t.queue if t.queue < 0 else _natural_queue(s)
            t.memory_state, t.desired_retention, t.decay = s.memory_state, s.desired_retention, s.decay
            targets.append(t)
        col.update_cards(targets)
        # 3. FSRS: what Anki's own FSRS computes from the copied history with the target's preset.
        if fsrs:
            from anki.cards_pb2 import FsrsMemoryState

            for t in targets:
                m = col.compute_memory_state(t.id)
                if m.stability is not None and m.difficulty is not None:
                    t.memory_state = FsrsMemoryState(stability=m.stability, difficulty=m.difficulty)
                    t.desired_retention, t.decay = m.desired_retention, m.decay
            col.update_cards(targets)
        if source_after == "suspend":
            sources = [col.get_card(st["source"].id) for st in steps]
            for s in sources:
                s.queue = -1
            col.update_cards(sources)
        # 4. Check every pair before calling it done.
        report = []
        for st in steps:
            s, t = st["source"], col.get_card(st["target"].id)
            if not _same_history(st["rows"], _revlog(col, t.id)):
                raise TransferError(f"The copied history of card {t.id} didn't match its source.")
            if _revlog(col, s.id) != st["rows"]:
                raise TransferError(f"The source card {s.id}'s history changed during the transfer.")
            for f in COPIED_FIELDS:
                if getattr(t, f) != getattr(s, f):
                    raise TransferError(f"Card {t.id}: '{f}' wasn't copied.")
            entry = {"from_card": s.id, "to_card": t.id, "reviews_copied": len(st["rows"]),
                     "due": t.due, "interval_days": t.ivl, "reps": t.reps, "lapses": t.lapses}
            if fsrs:
                m = col.compute_memory_state(t.id)
                stored = t.memory_state
                if m.stability is not None and stored is not None and (
                        abs(stored.stability - m.stability) > 1e-3 * max(1.0, m.stability)
                        or abs(stored.difficulty - m.difficulty) > 1e-3):
                    raise TransferError(f"Card {t.id}'s FSRS memory doesn't match its history.")
                if stored is not None:
                    entry["stability"] = round(stored.stability, 3)
                    entry["difficulty"] = round(stored.difficulty, 3)
                if s.memory_state is not None:
                    entry["source_stability"] = round(s.memory_state.stability, 3)
                    entry["source_difficulty"] = round(s.memory_state.difficulty, 3)
            report.append(entry)
    except Exception as e:
        _rollback(col, inserted, before)
        if isinstance(e, TransferError):
            raise TransferError(f"{e} Everything was put back; nothing was changed.") from e
        raise TransferError(f"The transfer failed ({e}). Everything was put back; nothing was changed.") from e
    _clear_undo(col)
    return report


def _rollback(col, inserted: list[int], before: dict) -> None:
    # The rows were never synced (usn -1, same session), so deleting them is safe.
    for i in range(0, len(inserted), 500):
        with contextlib.suppress(Exception):
            col.db.execute(f"delete from revlog where id in ({','.join(str(int(r)) for r in inserted[i:i + 500])})")
    with contextlib.suppress(Exception):
        col.update_cards(list(before.values()))
    _clear_undo(col)


def _clear_undo(col) -> None:
    """The history rows were written with SQL, which Anki's undo can't reverse; any SQL write empties the undo
    queue. Do one last (no-op) write so the card changes made through the API after it can't be undone on their
    own, which would leave history on a card whose schedule says it was never studied."""
    with contextlib.suppress(Exception):
        col.db.execute("update cards set usn = usn where 0")
