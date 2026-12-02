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

Between the search and the cross-encoder, the tag search (tag_candidates) looks for AnKing notes the search missed,
using AnKing's own tags and systems (from the user's AnKing deck; nothing extra is sent but those notes' text). The
first search shows which tags (and the tags above them) and systems the deck's best hits sit under, more than chance
would put them there, and which ones each card's own best hits share. Within those, every AnKing note is checked
against each card for shared rare words (a drug name counts, "patient" doesn't), and the best TAG_CANDIDATES per card
are scored by SapBERT like any other candidate; each card's best TAG_SLOTS of them are always read by the
cross-encoder. So a note whose whole-card embedding SapBERT didn't rank (the drug name drowned by the rest of the
card), or that sits under another note id in the service's index, can still get a match chance. Nothing is assumed
about how AnKing names its tags.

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
import re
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
TAG_CANDIDATES = 20     # extra AnKing notes per card found through AnKing's tags (scored by SapBERT, server top_k <= 50)
TAG_GROUP_MAX = 4000    # a tag on more AnKing notes than this (a deck root, "#Sketchy") says nothing about a topic
TAG_DECK_HITS = 3       # each card's best search hits whose tags count towards the deck's tags
TAG_LIFT = 3.0          # a deck tag: on this many times more of the deck's cards' hits than its share of AnKing
TAG_NEIGHBOURS = 5      # a card's best search hits whose shared tags count as relevant to that card
TAG_WORD_SHARE = 0.02   # a word on more than this share of AnKing notes is too common to point at a topic
TAG_WORD_MIN_DF = 20    # ... but never fewer than this many notes (small AnKing decks)
TAG_SLOTS = 3           # of each card's RERANK_DEPTH places for the cross-encoder, kept for its best tag-found notes
TAG_QUERIES = 50        # cards per tag-search request (up to 1,000 AnKing texts to embed)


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


# ---------------------------------------------------------------- the daily notes limit (through the relay)
# SapBERT is a shared, paid service: the relay lets each AnkiWeb account match 400 different notes a day (UTC; the
# number is set on the relay, relay/src/index.js). The add-on's requests go to <api>/a/<account hash>/match|parse, and
# a note counts once a day however often it's sent. note_hash is how the relay recognises a note: the same hash of the
# card text it sends, so quota() can say up front how many of a deck's notes would be new today.

def account_id(username: str) -> str:
    """What the relay is told about the AnkiWeb account: a hash of its name (never the name itself), or "" when Anki
    isn't signed in to AnkiWeb."""
    import hashlib

    name = (username or "").strip().lower()
    return hashlib.sha256(("aiconnector-anki-account:" + name).encode()).hexdigest() if name else ""


def note_hash(text: str) -> str:
    """The relay's name for a card text: the first 16 hex characters of its SHA-256 (relay/src/index.js)."""
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def no_account_error() -> SapbertError:
    return SapbertError("Sign in to AnkiWeb in Anki (Tools > Preferences > Syncing) to use cloud matching: "
                        "notes are counted per AnkiWeb account.", 400)


def quota(base: str, secret: str, texts: list[str] | None = None, timeout: float = 30) -> dict:
    """Today's notes for the account in base (<api>/a/<account>): {"used", "limit", "left", "resets", "new" (how many
    of texts it hasn't matched today), "pool"?: {"used", "limit", "left"}}."""
    hashes = sorted({note_hash(t) for t in texts or [] if t})
    req = urllib.request.Request(base.rstrip("/") + "/quota", data=json.dumps({"notes": hashes}).encode(),
                                 method="POST", headers={"Content-Type": "application/json", "User-Agent": USER_AGENT,
                                                         "Authorization": f"Bearer {secret}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - https URL from the add-on config
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        try:
            said = json.loads(e.read() or b"{}").get("message") or ""
        except (ValueError, AttributeError, OSError):
            said = ""
        raise SapbertError(said or f"The relay answered with an error ({e.code}).", e.code) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SapbertError(f"Couldn't reach the relay ({getattr(e, 'reason', e)}).") from None
    except ValueError:
        raise SapbertError("The relay sent back something that isn't JSON.") from None


def local_time(iso: str) -> str:
    """"2026-12-03T00:00:00.000Z" -> "6:00 PM" in this computer's time zone ("" if it can't be read)."""
    from datetime import datetime

    try:
        t = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()
    except (ValueError, AttributeError):
        return ""
    return t.strftime("%I:%M %p").lstrip("0")


def quota_text(info: dict | None) -> str:
    """One line for the window: "Cloud matching: 320 of 400 notes left today for your AnkiWeb account (...)." """
    if not info or "limit" not in info:
        return ""
    when = local_time(str(info.get("resets") or ""))
    text = (f"Cloud matching: {info.get('left', 0):,} of {info['limit']:,} notes left today for your AnkiWeb account"
            f"{f' (back at {when})' if when else ''}. A note counts once a day, however often you match it.")
    pool = info.get("pool")
    if isinstance(pool, dict) and pool.get("limit"):
        text += f" Shared by everyone today: {pool.get('left', 0):,} of {pool['limit']:,} left."
    return text


def too_many(info: dict, n_cards: int) -> str:
    """Why a deck can't be matched in the cloud today, or "" when it can: its notes new today are more than are left."""
    new, left = int(info.get("new") or 0), int(info.get("left") or 0)
    if new <= left:
        return ""
    when = local_time(str(info.get("resets") or ""))
    return (f"This deck has {new:,} notes not matched today, and your AnkiWeb account has {left:,} of its "
            f"{info.get('limit', 0):,} left for today{f' (back at {when})' if when else ''}. "
            "Pick a smaller deck, or match it then.") if n_cards else ""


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


# ---------------------------------------------------------------- tag search

_WORD = re.compile(r"[a-z0-9]+")
_CLOZE = re.compile(r"\{\{c\d+::(.*?)(?:::[^}]*)?\}\}", re.S)
_HTML = re.compile(r"<[^>]+>|&[a-z#0-9]+;", re.I)


def _words(text: str) -> set[str]:
    """A card's words, lower case, without HTML and cloze markup (the cloze answer kept); 3+ characters."""
    return {w for w in _WORD.findall(_HTML.sub(" ", _CLOZE.sub(r" \1 ", text)).lower()) if len(w) >= 3}


def tag_paths(tag: str) -> list[str]:
    """A tag and each tag above it: "A::B::C" -> ["A", "A::B", "A::B::C"], so notes on sibling topics share the parent."""
    parts = tag.split("::")
    return ["::".join(parts[:i]) for i in range(1, len(parts) + 1)]


def _note_groups(anking_tags: dict[int, list[str]], systems_of: dict[int, str]) -> dict[str, set[int]]:
    """{group: its AnKing notes}: every tag path (tag_paths) and every AnKing system ("system:<name>"), without the
    ones on more than TAG_GROUP_MAX notes (deck roots like "#AK_Step1_v12" say nothing about a topic)."""
    groups: dict[str, set[int]] = {}
    for nid, tags in anking_tags.items():
        for path in {p for t in tags for p in tag_paths(t)}:
            groups.setdefault(path, set()).add(nid)
    for nid, system in systems_of.items():
        if system and system != "Unassigned":
            groups.setdefault("system:" + system, set()).add(nid)
    return {g: v for g, v in groups.items() if len(v) <= TAG_GROUP_MAX}


def relevant_groups(results: list[dict], groups: dict[str, set[int]], n_notes: int) -> tuple[dict[str, float], list[dict[str, float]]]:
    """Which tags and systems the user's cards are about, from the first search: (for the whole deck, per card), each
    {group: weight}. Deck: a group carried by the TAG_DECK_HITS best hits of at least two cards and of at least
    TAG_LIFT times more of the deck's cards than its share of AnKing. Card: a group at least two of the card's
    TAG_NEIGHBOURS best hits share. Weight = how specific the group is, log(N / its notes) / log(N), 0-1."""
    member: dict[int, list[str]] = {}
    for g, notes in groups.items():
        for n in notes:
            member.setdefault(n, []).append(g)
    total = max(n_notes, 2)
    spec = lambda g: math.log(total / len(groups[g])) / math.log(total)  # noqa: E731
    deck_count: dict[str, int] = {}
    per_card = []
    for r in results:
        seen_deck = {g for m in r["matches"][:TAG_DECK_HITS] for g in member.get(m["note_id"], ())}
        for g in seen_deck:
            deck_count[g] = deck_count.get(g, 0) + 1
        shared: dict[str, int] = {}
        for m in r["matches"][:TAG_NEIGHBOURS]:
            for g in member.get(m["note_id"], ()):
                shared[g] = shared.get(g, 0) + 1
        per_card.append({g: spec(g) for g, k in shared.items() if k >= 2})
    n_cards = max(1, sum(1 for r in results if r["matches"]))
    deck = {g: spec(g) for g, k in deck_count.items()
            if k >= 2 and (k / n_cards) >= TAG_LIFT * len(groups[g]) / total}
    return deck, per_card


def tag_candidates(your_texts: list[str], results: list[dict], anking_tags: dict[int, list[str]],
                   anking_text: dict[int, str], systems_of: dict[int, str] | None = None) -> list[list[int]]:
    """Per card, up to TAG_CANDIDATES AnKing notes (in the user's AnKing deck) that its search results don't hold yet:
    notes under the tags and systems the deck (or that card's best hits) are about (relevant_groups) that share the
    card's rarer words. Ranked by those words (each weighted log(N / AnKing notes using it), so a drug or disease name
    counts far more than "patient"), then by how specific the shared tags are. Nothing is assumed about how AnKing
    names its tags: only which tags the user's own matches sit under."""
    systems_of = {n: s for n, s in (systems_of or {}).items() if n in anking_text}
    groups = _note_groups({n: t for n, t in anking_tags.items() if n in anking_text}, systems_of)
    total = max(len(anking_text), 2)
    deck, per_card = relevant_groups(results, groups, total)
    posting: dict[str, list[int]] = {}
    for nid, text in anking_text.items():
        for w in _words(text):
            posting.setdefault(w, []).append(nid)
    rare_cap = max(TAG_WORD_MIN_DF, int(total * TAG_WORD_SHARE))
    out = []
    deck_scope: dict[int, float] = {}
    for g, w in deck.items():
        for n in groups[g]:
            deck_scope[n] = deck_scope.get(n, 0.0) + w
    for text, r, mine in zip(your_texts, results, per_card):
        extra = {g: w for g, w in mine.items() if g not in deck}
        scope = dict(deck_scope) if extra else deck_scope
        for g, w in extra.items():
            for n in groups[g]:
                scope[n] = scope.get(n, 0.0) + w
        have = {m["note_id"] for m in r["matches"]}
        lexical: dict[int, float] = {}
        for w in _words(text):
            notes = posting.get(w, ())
            if not notes or len(notes) > rare_cap:
                continue
            idf = math.log(total / len(notes))
            for n in notes:
                if n in scope and n not in have:
                    lexical[n] = lexical.get(n, 0.0) + idf
        ranked = sorted(lexical, key=lambda n: (-lexical[n], -scope[n], n))
        out.append(ranked[:TAG_CANDIDATES])
    return out


def tag_requests(your_texts: list[str], candidates: list[list[int]], anking_text: dict[int, str]) -> list[dict]:
    """The SapBERT request bodies that score each card against its tag-found notes (cards with none are left out)."""
    keep = [i for i, c in enumerate(candidates) if c]
    bodies = build_requests([your_texts[i] for i in keep], [{"matches": [{"note_id": n} for n in candidates[i]]}
                                                            for i in keep], anking_text, TAG_QUERIES)
    for b in bodies:
        b["_cards"] = [keep[j] for j in b["_cards"]]
        b["top_k"] = TAG_CANDIDATES
    return bodies


def apply_tags(results: list[dict], bodies: list[dict], responses: list[dict],
               systems_of: dict[int, str] | None = None) -> list[dict]:
    """results with each card's tag-found notes added (SapBERT cosine in "score", "found_by": "tags"), best first,
    and its best TAG_SLOTS tag-found notes moved into its top RERANK_DEPTH so the cross-encoder reads them."""
    systems_of = systems_of or {}
    out = [dict(r, matches=list(r["matches"])) for r in results]
    for body, resp in zip(bodies, responses):
        rows = resp.get("results") if isinstance(resp, dict) else None
        if not isinstance(rows, list) or len(rows) != len(body["_cards"]):
            raise SapbertError("The SapBERT service sent back an answer that doesn't fit the request.")
        for card, row in zip(body["_cards"], rows):
            have = {m["note_id"] for m in out[card]["matches"]}
            for idx, score in row:
                if not isinstance(idx, int) or not 0 <= idx < len(body["_ids"]):
                    raise SapbertError("The SapBERT service sent back an answer that doesn't fit the request.")
                nid = body["_ids"][idx]
                if nid not in have:
                    have.add(nid)
                    out[card]["matches"].append({"note_id": nid, "score": round(float(score), 3), "lexical": None,
                                                 "system": systems_of.get(nid, "Unassigned"), "tagged": False,
                                                 "found_by": "tags"})
    for r in out:
        merged = sorted(r["matches"], key=lambda m: -m["score"])
        promote = [m for m in merged if m.get("found_by") == "tags"][:TAG_SLOTS]
        ids = {id(m) for m in promote}
        rest = [m for m in merged if id(m) not in ids]
        cut = max(0, RERANK_DEPTH - len(promote))
        r["matches"] = sorted(rest[:cut] + promote, key=lambda m: -m["score"]) + rest[cut:]
    return out


def run(your_texts: list[str], anking_text: dict[int, str], send: Callable[[dict], dict],
        shortlist: Callable[[], list[dict]], systems_of: dict[int, str] | None = None,
        progress: Callable[[int, int], None] | None = None,
        anking_tags: dict[int, list[str]] | None = None) -> dict:
    """Match the user's cards. Tries whole-AnKing search; if the service has no AnKing index (409), falls back to
    re-ranking the finder's shortlist (shortlist() = AnKingIndex.match_cards(..., top_k=SHORTLIST), only called then).
    With anking_tags ({AnKing note id: its tags}, from the user's AnKing deck), the tag search then adds the notes
    AnKing's tags point at (tag_candidates; "tag_note" says why if that failed, and the search results are kept).
    Then the cross-encoder reads each card's top matches; if the service can't (no reranker, or any error there), the
    match chance comes from SapBERT alone and "rerank_note" says why.
    send(body) posts one request (post() bound to the URL and key; tests pass a stand-in). Safe off Anki's main
    thread: touches nothing but its arguments. progress(done, total) counts requests.
    Returns {"results", "selection", "seconds", "mode", "reranked", "rerank_note", "tag_found", "tag_note"}
    (tag_found = matches the tag search added that made it into each card's results)."""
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
    tag_note = ""
    if anking_tags:
        try:
            tbodies = tag_requests(your_texts, tag_candidates(your_texts, results, anking_tags, anking_text,
                                                              systems_of), anking_text)
            total += len(tbodies)
            tresponses = []
            for b in tbodies:
                tresponses.append(send(b))
                done += 1
                if progress:
                    progress(done, total)
            results = apply_tags(results, tbodies, tresponses, systems_of)
        except SapbertError as e:
            tag_note = str(e)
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
    selection = select(results)
    picked = [set(p) for p in selection["per_card"]]
    tag_found = sum(1 for r, p in zip(results, picked) for m in r["matches"]
                    if m.get("found_by") == "tags" and m["note_id"] in p)
    return {"results": results, "selection": selection, "seconds": round(time.monotonic() - start, 1),
            "mode": mode, "reranked": reranked, "rerank_note": note, "tag_found": tag_found, "tag_note": tag_note}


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
