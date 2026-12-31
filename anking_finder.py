"""AIConnector > Find matching AnKing cards...: pick one of your own decks (not the AnKing deck), and the bundled AnKing Step 1 v12 matcher (anking_bundle/) finds the notes in your AnKing deck
(always the one downloaded as "AnKing Step Deck", "AnKingMed" or "AnKing") that best fit each of your cards, and which AnKing systems fit the deck as a whole.

Default: Find matches sends the deck's card text to SapBERT in the cloud (sapbert_client.py, through the relay), which
compares each card with ALL of AnKing; the MedCPT cross-encoder there then reads each card together with its top
AnKing matches, and every match gets a match chance (0-1: the chance the AnKing card tests the same fact; see
sapbert_client.py for how it was chosen). Before the cross-encoder, a tag search adds AnKing notes the whole-AnKing search
missed: it works out which AnKing tags and systems your deck's matches sit under (from your own AnKing deck's tags),
and checks every AnKing note under them against each card for shared rare words such as a drug name; the headline says
how many kept matches only the tag search found. There is no switch for it:
SapBERT is always used when sapbert_url is set (the default), and the AIConnector menu item is only clickable while
the computer can reach the service (setup.py); offline it isn't in the menu at all. Matches are kept from a match chance
of NEW_CUTOFF (0.15), as many per card as reach it (no top-3 limit); matches already in another AnKing subdeck are shown
too (from SUBDECK_CUTOFF, 0.50, when that is lower than NEW_CUTOFF). The folded-away Advanced section
changes both cutoffs (for that window only; the results update at once, without asking SapBERT again).
If SapBERT can't be reached, Find matches says so and matches offline instead:

Works fully offline: Find matches runs in two passes on the bundled data (no network) and never changes the
collection:
  1. the bundled index finds up to CANDIDATES AnKing notes on the same topic as each of your cards (keywords and
     lexicon entities across the whole card);
  2. the concept check (anking_concept.py) scores each pair with two medical text-embedding models (PubMedBERT and
     SapBERT, static, bundled) plus the index score, drops pairs that test something else, and keeps the best TOP_K
     per card (2). Without the embedding files it falls back to the index alone.
"Cram picks" (shows up with the results) is for a first-year cramming a deck: one click selects each card's single
surest AnKing match (online: match chance CRAM_MIN_CHANCE or more; offline: the best concept match) and unselects the
rest, so the fewest AnKing cards stand in for yours; cards with no sure match are left as they are (cram_picks).
"Move to subdeck" (shows up once Find matches has been clicked) can move the matches straight away, so AnKing
subdecks can be made with no internet. It asks first and is one Edit > Undo step, and moves the matched AnKing cards
into a new subdeck of the AnKing deck with the same name as your deck: matches for "Pharm" go to
"AnKing Step Deck::Pharm". Only cards sitting directly in the AnKing deck move; a card already in a subdeck under it
(for example moved there for another of your decks that overlaps) stays where it is.
A card with several AnKing matches gets one table row per match (its text only on the first row, the rest blank
and shaded), so every row stands for exactly one AnKing note. An AnKing note that matches 2 or more of your notes
shows on a row under each. There are no checkboxes: the table is clicked. Nothing starts selected. Clicking an AnKing
match selects it for Move to subdeck and colours its cells green, or purple when that AnKing note matches 2 or more of
your notes (then it turns purple on every row it shows on, since it is one note); clicking again unselects it. A match
that can't move (not in your AnKing deck) can't be selected. Selecting only marks the match: nothing moves until
"Move to subdeck" is clicked, which then moves the selected matches
(out of their subdeck too) into the target subdeck.
The same click also changes the suspensions of the notes of yours you clicked, and only those: a note of yours with
an AnKing match you selected (it ends up in the target subdeck) is suspended, since AnKing covers it. Every other card
keeps the state it has now: a match you didn't select, one hidden because it is already in the subdeck, or a card with
no match never suspends or unsuspends anything. Only cards in the picked deck change, only cards whose state differs
are touched, unsuspending never releases a buried card, and answering No changes nothing.
To keep studying one of your notes even though it has a match, click it (its Your card cell turns green): Move to
subdeck then never suspends it, and unsuspends its cards if they are suspended. The green notes are remembered
per collection (note ids only, user_files/anking_keep_unsuspended.json) for later moves until clicked again.
Before moving it saves which deck each of those cards is in, and which of your cards it suspends or unsuspends (ids only, one small file in user_files that the next move
replaces), so AIConnector > Revert last AnKing subdeck move can put the most recent move back even after other edits.

The pure helpers (no Qt) are at the top so tests can use them without Anki's GUI.
"""

from __future__ import annotations

import collections
import os
import re
import threading
from typing import Any, Callable

from . import anking_concept, anking_embed, anking_feedback

BUNDLE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "anking_bundle")
INDEX_FILE = os.path.join(BUNDLE_DIR, "anking_index.bin.gz")
# The AnKing deck is always downloaded under one of these top-level names; matches always resolve into it.
ANKING_DECK_NAMES = ("AnKing Step Deck", "AnKingMed", "AnKing")
# Offline settings, from first-year test decks judged card by card (reports/anking-cram-eval.md): every one of the index's
# top CANDIDATES goes to the concept check, whatever its index score (a floor of 0.35 within 0.25 of the best kept true
# matches such as digoxin -> Na+/K+ ATPase from ever being checked), and the best TOP_K per card are kept.
MIN_SCORE = 0.0    # lowest index score handed to the concept check (the concept check does the filtering)
CANDIDATES = 8     # AnKing notes the index pass hands to the concept check per card of yours
CANDIDATE_MARGIN = 1.0  # ... within this much of that card's best index score (1.0: no margin)
TOP_K = 2          # AnKing notes kept per card of yours, after the concept check
UNSCORED_MIN = 0.35  # a candidate the concept check can't score (no AnKing text, or no model files) needs this index score
TEXT_FIELDS = ("text", "front", "question")  # preferred field names, else the first two fields
UNDO_LABEL = "Move matched AnKing cards"
ask_move: Callable[[str], bool] | None = None    # confirmation prompt; set by show_window (tests replace it)

_index: Any = None
_index_lock = threading.Lock()


# ---------------------------------------------------------------- pure helpers (no Anki needed)

def is_anking_deck(name: str) -> bool:
    """True for the AnKing deck (any of ANKING_DECK_NAMES, any letter case) and its subdecks."""
    top = name.split("::", 1)[0].strip().casefold()
    return top in {n.casefold() for n in ANKING_DECK_NAMES}


def anking_decks(names: list[str]) -> list[str]:
    """The AnKing deck(s) present in the collection: the top-level decks named like ANKING_DECK_NAMES."""
    return sorted(n for n in names if "::" not in n and is_anking_deck(n))


def deck_choices(names: list[str]) -> list[str]:
    """The decks to offer: every deck that isn't an AnKing deck, sorted like Anki's deck list."""
    return sorted((n for n in names if not is_anking_deck(n)), key=lambda n: n.lower().split("::"))


def deck_tree(names: list[str]) -> list[dict]:
    """Nest deck names the way Anki's deck list does: one node per "::" level, each
    {"label": last part, "name": full name, "pickable": whether it's one of names, "children": [...]}.
    A parent missing from names (e.g. an AnKing parent left out of the picker) is still shown, but not pickable."""
    picks = set(names)
    roots: list[dict] = []
    nodes: dict[str, dict] = {}
    for full in sorted(names, key=lambda n: n.lower().split("::")):
        siblings, path = roots, []
        for part in full.split("::"):
            path.append(part)
            key = "::".join(path)
            node = nodes.get(key)
            if node is None:
                node = nodes[key] = {"label": part, "name": key, "pickable": key in picks, "children": []}
                siblings.append(node)
            siblings = node["children"]
    return roots


def deck_matches_filter(name: str, text: str) -> bool:
    """The deck picker's filter: every word typed appears somewhere in the deck's full name (any case)."""
    hay = name.casefold()
    return all(w in hay for w in text.casefold().split())


def note_text(fields: list[tuple[str, str]]) -> str:
    """The text to match for one of your notes: its Text/Front field if it has one (plus Back, which holds the
    answer of a basic card), else its first two fields."""
    names = [n.lower() for n, _ in fields]
    for want in TEXT_FIELDS:
        if want in names:
            i = names.index(want)
            parts = [fields[i][1]]
            if want != "text" and "back" in names:
                parts.append(fields[names.index("back")][1])
            return " ".join(p for p in parts if p)
    return " ".join(v for _, v in fields[:2] if v)


def plain(html: str, limit: int = 160) -> str:
    """Short plain-text version of a field for the results table."""
    text = re.sub(r"<[^>]+>", " ", html or "")
    text = re.sub(r"\{\{c\d+::(.*?)(::[^}]*)?\}\}", r"\1", text, flags=re.S)
    text = re.sub(r"\b[0-9a-f]{32}(-[a-z]{2}-\d+)?\b", " ", text)  # image occlusion note ids aren't content
    text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def load_index() -> Any:
    """The AnKing index, loaded once (~0.4 s, ~70 MB)."""
    global _index
    with _index_lock:
        if _index is None:
            _index = _import_matcher().AnKingIndex.load(INDEX_FILE)
        return _index


def _import_matcher() -> Any:
    """Import the vendored anking_match without leaving traces other add-ons could trip over: it puts its folder
    on sys.path and imports `cardbreakdown` as a top-level module; both are scoped to this package instead."""
    import importlib
    import sys

    existing = sys.modules.get("cardbreakdown")
    path_before = list(sys.path)
    cb = importlib.import_module(f"{__package__}.anking_bundle.cardbreakdown")
    sys.modules["cardbreakdown"] = cb
    try:
        return importlib.import_module(f"{__package__}.anking_bundle.anking_match")
    finally:
        if existing is not None:
            sys.modules["cardbreakdown"] = existing
        else:
            sys.modules.pop("cardbreakdown", None)
        sys.path[:] = path_before


def find_matches(texts: list[str], progress: Callable[[int, int], None] | None = None) -> dict:
    """Pass 1, the index (each card routed to its likely systems by itself).
    Returns {"results": per card, "selection": AnKingIndex.select(...) with up to CANDIDATES per card,
    "best_systems": [(system, n_cards)]}. refine_by_concept() then runs pass 2 on the candidates."""
    idx = load_index()
    results = idx.match_cards(texts, top_k=CANDIDATES, progress=progress)
    selection = idx.select(results, min_score=MIN_SCORE, top_k=CANDIDATES, rel_margin=CANDIDATE_MARGIN)
    return {"results": results, "selection": selection, "best_systems": best_systems(results, selection)}


def best_systems(results: list[dict], selection: dict) -> list[tuple[str, int]]:
    """Which AnKing systems fit the deck best: the system of every kept AnKing note, counted once each, so an AnKing
    note matched by several of your cards isn't counted twice (the counts add up to the AnKing notes found)."""
    system_of: dict[int, str] = {}
    for i, picks in enumerate(selection["per_card"]):
        info = {m["note_id"]: m for m in results[i]["matches"]}
        for n in picks:
            if n not in system_of and n in info:
                system_of[n] = info[n].get("system") or ""
    return collections.Counter(s for s in system_of.values() if s).most_common()


CRAM_MIN_CHANCE = 0.50   # Cram picks online: a card's best match is picked only from this match chance (8 in 10 right)


def cram_picks(found: dict, movable: set[int], done: set[int] | None = None, mine: list[int] | None = None,
               keep: set[int] | None = None, min_chance: float = CRAM_MIN_CHANCE) -> tuple[set[int], int]:
    """Cram picks: for a first-year cramming a deck, the fewest AnKing cards that safely stand in for theirs. For each
    card of yours, its single surest AnKing match (the first in its per_card list, which is best first): offline, the
    best concept match the check kept; online, the best match if its match chance reaches min_chance. A match that
    can't move (not in movable) gives way to the card's next one; a match already in the target subdeck (done) covers
    the card with nothing to select. Cards of yours kept unsuspended (mine[i] in keep) get no pick: you study those.
    Returns (AnKing notes to select, how many of your cards they cover, those in done included)."""
    done, keep = done or set(), keep or set()
    online = found.get("engine") == "sapbert"
    picks: set[int] = set()
    covered = 0
    for i, ranked in enumerate(found["selection"]["per_card"]):
        if mine is not None and i < len(mine) and mine[i] in keep:
            continue
        chance = {m["note_id"]: float(m.get("score") or 0) for m in found["results"][i]["matches"]} if online else {}
        for n in ranked:
            if online and chance.get(n, 0.0) < min_chance:
                break                            # best first: the rest are less sure still
            if n in done:
                covered += 1
                break
            if n in movable:
                picks.add(n)
                covered += 1
                break
    return picks, covered


def cram_text(n_picks: int, covered: int, n_cards: int, online: bool) -> str:
    """The headline line after Cram picks."""
    sure = f"match chance {CRAM_MIN_CHANCE:.2f} or more" if online else "its best concept match"
    rest = n_cards - covered
    return (f"Cram picks: {n_picks} AnKing note{'s' if n_picks != 1 else ''} selected, one per card ({sure}), covering "
            f"{covered} of your {n_cards} cards. The other {rest} are left as they are.")


def concept_matcher() -> Any:
    """The concept check (both embedding models loaded), or None when the add-on lacks their files."""
    return anking_concept.ConceptMatcher() if anking_embed.available() else None


def refine_by_concept(found: dict, texts: list[str], lookup: dict[int, str], matcher: Any,
                      minimum: float = anking_concept.MIN_SCORE, top_k: int = TOP_K,
                      progress: Callable[[int, int], None] | None = None) -> dict:
    """Pass 2, the concept check, on the index's candidates (found from find_matches). lookup = {AnKing note id: its
    Text field}. A candidate is dropped when its concept score is below minimum, and the rest are ranked by it, best
    top_k kept. A candidate with no text to compare (not in the AnKing deck), or every candidate when matcher is
    None, keeps its place by index score after the scored ones, if that index score reaches UNSCORED_MIN. Returns found with "selection" replaced,
    "best_systems" recounted, and "concept_scores": {(card index, note id): score dict or None}, "concept_dropped":
    pairs dropped, "concept_unmatched": cards left with nothing only because of the concept check."""
    results, old = found["results"], found["selection"]
    per, scores, best, unmatched, concept_unmatched, dropped = [], {}, {}, [], [], 0
    for i, picks in enumerate(old["per_card"]):
        info = {m["note_id"]: m for m in results[i]["matches"]}
        ranked = []
        for n in picks:
            idx_score = float(info.get(n, {}).get("score") or 0)
            sc = matcher.score(texts[i], lookup[n], idx_score) if matcher is not None and n in lookup else None
            scores[(i, n)] = sc
            if not anking_concept.keep(sc, minimum) or (sc is None and idx_score < UNSCORED_MIN):
                dropped += 1
                continue
            # Scored pairs first, by concept score; unscored ones after, by index score.
            ranked.append(((1, sc["score"]) if sc else (0, idx_score), n))
        ranked.sort(key=lambda x: (-x[0][0], -x[0][1]))
        keep = [n for _, n in ranked[:top_k]]
        per.append(keep)
        if not keep:
            unmatched.append(i)
            if picks:
                concept_unmatched.append(i)
        for (_, value), n in ranked[:top_k]:
            best[n] = max(best.get(n, -1.0), value)
        if progress:
            progress(i + 1, len(old["per_card"]))
    selection = {"note_ids": [n for n, _ in sorted(best.items(), key=lambda x: -x[1])], "scores": best,
                 "per_card": per, "unmatched": unmatched}
    return {**found, "selection": selection, "best_systems": best_systems(results, selection),
            "concept_scores": scores, "concept_dropped": dropped, "concept_unmatched": concept_unmatched}


def sapbert_matches(texts: list[str], lookup: dict[int, str],
                    service: Callable[[], tuple[str, str]],
                    progress: Callable[[int, int], None] | None = None, min_score: float | None = None,
                    tags: dict[int, list[str]] | None = None) -> dict:
    """Find matches with SapBERT in the cloud (sapbert_client): every card compared with all of AnKing. lookup =
    {AnKing note id: Text field} of EVERY note in the user's AnKing deck (only those can be matched). service()
    gives (url, key) and may contact the relay, so call this off the main thread. Raises sapbert_client.SapbertBusy
    when the cloud is near capacity (the window shows the busy banner and stops) and SapbertError when the service
    can't help (the window then matches offline). tags = {AnKing note id: its tags} (_anking_tags): the tag search then also finds the AnKing notes
    under the tags and systems the deck's matches share (sapbert_client.tag_candidates). Returns the same shape as
    refine_by_concept, plus "engine": "sapbert", "seconds" and "tag_found" (matches the tag search added)."""
    from . import sapbert_client as sc

    url, key = service()
    job = sc.new_job()            # the service counts runs: this one is never told "busy" once it has started
    sc.check_busy(url, key, job)  # raises SapbertBusy when the cloud is near capacity (the window says so)
    send = sc.with_job(lambda b: sc.post(url, key, b), job)
    idx = load_index()
    gi = idx.gi
    systems_of = {int(gi.ids[d]): idx.systems[gi.sysc[d]] for d in range(len(gi.ids)) if gi.sysc[d] >= 0}
    n = len(texts)
    out = sc.run(texts, lookup, send,
                 lambda: idx.match_cards(texts, top_k=sc.SHORTLIST), systems_of,
                 progress=(lambda i, total: progress(n * i // max(1, total), n)) if progress else None,
                 anking_tags=tags)
    found = {"results": out["results"], "concept_scores": {}, "concept_dropped": 0, "concept_unmatched": [],
             "engine": "sapbert", "seconds": out["seconds"], "reranked": out.get("reranked", False),
             "rerank_note": out.get("rerank_note", ""), "tag_found": out.get("tag_found", 0)}
    return reselect(found, min_score)


def reselect(found: dict, min_score: float | None) -> dict:
    """SapBERT results kept at one cutoff (default sapbert_client.MIN_SCORE); the window then applies its two."""
    from . import sapbert_client as sc

    cutoff = sc.MIN_SCORE if min_score is None else float(min_score)
    selection = sc.select(found["results"], cutoff)
    return {**found, "selection": selection, "best_systems": best_systems(found["results"], selection),
            "min_score": cutoff}


CUTOFF_RANGE = (0.01, 0.99)   # what the Advanced cutoff boxes allow (match chance)


# Two cutoffs on the match chance, each window opening starting at these defaults; the Advanced section changes them
# for that window only. On hand-judged IIH decks, 0.15 kept as many true matches as the old SapBERT cutoff of 0.70 with
# a third of the wrong ones; at 0.50, 8 in 10 matches were right.
NEW_CUTOFF = 0.15       # a match is kept (shown, and moved if it's in the AnKing master deck) from this match chance up
SUBDECK_CUTOFF = 0.50   # a match already in another AnKing subdeck is also shown from this match chance, when that is
                        # lower than the new-match cutoff (nothing starts selected either way)


def notes_in_other_subdecks(col: Any, source_deck: str, anking: list[str], note_ids: list[int]) -> set[int]:
    """The AnKing notes whose cards all sit in a subdeck under the AnKing deck other than this deck's own subdeck
    ("<AnKing deck>::<source deck>"): the matches the subdeck cutoff (which ones start ticked) applies to."""
    in_sub = set(plan_subdeck_moves(col, source_deck, anking, note_ids))
    tops = [int(did) for name in anking if (did := col.decks.id_for_name(name))]
    if not in_sub or not tops:
        return in_sub
    dids = ",".join(map(str, tops))
    ids = ",".join(str(int(n)) for n in in_sub)
    in_master = {int(n) for n in col.db.list(
        f"select distinct nid from cards where nid in ({ids}) and (did in ({dids}) or odid in ({dids}))")}
    return in_sub - in_master


def apply_cutoffs(found: dict, in_subdeck: set[int], new_cutoff: float, subdeck_cutoff: float) -> dict:
    """SapBERT results kept at new_cutoff, without asking SapBERT again. Matches already in another subdeck are kept
    from the lower of the two cutoffs, so subdeck_cutoff never hides one; it only shows more when set below new_cutoff. Same shape as reselect,
    plus both cutoffs."""
    from . import sapbert_client as sc

    lowest = min(new_cutoff, subdeck_cutoff)
    kept = [{**r, "matches": [m for m in r["matches"]
                              if m["score"] >= (lowest if m["note_id"] in in_subdeck else new_cutoff)]}
            for r in found["results"]]
    selection = sc.select(kept, lowest)
    return {**found, "selection": selection, "best_systems": best_systems(found["results"], selection),
            "min_score": new_cutoff, "subdeck_min_score": subdeck_cutoff}


def notes_in_target(col: Any, source_deck: str, anking: list[str], note_ids: list[int]) -> set[int]:
    """The AnKing notes that already have a card in the target subdeck ("<AnKing deck>::<source deck>"): moving them
    would change nothing, so their rows are hidden (or greyed out and disabled, by the Advanced option)."""
    return landing_notes(col, {"move": {}}, anking, source_deck, note_ids) if note_ids else set()


def _sapbert_service() -> Callable[[], tuple[str, str]] | None:
    """How to reach SapBERT in the cloud, from the add-on's config, or None when it isn't set up. Only this window
    uses SapBERT: it is deliberately not an MCP tool, so ChatGPT/Claude can't send card text to it.
    sapbert_url "relay": through this install's relay address (relay_url), signed in with its relay secret; the
    relay adds the service's key, so the add-on never holds it. Any other sapbert_url: that service directly, with
    sapbert_key (for testing a service of your own). The returned function may contact the relay (to get this
    install's relay address the first time), so call it off the main thread."""
    try:
        from aqt import mw

        config = mw.addonManager.getConfig(__name__.split(".")[0]) or {}
    except Exception:  # noqa: BLE001 - no config: match offline
        return None
    url = str(config.get("sapbert_url") or "").strip()
    if not url:
        return None
    if url.lower() != "relay":
        key = str(config.get("sapbert_key") or "")
        return lambda: (url, key)
    relay = str(config.get("relay_url") or "").strip().rstrip("/")
    if not relay:
        return None

    def through_relay() -> tuple[str, str]:
        from . import remote, sapbert_client as sc

        state = remote.load_state()
        if not state.get("id") or state.get("relay") != relay:
            import requests  # bundled with Anki

            try:  # the relay address this install also uses for remote access (made once, kept)
                state = remote.register(relay, requests.Session())
            except Exception as e:  # noqa: BLE001 - shown in the banner; the window then matches offline
                raise sc.SapbertError(f"couldn't sign in to the relay: {e}") from None
        return f"{relay}/u/{state['id']}/agent/sapbert", state["secret"]

    return through_relay


def _feedback_poster() -> Callable[[str], None] | None:
    """How to send the weekly feedback batch (anking_feedback.py) to this install's relay, or None when sapbert_url
    isn't "relay". Call the result off the main thread; it raises when the relay refuses."""
    service = _sapbert_service()
    try:
        from aqt import mw

        config = mw.addonManager.getConfig(__name__.split(".")[0]) or {}
    except Exception:  # noqa: BLE001
        return None
    if service is None or str(config.get("sapbert_url") or "").strip().lower() != "relay":
        return None

    def post(body: str) -> None:
        import requests  # bundled with Anki

        url, secret = service()
        r = requests.post(url.removesuffix("/sapbert") + "/anking-feedback", data=body.encode("utf-8"),
                          headers={"authorization": f"Bearer {secret}", "content-type": "application/x-ndjson"},
                          timeout=60)
        r.raise_for_status()

    return post


def _anking_all(col: Any, deck_ids: list[int]) -> dict[int, str]:
    """{note id: Text field} of every note with a card in the AnKing deck (read only)."""
    if not deck_ids:
        return {}
    dids = ",".join(str(int(d)) for d in deck_ids)
    rows = col.db.all(f"select id, flds from notes where id in (select nid from cards where did in ({dids}) "
                      f"or odid in ({dids}))")
    return {int(nid): flds.split("\x1f", 1)[0] for nid, flds in rows}


def _anking_tags(col: Any, deck_ids: list[int]) -> dict[int, list[str]]:
    """{note id: its tags} of every note with a card in the AnKing deck (read only), for the tag search."""
    if not deck_ids:
        return {}
    dids = ",".join(str(int(d)) for d in deck_ids)
    rows = col.db.all(f"select id, tags from notes where id in (select nid from cards where did in ({dids}) "
                      f"or odid in ({dids}))")
    return {int(nid): tags.split() for nid, tags in rows if tags and tags.strip()}


def tag_found_count(found: dict) -> int:
    """Kept matches (at the window's cutoffs) that only the tag search found."""
    per = found.get("selection", {}).get("per_card", [])
    return sum(1 for r, picks in zip(found.get("results", []), per) for m in r["matches"]
               if m.get("found_by") == "tags" and m["note_id"] in set(picks))


BANNERS = {   # mode -> (text, background, text colour); explicit colours so it reads in light and night mode
    "online": ("<b>Online.</b> Card text is sent to the matching service (not stored).", "#e3f4e6", "#1b5e20"),
    "offline": ("<b>Offline.</b> On this computer; nothing is sent.", "#eceff1", "#37474f"),
    "fallback": ("<b>Couldn't reach the matching service{why}.</b> Offline matches shown; check your internet.",
                 "#fff3e0", "#8a4b00"),
    "busy": ("<b>The cloud is busy right now.</b> Other people are matching cards; try again in a few minutes.",
             "#fff8e1", "#7a5200"),
}


def banner(mode: str, why: str = "") -> tuple[str, str]:
    """(text, style sheet) for the online/offline banner at the top of the window."""
    text, bg, fg = BANNERS[mode]
    return (text.format(why=f" ({why})" if why else ""),
            f"background: {bg}; color: {fg}; border-radius: 4px; padding: 6px 8px;")


def deck_note(new_cutoff: float, subdeck_cutoff: float, rerank_note: str = "", tag_found: int = 0) -> str:
    """The line above the results with the cutoffs in use (this window), how many matches only the AnKing tag search
    found, and why matches weren't checked with MedCPT when they weren't (the match chance then comes from SapBERT
    alone)."""
    # Matches already in another subdeck are shown from the lower of the two cutoffs (apply_cutoffs).
    text = f"Showing match chance {new_cutoff:.2f} and up" + (
        f" ({subdeck_cutoff:.2f} and up if already in another subdeck)." if subdeck_cutoff < new_cutoff else ".")
    if tag_found:
        text += f" {tag_found} found through AnKing tags."
    return text + (f" Not checked with MedCPT: {rerank_note}." if rerank_note else "")


def summary_text(best: list[tuple[str, int]], n_cards: int, n_unmatched: int, n_notes: int, n_present: int,
                 n_dropped: int = 0) -> str:
    """The headline above the results table. n_dropped = pairs the concept check removed."""
    if n_cards == 0:
        return "That deck has no cards to match."
    dropped = (f"{n_dropped} same-topic match{'es' if n_dropped != 1 else ''} testing something else "
               f"left out.") if n_dropped else ""
    if not best:
        return " ".join(filter(None, [f"No close AnKing matches for your {n_cards} cards.", dropped]))
    top = ", ".join(f"{s} ({n})" for s, n in best[:3])
    matched = (f"All {n_cards} of your notes" if n_unmatched == 0 and n_cards > 1
               else f"{n_cards - n_unmatched} of your {n_cards} note{'s' if n_cards != 1 else ''}")
    lines = [f"{matched} matched {n_notes} AnKing note{'s' if n_notes != 1 else ''} · mostly {top}"]
    if n_present < n_notes:
        lines.append(f"{n_notes - n_present} not in your AnKing deck.")
    if dropped:
        lines.append(dropped)
    return "\n".join(lines)


COLUMNS = ["Your card", "Best AnKing match", "Subdeck", "Score", "Concept match", "System"]
COLUMN_TIPS = {   # header tooltips: what each column means, in plain words
    "Your card": "One of your notes. Click it to keep it unsuspended at Move to subdeck even though it has a match "
                 "(it turns green; remembered for later moves). A blank cell is another AnKing match for the note above.",
    "Best AnKing match": "The AnKing note that seems to test the same fact. Click it to select it for Move to subdeck: "
                         "green, or purple if it matches several of your notes (then it turns purple on every row). "
                         "Click again to unselect.",
    "Subdeck": "The AnKing subdeck the match is already in: its lowest deck, with the parent and grandparent. "
               "Blank when it sits directly in the AnKing deck.",
    "Score": "Online: the match chance, how likely the AnKing card tests the same fact as yours. Offline: how close "
             "the two cards are. From 0 to 1. Closer to 1 = surer match.",
    "Concept match": "How likely the two cards test the same idea, from 0 to 1 (offline matching only).",
    "System": "The AnKing body system of the match.",
}
PICK_GREEN = (129, 199, 132)    # a selected AnKing match, or a note of yours kept unsuspended
PICK_PURPLE = (186, 104, 200)   # a selected AnKing match that matches 2+ of your notes (purple on every row)
PICK_TEXT = (0, 0, 0)           # text on a coloured cell, readable in light and dark mode
FILLER_SHADE = (128, 128, 128, 40)   # the blank rows under a note with several matches
KEEP_NOTE = "your green notes"  # how the confirmation names the notes kept unsuspended
PICK_TIP = "Click to select this AnKing match for Move to subdeck (click again to unselect)."
PICK_SHARED_TIP = ("This AnKing note matches {n} of your notes. Click to select it for Move to subdeck: it turns "
                   "purple on every row (click again to unselect).")
KEEP_TIP = "Click to keep this note of yours unsuspended at Move to subdeck, even with a match (it turns green)."
CANT_MOVE_TIP = "This AnKing note can't be moved (not in your AnKing deck)."


def shared_notes(per_card: list[list[int]]) -> dict[int, int]:
    """The AnKing notes matched by 2 or more of your notes: {AnKing note id: how many of your notes it matches}."""
    count: collections.Counter = collections.Counter(n for picks in per_card for n in set(picks))
    return {n: k for n, k in count.items() if k >= 2}
INTRO = "1. Pick your deck and click Find matches.  2. Click the AnKing matches you want.  3. Click Move to subdeck."
# Folded under "How it works" below the one-line INTRO: what the colours mean and what Move to subdeck does.
INTRO_MORE = ("Nothing starts selected. A match you click turns green (purple if it matches 2+ of your cards: then it "
              "turns purple on all their rows); click it again to unselect.\n"
              "Move to subdeck moves the selected AnKing cards into a subdeck named after your deck, suspends your "
              "cards whose selected match ends up there and leaves your other cards as they are. It asks first, and Edit > Undo puts it back.\n"
              "To keep one of your own matched cards unsuspended anyway, click it in the Your card column (it turns "
              "green).")
SCORE_HEADER = {"sapbert": "Match chance", "offline": "Score"}   # the Score column's header, by engine
SCORE_TIP = {"sapbert": "How likely the AnKing card tests the same fact as yours, from 0 to 1. Closer to 1 = surer "
                        "match.",
             "offline": "How close the two cards are (offline matching), from 0 to 1. Closer to 1 = surer match."}

CRAM_TIP = ("Cramming? Selects one AnKing match per card of yours, its surest one (online: match chance 0.50 or more; "
            "offline: its best concept match), and unselects the rest. Cards with no sure match are left as they are for "
            "you to study. Click matches afterwards to change it. Nothing moves until Move to subdeck.")
SAME_CARD_TIP = "Another AnKing match for the note above."
IN_TARGET_TIP = "Already in the subdeck it would move to: nothing to do."
CUTOFFS_OFFLINE_NOTE = "These cut-offs apply to online matching only; offline matches use their own checks."


def deck_count_text(n_notes: int, n_cards: int) -> str:
    """Next to the deck picker: notes (what's matched) and cards (what Anki's deck list counts)."""
    return f"{n_notes:,} note{'s' if n_notes != 1 else ''} ({n_cards:,} card{'s' if n_cards != 1 else ''})"


# ---------------------------------------------------------------- the window (needs Anki)

def _deck_note_ids(col: Any, deck: str) -> list[int]:
    from anki.collection import SearchNode

    return list(col.find_notes(col.build_search_string(SearchNode(deck=deck))))


def _deck_card_count(col: Any, deck: str) -> int:
    from anki.collection import SearchNode

    return len(col.find_cards(col.build_search_string(SearchNode(deck=deck))))


def _note_parts(col: Any, nids: list[int]) -> tuple[list[str], list[list[list[str]]]]:
    """For each note: the text to match (note_text) and its answers (anking_concept.note_answers)."""
    texts, answers = [], []
    for nid in nids:
        fields = list(col.get_note(nid).items())
        texts.append(note_text(fields))
        answers.append(anking_concept.note_answers(fields))
    return texts, answers


def _anking_deck_ids(col: Any, decks: list[str]) -> list[int]:
    """Ids of the AnKing deck(s) and all their subdecks."""
    ids: set[int] = set()
    for name in decks:
        did = col.decks.id_for_name(name)
        if did:
            ids.add(int(did))
            ids.update(int(child) for _, child in col.decks.children(did))
    return sorted(ids)


def _anking_lookup(col: Any, nids: list[int], deck_ids: list[int]) -> dict[int, str]:
    """{note id: first field} for the matched AnKing notes that have a card in the AnKing deck."""
    found: dict[int, str] = {}
    if not deck_ids:
        return found
    dids = ",".join(str(d) for d in deck_ids)
    for start in range(0, len(nids), 500):
        chunk = ",".join(str(int(n)) for n in nids[start:start + 500])
        rows = col.db.all(f"select id, flds from notes where id in ({chunk}) and id in "
                          f"(select nid from cards where did in ({dids}) or odid in ({dids}))")
        for nid, flds in rows:
            found[int(nid)] = flds.split("\x1f", 1)[0]
    return found


def plan_move(col: Any, source_deck: str, anking: list[str], note_ids: list[int]) -> dict:
    """What "Move to subdeck" would do with the cards of the matched AnKing notes, without changing anything.
    Only cards directly in an AnKing top-level deck move, into "<that deck>::<source deck>".
    {"move": {target deck name: [card ids]}, "already": [card ids already in a subdeck under the AnKing deck],
     "filtered": [card ids in a filtered deck right now],
     "existing": [the target decks that already exist: the cards are added to them, no new deck is made]}"""
    plan: dict[str, Any] = {"move": {}, "already": [], "filtered": [], "existing": []}
    tops = {int(did): name for name in anking if (did := col.decks.id_for_name(name))}
    subdecks = {int(child) for did in tops for _, child in col.decks.children(did)}
    if not tops or not note_ids:
        return plan
    rows = []
    for start in range(0, len(note_ids), 500):
        chunk = ",".join(str(int(n)) for n in note_ids[start:start + 500])
        rows += col.db.all(f"select id, did, odid from cards where nid in ({chunk}) order by id")
    for cid, did, odid in rows:
        home = int(odid or did)
        if home in subdecks:
            plan["already"].append(int(cid))          # already in a subdeck under AnKing: leave it
        elif home not in tops:
            continue                                  # not in the AnKing deck at all
        elif odid:
            plan["filtered"].append(int(cid))         # studying it in a filtered deck right now: leave it
        else:
            plan["move"].setdefault(f"{tops[home]}::{source_deck}", []).append(int(cid))
    # A target that already exists (Anki ignores letter case in deck names) is reused, never duplicated.
    plan["existing"] = [t for t in plan["move"] if col.decks.id_for_name(t)]
    return plan


def plan_subdeck_moves(col: Any, source_deck: str, anking: list[str], note_ids: list[int]) -> dict[int, dict]:
    """For the per-row "Move" checkbox: {note id: {"target": "<AnKing deck>::<source deck>", "cards": {card id: the
    subdeck it is in now}, "master": [card ids sitting directly in the AnKing deck]}} for every matched AnKing note
    with a card that can move: one in a subdeck under the AnKing deck (not the target already), or one directly in the
    AnKing deck. Cards in a filtered deck never move. Notes with nothing movable are left out: they get no checkbox."""
    out: dict[int, dict] = {}
    tops = {int(did): name for name in anking if (did := col.decks.id_for_name(name))}
    if not tops or not note_ids:
        return out
    subdecks: dict[int, int] = {}                    # subdeck id -> its top-level AnKing deck id
    for top in tops:
        for _, child in col.decks.children(top):
            subdecks[int(child)] = top
    for start in range(0, len(note_ids), 500):
        chunk = ",".join(str(int(n)) for n in note_ids[start:start + 500])
        for nid, cid, did, odid in col.db.all(f"select nid, id, did, odid from cards where nid in ({chunk}) order by id"):
            home = int(odid or did)
            if odid:
                continue                             # in a filtered deck right now: leave it
            if home in tops:                         # directly in the AnKing deck: moves by default
                entry = out.setdefault(int(nid), {"target": f"{tops[home]}::{source_deck}", "cards": {}, "master": []})
                entry["master"].append(int(cid))
                continue
            if home not in subdecks:
                continue
            target = f"{tops[subdecks[home]]}::{source_deck}"
            if col.decks.name(home).lower() == target.lower():
                continue                             # already where the checkbox would put it
            entry = out.setdefault(int(nid), {"target": target, "cards": {}, "master": []})
            entry["cards"][int(cid)] = home
    return out


SUBDECK_LEVELS = 3   # the Subdeck column shows the lowest deck, its parent and grandparent


def short_deck_name(name: str, levels: int = SUBDECK_LEVELS) -> str:
    """The last `levels` parts of a deck name: "A::B::C::D::E" -> "C::D::E"."""
    return "::".join(name.split("::")[-levels:])


def subdeck_names(col: Any, anking: list[str], note_ids: list[int]) -> dict[int, str]:
    """For the Subdeck column: {AnKing note id: the subdeck(s) under the AnKing deck its cards are in, as just the
    last SUBDECK_LEVELS levels of the name, grandparent::parent::lowest ("AnKing Step Deck::Pharm",
    "Cardio::Drugs::Beta blockers"; several are joined with ", ")}. A card in a filtered deck counts in its home deck.
    Notes with no card in a subdeck (all directly in the AnKing deck) are left out."""
    out: dict[int, list[str]] = {}
    tops = {int(did): name for name in anking if (did := col.decks.id_for_name(name))}
    if not tops or not note_ids:
        return {}
    subdecks: dict[int, str] = {}                    # subdeck id -> its short name
    for top in tops:
        for name, child in col.decks.children(top):
            subdecks[int(child)] = short_deck_name(name)
    for start in range(0, len(note_ids), 500):
        chunk = ",".join(str(int(n)) for n in note_ids[start:start + 500])
        for nid, did, odid in col.db.all(f"select nid, did, odid from cards where nid in ({chunk}) order by id"):
            name = subdecks.get(int(odid or did))
            if name and name not in out.setdefault(int(nid), []):
                out[int(nid)].append(name)
    return {n: ", ".join(names) for n, names in out.items() if names}


def add_ticked(col: Any, plan: dict, entries: list[dict]) -> None:
    """Add the cards of the ticked per-row boxes to a plan_move plan, so Move to subdeck moves them together with the
    cards still in the master deck. (Cards sitting in a subdeck were listed under "already"; ticked ones leave it.)"""
    for entry in entries:
        cids = [c for c in entry["cards"] if c not in plan["move"].get(entry["target"], [])]
        if not cids:
            continue
        plan["move"].setdefault(entry["target"], []).extend(cids)
        plan["already"] = [c for c in plan["already"] if c not in cids]
    plan["existing"] = [t for t in plan["move"] if col.decks.id_for_name(t)]


def drop_unticked(plan: dict, entries: list[dict]) -> None:
    """Take the cards of the unticked per-row boxes out of a plan_move plan: a match still in the master deck moves
    only while its box is ticked."""
    for entry in entries:
        drop = set(entry.get("master", []))
        if not drop:
            continue
        for target in list(plan["move"]):
            plan["move"][target] = [c for c in plan["move"][target] if c not in drop]
            if not plan["move"][target]:
                del plan["move"][target]
    plan["existing"] = [t for t in plan.get("existing", []) if t in plan["move"]]


def landing_notes(col: Any, plan: dict, anking: list[str], source_deck: str, note_ids: list[int]) -> set[int]:
    """The AnKing notes (of note_ids) that have a card in the target subdeck "<AnKing deck>::<source deck>" once the
    plan runs: a card the plan moves there, or one sitting there already. A match whose cards all stay put (its box
    unticked, still in another subdeck, or in a filtered deck right now) is not among them."""
    moving = {int(c) for cids in plan.get("move", {}).values() for c in cids}
    targets = {f"{a}::{source_deck}".lower() for a in anking if a}
    out: set[int] = set()
    ids = [int(n) for n in note_ids]
    for start in range(0, len(ids), 500):
        chunk = ",".join(map(str, ids[start:start + 500]))
        for nid, cid, did, odid in col.db.all(f"select nid, id, did, odid from cards where nid in ({chunk})"):
            if int(nid) in out:
                continue
            if int(cid) in moving or (not odid and (col.decks.name(int(did)) or "").lower() in targets):
                out.add(int(nid))
    return out


def matched_after_move(col: Any, plan: dict, anking: list[str], source_deck: str,
                       picks: dict[int, list[int]], selected: set[int] | list[int] | None = None) -> set[int]:
    """Your notes that Move to subdeck suspends: those with an AnKing match you selected (in selected) that lands in
    the target subdeck (landing_notes). picks = {your note id: [its AnKing note ids]}. A match you didn't select never
    counts, not even one already in the subdeck (those rows are hidden, so it can't be seen or unselected), so a note
    of yours is suspended only by a click of yours. selected=None counts every match (for callers without clicks)."""
    if selected is not None:
        chosen = {int(n) for n in selected}
        picks = {mine: [n for n in ns if int(n) in chosen] for mine, ns in picks.items()}
    every = sorted({int(n) for ns in picks.values() for n in ns})
    landed = landing_notes(col, plan, anking, source_deck, every) if every else set()
    return {int(mine) for mine, ns in picks.items() if any(int(n) in landed for n in ns)}


def anking_card_ids(col: Any, cids: list[int] | set[int], anking: list[str] | None = None) -> set[int]:
    """The cards (of cids) that belong to an AnKing note, which Move to subdeck must never suspend: a note with any card
    in an AnKing deck or one of its subdecks (also while in a filtered deck), of an AnKing note type (its name has
    "AnKing" in it), or with an AnKing tag (#AK_..., which every AnKing note carries), so an AnKing card you moved into
    your own deck still counts. anking = the AnKing top-level decks
    (default: every deck named like ANKING_DECK_NAMES)."""
    ids = sorted({int(c) for c in cids})
    if not ids:
        return set()
    names = [d.name for d in col.decks.all_names_and_ids()]
    tops = [n for n in (anking or anking_decks(names)) if n]
    dids = sorted(set(_anking_deck_ids(col, tops)) | {int(d.id) for d in col.decks.all_names_and_ids()
                                                      if is_anking_deck(d.name)})
    models = [int(m.id) for m in col.models.all_names_and_ids() if "anking" in m.name.casefold()]
    out: set[int] = set()
    for start in range(0, len(ids), 500):
        chunk = ",".join(map(str, ids[start:start + 500]))
        nids = {int(n) for n in col.db.list(f"select distinct nid from cards where id in ({chunk})")}
        if not nids:
            continue
        nchunk = ",".join(map(str, sorted(nids)))
        conds = ["instr(lower(tags), ' #ak_') > 0"]   # Anki keeps tags as " tag1 tag2 "
        if dids:
            dl = ",".join(map(str, dids))
            conds.append(f"id in (select nid from cards where nid in ({nchunk}) and (did in ({dl}) or odid in ({dl})))")
        if models:
            conds.append(f"mid in ({','.join(map(str, models))})")
        bad = {int(n) for n in col.db.list(f"select id from notes where id in ({nchunk}) and ({' or '.join(conds)})")}
        if bad:
            out.update(int(c) for c in col.db.list(
                f"select id from cards where id in ({chunk}) and nid in ({','.join(map(str, sorted(bad)))})"))
    return out


def plan_suspend(col: Any, decks: list[str], note_ids: list[int], matched: set[int] | list[int],
                 keep: set[int] | list[int] = (), anking: list[str] | None = None) -> dict:
    """For your own deck(s): which cards Move to subdeck suspends and which it unsuspends, without changing anything.
    Only the notes you clicked change: the cards (in the given decks and their subdecks) of a note in note_ids and in
    matched (an AnKing match you selected lands in the subdeck) are suspended, and those of a note in keep (clicked
    green) are unsuspended. Every other card keeps its state, suspended or not. Only the net change is listed:
    {"suspend": [card ids not suspended yet], "unsuspend": [kept card ids suspended now], "kept": [the card ids of
    the kept notes, whether or not they change]}. keep wins over matched: a green note is never suspended.
    A card of an AnKing note (anking_card_ids) is never suspended, whatever deck you picked: AnKing cards you moved
    into your own deck, or that a filtered deck you picked holds, are left as they are."""
    from anki.collection import SearchNode

    out: dict[str, list[int]] = {"suspend": [], "unsuspend": [], "kept": []}
    wanted = {int(n) for n in note_ids}
    keep = {int(n) for n in keep}
    matched = {int(n) for n in matched}
    cids: set[int] = set()
    for deck in dict.fromkeys(d for d in decks if d):
        cids.update(int(c) for c in col.find_cards(col.build_search_string(SearchNode(deck=deck))))
    ordered = sorted(cids)
    for start in range(0, len(ordered), 500):
        chunk = ",".join(map(str, ordered[start:start + 500]))
        for cid, nid, queue in col.db.all(f"select id, nid, queue from cards where id in ({chunk}) order by id"):
            if int(nid) not in wanted:
                continue                      # not part of this match: left as it is
            if int(nid) in keep:
                out["kept"].append(int(cid))
                if queue == -1:
                    out["unsuspend"].append(int(cid))
            elif int(nid) in matched and queue != -1:
                out["suspend"].append(int(cid))
    if out["suspend"]:
        never = anking_card_ids(col, out["suspend"], anking)
        out["suspend"] = [c for c in out["suspend"] if c not in never]
    return out


KEEP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_files", "anking_keep_unsuspended.json")


def load_keep(col: Any, path: str | None = None) -> set[int]:
    """Your notes ticked in the Keep unsuspended column for this collection (saved between windows), or none."""
    import json

    try:
        with open(path or KEEP_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        return {int(n) for n in saved.get(os.path.abspath(col.path), [])}
    except Exception:  # noqa: BLE001 - missing or unreadable: nothing kept
        return set()


def save_keep(col: Any, keep: set[int] | list[int], path: str | None = None) -> None:
    """Remember the Keep unsuspended ticks for this collection (other collections' ticks are kept as they are)."""
    import json

    path = path or KEEP_FILE
    try:
        with open(path, encoding="utf-8") as f:
            saved = json.load(f)
        if not isinstance(saved, dict):
            saved = {}
    except Exception:  # noqa: BLE001
        saved = {}
    saved[os.path.abspath(col.path)] = sorted(int(n) for n in keep)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(saved, f, separators=(",", ":"))
    os.replace(tmp, path)


def set_suspended(col: Any, suspend: list[int], unsuspend: list[int]) -> None:
    """Suspend / unsuspend cards. Unsuspending touches only suspended cards, so a buried card stays buried. A card of
    an AnKing note is never suspended, even if a plan lists it (anking_card_ids)."""
    if suspend:
        never = anking_card_ids(col, suspend)
        suspend = [c for c in suspend if int(c) not in never]
    if suspend:
        col.sched.suspend_cards(list(suspend))
    if unsuspend:
        alive = ",".join(str(int(c)) for c in unsuspend)
        still = [int(c) for c in col.db.list(f"select id from cards where id in ({alive}) and queue = -1")]
        if still:
            col.sched.unsuspend_cards(still)


def move_note_cards(col: Any, entry: dict, back: bool = False) -> int:
    """Move one row's cards into its target subdeck (creating it if missing), or back to where they were. One undo step."""
    pos = col.add_custom_undo_entry(UNDO_LABEL)
    try:
        if back:
            by_deck: dict[int, list[int]] = {}
            for cid, did in entry["cards"].items():
                by_deck.setdefault(did, []).append(cid)
            for did, cids in by_deck.items():
                col.set_deck(cids, did)
        else:
            did = col.decks.id_for_name(entry["target"]) or col.decks.id(entry["target"])
            col.set_deck(list(entry["cards"]), int(did))
    finally:
        col.merge_undo_entries(pos)
    return len(entry["cards"])


def move_text(plan: dict) -> str:
    """The confirmation question for a plan."""
    n = sum(len(c) for c in plan["move"].values())
    lines = []
    if plan["move"]:
        lines.append(f"Move {n} AnKing card{'s' if n != 1 else ''} (the cards of the AnKing notes you selected) into "
                     + ", ".join(f'"{t}"' for t in plan["move"]) + "?")
        lines += _deck_note(plan)
    lines += _suspend_note(plan, ask=not plan["move"])
    lines += _left_alone(plan)
    lines.append("Undo: Edit > Undo, or AIConnector > Revert last AnKing subdeck move.")
    return "\n\n".join(lines)


def _deck_note(plan: dict) -> list[str]:
    """Says whether the target subdeck(s) already exist (the cards are added to them) or will be created."""
    existing = [t for t in plan["move"] if t in plan.get("existing", [])]
    new = [t for t in plan["move"] if t not in existing]
    out = []
    if existing:
        out.append(("Subdeck exists; cards are added to it." if len(existing) == 1 and not new
                    else "Added to existing: " + ", ".join(f'"{t}"' for t in existing) + "."))
    if new:
        out.append(("Creates a new subdeck." if len(new) == 1 and not existing
                    else "New subdecks: " + ", ".join(f'"{t}"' for t in new) + "."))
    return out


def _suspend_note(plan: dict, ask: bool = False, done: bool = False) -> list[str]:
    """What happens to your own cards: suspended (a match you selected for them is in the subdeck afterwards) /
    unsuspended (your green notes that are suspended now). Every other card of yours is left as it is."""
    kept = set(plan.get("kept", []))
    s = len(plan.get("suspend", []))
    k = len(kept)
    parts = []
    if s:
        parts.append(f"{'suspended' if done else 'suspend'} {s} matched card{'s' if s != 1 else ''} of yours")
    if k:   # clicked green: never suspended, unsuspended if suspended now
        parts.append(f"{'kept' if done else 'keep'} {k} card{'s' if k != 1 else ''} of yours unsuspended "
                     f"({KEEP_NOTE})")
    if not parts:
        return []
    text = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]
    if done:
        return [text[0].upper() + text[1:] + "."]
    return [(text[0].upper() + text[1:] + "?") if ask else ("Also " + text + ".")]


def has_changes(plan: dict) -> bool:
    """Does Move to subdeck have anything to do: cards to move, or your cards to suspend / unsuspend?"""
    return bool(plan["move"] or plan.get("suspend") or plan.get("unsuspend"))


def _left_alone(plan: dict) -> list[str]:
    out = []
    if plan["already"]:
        n = len(plan["already"])
        out.append(f"{n} card{'s' if n != 1 else ''} already in a subdeck stay{'s' if n == 1 else ''}.")
    if plan["filtered"]:
        n = len(plan["filtered"])
        out.append(f"{n} card{'s' if n != 1 else ''} in a filtered deck skipped.")
    return out


def execute_move(col: Any, plan: dict) -> int:
    """Move the cards as planned, and suspend / unsuspend your own cards as planned, as one undo step. Returns how
    many cards moved."""
    if not has_changes(plan):
        return 0
    before = _state_before(col, plan)
    pos = col.add_custom_undo_entry(UNDO_LABEL)
    moved = 0
    try:
        for target, cids in plan["move"].items():
            # An existing subdeck is used as it is; only a missing one is created.
            did = col.decks.id_for_name(target) or col.decks.id(target)
            col.set_deck(cids, int(did))
            moved += len(cids)
        set_suspended(col, plan.get("suspend", []), plan.get("unsuspend", []))
    except BaseException:
        _roll_back(col, pos, before)   # a move that doesn't finish leaves nothing changed, AnKing deck included
        raise
    col.merge_undo_entries(pos)
    return moved


def _roll_back(col: Any, pos: int, before: dict) -> None:
    """Undo a move that stopped partway. Anki's own undo puts the cards back exactly as they were (modified time
    included, so nothing syncs as changed); if that can't be used, _restore_state puts back decks and queues."""
    try:
        col.merge_undo_entries(pos)
        if col.undo_status().undo == UNDO_LABEL:
            col.undo()
    except Exception:  # noqa: BLE001
        pass
    try:
        now = _state_before(col, {"move": {"": list(before["decks"])}, "suspend": list(before["queues"])})
        undone = now["decks"] == before["decks"] and now["queues"] == before["queues"] \
            and not any(col.decks.id_for_name(t) for t in before["created"])
    except Exception:  # noqa: BLE001
        undone = False
    if not undone:
        _restore_state(col, before)


def _state_before(col: Any, plan: dict) -> dict:
    """What execute_move could change, as it is now: the deck of every card it moves, the queue of every card it
    suspends or unsuspends, and the target subdecks that don't exist yet."""
    decks: dict[int, int] = {}
    queues: dict[int, int] = {}
    moving = [int(c) for cids in plan.get("move", {}).values() for c in cids]
    changing = [int(c) for c in list(plan.get("suspend", [])) + list(plan.get("unsuspend", []))]
    for ids, sql, into in ((moving, "select id, did from cards where id in ({})", decks),
                           (changing, "select id, queue from cards where id in ({})", queues)):
        for start in range(0, len(ids), 500):
            chunk = ",".join(map(str, ids[start:start + 500]))
            for cid, value in col.db.all(sql.format(chunk)):
                into[int(cid)] = int(value)
    return {"decks": decks, "queues": queues,
            "created": [t for t in plan.get("move", {}) if not col.decks.id_for_name(t)]}


def _restore_state(col: Any, before: dict) -> None:
    """Put back what _state_before saw: cards into their decks, suspended / buried / active as they were, and the
    subdecks that didn't exist removed again (if empty). Best effort: each part is tried even if another fails."""
    by_deck: dict[int, list[int]] = {}
    for cid, did in before["decks"].items():
        by_deck.setdefault(did, []).append(cid)
    for did, cids in by_deck.items():
        try:
            col.set_deck(cids, did)
        except Exception:  # noqa: BLE001
            pass
    if before["queues"]:
        try:
            ids = ",".join(map(str, before["queues"]))
            now = {int(c): int(q) for c, q in col.db.all(f"select id, queue from cards where id in ({ids})")}
            was_suspended = [c for c, q in before["queues"].items() if q == -1 and now.get(c, -1) != -1]
            now_suspended = [c for c, q in before["queues"].items() if q != -1 and now.get(c) == -1]
            if now_suspended:
                col.sched.unsuspend_cards(now_suspended)
            if was_suspended:
                col.sched.suspend_cards(was_suspended)
            for bury_q, manual in ((-2, False), (-3, True)):   # unsuspending doesn't bring back a bury
                buried = [c for c in now_suspended if before["queues"][c] == bury_q]
                if buried:
                    col.sched.bury_cards(buried, manual=manual)
        except Exception:  # noqa: BLE001
            pass
    for name in before["created"]:
        try:
            did = col.decks.id_for_name(name)
            if did and not list(col.decks.children(did)) and \
                    not col.db.scalar("select count() from cards where did = ? or odid = ?", did, did):
                col.decks.remove([did])
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------- undo the last Move to subdeck (from the menu)
# Before each Move to subdeck, how the AnKing deck looked is saved: the deck every card about to move sits in now, and
# which target subdecks don't exist yet. Only card and deck ids are kept (a few KB), in one file that the next move
# overwrites, so only the most recent move can be reverted and nothing piles up on disk.

SNAPSHOT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_files", "anking_last_move.json")
REVERT_LABEL = "Revert last AnKing subdeck move"


def snapshot_move(col: Any, plan: dict) -> dict:
    """How the cards a plan will move look now: {card id: deck id}, plus the target subdecks the move will create."""
    cids = [c for cards in plan["move"].values() for c in cards]
    cards: dict[str, int] = {}
    for start in range(0, len(cids), 500):
        chunk = ",".join(str(int(c)) for c in cids[start:start + 500])
        for cid, did in col.db.all(f"select id, did from cards where id in ({chunk})"):
            cards[str(int(cid))] = int(did)
    return {"collection": os.path.abspath(col.path), "cards": cards,
            "created": [t for t in plan["move"] if not col.decks.id_for_name(t)],
            "suspended": [int(c) for c in plan.get("suspend", [])],
            "unsuspended": [int(c) for c in plan.get("unsuspend", [])]}


def save_snapshot(snapshot: dict, path: str | None = None) -> None:
    """Keep this snapshot as the only one: any earlier one is replaced (written to a temp file, then swapped in)."""
    import json

    path = path or SNAPSHOT_FILE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, separators=(",", ":"))
    os.replace(tmp, path)


def load_snapshot(col: Any, path: str | None = None) -> dict | None:
    """The saved snapshot if there is one for this collection, else None."""
    import json

    try:
        with open(path or SNAPSHOT_FILE, encoding="utf-8") as f:
            snap = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(snap, dict) or not (snap.get("cards") or snap.get("suspended") or snap.get("unsuspended")) \
            or snap.get("collection") != os.path.abspath(col.path):
        return None
    return snap


def clear_snapshot(path: str | None = None) -> None:
    try:
        os.remove(path or SNAPSHOT_FILE)
    except OSError:
        pass


def move_and_remember(col: Any, plan: dict) -> int:
    """Save how the AnKing deck looks now (replacing the last move's snapshot), then move, so the menu can revert the
    most recent move."""
    if not has_changes(plan):
        return 0
    try:
        snapshot = snapshot_move(col, plan)
    except Exception:  # noqa: BLE001 - not being able to revert later must not stop the move
        snapshot = None
    moved = execute_move(col, plan)   # if this fails, nothing changed and the last move's snapshot stays as it was
    try:
        if snapshot is None:
            raise ValueError("no snapshot")
        save_snapshot(snapshot)
    except Exception:  # noqa: BLE001
        clear_snapshot()   # never leave an older move's snapshot to be "reverted" by mistake
    return moved


def revert_text(snap: dict) -> str:
    """The confirmation question for reverting."""
    n = len(snap["cards"])
    lines = []
    if n:
        lines.append(f"Put {n} AnKing card{'s' if n != 1 else ''} back where {'they were' if n != 1 else 'it was'} "
                     "before the last Move to subdeck?")
    s, u = len(snap.get("suspended", [])), len(snap.get("unsuspended", []))
    if s or u:
        what = " and ".join(p for p in (s and f"unsuspend the {s} card{'s' if s != 1 else ''} of yours it suspended",
                                        u and f"suspend again the {u} card{'s' if u != 1 else ''} of yours it unsuspended") if p)
        lines.append(("Also " if n else "") + (what if n else what[0].upper() + what[1:]) + ("." if n else "?"))
    if snap.get("created"):
        lines.append("Removes the subdeck" + ("s " if len(snap["created"]) != 1 else " ")
                     + ", ".join(f'"{t}"' for t in snap["created"]) + " it created, if left empty.")
    lines.append("You can undo this with Edit > Undo.")
    return "\n\n".join(lines)


def revert_move(col: Any, snap: dict) -> dict:
    """Put the snapshot's cards back into the decks they were in, then remove the subdecks that move created if they
    are empty now (no cards, no subdecks of their own). One undo step. Cards or decks deleted since are skipped.
    The cards of yours it suspended are unsuspended again (if still suspended) and those it unsuspended are suspended
    again. {"moved": cards put back, "removed": [deck names removed], "skipped": cards that couldn't go back,
            "unsuspended": cards of yours unsuspended again, "suspended": cards of yours suspended again}"""
    out: dict[str, Any] = {"moved": 0, "removed": [], "skipped": 0, "unsuspended": 0, "suspended": 0}
    by_deck: dict[int, list[int]] = {}
    for cid, did in snap["cards"].items():
        by_deck.setdefault(int(did), []).append(int(cid))
    pos = col.add_custom_undo_entry(REVERT_LABEL)
    try:
        for key, queue_now in (("suspended", "queue = -1"), ("unsuspended", "queue >= 0")):
            ids = [int(c) for c in snap.get(key, [])]
            if not ids:
                continue
            now = [int(c) for c in col.db.list(
                f"select id from cards where id in ({','.join(map(str, ids))}) and {queue_now}")]
            if key == "suspended" and now:
                col.sched.unsuspend_cards(now)
                out["unsuspended"] = len(now)
            elif now:
                col.sched.suspend_cards(now)
                out["suspended"] = len(now)
        for did, cids in by_deck.items():
            alive = [int(c) for c in col.db.list(f"select id from cards where id in ({','.join(map(str, cids))})")]
            out["skipped"] += len(cids) - len(alive)
            if not alive or col.decks.get(did, default=False) is None:
                out["skipped"] += len(alive)
                continue
            col.set_deck(alive, did)
            out["moved"] += len(alive)
        for name in snap.get("created", []):
            did = col.decks.id_for_name(name)
            if not did or list(col.decks.children(did)):
                continue
            if col.db.scalar("select count() from cards where did = ? or odid = ?", did, did):
                continue
            col.decks.remove([did])
            out["removed"].append(name)
    finally:
        col.merge_undo_entries(pos)
    return out


def reverted_text(result: dict) -> str:
    n = result["moved"]
    lines = [f"Put {n} card{'s' if n != 1 else ''} back where {'they were' if n != 1 else 'it was'}."] if n \
        or not (result.get("unsuspended") or result.get("suspended")) else []
    if result.get("unsuspended"):
        n_u = result["unsuspended"]
        lines.append(f"Unsuspended {n_u} card{'s' if n_u != 1 else ''} of yours again.")
    if result.get("suspended"):
        n_s = result["suspended"]
        lines.append(f"Suspended {n_s} card{'s' if n_s != 1 else ''} of yours again.")
    if result["removed"]:
        lines.append("Removed " + ", ".join(result["removed"]) + ".")
    if result["skipped"]:
        lines.append(f"{result['skipped']} card{'s were' if result['skipped'] != 1 else ' was'} deleted, or "
                     "its deck was, since the move, and left alone.")
    return "\n".join(lines)


def can_revert() -> bool:
    """For the menu: is there a move to revert for the open collection?"""
    from aqt import mw

    return mw is not None and mw.col is not None and load_snapshot(mw.col) is not None


def revert_last_move() -> None:
    """AIConnector > Revert last AnKing subdeck move: asks, reverts, and forgets the snapshot."""
    from aqt import mw
    from aqt.utils import askUser, showInfo

    if mw.col is None:
        return
    snap = load_snapshot(mw.col)
    if snap is None:
        showInfo("There is no Move to subdeck to revert.", parent=mw, title=REVERT_LABEL)
        return
    confirm = ask_move or (lambda text: askUser(text, parent=mw, title=REVERT_LABEL, defaultno=True))
    if not confirm(revert_text(snap)):
        return
    result = revert_move(mw.col, snap)
    clear_snapshot()
    _refresh_anki(mw)
    showInfo(reverted_text(result), parent=mw, title=REVERT_LABEL)


def done_text(moved: int, plan: dict) -> str:
    """The headline after moving."""
    lines = [f"Moved {moved} card{'s' if moved != 1 else ''} into " + ", ".join(plan["move"]) + "."] \
        if plan["move"] else []
    lines += _suspend_note(plan, done=True)
    lines += [("(Subdeck already existed.)" if len(plan["move"]) == 1 else "(Existing subdecks reused.)")
              ] if plan["move"] and all(t in plan.get("existing", []) for t in plan["move"]) else []
    return "\n".join(lines + _left_alone(plan))


def concept_cell(score: dict | None) -> str:
    """The Concept match column: the concept score, or blank when there was nothing to compare."""
    return "" if score is None else f"{score['score']:.2f}"


def _refresh_anki(mw: Any) -> None:
    """Let Anki's windows (deck list, Browser, undo menu) see the move, the same way the add-on's tools do."""
    try:
        from . import tools

        tools._refresh_gui()
    except Exception:  # noqa: BLE001 - a stale screen is better than a crash
        for name in ("reset", "update_undo_actions"):
            try:
                getattr(mw, name)()
            except Exception:  # noqa: BLE001
                pass


def _deck_picker(names: list[str]):
    """A QComboBox of the full deck names (so currentText()/findText()/setCurrentText() keep working) whose dropdown
    is a collapsible deck tree with a filter box, like Anki's deck list, instead of one long flat list."""
    from aqt.qt import QComboBox, QFrame, QKeyEvent, QLineEdit, QPoint, Qt, QTreeWidget, QTreeWidgetItem, QVBoxLayout

    role = Qt.ItemDataRole.UserRole

    class DeckPicker(QComboBox):
        def __init__(self) -> None:
            super().__init__()
            self.addItems(names)
            self._tree_data = deck_tree(names)
            self._popup: Any = None

        def showPopup(self) -> None:  # noqa: N802 (Qt override)
            popup = QFrame(self, Qt.WindowType.Popup)
            popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            popup.setFrameShape(QFrame.Shape.StyledPanel)
            layout = QVBoxLayout(popup)
            layout.setContentsMargins(4, 4, 4, 4)
            search = QLineEdit()
            search.setPlaceholderText("Filter decks")
            search.setClearButtonEnabled(True)
            layout.addWidget(search)
            tree = QTreeWidget()
            tree.setHeaderHidden(True)
            tree.setUniformRowHeights(True)
            layout.addWidget(tree)
            items: list[Any] = []
            current = self.currentText()
            current_item = None

            def add(parent: Any, node: dict) -> None:
                nonlocal current_item
                item = QTreeWidgetItem(parent, [node["label"]])
                item.setData(0, role, node["name"])
                item.setToolTip(0, node["name"])
                if not node["pickable"]:
                    item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                    font = item.font(0)
                    font.setItalic(True)
                    item.setFont(0, font)
                if node["name"] == current:
                    current_item = item
                items.append(item)
                for child in node["children"]:
                    add(item, child)

            for node in self._tree_data:
                add(tree, node)
            if current_item is not None:
                parent = current_item.parent()
                while parent is not None:
                    parent.setExpanded(True)
                    parent = parent.parent()
                tree.setCurrentItem(current_item)

            def pick(item: Any) -> None:
                if item is None:
                    return
                if not item.flags() & Qt.ItemFlag.ItemIsSelectable:
                    item.setExpanded(not item.isExpanded())
                    return
                i = self.findText(item.data(0, role))
                if i >= 0:
                    self.setCurrentIndex(i)
                popup.close()

            def apply_filter(text: str) -> None:
                if not text.strip():
                    for item in items:
                        item.setHidden(False)
                    tree.collapseAll()
                    if current_item is not None:
                        tree.setCurrentItem(current_item)
                        tree.scrollToItem(current_item)
                    return
                for item in reversed(items):  # children before parents: a parent stays to show a matching child
                    shown = deck_matches_filter(item.data(0, role), text) or any(
                        not item.child(k).isHidden() for k in range(item.childCount()))
                    item.setHidden(not shown)
                tree.expandAll()
                first = next((it for it in items if not it.isHidden() and it.flags() & Qt.ItemFlag.ItemIsSelectable
                              and deck_matches_filter(it.data(0, role), text)), None)
                if first is not None:
                    tree.setCurrentItem(first)
                    tree.scrollToItem(first)

            def search_keys(event: QKeyEvent) -> None:
                if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    pick(tree.currentItem())
                elif event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_PageDown, Qt.Key.Key_PageUp):
                    tree.setFocus()
                    tree.keyPressEvent(event)
                else:
                    QLineEdit.keyPressEvent(search, event)

            search.keyPressEvent = search_keys
            search.textChanged.connect(apply_filter)
            tree.itemClicked.connect(lambda item, _col: pick(item))
            tree.itemActivated.connect(lambda item, _col: pick(item))
            def forget(*_: Any, mine: Any = popup) -> None:  # only if no newer dropdown has opened since
                if self._popup is mine:
                    self._popup = None

            popup.destroyed.connect(forget)
            self._popup = popup

            screen = self.screen().availableGeometry()
            width = max(self.width(), 360)
            height = min(460, max(200, screen.height() // 2))
            pos = self.mapToGlobal(QPoint(0, self.height()))
            if pos.y() + height > screen.bottom():
                pos = self.mapToGlobal(QPoint(0, -height))
            popup.setGeometry(pos.x(), max(screen.top(), pos.y()), width, height)
            popup.show()
            search.setFocus()
            if current_item is not None:
                tree.scrollToItem(current_item)

        def hidePopup(self) -> None:  # noqa: N802 (Qt override)
            if self._popup is not None:
                self._popup.close()
            super().hidePopup()

    return DeckPicker()


def show_window() -> None:
    from aqt import mw
    from aqt.qt import (QAbstractItemView, QBrush, QCheckBox, QColor, QDialog, QDoubleSpinBox, QHBoxLayout, QHeaderView,
                        QFormLayout, QLabel, QProgressBar, QPushButton, Qt,
                        QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)
    from aqt.utils import askUser, showWarning

    if mw.col is None:
        showWarning("Open a profile first.")
        return
    all_names = [d.name for d in mw.col.decks.all_names_and_ids()]
    decks = deck_choices(all_names)
    anking = anking_decks(all_names)
    if not decks:
        showWarning("You have no decks besides AnKing ones to match.")
        return

    dialog = QDialog(mw)
    dialog.setWindowTitle("AIConnector: Find matching AnKing cards")
    layout = QVBoxLayout(dialog)

    intro_row = QHBoxLayout()
    intro = QLabel(INTRO)
    intro.setWordWrap(True)
    intro_row.addWidget(intro, 1)
    how = QToolButton()
    how.setObjectName("how_it_works")
    how.setText("How it works")
    how.setCheckable(True)
    how.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    how.setArrowType(Qt.ArrowType.RightArrow)
    how.setAutoRaise(True)
    intro_row.addWidget(how, 0, Qt.AlignmentFlag.AlignTop)
    layout.addLayout(intro_row)
    intro_more = QLabel(INTRO_MORE)
    intro_more.setObjectName("intro_more")
    intro_more.setWordWrap(True)
    intro_more.setStyleSheet("color: gray")
    intro_more.hide()
    layout.addWidget(intro_more)
    how.toggled.connect(lambda on: (how.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow),
                                    intro_more.setVisible(on)))
    mode_banner = QLabel()
    mode_banner.setObjectName("mode_banner")
    mode_banner.setWordWrap(True)
    mode_banner.setTextFormat(Qt.TextFormat.RichText)
    layout.addWidget(mode_banner)

    def show_mode(mode: str, why: str = "") -> None:
        text, style = banner(mode, why)
        mode_banner.setText(text)
        mode_banner.setStyleSheet(style)

    deck_row = QHBoxLayout()
    deck_row.addWidget(QLabel("Your deck:"))
    deck_box = _deck_picker(decks)
    deck_box.setMinimumWidth(320)
    deck_row.addWidget(deck_box, 1)
    deck_count = QLabel()
    deck_row.addWidget(deck_count)
    layout.addLayout(deck_row)
    target = QLabel(f"Matching to: <b>{' + '.join(anking)}</b>" if anking else
                    "<span style='color:#c62828'>No AnKing deck found. Download AnKing first.</span>")
    target.setWordWrap(True)
    layout.addWidget(target)


    results_panel = QWidget()
    results_layout = QVBoxLayout(results_panel)
    results_layout.setContentsMargins(0, 0, 0, 0)
    headline = QLabel("Click Find matches to start.")
    headline.setWordWrap(True)
    headline.setStyleSheet("font-weight: bold")
    results_layout.addWidget(headline)
    # Under the bold headline (what matched, what's selected): the finer print, in grey (the cutoffs in use, where
    # Move to subdeck goes and what it does, Cram picks).
    details = QLabel("")
    details.setObjectName("headline_details")
    details.setWordWrap(True)
    details.setStyleSheet("color: gray")
    details.hide()
    results_layout.addWidget(details)
    table = QTableWidget(0, len(COLUMNS))
    table.setHorizontalHeaderLabels(COLUMNS)
    for i, name in enumerate(COLUMNS):
        table.horizontalHeaderItem(i).setToolTip(COLUMN_TIPS[name])
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)   # the colours are the selection
    table.setWordWrap(True)
    header = table.horizontalHeader()
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
    for c in range(2, len(COLUMNS)):
        header.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
    results_layout.addWidget(table, 1)
    layout.addWidget(results_panel, 1)

    progress_bar = QProgressBar()
    progress_bar.hide()
    layout.addWidget(progress_bar)

    buttons = QHBoxLayout()
    find = QPushButton("Find matches")
    find.setDefault(True)
    cloud_service = _sapbert_service()     # SapBERT in the cloud is always used when it is set up (the default)
    show_mode("online" if cloud_service is not None else "offline")
    table.setColumnHidden(COLUMNS.index("Concept match"), cloud_service is not None)   # an offline-only score
    move = QPushButton("Move to subdeck")
    move.setToolTip("Move the matches into an AnKing subdeck named after your deck")
    move.hide()      # shows up once Find matches has been clicked
    cram = QPushButton("Cram picks")
    cram.setObjectName("cram")
    cram.setToolTip(CRAM_TIP)
    cram.hide()      # shows up with the results
    close = QPushButton("Close")
    move.setEnabled(False)
    advanced = QToolButton()
    advanced.setObjectName("advanced")
    advanced.setText("Advanced")
    advanced.setCheckable(True)
    advanced.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    advanced.setArrowType(Qt.ArrowType.RightArrow)
    advanced.setAutoRaise(True)
    buttons.addWidget(find)
    buttons.addWidget(move)
    buttons.addWidget(cram)
    buttons.addStretch()
    buttons.addWidget(advanced)
    buttons.addWidget(close)
    layout.addLayout(buttons)
    close.clicked.connect(dialog.reject)

    # Advanced (folded away by default): the two cutoffs.
    advanced_panel = QWidget()
    advanced_panel.setObjectName("advanced_panel")
    form = QFormLayout(advanced_panel)
    form.setContentsMargins(8, 0, 0, 0)

    def cutoff_box(name: str, value: float, tip: str) -> Any:
        box = QDoubleSpinBox()
        box.setObjectName(name)
        box.setRange(*CUTOFF_RANGE)
        box.setSingleStep(0.01)
        box.setDecimals(2)
        box.setValue(value)
        box.setToolTip(tip)
        box.setMaximumWidth(90)
        return box
    new_cutoff = cutoff_box("new_cutoff", NEW_CUTOFF, "Lowest match chance kept. Higher = fewer, surer matches; "
                            "lower = more matches to check.")
    sub_cutoff = cutoff_box("subdeck_cutoff", SUBDECK_CUTOFF,
                            "Matches already in another subdeck are also shown from this match chance, when it is lower "
                            "than the cutoff for new matches.")
    form.addRow("Cutoff for new matches:", new_cutoff)
    form.addRow("Show matches already in a subdeck from:", sub_cutoff)
    cutoffs_note = QLabel(CUTOFFS_OFFLINE_NOTE)
    cutoffs_note.setObjectName("cutoffs_note")
    cutoffs_note.setWordWrap(True)
    cutoffs_note.setStyleSheet("color: gray")
    cutoffs_note.hide()
    form.addRow(cutoffs_note)
    show_done = QCheckBox("Show matches already in the target subdeck (greyed out, disabled)")
    show_done.setObjectName("show_in_target")
    show_done.setToolTip("Off: an AnKing note that is already in the subdeck it would move to gets no row at all.")
    form.addRow(show_done)
    advanced_panel.hide()
    layout.addWidget(advanced_panel)

    def toggle_advanced(on: bool) -> None:
        advanced.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        advanced_panel.setVisible(on)
    advanced.toggled.connect(toggle_advanced)

    state: dict[str, Any] = {"running": False, "row_moves": [], "row_notes": [], "row_mine": [], "picked": set(),
                             "keep": set(), "present": [], "deck": "", "last_sapbert": None}

    def cutoff_changed(_value: float) -> None:
        last = state.get("last_sapbert")
        if last and not state["running"]:
            show_results(*last)
    new_cutoff.valueChanged.connect(cutoff_changed)
    sub_cutoff.valueChanged.connect(cutoff_changed)
    show_done.toggled.connect(lambda _on: state.get("last_args") and not state["running"]
                              and show_results(*state["last_args"]))

    def filler(r: int) -> bool:
        """Is row r a blank filler row (another AnKing match for the note of yours above)?"""
        first = table.item(r, 0)
        return r > 0 and first is not None and not first.text() and state["row_notes"][r] is not None

    def paint_row(r: int) -> None:
        """Colour row r from the selection: its AnKing cells green when that AnKing note is selected to move (purple
        when it matches 2+ of your notes), its Your card cell green when that note of yours is kept unsuspended."""
        note = state["row_notes"][r] if r < len(state["row_notes"]) else None
        if note in state.get("in_target", set()):
            return                                   # already in the target subdeck: stays greyed out
        plain_bg = QColor(*FILLER_SHADE) if filler(r) else QBrush()
        picked = bool(state["row_moves"][r]) and note in state["picked"]
        colour = QColor(*(PICK_PURPLE if state.get("shared", {}).get(note, 0) else PICK_GREEN)) if picked else None
        for c in range(1, len(COLUMNS)):
            item = table.item(r, c)
            if item is not None:
                item.setBackground(colour if colour is not None else plain_bg)
                item.setForeground(QColor(*PICK_TEXT) if colour is not None else QBrush())
        mine = state["row_mine"][r] if r < len(state["row_mine"]) else None
        first = table.item(r, 0)
        if mine is not None and first is not None:
            kept = mine in state["keep"]
            first.setBackground(QColor(*PICK_GREEN) if kept else plain_bg)
            first.setForeground(QColor(*PICK_TEXT) if kept else QBrush())

    def fill_table(rows: list[tuple[str, ...]]) -> None:
        table.blockSignals(True)
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            note = state["row_notes"][r]
            done = note in state.get("in_target", set())
            entries = state["row_moves"][r] if r < len(state["row_moves"]) else []
            shared = state.get("shared", {}).get(note, 0)
            mine = state["row_mine"][r] if r < len(state["row_mine"]) else None
            for c, value in enumerate(row):
                item = QTableWidgetItem(value)
                if c == 0 and mine is not None:
                    item.setToolTip(f"{value}\n\n{KEEP_TIP}")
                elif c >= 1 and entries:
                    tip = PICK_SHARED_TIP.format(n=shared) if shared >= 2 else PICK_TIP
                    item.setToolTip(f"{value}\n\n{tip}" if c == 1 else tip)
                elif c >= 1 and note is not None and not done:
                    item.setToolTip(f"{value}\n\n{CANT_MOVE_TIP}" if c == 1 else CANT_MOVE_TIP)
                elif c < 3:
                    item.setToolTip(value)
                if done:                              # already in the target subdeck: greyed out, disabled
                    item.setFlags(Qt.ItemFlag.NoItemFlags)
                    item.setForeground(QColor(150, 150, 150))
                    item.setToolTip(IN_TARGET_TIP)
                if r > 0 and not row[0] and note is not None:   # another match of the card above
                    item.setBackground(QColor(*FILLER_SHADE))
                    if c == 0:
                        item.setToolTip(SAME_CARD_TIP)
                table.setItem(r, c, item)
            paint_row(r)
        # Row numbers count your notes, not matches: a note's extra matches get no number of their own.
        labels, n = [], 0
        for r, row in enumerate(rows):
            if r == 0 or row[0] or state["row_notes"][r] is None:
                n += 1
                labels.append(str(n))
            else:
                labels.append("")
        table.setVerticalHeaderLabels(labels)
        table.blockSignals(False)
        table.resizeRowsToContents()

    def deck_changed() -> None:
        if mw.col is None:
            return
        nids = _deck_note_ids(mw.col, deck_box.currentText())
        n_cards = _deck_card_count(mw.col, deck_box.currentText())
        deck_count.setText(deck_count_text(len(nids), n_cards))

    def set_busy(busy: bool) -> None:
        state["running"] = busy
        find.setEnabled(not busy)
        if busy:
            move.setEnabled(False)
        deck_box.setEnabled(not busy)
        new_cutoff.setEnabled(not busy and state.get("cutoffs_apply", True))
        sub_cutoff.setEnabled(not busy and state.get("cutoffs_apply", True))
        progress_bar.setVisible(busy)

    def show_results(nids: list[int], texts: list[str], answers: list, found: dict, lookup: dict[int, str]) -> None:
        raw = found
        if found.get("engine") == "sapbert":    # the two cutoffs (Advanced), applied here: they need the collection
            candidates = sorted({m["note_id"] for r in found["results"] for m in r["matches"] if m["note_id"] in lookup})
            try:
                in_sub = notes_in_other_subdecks(mw.col, state["deck"], anking, candidates)
            except Exception:  # noqa: BLE001 - treat every match as new rather than crash
                in_sub = set()
            found = apply_cutoffs(found, in_sub, new_cutoff.value(), sub_cutoff.value())
        results, selection = found["results"], found["selection"]
        concept_scores = found.get("concept_scores", {})
        concept_unmatched = set(found.get("concept_unmatched", []))
        # One table row per AnKing note: a card with several matches gets one row each (the card's text only on the
        # first; the rest are blank filler), so a row always stands for exactly one AnKing note. Nothing starts
        # selected: clicking a match selects that AnKing note (on all its rows).
        rows: list[tuple[str, ...]] = []
        row_notes: list[int | None] = []
        row_mine: list[int | None] = []      # your note id on the first row of each of your matched notes
        state["present"] = [n for n in selection["note_ids"] if n in lookup]
        try:
            by_note = plan_subdeck_moves(mw.col, state["deck"], anking, state["present"])
        except Exception:  # noqa: BLE001 - no checkboxes rather than a crash
            by_note = {}
        row_moves: list[list[dict]] = []
        try:
            in_target = notes_in_target(mw.col, state["deck"], anking, state["present"])
        except Exception:  # noqa: BLE001 - hide nothing rather than crash
            in_target = set()
        state["in_target"] = in_target if show_done.isChecked() else set()
        try:
            subdeck_of = subdeck_names(mw.col, anking, state["present"])
        except Exception:  # noqa: BLE001 - a blank Subdeck column rather than a crash
            subdeck_of = {}
        for i, picks in enumerate(selection["per_card"]):
            mine = plain(texts[i])
            if picks and not show_done.isChecked():   # notes already in the target subdeck get no row
                picks = [n for n in picks if n not in in_target]
                if not picks:
                    continue
            if picks:
                info = {m["note_id"]: m for m in results[i]["matches"]}
                for k, n in enumerate(picks):
                    m = info.get(n) or {"note_id": n, "score": 0.0, "system": ""}
                    sc = concept_scores.get((i, n))
                    match_text = plain(lookup[n]) if n in lookup else f"AnKing note {n} (not in your AnKing deck)"
                    score = float(m.get("score") or 0) if m.get("score") is not None else 0.0
                    rows.append((mine if k == 0 else "", match_text, subdeck_of.get(n, ""), f"{score:.2f}",
                                 concept_cell(sc),
                                 m.get("system") or ""))
                    row_notes.append(n)
                    row_mine.append(nids[i] if k == 0 and i < len(nids) else None)
                    row_moves.append([by_note[n]] if n in by_note else [])
            else:
                rows.append((mine, "No AnKing match for the same concept" if i in concept_unmatched
                             else "No close match", "", "", "", ""))
                row_notes.append(None)
                row_mine.append(None)
                row_moves.append([])
        # Your notes and their AnKing matches (ones in your AnKing deck). Move to subdeck suspends the cards of a note
        # only if one of its matches ends up in the target subdeck (after your clicks), unless you kept it (green).
        state["nids"] = list(nids)
        state["mine_picks"] = {nids[i]: [n for n in picks if n in lookup]
                               for i, picks in enumerate(selection["per_card"]) if i < len(nids)}
        state["row_moves"] = row_moves
        state["shared"] = shared_notes(selection["per_card"])
        state["row_notes"] = row_notes
        state["row_mine"] = row_mine
        fill_table(rows)
        table.setColumnHidden(COLUMNS.index("Concept match"), found.get("engine") == "sapbert")  # offline-only score
        engine = "sapbert" if found.get("engine") == "sapbert" else "offline"
        score_header = table.horizontalHeaderItem(COLUMNS.index("Score"))
        score_header.setText(SCORE_HEADER[engine])   # online it is the match chance, the words the headline uses
        score_header.setToolTip(SCORE_TIP[engine])
        # The two cut-offs (Advanced) only steer online matching: offline, grey them out and say so, rather than show a
        # 0.70 cut-off next to kept matches scoring 0.37.
        state["cutoffs_apply"] = found.get("engine") == "sapbert"
        new_cutoff.setEnabled(state["cutoffs_apply"] and not state["running"])
        sub_cutoff.setEnabled(state["cutoffs_apply"] and not state["running"])
        cutoffs_note.setVisible(not state["cutoffs_apply"])
        state["last_args"] = (nids, texts, answers, raw, lookup)
        state["last_sapbert"] = (nids, texts, answers, raw, lookup) if found.get("engine") == "sapbert" else None
        state["shown"] = (texts, found, lookup)
        state["unrecorded"] = (texts, found, lookup) if found.get("engine") == "sapbert" else None
        state["cram_line"] = ""
        update_headline()
        move.setEnabled(bool(state["present"]))
        cram.setVisible(True)
        cram.setEnabled(any(state["row_moves"]))

    def record_try(judged: bool) -> None:
        """Log this try for the weekly feedback batch (anking_feedback.py): once, with the boxes as they are now when
        the user moved (judged), or with no judgement when they re-ran Find or closed the window. Never raises."""
        pending, state["unrecorded"] = state.get("unrecorded"), None
        if not pending:
            return
        try:
            texts_, found_, lookup_ = pending
            kept = ({n for n in state["present"]} - unticked_notes()) if judged else None
            anking_feedback.append(anking_feedback.build_record(found_, texts_, lookup_, kept))
        except Exception:  # noqa: BLE001 - feedback must never get in the way
            pass

    def unticked_notes() -> set[int]:
        """The AnKing notes that could move (they have a row that can be selected) but aren't selected."""
        return {note for r, note in enumerate(state["row_notes"])
                if note is not None and state["row_moves"][r] and note not in state["picked"]}

    def update_headline() -> None:
        """The headline for the results shown (bold: what matched and what's selected), and under it, in grey, the
        finer print (cutoffs, where Move to subdeck goes and what it does)."""
        if not state.get("shown"):
            return
        texts, found, lookup = state["shown"]
        selection = found["selection"]
        present = [n for n in selection["note_ids"] if n in lookup]
        text = summary_text(found["best_systems"], len(texts), len(selection["unmatched"]),
                            len(selection["note_ids"]), len(present), found.get("concept_dropped", 0))
        fine: list[str] = []
        if found.get("engine") == "sapbert":
            fine.append(deck_note(found["min_score"], found["subdeck_min_score"], found.get("rerank_note", ""),
                                  tag_found_count(found)))
        elif state.get("offline_note"):
            text = state["offline_note"] + "\n" + text
        movable = {note for r, note in enumerate(state["row_notes"]) if note is not None and state["row_moves"][r]}
        k = len(movable & state["picked"])
        if movable:
            text += f"\nSelected to move: {k} of {len(movable)} AnKing note{'s' if len(movable) != 1 else ''}."
        kept = len(set(state["keep"]) & {m for m in state["row_mine"] if m is not None})
        if kept:
            text += f"\nKept unsuspended: {kept} note{'s' if kept != 1 else ''} of yours."
        if state.get("cram_line"):
            fine.append(state["cram_line"])
        if state["present"]:
            target_name = f"{anking[0]}::{state['deck']}" if anking else state["deck"]
            fine.append(f'Move to subdeck → "{target_name.split("::")[-1]}"'
                        + (" (suspends your cards whose match you selected; your other cards stay as they are)."
                           if texts else "."))
            headline.setToolTip(target_name)
        headline.setText(text)
        details.setText("\n".join(fine))
        details.setVisible(bool(fine))

    def run() -> None:
        if state["running"] or mw.col is None:
            return
        record_try(False)
        deck = deck_box.currentText()          # also names the subdeck
        nids = _deck_note_ids(mw.col, deck)
        texts, answers = _note_parts(mw.col, nids)
        table.setRowCount(0)
        details.hide()                          # the last results' fine print
        state["deck"] = deck
        state["shown"] = None
        state["picked"] = set()                 # new matches: nothing selected yet
        state["nids"], state["mine_picks"] = [], {}
        state["keep"] = load_keep(mw.col)       # notes kept unsuspended (green) are remembered between windows
        move.show()
        move.setEnabled(False)
        cram.hide()
        if not texts:
            headline.setText(summary_text([], 0, 0, 0, 0))
            return
        service = cloud_service
        everything = None
        tags = None
        state["offline_note"] = ""
        if service is not None:
            try:
                ak_ids = _anking_deck_ids(mw.col, anking)
                everything = _anking_all(mw.col, ak_ids)
            except Exception:  # noqa: BLE001 - match offline instead
                service = None
        if service is not None:
            try:
                tags = _anking_tags(mw.col, ak_ids)
            except Exception:  # noqa: BLE001 - match without the tag search rather than offline
                tags = None
        show_mode("online" if service else "offline")
        headline.setText(f"Matching {len(texts):,} cards from {deck}...")
        progress_bar.setRange(0, len(texts))
        progress_bar.setValue(0)
        set_busy(True)

        def progress(done: int, total: int) -> None:
            if done == total or done % 25 == 0:
                mw.taskman.run_on_main(lambda d=done: progress_bar.setValue(d))

        def stopped(e: Exception) -> None:
            mw.taskman.run_on_main(lambda: (set_busy(False), headline.setText(
                f"Matching stopped: {type(e).__name__}: {e}")))

        def work() -> None:
            # With SapBERT: one call to the cloud for the whole deck (background). Without, or if it fails: pass 1
            # (index) in the background, then the AnKing texts from the collection (main thread), then pass 2
            # (answers) in the background again.
            if service is not None:
                try:
                    found = sapbert_matches(texts, everything, service, progress, tags=tags)
                    return mw.taskman.run_on_main(
                        lambda: (set_busy(False), show_results(nids, texts, answers, found, everything)))
                except Exception as e:  # noqa: BLE001 - match offline instead, and say why
                    if type(e).__name__ == "SapbertBusy":   # near capacity: say so and stop (try again later)
                        return mw.taskman.run_on_main(lambda: (set_busy(False), show_mode("busy"), headline.setText(
                            "The cloud is busy right now. Click Find matches again in a few minutes.")))
                    why = str(e) if type(e).__name__ == "SapbertError" else f"{type(e).__name__}: {e}"
                    state["offline_note"] = "Matching service unavailable: offline matches."
                    mw.taskman.run_on_main(lambda: (show_mode("fallback", why), progress_bar.setValue(0), headline.setText(
                        f"Matching {len(texts):,} cards offline...")))
            try:
                found = find_matches(texts, progress)
            except Exception as e:  # noqa: BLE001 - never crash Anki
                return stopped(e)
            mw.taskman.run_on_main(lambda: fetch_anking(found))

        def fetch_anking(found: dict) -> None:
            if mw.col is None:
                return set_busy(False)
            try:
                lookup = _anking_lookup(mw.col, found["selection"]["note_ids"], _anking_deck_ids(mw.col, anking))
            except Exception as e:  # noqa: BLE001
                return stopped(e)
            headline.setText(f"Checking {sum(len(p) for p in found['selection']['per_card']):,} possible matches...")
            progress_bar.setValue(0)
            threading.Thread(target=check_concepts, args=(found, lookup), name="aiconnector-anking-concepts",
                             daemon=True).start()

        def check_concepts(found: dict, lookup: dict[int, str]) -> None:
            try:
                refined = refine_by_concept(found, texts, lookup, concept_matcher(), progress=progress)
            except Exception as e:  # noqa: BLE001
                return stopped(e)
            mw.taskman.run_on_main(lambda: (set_busy(False), show_results(nids, texts, answers, refined, lookup)))

        threading.Thread(target=work, name="aiconnector-anking", daemon=True).start()

    def cell_clicked(r: int, c: int) -> None:
        """Clicking a cell selects or unselects: an AnKing match (any of its cells but Your card) toggles that AnKing
        note for Move to subdeck on every row it shows on; Your card toggles keeping that note of yours unsuspended,
        saved at once. Nothing moves or changes until Move to subdeck is clicked."""
        if state["running"] or r >= len(state["row_notes"]):
            return
        note = state["row_notes"][r]
        if note in state.get("in_target", set()):
            return
        if c == 0:
            mine = state["row_mine"][r] if r < len(state["row_mine"]) else None
            if mine is None or mw.col is None:
                return
            (state["keep"].discard if mine in state["keep"] else state["keep"].add)(mine)
            try:
                save_keep(mw.col, state["keep"])
            except Exception:  # noqa: BLE001 - still used for this window's move
                pass
            paint_row(r)
        else:
            if note is None or not state["row_moves"][r]:
                return
            (state["picked"].discard if note in state["picked"] else state["picked"].add)(note)
            state["cram_line"] = ""          # the selection is the user's own again
            for other, other_note in enumerate(state["row_notes"]):
                if other_note == note:
                    paint_row(other)
        move.setEnabled(bool(state["present"]))   # back on after "Nothing to move."
        update_headline()   # the counts at the top follow the clicks

    def cram_select() -> None:
        """Cram picks: select only each card's surest AnKing match (cram_picks), replacing the clicks so far."""
        if state["running"] or not state.get("shown"):
            return
        texts_, found_, _lookup = state["shown"]
        movable = {note for r, note in enumerate(state["row_notes"]) if note is not None and state["row_moves"][r]}
        try:
            done = notes_in_target(mw.col, state["deck"], anking, state["present"]) if mw.col is not None else set()
        except Exception:  # noqa: BLE001 - nothing counts as already there
            done = set()
        picks, covered = cram_picks(found_, movable, done, state.get("nids"), state.get("keep", set()))
        state["picked"] = picks
        for r in range(len(state["row_notes"])):
            paint_row(r)
        state["cram_line"] = cram_text(len(picks), covered, len(texts_), found_.get("engine") == "sapbert")
        move.setEnabled(bool(state["present"]))
        update_headline()

    def checked_entries(picked: bool = True) -> list[dict]:
        """The move entries of the selected AnKing notes (or of the unselected ones, when asked), no repeats."""
        out, seen = [], set()
        for r, entries in enumerate(state["row_moves"]):
            if entries and (state["row_notes"][r] in state["picked"]) == picked:
                for e in entries:
                    if id(e) not in seen:
                        seen.add(id(e))
                        out.append(e)
        return out

    def move_to_subdeck() -> None:
        if state["running"] or mw.col is None or not state["present"]:
            return
        plan = plan_move(mw.col, state["deck"], anking, state["present"])
        add_ticked(mw.col, plan, checked_entries())
        drop_unticked(plan, checked_entries(False))
        try:
            matched_mine = matched_after_move(mw.col, plan, anking, state["deck"], state.get("mine_picks", {}),
                                              selected=state["picked"])
            plan.update(plan_suspend(mw.col, [state["deck"]], state.get("nids", []), matched_mine,
                                     keep=state.get("keep", set()), anking=anking))
        except Exception:  # noqa: BLE001 - still move the AnKing cards
            plan.update({"suspend": [], "unsuspend": [], "kept": []})
        if not has_changes(plan):
            headline.setText("\n".join(["Nothing to move."] + _left_alone(plan)))
            move.setEnabled(False)
            return
        confirm = ask_move or (lambda text: askUser(text, parent=dialog, title="Move matched AnKing cards",
                                                    defaultno=True))   # Enter never moves cards by accident
        if not confirm(move_text(plan)):
            return
        try:
            moved = move_and_remember(mw.col, plan)
        except Exception as e:  # noqa: BLE001 - the move put everything back; say so instead of crashing
            _refresh_anki(mw)
            headline.setText(f"Move to subdeck stopped ({type(e).__name__}: {e}). Nothing was changed: "
                             "your deck and the AnKing deck are as they were.")
            return
        record_try(True)
        _refresh_anki(mw)
        state["shown"] = None   # keep saying what was moved, even if something is clicked afterwards
        details.hide()
        headline.setText(done_text(moved, plan))
        move.setEnabled(False)
        cram.setEnabled(False)

    deck_box.currentIndexChanged.connect(lambda _i: deck_changed())
    find.clicked.connect(run)
    move.clicked.connect(move_to_subdeck)
    cram.clicked.connect(cram_select)
    table.cellClicked.connect(cell_clicked)

    # Load the index in the background so the window opens at once.
    find.setEnabled(False)

    def load() -> None:
        try:
            load_index()
        except Exception as e:  # noqa: BLE001
            err = e
            mw.taskman.run_on_main(lambda: headline.setText(f"Couldn't load the AnKing index: {err}"))
            return

        mw.taskman.run_on_main(lambda: find.setEnabled(bool(anking) and not state["running"]))

    threading.Thread(target=load, name="aiconnector-anking-load", daemon=True).start()

    def send_feedback() -> None:   # the weekly batch (Sundays); off the main thread, silent
        post = _feedback_poster()
        if post is not None:
            anking_feedback.maybe_upload(post)

    threading.Thread(target=send_feedback, name="aiconnector-anking-feedback", daemon=True).start()
    deck_changed()
    dialog.resize(940, 620)
    dialog.exec()
    record_try(False)
