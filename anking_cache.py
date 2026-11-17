"""The AnKing match cache: what Find matching AnKing cards found, for an optional AI check (no Anki, no Qt).

Find matches writes one cache for the collection: every pair of (your note, matched AnKing note), each side clearly
labelled, with each side's answer (cloze answers or Back field) and the concept check's score when Find had them
(anking_concept.py). The AI assistant connected to Anki (ChatGPT or Claude, through this add-on's MCP tools anking_matches and
anking_matches_prune) reads the pairs from here, judges whether each pair tests the same concept, and removes the
pairs that don't. The Find matching window's Reload button then rebuilds its results from what's left, and Move to
subdeck moves only those AnKing notes. Only plain text goes in (cut to TEXT_CHARS), so reading it costs few tokens.

The cache lives in the add-on's user_files folder (kept across add-on updates) and is tied to one collection file.
"""

from __future__ import annotations

import datetime
import json
import os
from typing import Any

VERSION = 1
TEXT_CHARS = 300
ANSWER_CHARS = 120
FILE_NAME = "anking_matches.json"
PATH: str | None = None   # tests point this somewhere else


def cache_path() -> str:
    if PATH:
        return PATH
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_files", FILE_NAME)


def _side(note: dict) -> dict:
    """One side of a pair: note id, text cut to TEXT_CHARS, and its answer if Find had one."""
    out = {"note_id": int(note["note_id"]), "text": note["text"][:TEXT_CHARS]}
    if note.get("answer"):
        out["answer"] = note["answer"][:ANSWER_CHARS]
    return out


def build(your_deck: str, collection: str, cards: list[dict]) -> dict:
    """cards: [{"your_note": {"note_id", "text", "answer"?}, "anking": [{"note_id", "text", "score", "system",
    "answer"?, "concept_match"?}, ...best first]}]. Each (your note, AnKing note) pair gets a number; every pair
    starts out kept."""
    out_cards, pairs = [], []
    for card in cards:
        ids = []
        for m in card["anking"]:
            pair = len(pairs) + 1
            ids.append(pair)
            item = {"pair": pair, "your_note": _side(card["your_note"]), "anking_note": _side(m),
                    "score": m.get("score"), "system": m.get("system", "")}
            if "concept_match" in m:
                item["concept_match"] = m["concept_match"]
            pairs.append(item)
        if ids:
            out_cards.append({"your_note": _side(card["your_note"]), "pairs": ids})
    return {"version": VERSION, "collection": collection, "your_deck": your_deck,
            "created": datetime.datetime.now().isoformat(timespec="seconds"), "checked": False,
            "cards": out_cards, "pairs": pairs}


def save(cache: dict) -> None:
    path = cache_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False)
    os.replace(tmp, path)


def load(collection: str | None = None) -> dict | None:
    """The cache, or None if there is none (or it's broken, or it belongs to another collection)."""
    try:
        with open(cache_path(), encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(cache, dict) or cache.get("version") != VERSION or not isinstance(cache.get("pairs"), list):
        return None
    if collection is not None and os.path.normcase(str(cache.get("collection"))) != os.path.normcase(collection):
        return None
    return cache


def view(cache: dict, offset: int = 0, limit: int = 50) -> dict:
    """The kept pairs for the AI, grouped by your note so each of your notes' text is sent once. Answers and the
    concept score (0-1, from the offline concept check) are included when Find had them."""
    kept = {p["pair"]: p for p in cache["pairs"]}
    groups = []
    for card in cache["cards"]:
        anking = []
        for i in card["pairs"]:
            if i not in kept:
                continue
            item: dict[str, Any] = {"pair": i, "anking_note": kept[i]["anking_note"]["text"]}
            if kept[i]["anking_note"].get("answer"):
                item["anking_answer"] = kept[i]["anking_note"]["answer"]
            if kept[i].get("concept_match") is not None:
                item["concept_match"] = kept[i]["concept_match"]
            anking.append(item)
        if anking:
            group: dict[str, Any] = {"your_note": card["your_note"]["text"]}
            if card["your_note"].get("answer"):
                group["your_answer"] = card["your_note"]["answer"]
            group["anking_notes"] = anking
            groups.append(group)
    page = groups[offset:offset + limit]
    out: dict[str, Any] = {"your_deck": cache["your_deck"], "checked": bool(cache.get("checked")),
                           "pairs_left": len(kept), "your_notes": len(groups), "offset": offset, "items": page}
    if offset + limit < len(groups):
        out["next_offset"] = offset + limit
    return out


def prune(cache: dict, remove: list[int], done: bool = False) -> dict:
    """Remove pairs (unknown numbers are ignored and reported). done=True marks the check finished."""
    kept = {p["pair"] for p in cache["pairs"]}
    wanted = {int(r) for r in remove}
    cache["pairs"] = [p for p in cache["pairs"] if p["pair"] not in wanted]
    if done:
        cache["checked"] = True
    return {"removed": sorted(wanted & kept), "unknown": sorted(wanted - kept), "pairs_left": len(cache["pairs"]),
            "checked": bool(cache.get("checked"))}


def kept_anking_ids(cache: dict) -> list[int]:
    """The AnKing notes still in the cache, best score first, each once."""
    seen: dict[int, float] = {}
    for p in cache["pairs"]:
        nid = p["anking_note"]["note_id"]
        seen[nid] = max(seen.get(nid, -1.0), float(p.get("score") or 0))
    return [n for n, _ in sorted(seen.items(), key=lambda x: -x[1])]


def rows(cache: dict) -> list[tuple[str, str, str, str, str, str]]:
    """The results table rebuilt from the cache: one row per note of yours that had matches."""
    kept = {p["pair"]: p for p in cache["pairs"]}
    out = []
    for card in cache["cards"]:
        left = [kept[i] for i in card["pairs"] if i in kept]
        if left:
            best = left[0]
            verdict = ("Same concept" if cache.get("checked") else
                       "Checking..." if cache.get("ai_requested") else "Not checked") + f" ({len(left)})"
            answer = "" if best.get("concept_match") is None else f"{float(best['concept_match']):.2f}"
            out.append((card["your_note"]["text"], best["anking_note"]["text"],
                        f"{float(best.get('score') or 0):.2f}", answer, best.get("system", ""), verdict))
        else:
            out.append((card["your_note"]["text"], "No match left after the AI check", "", "", "",
                        "Not the same concept"))
    return out
