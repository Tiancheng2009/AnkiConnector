"""SapBERT matching in the cloud for "find the AnKing cards that match my deck" (no Anki or Qt in this module).

The heavy work runs on the SapBERT service (sapbert_server/), not on the user's computer:

1. Whole-AnKing search (the normal case): the add-on sends only the user's cards. The service holds SapBERT vectors
   of every AnKing note (built once, build_index.py), embeds the cards and compares each with all of AnKing.
   Results are kept only for AnKing notes that are in the user's own AnKing deck.
2. Shortlist (fallback, when the service has no AnKing index, answering 409): the bundled AnKing finder shortlists
   SHORTLIST AnKing notes per card (offline), and their text from the user's AnKing deck goes along to be re-ranked.

Either way the ranking becomes the finder's usual results (best AnKing notes per card, with SapBERT scores), saved
to the AnKing match cache, so Check with AI and Move to subdeck work as before. The service keeps nothing.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any, Callable

SHORTLIST = 20          # AnKing candidates per card that SapBERT re-ranks (fallback mode)
SEARCH_K = 30           # whole-AnKing mode: matches asked for per card, before dropping notes not in the user's deck
TOP_K = 5               # ranked candidates kept per card
MIN_SCORE = 0.80        # SapBERT cosine for "this AnKing note fits". From hand-judging 48 matches on 3 real decks
                        # (6,818 cards): ~0/12 same concept at 0.55-0.65, ~2/12 at 0.65-0.75, ~7/12 at 0.75-0.85, ~12/12 above
REL_MARGIN = 0.05       # keep matches within this of the card's best (SapBERT scores sit closer together)
KEEP = 3                # AnKing notes kept per card for the subdeck
TIMEOUT = 120           # seconds; a sleeping cloud container needs time to start
MAX_QUERIES = 100       # cards per request (the service allows 2000): ~15 s each on 2 CPUs, well inside TIMEOUT
MAX_CANDIDATES = 40000


USER_AGENT = "AIConnector-Anki"


class SapbertError(Exception):
    """A message for the user or the AI: the service can't be reached, refused, or answered nonsense."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def build_requests(your_texts: list[str], lexical: list[dict], anking_text: dict[int, str]) -> list[dict]:
    """The /match request bodies (batched under the service's limits) for the cards and their lexical shortlists.
    lexical = AnKingIndex.match_cards(..., top_k=SHORTLIST) results; anking_text = {AnKing note id: text} for the
    notes present in the user's AnKing deck (others can't be compared or moved, so they're dropped).
    Each body carries "_cards" (which of the user's cards it holds) and "_ids" (candidate index -> note id); both
    are stripped before sending."""
    bodies: list[dict] = []
    cur: dict | None = None
    for i, text in enumerate(your_texts):
        nids = [m["note_id"] for m in lexical[i]["matches"] if m["note_id"] in anking_text]
        if cur is None or len(cur["queries"]) >= MAX_QUERIES or len(cur["_ids"]) + len(nids) > MAX_CANDIDATES:
            cur = {"queries": [], "candidates": [], "shortlist": [], "top_k": TOP_K, "_cards": [], "_ids": [],
                   "_pos": {}}
            bodies.append(cur)
        row = []
        for nid in nids:
            if nid not in cur["_pos"]:
                cur["_pos"][nid] = len(cur["_ids"])
                cur["_ids"].append(nid)
                cur["candidates"].append(anking_text[nid])
            row.append(cur["_pos"][nid])
        cur["queries"].append(text)
        cur["shortlist"].append(row)
        cur["_cards"].append(i)
    for b in bodies:
        b.pop("_pos")
    return bodies


def wire(body: dict) -> bytes:
    """What actually goes over the network: the request without its bookkeeping."""
    return json.dumps({k: v for k, v in body.items() if not k.startswith("_")}, ensure_ascii=False).encode()


def apply(lexical: list[dict], bodies: list[dict], responses: list[dict]) -> list[dict]:
    """The finder's results with each card's matches replaced by the SapBERT ranking (best first). Each match keeps
    its system from the lexical finder, and its lexical score as "lexical"; "score" is SapBERT's cosine."""
    out = [dict(r, matches=[]) for r in lexical]
    for body, resp in zip(bodies, responses):
        ranked = resp.get("results") if isinstance(resp, dict) else None
        if not isinstance(ranked, list) or len(ranked) != len(body["_cards"]):
            raise SapbertError("The SapBERT service sent back an answer that doesn't fit the request.")
        for card, row in zip(body["_cards"], ranked):
            info = {m["note_id"]: m for m in lexical[card]["matches"]}
            ms = []
            for idx, score in row:
                if not isinstance(idx, int) or not 0 <= idx < len(body["_ids"]):
                    raise SapbertError("The SapBERT service sent back an answer that doesn't fit the request.")
                nid = body["_ids"][idx]
                lex = info.get(nid, {})
                ms.append({"note_id": nid, "score": round(float(score), 3), "lexical": lex.get("score"),
                           "system": lex.get("system", "Unassigned"), "tagged": lex.get("tagged", False)})
            out[card]["matches"] = ms
            out[card]["ranker"] = "sapbert"
    return out


def select(results: list[dict], min_score: float | None = None) -> dict:
    """Like AnKingIndex.select, with SapBERT's thresholds. min_score = the cutoff (default MIN_SCORE; the Find window
    lets the user change it)."""
    cutoff = MIN_SCORE if min_score is None else float(min_score)
    best: dict[int, float] = {}
    per, unmatched = [], []
    for i, r in enumerate(results):
        ms = r["matches"]
        if not ms or ms[0]["score"] < cutoff:
            unmatched.append(i)
            per.append([])
            continue
        top = ms[0]["score"]
        keep = [m for m in ms if m["score"] >= cutoff and m["score"] >= top - REL_MARGIN][:KEEP]
        per.append([m["note_id"] for m in keep])
        for m in keep:
            best[m["note_id"]] = max(best.get(m["note_id"], -1.0), m["score"])
    return {"note_ids": [n for n, _ in sorted(best.items(), key=lambda x: -x[1])], "scores": best,
            "per_card": per, "unmatched": unmatched}


def post(url: str, key: str, body: dict, timeout: float = TIMEOUT) -> dict:
    """POST one request to <url>/match. Raises SapbertError with a message a person can act on."""
    # Cloudflare (in front of the relay) refuses urllib's default "Python-urllib/x" agent (error 1010), so say who we
    # are, like the rest of the add-on (setup.py, remote.py).
    req = urllib.request.Request(url.rstrip("/") + "/match", data=wire(body), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - https URL from the add-on config
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        try:  # the relay explains itself ("isn't switched on yet", "daily limit reached")
            said = json.loads(e.read() or b"{}").get("message") or ""
        except (ValueError, AttributeError, OSError):
            said = ""
        if e.code in (401, 403):
            raise SapbertError("The SapBERT service refused the add-on (sign-in problem).", e.code) from None
        raise SapbertError(said or f"The SapBERT service answered with an error ({e.code}).", e.code) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SapbertError(f"Couldn't reach the SapBERT service ({getattr(e, 'reason', e)}). "
                           "It needs an internet connection.") from None
    except ValueError:
        raise SapbertError("The SapBERT service sent back something that isn't JSON.") from None


def search_requests(your_texts: list[str]) -> list[dict]:
    """Whole-AnKing mode request bodies: just the user's cards, in batches."""
    return [{"queries": your_texts[i:i + MAX_QUERIES], "search": "anking", "top_k": SEARCH_K,
             "_cards": list(range(i, min(i + MAX_QUERIES, len(your_texts))))}
            for i in range(0, len(your_texts), MAX_QUERIES)]


def apply_search(n_cards: int, bodies: list[dict], responses: list[dict], anking_text: dict[int, str],
                 systems_of: dict[int, str]) -> list[dict]:
    """Whole-AnKing results in the finder's shape, keeping only AnKing notes present in the user's AnKing deck."""
    out = [{"matches": [], "ranker": "sapbert-all"} for _ in range(n_cards)]
    for body, resp in zip(bodies, responses):
        ranked = resp.get("results") if isinstance(resp, dict) else None
        if not isinstance(ranked, list) or len(ranked) != len(body["_cards"]):
            raise SapbertError("The SapBERT service sent back an answer that doesn't fit the request.")
        for card, row in zip(body["_cards"], ranked):
            out[card]["matches"] = [{"note_id": int(nid), "score": round(float(score), 3), "lexical": None,
                                     "system": systems_of.get(int(nid), "Unassigned"), "tagged": False}
                                    for nid, score in row if int(nid) in anking_text][:TOP_K]
    return out


def run(your_texts: list[str], anking_text: dict[int, str], send: Callable[[dict], dict],
        shortlist: Callable[[], list[dict]], systems_of: dict[int, str] | None = None,
        progress: Callable[[int, int], None] | None = None) -> dict:
    """Match the user's cards. Tries whole-AnKing search; if the service has no AnKing index (409), falls back to
    re-ranking the finder's shortlist (shortlist() = AnKingIndex.match_cards(..., top_k=SHORTLIST), only called then).
    send(body) posts one request (post() bound to the URL and key; tests pass a stand-in). Safe off Anki's main
    thread: touches nothing but its arguments. Returns {"results", "selection", "seconds", "mode"}."""
    start = time.monotonic()
    bodies = search_requests(your_texts)
    responses: list[dict] = []
    mode = "all"
    try:
        for i, b in enumerate(bodies):
            responses.append(send(b))
            if progress:
                progress(i + 1, len(bodies))
        results = apply_search(len(your_texts), bodies, responses, anking_text, systems_of or {})
    except SapbertError as e:
        if e.status != 409:
            raise
        mode = "shortlist"
        lexical = shortlist()
        bodies, responses = build_requests(your_texts, lexical, anking_text), []
        for i, b in enumerate(bodies):
            responses.append(send(b) if any(b["shortlist"]) else {"results": [[] for _ in b["_cards"]]})
            if progress:
                progress(i + 1, len(bodies))
        results = apply(lexical, bodies, responses)
    return {"results": results, "selection": select(results), "seconds": round(time.monotonic() - start, 1),
            "mode": mode}


def summary(your_texts: list[str], results: list[dict], selection: dict, anking_text: dict[int, str],
            plain: Callable[[str, int], str], limit: int = 50, offset: int = 0) -> dict[str, Any]:
    """Per-card best AnKing notes for the AI to report (short plain text, paged)."""
    items = []
    for i in range(offset, min(len(results), offset + limit)):
        picks = set(selection["per_card"][i])
        items.append({"your_card": plain(your_texts[i], 160),
                      "best_anking": [{"note_id": m["note_id"], "score": m["score"], "system": m["system"],
                                       "text": plain(anking_text.get(m["note_id"], ""), 160),
                                       "picked": m["note_id"] in picks} for m in results[i]["matches"][:3]]})
    out: dict[str, Any] = {"cards": len(results), "matched": len(results) - len(selection["unmatched"]),
                           "anking_notes_picked": len(selection["note_ids"]), "min_score": MIN_SCORE,
                           "offset": offset, "items": items}
    if offset + limit < len(results):
        out["next_offset"] = offset + limit
    return out
