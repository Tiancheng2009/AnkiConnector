"""SapBERT matching in the cloud for "find the AnKing cards that match my deck" (no Anki or Qt in this module).

The heavy work runs on the SapBERT service (sapbert_server/), not on the user's computer:

1. Whole-AnKing search (the normal case): the add-on sends only the user's cards. The service holds SapBERT vectors
   of every AnKing note (built once, build_index.py), embeds the cards and compares each with all of AnKing.
   Results are kept only for AnKing notes that are in the user's own AnKing deck.
2. Shortlist (fallback, when the service has no AnKing index, answering 409): the bundled AnKing finder shortlists
   SHORTLIST AnKing notes per card (offline), and their text from the user's AnKing deck goes along to be re-ranked.

Then each card's top RERANK_DEPTH matches go back once more (their AnKing text from the user's own AnKing deck) to be
read pair by pair by the MedCPT cross-encoder (rerank_requests), and every match gets a match chance (match_chance):
the chance, from 0 to 1, that the AnKing card tests the same fact as the user's card. A service without the reranker
(409) gets a SapBERT-only match chance instead. The finder keeps matches by match chance, not by SapBERT's cosine.
The service keeps nothing.

Why a match chance and not a SapBERT cutoff (evidence: hand-judged matches for 368 cards from IIH Exam 2 weeks 4-7
and SFoM Exams 1-2, 3,362 pairs; weights fitted on one set and judged on the other; scripts/fit_match_chance.py):
  - SapBERT was trained to match entity NAMES (synonyms of one concept), not sentences, so cards about the same drug
    or disease score high even when they test a different fact, and a reworded true match can score low. No single
    cosine cutoff separates them: at 0.70, 74% of the IIH cards' true matches were kept but 717 of the 974 matches
    shown were wrong; at 0.65, 89% were kept but 2,047 of 2,355 shown were wrong.
  - Scores mean different things for different cards, so each match is also judged against its own card's best match
    (the gap and rank: a per-query cutoff, as in score-gap / ranked-list-truncation work on dense retrieval).
  - A cross-encoder reads both cards together (retrieve with a bi-encoder, rerank with a cross-encoder); MedCPT's was
    trained on 18M PubMed search pairs.
  - Within the deck, an AnKing note that fits several of the user's cards fits best the card it is mutually closest
    to (card_rank: a hubness correction, as in cross-domain similarity local scaling).
  At the default MIN_SCORE (0.15), judged on cards the weights weren't fitted on: IIH, 471 matches shown instead of
  974, 234 wrong instead of 717, with about as many true matches kept (69% vs 74%) and more cards finding one (136 vs
  134 of 152); SFoM, 293 shown instead of 599, 193 wrong instead of 493 (69 vs 66 of 83 cards). The SapBERT-only match
  chance: IIH 457 shown, 245 wrong, 61% of true matches kept.
"""

from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.request
from typing import Any, Callable

SHORTLIST = 20          # AnKing candidates per card that SapBERT re-ranks (fallback mode)
SEARCH_K = 50           # whole-AnKing mode: matches asked for per card, before dropping notes not in the user's deck
TOP_K = 30              # ranked candidates kept per card (every one above the cutoff can be kept)
MIN_SCORE = 0.15        # match chance for "this AnKing note fits" (see the module docstring for how it was chosen)
RERANK_DEPTH = 10       # each card's best SapBERT matches that the cross-encoder reads (top 10 held 90-92% of the true
                        # matches; reading 20 or 50 found no more at the same number shown)
RERANK_QUERIES = 100    # cards per rerank request: up to 1,000 pairs, ~20 s on one vCPU
KEEP = 30               # AnKing notes kept per card: every match at or above the cutoff, up to this many
TIMEOUT = 120           # seconds; a sleeping cloud container needs time to start
MAX_QUERIES = 100       # cards per request (the service allows 2000): ~15 s each on 2 CPUs, well inside TIMEOUT
MAX_CANDIDATES = 40000


USER_AGENT = "AIConnector-Anki"


class SapbertError(Exception):
    """A message for the user or the AI: the service can't be reached, refused, or answered nonsense."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def build_requests(your_texts: list[str], lexical: list[dict], anking_text: dict[int, str],
                   max_queries: int | None = None) -> list[dict]:
    """The /match request bodies (batched under the service's limits) for the cards and their lexical shortlists.
    lexical = AnKingIndex.match_cards(..., top_k=SHORTLIST) results; anking_text = {AnKing note id: text} for the
    notes present in the user's AnKing deck (others can't be compared or moved, so they're dropped).
    Each body carries "_cards" (which of the user's cards it holds) and "_ids" (candidate index -> note id); both
    are stripped before sending."""
    bodies: list[dict] = []
    cur: dict | None = None
    for i, text in enumerate(your_texts):
        nids = [m["note_id"] for m in lexical[i]["matches"] if m["note_id"] in anking_text]
        if (cur is None or len(cur["queries"]) >= (max_queries or MAX_QUERIES)
                or len(cur["_ids"]) + len(nids) > MAX_CANDIDATES):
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
    """Which AnKing notes each card keeps: EVERY match at or above the cutoff (up to KEEP), best first, so one card can
    match several AnKing cards. min_score = the cutoff (default MIN_SCORE; the Find window lets the user change it)."""
    cutoff = MIN_SCORE if min_score is None else float(min_score)
    best: dict[int, float] = {}
    per, unmatched = [], []
    for i, r in enumerate(results):
        ms = r["matches"]
        if not ms or ms[0]["score"] < cutoff:
            unmatched.append(i)
            per.append([])
            continue
        keep = [m for m in ms if m["score"] >= cutoff][:KEEP]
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


# ---------------------------------------------------------------- match chance

# Logistic regression on the hand-judged pairs (scripts/fit_match_chance.py), one weight per feature:
#   sapbert / medcpt: the pair's score; *_gap: that minus the card's best; rank / medcpt_rank: log(1 + place in the
#   card's list); card_rank_*: log(1 + place of this card among the deck's cards that list this AnKing note).
CHANCE_WEIGHTS = {"sapbert": 6.939, "sapbert_gap": 6.5429, "rank": -0.1656, "medcpt": 0.134, "medcpt_gap": 0.0079,
                  "medcpt_rank": -0.8183, "card_rank_sapbert": -0.546, "card_rank_medcpt": -0.6711}
CHANCE_BIAS = -5.6383
SAPBERT_ONLY_WEIGHTS = {"sapbert": 12.9508, "sapbert_gap": 6.4667, "rank": -0.4892, "card_rank_sapbert": -0.7662}
SAPBERT_ONLY_BIAS = -9.7725
NO_MEDCPT = -12.0       # a pair the cross-encoder couldn't read (no text): scored as clearly not the same fact


def _places(values: list[float]) -> list[int]:
    """Place of each value when sorted best (highest) first, 0-based; ties keep their order."""
    order = sorted(range(len(values)), key=lambda i: -values[i])
    out = [0] * len(values)
    for place, i in enumerate(order):
        out[i] = place
    return out


def chance_features(results: list[dict], use_medcpt: bool) -> list[dict]:
    """Each card's top RERANK_DEPTH matches (copies), each with its match-chance features in "_f" (the names in
    CHANCE_WEIGHTS, or SAPBERT_ONLY_WEIGHTS without the cross-encoder). The SapBERT cosine moves to "sapbert". The card
    ranks compare the cards of this run, so match a whole deck at once. scripts/fit_match_chance.py fits on these."""
    out = [dict(r, matches=[dict(m) for m in r["matches"][:RERANK_DEPTH]]) for r in results]
    for r in out:
        for m in r["matches"]:
            m.setdefault("sapbert", m["score"])
            if use_medcpt and m.get("medcpt") is None:
                m["medcpt"] = NO_MEDCPT
    keys = ("sapbert", "medcpt") if use_medcpt else ("sapbert",)
    by_note: dict[int, list[dict]] = {}
    for r in out:
        for m in r["matches"]:
            by_note.setdefault(m["note_id"], []).append(m)
    card_rank: dict[int, dict[str, int]] = {}
    for ms in by_note.values():
        for key in keys:
            for m, place in zip(ms, _places([float(x[key]) for x in ms])):
                card_rank.setdefault(id(m), {})[key] = place
    for r in out:
        ms = r["matches"]
        if not ms:
            continue
        for key in keys:
            vals = [float(m[key]) for m in ms]
            best, places = max(vals), _places(vals)
            name = "rank" if key == "sapbert" else "medcpt_rank"
            for m, v, place in zip(ms, vals, places):
                f = m.setdefault("_f", {})
                f[key], f[key + "_gap"], f[name] = v, v - best, math.log1p(place)
                f["card_rank_" + key] = math.log1p(card_rank[id(m)][key])
    return out


def match_chance(results: list[dict], use_medcpt: bool) -> list[dict]:
    """Each card's top RERANK_DEPTH matches, with "score" replaced by the match chance (0-1) and sorted by it; the
    SapBERT cosine moves to "sapbert" (and the cross-encoder's score is in "medcpt" when use_medcpt)."""
    w, b = (CHANCE_WEIGHTS, CHANCE_BIAS) if use_medcpt else (SAPBERT_ONLY_WEIGHTS, SAPBERT_ONLY_BIAS)
    out = chance_features(results, use_medcpt)
    for r in out:
        for m in r["matches"]:
            f = m.pop("_f")
            m["score"] = round(1 / (1 + math.exp(-(b + sum(w[name] * f[name] for name in w)))), 3)
        r["matches"].sort(key=lambda m: -m["score"])
    return out


def rerank_requests(your_texts: list[str], results: list[dict], anking_text: dict[int, str]) -> list[dict]:
    """The cross-encoder request bodies: each card with the AnKing text of its top RERANK_DEPTH matches (batched)."""
    bodies = build_requests(your_texts, [{"matches": r["matches"][:RERANK_DEPTH]} for r in results], anking_text,
                            RERANK_QUERIES)
    for b in bodies:
        b["rerank"] = "medcpt"
        b["top_k"] = RERANK_DEPTH
    return [b for b in bodies if any(b["shortlist"])]


def apply_rerank(results: list[dict], bodies: list[dict], responses: list[dict]) -> list[dict]:
    """results with each reranked match's cross-encoder score in "medcpt"."""
    out = [dict(r, matches=[dict(m) for m in r["matches"]]) for r in results]
    for body, resp in zip(bodies, responses):
        rows = resp.get("results") if isinstance(resp, dict) else None
        if not isinstance(rows, list) or len(rows) != len(body["_cards"]):
            raise SapbertError("The SapBERT service sent back an answer that doesn't fit the request.")
        for card, row in zip(body["_cards"], rows):
            got = {}
            for idx, score in row:
                if not isinstance(idx, int) or not 0 <= idx < len(body["_ids"]):
                    raise SapbertError("The SapBERT service sent back an answer that doesn't fit the request.")
                got[body["_ids"][idx]] = float(score)
            for m in out[card]["matches"][:RERANK_DEPTH]:
                if m["note_id"] in got:
                    m["medcpt"] = got[m["note_id"]]
    return out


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
    Then the cross-encoder reads each card's top matches; if the service can't (no reranker, or any error there), the
    match chance comes from SapBERT alone and "rerank_note" says why.
    send(body) posts one request (post() bound to the URL and key; tests pass a stand-in). Safe off Anki's main
    thread: touches nothing but its arguments. progress(done, total) counts requests.
    Returns {"results", "selection", "seconds", "mode", "reranked", "rerank_note"}."""
    start = time.monotonic()
    bodies = search_requests(your_texts)
    n_rerank = -(-len(your_texts) // RERANK_QUERIES)
    total = len(bodies) + n_rerank
    responses: list[dict] = []
    mode = "all"
    try:
        for i, b in enumerate(bodies):
            responses.append(send(b))
            if progress:
                progress(i + 1, total)
        results = apply_search(len(your_texts), bodies, responses, anking_text, systems_of or {})
    except SapbertError as e:
        if e.status != 409:
            raise
        mode = "shortlist"
        lexical = shortlist()
        bodies, responses = build_requests(your_texts, lexical, anking_text), []
        total = len(bodies) + n_rerank
        for i, b in enumerate(bodies):
            responses.append(send(b) if any(b["shortlist"]) else {"results": [[] for _ in b["_cards"]]})
            if progress:
                progress(i + 1, total)
        results = apply(lexical, bodies, responses)
    done = len(bodies)
    reranked, note = False, ""
    rbodies = rerank_requests(your_texts, results, anking_text)
    try:
        rresponses = []
        for b in rbodies:
            rresponses.append(send(b))
            done += 1
            if progress:
                progress(done, total)
        results = apply_rerank(results, rbodies, rresponses)
        reranked = bool(rbodies)
    except SapbertError as e:
        note = "the matching service can't check matches with MedCPT yet" if e.status == 409 else str(e)
    if progress:
        progress(total, total)
    results = match_chance(results, reranked)
    return {"results": results, "selection": select(results), "seconds": round(time.monotonic() - start, 1),
            "mode": mode, "reranked": reranked, "rerank_note": note}


def summary(your_texts: list[str], results: list[dict], selection: dict, anking_text: dict[int, str],
            plain: Callable[[str, int], str], limit: int = 50, offset: int = 0) -> dict[str, Any]:
    """Per-card best AnKing notes for the AI to report (short plain text, paged)."""
    items = []
    for i in range(offset, min(len(results), offset + limit)):
        picks = set(selection["per_card"][i])
        items.append({"your_card": plain(your_texts[i], 160),
                      "best_anking": [{"note_id": m["note_id"], "match_chance": m["score"], "system": m["system"],
                                       "text": plain(anking_text.get(m["note_id"], ""), 160),
                                       "picked": m["note_id"] in picks} for m in results[i]["matches"][:3]]})
    out: dict[str, Any] = {"cards": len(results), "matched": len(results) - len(selection["unmatched"]),
                           "anking_notes_picked": len(selection["note_ids"]), "min_score": MIN_SCORE,
                           "offset": offset, "items": items}
    if offset + limit < len(results):
        out["next_offset"] = offset + limit
    return out
