"""AIConnector > Find matching AnKing cards...: pick one of your own decks (not the AnKing deck), optionally tick the
body systems it covers, and the bundled AnKing Step 1 v12 matcher (anking_bundle/) finds the notes in your AnKing deck
(always the one downloaded as "AnKing Step Deck", "AnKingMed" or "AnKing") that best fit each of your cards, and which AnKing systems fit the deck as a whole.

With internet (the default when the add-on's sapbert_url is set): Find matches sends the deck's card text to SapBERT
in the cloud (sapbert_client.py, through the relay), which compares each card with ALL of AnKing and returns the best
AnKing notes with a SapBERT score (0.80 and up = the same fact). "Use SapBERT in the cloud" next to Find matches turns
it off. If SapBERT can't be reached, Find matches says why and matches offline instead:

Works fully offline: Find matches runs in two passes on the bundled data (no network) and never changes the
collection:
  1. the bundled index finds up to CANDIDATES AnKing notes on the same topic as each of your cards (keywords and
     lexicon entities across the whole card);
  2. the concept check (anking_concept.py) scores each pair with two medical text-embedding models (PubMedBERT and
     SapBERT, static, bundled) plus the index score, drops pairs that test something else, and keeps the best TOP_K
     per card. Without the embedding files it falls back to the index alone.
"Move to subdeck" (shows up once Find matches has been clicked) can move the matches straight away, so AnKing
subdecks can be made with no internet. It asks first and is one Edit > Undo step, and moves the matched AnKing cards
into a new subdeck of the AnKing deck with the same name as your deck: matches for "Pharm" go to
"AnKing Step Deck::Pharm". Only cards sitting directly in the AnKing deck move; a card already in a subdeck under it
(for example moved there for another of your decks that overlaps) stays where it is.

Optional AI check (needs internet): Find matches also saves every (your note, matched AnKing note) pair to the match
cache (anking_cache.py), each side labelled. "Check with AI" sends one short request (no card text) into the AI
sidebar's chat for the AI chosen in AIConnector > AI sidebar settings. The AI, connected to Anki, reads the pairs
with the add-on's anking_matches tool and removes the ones that aren't the same concept with anking_matches_prune.
The window watches the cache and reloads by itself whenever it changes ("Reload" does the same by hand); Move then
moves only what's left. Nothing goes to the AI unless "Check with AI" is clicked (or the user asks their AI).

The pure helpers (no Qt) are at the top so tests can use them without Anki's GUI.
"""

from __future__ import annotations

import collections
import os
import re
import threading
from typing import Any, Callable

from . import anking_cache, anking_concept, anking_embed

BUNDLE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "anking_bundle")
INDEX_FILE = os.path.join(BUNDLE_DIR, "anking_index.bin.gz")
# The AnKing deck is always downloaded under one of these top-level names; matches always resolve into it.
ANKING_DECK_NAMES = ("AnKing Step Deck", "AnKingMed", "AnKing")
MIN_SCORE = 0.35   # the bundle's own (untuned) default for "this AnKing note fits"
CANDIDATES = 8     # AnKing notes the index pass hands to the concept check per card of yours
CANDIDATE_MARGIN = 0.25  # ... within this much of that card's best index score
TOP_K = 3          # AnKing notes kept per card of yours, after the concept check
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


def find_matches(texts: list[str], systems: list[str] | None,
                 progress: Callable[[int, int], None] | None = None) -> dict:
    """Pass 1, the index. systems = the ticked hints (None/[] = work them out per card).
    Returns {"results": per card, "selection": AnKingIndex.select(...) with up to CANDIDATES per card,
    "best_systems": [(system, n_cards)]}. refine_by_concept() then runs pass 2 on the candidates."""
    idx = load_index()
    results = idx.match_cards(texts, systems=systems or None, top_k=CANDIDATES, progress=progress)
    selection = idx.select(results, min_score=MIN_SCORE, top_k=CANDIDATES, rel_margin=CANDIDATE_MARGIN)
    return {"results": results, "selection": selection, "best_systems": best_systems(results, selection)}


def best_systems(results: list[dict], selection: dict) -> list[tuple[str, int]]:
    """Which AnKing systems fit the deck best: the system of each matched card's best kept AnKing note, counted."""
    count: collections.Counter = collections.Counter()
    for i, picks in enumerate(selection["per_card"]):
        if picks:
            info = {m["note_id"]: m for m in results[i]["matches"]}
            count[info.get(picks[0], results[i]["matches"][0])["system"]] += 1
    return count.most_common()


def concept_matcher() -> Any:
    """The concept check (both embedding models loaded), or None when the add-on lacks their files."""
    return anking_concept.ConceptMatcher() if anking_embed.available() else None


def refine_by_concept(found: dict, texts: list[str], lookup: dict[int, str], matcher: Any,
                      minimum: float = anking_concept.MIN_SCORE, top_k: int = TOP_K,
                      progress: Callable[[int, int], None] | None = None) -> dict:
    """Pass 2, the concept check, on the index's candidates (found from find_matches). lookup = {AnKing note id: its
    Text field}. A candidate is dropped when its concept score is below minimum, and the rest are ranked by it, best
    top_k kept. A candidate with no text to compare (not in the AnKing deck), or every candidate when matcher is
    None, keeps its place by index score after the scored ones. Returns found with "selection" replaced,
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
            if not anking_concept.keep(sc, minimum):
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


def sapbert_matches(texts: list[str], systems: list[str] | None, lookup: dict[int, str],
                    service: Callable[[], tuple[str, str]],
                    progress: Callable[[int, int], None] | None = None, min_score: float | None = None) -> dict:
    """Find matches with SapBERT in the cloud (sapbert_client): every card compared with all of AnKing. lookup =
    {AnKing note id: Text field} of EVERY note in the user's AnKing deck (only those can be matched). service()
    gives (url, key) and may contact the relay, so call this off the main thread. Ticked systems keep only matches
    in them (or with no system). Raises sapbert_client.SapbertError when the service can't help; the window then
    matches offline. Returns the same shape as refine_by_concept, plus "engine": "sapbert" and "seconds"."""
    from . import sapbert_client as sc

    url, key = service()
    idx = load_index()
    gi = idx.gi
    systems_of = {int(gi.ids[d]): idx.systems[gi.sysc[d]] for d in range(len(gi.ids)) if gi.sysc[d] >= 0}
    n = len(texts)
    out = sc.run(texts, lookup, lambda b: sc.post(url, key, b),
                 lambda: idx.match_cards(texts, systems=systems or None, top_k=sc.SHORTLIST), systems_of,
                 progress=(lambda i, total: progress(min(i * sc.MAX_QUERIES, n), n)) if progress else None)
    results = out["results"]
    if systems:
        wanted = set(systems) | {"Unassigned"}
        for r in results:
            r["matches"] = [m for m in r["matches"] if m.get("system") in wanted]
    found = {"results": results, "concept_scores": {}, "concept_dropped": 0, "concept_unmatched": [],
             "engine": "sapbert", "seconds": out["seconds"]}
    return reselect(found, min_score)


def reselect(found: dict, min_score: float | None) -> dict:
    """SapBERT results kept at another cutoff, without asking SapBERT again (the window's Cutoff box)."""
    from . import sapbert_client as sc

    cutoff = sc.MIN_SCORE if min_score is None else float(min_score)
    selection = sc.select(found["results"], cutoff)
    return {**found, "selection": selection, "best_systems": best_systems(found["results"], selection),
            "min_score": cutoff}


CUTOFF_RANGE = (0.50, 0.99)   # what the Cutoff box allows
CUTOFF_CONFIG = "sapbert_min_score"
DEFAULT_CUTOFF = 0.80          # = sapbert_client.MIN_SCORE (kept here so opening the window doesn't load SapBERT code)


def clamp_cutoff(value: Any) -> float:
    """A saved or typed cutoff, kept within CUTOFF_RANGE; anything unusable gives the default."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return DEFAULT_CUTOFF
    if v != v:  # NaN
        return DEFAULT_CUTOFF
    return round(min(max(v, CUTOFF_RANGE[0]), CUTOFF_RANGE[1]), 2)


def _addon_config() -> dict:
    try:
        from aqt import mw

        return mw.addonManager.getConfig(__name__.split(".")[0]) or {}
    except Exception:  # noqa: BLE001
        return {}


def _save_cutoff(value: float) -> None:
    """Remember the Cutoff box for next time (the add-on's config)."""
    try:
        from aqt import mw

        key = __name__.split(".")[0]
        config = mw.addonManager.getConfig(key) or {}
        if config.get(CUTOFF_CONFIG) != value:
            config[CUTOFF_CONFIG] = value
            mw.addonManager.writeConfig(key, config)
    except Exception:  # noqa: BLE001 - not remembered; the window still uses it
        pass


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


def _anking_all(col: Any, deck_ids: list[int]) -> dict[int, str]:
    """{note id: Text field} of every note with a card in the AnKing deck (read only)."""
    if not deck_ids:
        return {}
    dids = ",".join(str(int(d)) for d in deck_ids)
    rows = col.db.all(f"select id, flds from notes where id in (select nid from cards where did in ({dids}) "
                      f"or odid in ({dids}))")
    return {int(nid): flds.split("\x1f", 1)[0] for nid, flds in rows}


BANNERS = {   # mode -> (text, background, text colour); explicit colours so it reads in light and night mode
    "online": ("<b>Online: SapBERT in the cloud.</b> Find matches compares each card with all of AnKing. This deck's "
               "card text is sent to the add-on's SapBERT service, which keeps nothing.", "#e3f4e6", "#1b5e20"),
    "offline": ("<b>Offline: matching on this computer.</b> Find matches uses the bundled matcher; nothing leaves "
                "your computer.", "#eceff1", "#37474f"),
    "fallback": ("<b>Offline: SapBERT couldn't be reached{why}.</b> These results come from the bundled matcher on "
                 "this computer. Check your internet and click Find matches to try SapBERT again.",
                 "#fff3e0", "#8a4b00"),
}


def banner(mode: str, why: str = "") -> tuple[str, str]:
    """(text, style sheet) for the online/offline banner at the top of the window."""
    text, bg, fg = BANNERS[mode]
    return (text.format(why=f" ({why})" if why else ""),
            f"background: {bg}; color: {fg}; border-radius: 4px; padding: 6px 8px;")


SAPBERT_NOTE = "Matched with SapBERT in the cloud: each card compared with all of AnKing."


def sapbert_note(cutoff: float) -> str:
    return f"{SAPBERT_NOTE} Kept: Score {cutoff:.2f} and up (change it in Cutoff)."


def summary_text(best: list[tuple[str, int]], n_cards: int, n_unmatched: int, n_notes: int, n_present: int,
                 n_dropped: int = 0) -> str:
    """The headline above the results table. n_dropped = pairs the concept check removed."""
    if n_cards == 0:
        return "That deck has no cards to match."
    if not best:
        return (f"None of your {n_cards} cards has a close AnKing Step 1 match. Try ticking the systems the deck "
                "covers, or pick another deck."
                + (f" (The concept check removed {n_dropped} match{'es' if n_dropped != 1 else ''} on the same "
                   "topic that test something else.)" if n_dropped else ""))
    top = ", ".join(f"{s} ({n} card{'s' if n != 1 else ''})" for s, n in best[:3])
    lines = [f"Best fitting AnKing systems: {top}.",
             f"{n_cards - n_unmatched} of your {n_cards} cards matched {n_notes} AnKing note{'s' if n_notes != 1 else ''}"
             + (f"; {n_unmatched} had no close match." if n_unmatched else ".")]
    if n_present < n_notes:
        lines.append(f"{n_notes - n_present} of those notes aren't in your AnKing deck.")
    if n_dropped:
        lines.append(f"The concept check removed {n_dropped} match{'es' if n_dropped != 1 else ''} on the same "
                     "topic that test something else.")
    return "\n".join(lines)


COLUMNS = ["Your card", "Best AnKing match", "Score", "Concept match", "System", "AI check"]
ASK_AI = "Check my AnKing matches"   # what the user can say to ChatGPT or Claude (connected to Anki) themselves
WATCH_MS = 1000                      # how often the window looks whether the AI changed the cache
RETRY = "click Find matches"


def ai_request(deck: str, n_pairs: int) -> str:
    """The one message put into the AI sidebar's chat. No card text: the AI pulls the pairs through the tools."""
    return (f"Using the Anki connector (AI Assistant Connector), check my AnKing matches for my deck \"{deck}\" "
            f"({n_pairs} pairs): get them with the anking_matches tool, decide for each pair whether the AnKing note "
            "tests the same concept as my note (not just the same topic): compare the answers first (your_answer "
            "and anking_answer), counting synonyms, abbreviations and generic/brand names as the same. Remove the "
            "ones that don't match with anking_matches_prune, and set done=true on the last call. Don't ask me "
            "first; just tell me how many you kept.")


def results_tsv(rows: list[tuple[str, ...]]) -> str:
    """Tab-separated copy of the results table, with a header row."""
    clean = lambda s: str(s).replace("\t", " ").replace("\n", " ")  # noqa: E731
    lines = ["\t".join(COLUMNS)]
    lines += ["\t".join(clean(c) for c in row) for row in rows]
    return "\n".join(lines)


# ---------------------------------------------------------------- the window (needs Anki)

def _deck_note_ids(col: Any, deck: str) -> list[int]:
    from anki.collection import SearchNode

    return list(col.find_notes(col.build_search_string(SearchNode(deck=deck))))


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
     "filtered": [card ids in a filtered deck right now]}"""
    plan: dict[str, Any] = {"move": {}, "already": [], "filtered": []}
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
    return plan


def move_text(plan: dict) -> str:
    """The confirmation question for a plan."""
    n = sum(len(c) for c in plan["move"].values())
    lines = [f"Move {n} matched AnKing card{'s' if n != 1 else ''} into "
             + ", ".join(f'"{t}"' for t in plan["move"]) + "?"]
    lines += _left_alone(plan)
    lines.append("You can undo this with Edit > Undo.")
    return "\n\n".join(lines)


def _left_alone(plan: dict) -> list[str]:
    out = []
    if plan["already"]:
        n = len(plan["already"])
        out.append(f"{n} card{'s are' if n != 1 else ' is'} already in a subdeck of the AnKing deck and "
                   f"stay{'s' if n == 1 else ''} where {'it is' if n == 1 else 'they are'}.")
    if plan["filtered"]:
        n = len(plan["filtered"])
        out.append(f"{n} card{'s are' if n != 1 else ' is'} in a filtered deck right now and "
                   f"{'are' if n != 1 else 'is'} left alone; empty that deck and match again to move "
                   f"{'them' if n != 1 else 'it'}.")
    return out


def execute_move(col: Any, plan: dict) -> int:
    """Move the cards as planned, as one undo step. Returns how many cards moved."""
    if not plan["move"]:
        return 0
    pos = col.add_custom_undo_entry(UNDO_LABEL)
    moved = 0
    try:
        for target, cids in plan["move"].items():
            col.set_deck(cids, int(col.decks.id(target)))
            moved += len(cids)
    finally:
        col.merge_undo_entries(pos)
    return moved


def done_text(moved: int, plan: dict) -> str:
    """The headline after moving."""
    lines = [f"Moved {moved} card{'s' if moved != 1 else ''} into " + ", ".join(plan["move"]) + "."]
    return "\n".join(lines + _left_alone(plan))


def more_matches_text(scores: list[float]) -> str:
    """The note under a card's best match when it matched more AnKing cards: "+2 more AnKing cards (0.86, 0.82)"."""
    if not scores:
        return ""
    shown = ", ".join(f"{s:.2f}" for s in scores[:8]) + (", ..." if len(scores) > 8 else "")
    return f"+{len(scores)} more AnKing card{'s' if len(scores) != 1 else ''} ({shown})"


def concept_cell(score: dict | None) -> str:
    """The Concept match column: the concept score, or blank when there was nothing to compare."""
    return "" if score is None else f"{score['score']:.2f}"


def cache_cards(nids: list[int], texts: list[str], results: list[dict], per_card: list[list[int]],
                lookup: dict[int, str], answers: list[list[list[str]]] | None = None,
                concept_scores: dict | None = None) -> list[dict]:
    """The pairs for the match cache: each of your notes with its matched AnKing notes that are in the AnKing deck
    (best first), as plain text, with each side's answer and the answer score when there are any."""
    out = []
    concept_scores = concept_scores or {}
    for i, picks in enumerate(per_card):
        info = {m["note_id"]: m for m in results[i]["matches"]}
        anking = []
        for n in picks:
            if n not in lookup:
                continue
            item = {"note_id": n, "text": plain(lookup[n], anking_cache.TEXT_CHARS),
                    "score": info.get(n, {}).get("score"), "system": info.get(n, {}).get("system", "")}
            if answers is not None:
                item["answer"] = anking_concept.answer_text(anking_concept.cloze_answers(lookup[n]))
                sc = concept_scores.get((i, n))
                item["concept_match"] = None if sc is None else sc["score"]
            anking.append(item)
        if anking:
            mine = {"note_id": nids[i], "text": plain(texts[i], anking_cache.TEXT_CHARS)}
            if answers is not None:
                mine["answer"] = anking_concept.answer_text(answers[i])
            out.append({"your_note": mine, "anking": anking})
    return out


def reload_text(cache: dict, n_kept_notes: int) -> str:
    """The headline after Reload."""
    left, total = len(cache["pairs"]), sum(len(c["pairs"]) for c in cache["cards"])
    if not cache.get("checked") and not cache.get("ai_requested"):
        return (f"Matches from {cache['your_deck']}: {n_kept_notes} AnKing note{'s' if n_kept_notes != 1 else ''} "
                "(not checked by an AI). Move to subdeck moves them; Check with AI is optional.")
    if not cache.get("checked"):
        return (f"The AI is checking the matches from {cache['your_deck']} ({left} of {total} pairs left so far). "
                "This window updates by itself when it's done; Move to subdeck moves what's left now.")
    if not n_kept_notes:
        return f"The AI checked the matches from {cache['your_deck']}: none test the same concept. Nothing to move."
    return (f"The AI checked the matches from {cache['your_deck']} and kept {left} of {total} pairs "
            f"({n_kept_notes} AnKing note{'s' if n_kept_notes != 1 else ''}). Click Move to subdeck to put them into "
            "a subdeck named like your deck.")


def _ai_name() -> str:
    from . import sidebar

    return sidebar.ai_name()


def _ask_ai(text: str, on_done: Callable[[bool, str], None]) -> bool:
    """Send the request into the AI sidebar's chat (sidebar.send_message). Tests replace this."""
    from . import sidebar

    return sidebar.send_message(text, on_done, retry=RETRY)


def browser_search(col: Any, decks: list[str], nids: list[int]) -> str:
    """Browser search for the matched notes, inside the AnKing deck only."""
    from anki.collection import SearchNode

    deck_part = col.group_searches(*(SearchNode(deck=d) for d in decks), joiner="OR")
    return col.build_search_string(deck_part, SearchNode(nids=SearchNode.IdList(ids=list(nids))))


def _cache_mtime() -> tuple[int, int] | None:
    """(modification time, size) of the cache: changes whenever anyone writes it, even within the same second."""
    try:
        st = os.stat(anking_cache.cache_path())
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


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
    from aqt.qt import (QAbstractItemView, QApplication, QCheckBox, QDialog, QDoubleSpinBox, QEventLoop, QHBoxLayout, QHeaderView,
                        QLabel, QListWidget, QListWidgetItem, QProgressBar, QPushButton, QSplitter, Qt, QTableWidget,
                        QTableWidgetItem, QTimer, QVBoxLayout, QWidget)
    from aqt.utils import askUser, showWarning, tooltip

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

    intro = QLabel("Pick one of your own decks. With internet, SapBERT (a biomedical meaning model, in the cloud) "
                   "compares each of its cards with all of AnKing Step 1 v12; without, the bundled offline matcher "
                   "does. Move to subdeck puts the matches into a subdeck of AnKing named like your deck. Optional: "
                   "Check with AI has the AI you chose for the AI sidebar remove the matches that aren't the same "
                   "concept first.")
    intro.setWordWrap(True)
    layout.addWidget(intro)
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
                    "<span style='color:#c62828'>No AnKing deck found (looked for "
                    + ", ".join(ANKING_DECK_NAMES) + "). Download AnKing first.</span>")
    target.setWordWrap(True)
    layout.addWidget(target)

    splitter = QSplitter(Qt.Orientation.Horizontal)
    hints_panel = QWidget()
    hints_layout = QVBoxLayout(hints_panel)
    hints_layout.setContentsMargins(0, 0, 0, 0)
    hints_label = QLabel("<b>Hints (optional)</b><br>Tick the systems your deck covers. "
                         "Leave all unticked to work it out for each card.")
    hints_label.setWordWrap(True)
    hints_layout.addWidget(hints_label)
    hints = QListWidget()
    hints.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
    hints_layout.addWidget(hints, 1)
    clear_hints = QPushButton("Untick all")
    hints_layout.addWidget(clear_hints)
    splitter.addWidget(hints_panel)

    results_panel = QWidget()
    results_layout = QVBoxLayout(results_panel)
    results_layout.setContentsMargins(0, 0, 0, 0)
    headline = QLabel("Click Find matches to start.")
    headline.setWordWrap(True)
    headline.setStyleSheet("font-weight: bold")
    results_layout.addWidget(headline)
    table = QTableWidget(0, len(COLUMNS))
    table.setHorizontalHeaderLabels(COLUMNS)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setWordWrap(True)
    header = table.horizontalHeader()
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
    header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
    header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
    header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
    header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
    results_layout.addWidget(table, 1)
    splitter.addWidget(results_panel)
    splitter.setStretchFactor(1, 1)
    splitter.setSizes([220, 640])
    layout.addWidget(splitter, 1)

    progress_bar = QProgressBar()
    progress_bar.hide()
    layout.addWidget(progress_bar)

    buttons = QHBoxLayout()
    find = QPushButton("Find matches")
    find.setDefault(True)
    cloud = QCheckBox("Use SapBERT in the cloud")
    cloud.setToolTip("More accurate, needs internet: this deck's card text goes to the add-on's SapBERT service, "
                     "which keeps nothing. Untick to match offline.")
    cloud_service = _sapbert_service()
    cloud.setChecked(cloud_service is not None)
    cloud.setVisible(cloud_service is not None)
    show_mode("online" if cloud_service is not None else "offline")
    cloud.toggled.connect(lambda on: show_mode("online" if on else "offline"))
    cutoff_label = QLabel("Cutoff:")
    cutoff = QDoubleSpinBox()
    cutoff.setObjectName("sapbert_cutoff")
    cutoff.setRange(*CUTOFF_RANGE)
    cutoff.setSingleStep(0.01)
    cutoff.setDecimals(2)
    cutoff.setValue(clamp_cutoff(_addon_config().get(CUTOFF_CONFIG, DEFAULT_CUTOFF)))
    tip = ("SapBERT score a match needs to be kept (and moved by Move to subdeck). Higher = fewer, surer matches; "
           "lower = more matches to check. 0.80 is the tested default. Changing it updates the results at once, "
           "without asking SapBERT again.")
    cutoff.setToolTip(tip)
    cutoff_label.setToolTip(tip)

    def cutoff_visible() -> None:
        on = cloud_service is not None and cloud.isChecked()
        cutoff.setVisible(on)
        cutoff_label.setVisible(on)
    cloud.toggled.connect(lambda _on: cutoff_visible())
    check_ai = QPushButton("Check with AI")
    check_ai.setToolTip("Optional, needs internet: the AI in the AI sidebar (connected to Anki) removes the matches "
                        "that aren't the same concept. Move to subdeck works without it.")
    check_ai.hide()   # shows up once Find matches has been clicked
    check_ai.setEnabled(False)
    reload_button = QPushButton("Reload")
    reload_button.setToolTip("Show the matches the AI kept (read from the match cache)")
    browse = QPushButton("Show in Browser")
    move = QPushButton("Move to subdeck")
    move.setToolTip("Move the AnKing cards the AI kept into a new subdeck of the AnKing deck named like your deck")
    move.hide()      # shows up once Find matches has been clicked (or a saved check is reloaded)
    copy = QPushButton("Copy results")
    close = QPushButton("Close")
    browse.setEnabled(False)
    move.setEnabled(False)
    copy.setEnabled(False)
    reload_button.setEnabled(anking_cache.load(mw.col.path) is not None)
    buttons.addWidget(find)
    buttons.addWidget(cloud)
    buttons.addWidget(cutoff_label)
    buttons.addWidget(cutoff)
    buttons.addWidget(check_ai)
    buttons.addWidget(reload_button)
    buttons.addWidget(browse)
    buttons.addWidget(move)
    buttons.addWidget(copy)
    buttons.addStretch()
    buttons.addWidget(close)
    layout.addLayout(buttons)
    close.clicked.connect(dialog.reject)

    state: dict[str, Any] = {"running": False, "rows": [], "present": [], "deck": "", "mtime": _cache_mtime(),
                             "last_sapbert": None}
    cutoff_label.setVisible(cloud_service is not None)
    cutoff.setVisible(cloud_service is not None)

    def cutoff_changed(value: float) -> None:
        _save_cutoff(round(value, 2))
        last = state.get("last_sapbert")
        if last and not state["running"]:
            nids, texts, answers, found, lookup = last
            show_results(nids, texts, answers, reselect(found, value), lookup)
    cutoff.valueChanged.connect(cutoff_changed)

    def fill_table(rows: list[tuple[str, ...]]) -> None:
        state["rows"] = rows
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                item = QTableWidgetItem(value)
                if c < 2:
                    item.setToolTip(value)
                table.setItem(r, c, item)
        table.resizeRowsToContents()

    def fill_hints(systems: list[tuple[str, int]]) -> None:
        hints.clear()
        for name, count in systems:
            item = QListWidgetItem(f"{name}  ({count:,} cards)")
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            hints.addItem(item)

    def ticked() -> list[str]:
        return [hints.item(i).data(Qt.ItemDataRole.UserRole) for i in range(hints.count())
                if hints.item(i).checkState() == Qt.CheckState.Checked]

    def untick_all() -> None:
        for i in range(hints.count()):
            hints.item(i).setCheckState(Qt.CheckState.Unchecked)

    def deck_changed() -> None:
        if mw.col is None:
            return
        n = len(_deck_note_ids(mw.col, deck_box.currentText()))
        deck_count.setText(f"{n:,} note{'s' if n != 1 else ''}")

    def set_busy(busy: bool) -> None:
        state["running"] = busy
        find.setEnabled(not busy)
        reload_button.setEnabled(not busy and os.path.exists(anking_cache.cache_path()))
        if busy:
            move.setEnabled(False)
        deck_box.setEnabled(not busy)
        cloud.setEnabled(not busy)
        cutoff.setEnabled(not busy)
        hints.setEnabled(not busy)
        clear_hints.setEnabled(not busy)
        progress_bar.setVisible(busy)

    def show_results(nids: list[int], texts: list[str], answers: list, found: dict, lookup: dict[int, str]) -> None:
        results, selection = found["results"], found["selection"]
        concept_scores = found.get("concept_scores", {})
        concept_unmatched = set(found.get("concept_unmatched", []))
        rows = []
        for i, picks in enumerate(selection["per_card"]):
            mine = plain(texts[i])
            if picks:
                info = {m["note_id"]: m for m in results[i]["matches"]}
                best = info.get(picks[0], results[i]["matches"][0])
                match_text = plain(lookup[best["note_id"]]) if best["note_id"] in lookup else \
                    f"AnKing note {best['note_id']} (not in your AnKing deck)"
                # The others this card matched (all kept, all moved): their score is SapBERT's, or the concept score.
                others = []
                for n in picks[1:]:
                    sc = concept_scores.get((i, n))
                    others.append(sc["score"] if sc else float(info.get(n, {}).get("score") or 0))
                if others:
                    match_text += "\n" + more_matches_text(others)
                waiting = "Waiting for the AI" if any(n in lookup for n in picks) else ""
                rows.append((mine, match_text, f"{best['score']:.2f}",
                             concept_cell(concept_scores.get((i, best["note_id"]))), best["system"], waiting))
            elif i in concept_unmatched:
                rows.append((mine, "No AnKing match for the same concept", "", "", "", ""))
            else:
                rows.append((mine, "No close match", "", "", "", ""))
        state["present"] = [n for n in selection["note_ids"] if n in lookup]
        fill_table(rows)
        text = summary_text(found["best_systems"], len(texts), len(selection["unmatched"]),
                            len(selection["note_ids"]), len(state["present"]), found.get("concept_dropped", 0))
        table.setColumnHidden(COLUMNS.index("Concept match"), found.get("engine") == "sapbert")  # offline-only score
        state["last_sapbert"] = (nids, texts, answers, found, lookup) if found.get("engine") == "sapbert" else None
        if found.get("engine") == "sapbert":
            text = sapbert_note(found.get("min_score", cutoff.value())) + "\n" + text
        elif state.get("offline_note"):
            text = state["offline_note"] + "\n" + text
        # Save the pairs for the AI to check; this replaces any earlier, unfinished check.
        cards = cache_cards(nids, texts, results, selection["per_card"], lookup, answers, concept_scores)
        cache = None
        if cards and mw.col is not None:
            cache = anking_cache.build(state["deck"], mw.col.path, cards)
            try:
                anking_cache.save(cache)
                state["mtime"] = _cache_mtime()   # our own write isn't a change by the AI
                reload_button.setEnabled(True)
            except OSError as e:
                text += f"\nCouldn't save the matches for the AI check: {e}"
                cache = None
        if state["present"]:
            text += ("\nClick Move to subdeck to put the matched AnKing cards into a subdeck named like your deck "
                     "(works offline). Optional: Check with AI first, to keep only the same-concept matches.")
        state["summary"] = text
        headline.setText(text)
        browse.setEnabled(bool(state["present"]))
        move.setEnabled(bool(state["present"]))
        check_ai.setEnabled(cache is not None)
        copy.setEnabled(bool(rows))

    def run() -> None:
        if state["running"] or mw.col is None:
            return
        deck = deck_box.currentText()
        nids = _deck_note_ids(mw.col, deck)
        texts, answers = _note_parts(mw.col, nids)
        systems = ticked()
        table.setRowCount(0)
        state["deck"] = deck
        browse.setEnabled(False)
        move.show()
        move.setEnabled(False)
        check_ai.show()
        check_ai.setEnabled(False)
        copy.setEnabled(False)
        if not texts:
            headline.setText(summary_text([], 0, 0, 0, 0))
            return
        service = cloud_service if cloud.isVisible() and cloud.isChecked() else None
        min_score = cutoff.value()
        everything = None
        state["offline_note"] = ""
        if service is not None:
            try:
                everything = _anking_all(mw.col, _anking_deck_ids(mw.col, anking))
            except Exception:  # noqa: BLE001 - match offline instead
                service = None
        show_mode("online" if service else "offline")
        headline.setText(f"Matching {len(texts):,} cards from {deck}"
                         + (" with SapBERT in the cloud (the first search after a quiet spell takes a little longer)"
                            if service else "") + "...")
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
                    found = sapbert_matches(texts, systems, everything, service, progress, min_score)
                    return mw.taskman.run_on_main(
                        lambda: (set_busy(False), show_results(nids, texts, answers, found, everything)))
                except Exception as e:  # noqa: BLE001 - match offline instead, and say why
                    why = str(e) if type(e).__name__ == "SapbertError" else f"{type(e).__name__}: {e}"
                    state["offline_note"] = f"SapBERT in the cloud wasn't available ({why}). Matched offline instead."
                    mw.taskman.run_on_main(lambda: (show_mode("fallback", why), progress_bar.setValue(0), headline.setText(
                        f"SapBERT wasn't available; matching {len(texts):,} cards offline...")))
            try:
                found = find_matches(texts, systems, progress)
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
            headline.setText(f"Checking which of {sum(len(p) for p in found['selection']['per_card']):,} "
                             f"possible matches from {deck} test the same concept...")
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

    def show_in_browser() -> None:
        import aqt

        if state["present"]:
            aqt.dialogs.open("Browser", mw, search=(browser_search(mw.col, anking, state["present"]),))

    def move_to_subdeck() -> None:
        if state["running"] or mw.col is None or not state["present"]:
            return
        plan = plan_move(mw.col, state["deck"], anking, state["present"])
        if not plan["move"]:
            headline.setText("\n".join(["Nothing to move."] + _left_alone(plan)))
            move.setEnabled(False)
            return
        confirm = ask_move or (lambda text: askUser(text, parent=dialog, title="Move matched AnKing cards"))
        if not confirm(move_text(plan)):
            return
        moved = execute_move(mw.col, plan)
        _refresh_anki(mw)
        headline.setText(done_text(moved, plan))
        move.setEnabled(False)

    def check_with_ai() -> None:
        if state["running"] or mw.col is None:
            return
        cache = anking_cache.load(mw.col.path)
        if cache is None or not cache["pairs"]:
            headline.setText("There are no matches to check. Click Find matches first.")
            return
        state.setdefault("summary", f"Matches from {cache['your_deck']}.")
        cache["ai_requested"] = True
        try:
            anking_cache.save(cache)
            state["mtime"] = _cache_mtime()
        except OSError as e:
            headline.setText(f"Couldn't save the matches for the AI check: {e}")
            return
        fill_table(anking_cache.rows(cache))
        check_ai.setEnabled(False)
        ask_ai(cache)

    def ask_ai(cache: dict) -> None:
        name = _ai_name()
        n = len(cache["pairs"])
        by_hand = (f"You can also ask ChatGPT or Claude (connected to Anki) yourself: \"{ASK_AI}\". This window "
                   "updates by itself.")

        def sent(ok: bool, message: str) -> None:
            if not ok:
                check_ai.setEnabled(True)
                headline.setText(f"{state['summary']}\nCouldn't ask {name} in the AI sidebar: {message}\n{by_hand}\n"
                                 "Move to subdeck works without it.")

        headline.setText(f"{state['summary']}\nAsking {name} in the AI sidebar to check the {n} match pair"
                         f"{'s' if n != 1 else ''} (it reads them from Anki itself). This window updates by itself "
                         f"when it's done. If {name} can't reach Anki, connect it first (AIConnector > Connect "
                         "to AI...).")
        try:
            started = _ask_ai(ai_request(cache["your_deck"], n), sent)
        except Exception as e:  # noqa: BLE001 - never crash Anki
            return sent(False, f"{type(e).__name__}: {e}")
        if not started:
            sent(False, "it's busy with something else.")

    def watch_cache() -> None:
        """Reload by itself when the AI changes the cache (and only then)."""
        mtime = _cache_mtime()
        if mtime != state["mtime"] and not state["running"]:
            state["mtime"] = mtime
            if mtime is not None:
                reload_cache()

    def reload_cache() -> None:
        if state["running"] or mw.col is None:
            return
        cache = anking_cache.load(mw.col.path)
        if cache is None:
            headline.setText("There are no saved matches to reload. Click Find matches first.")
            reload_button.setEnabled(False)
            return
        state["deck"] = cache["your_deck"]
        if deck_box.findText(cache["your_deck"]) >= 0:
            deck_box.setCurrentText(cache["your_deck"])
        fill_table(anking_cache.rows(cache))
        kept = anking_cache.kept_anking_ids(cache)
        present = _anking_lookup(mw.col, kept, _anking_deck_ids(mw.col, anking))
        state["present"] = [n for n in kept if n in present]
        headline.setText(reload_text(cache, len(state["present"])))
        browse.setEnabled(bool(state["present"]))
        copy.setEnabled(bool(state["rows"]))
        move.show()
        move.setEnabled(bool(state["present"]))
        check_ai.show()
        check_ai.setEnabled(not cache.get("checked") and not cache.get("ai_requested") and bool(cache["pairs"]))

    def copy_results() -> None:
        QApplication.clipboard().setText(results_tsv(state["rows"]))
        tooltip("Results copied", parent=dialog)

    deck_box.currentIndexChanged.connect(lambda _i: deck_changed())
    clear_hints.clicked.connect(untick_all)
    find.clicked.connect(run)
    browse.clicked.connect(show_in_browser)
    move.clicked.connect(move_to_subdeck)
    reload_button.clicked.connect(reload_cache)
    check_ai.clicked.connect(check_with_ai)
    copy.clicked.connect(copy_results)

    # The list of systems comes from the index; load it in the background so the window opens at once.
    hints.addItem("Loading...")
    hints.setEnabled(False)
    find.setEnabled(False)

    def load() -> None:
        try:
            systems = load_index().list_systems()
        except Exception as e:  # noqa: BLE001
            err = e
            mw.taskman.run_on_main(lambda: headline.setText(f"Couldn't load the AnKing index: {err}"))
            return

        def ready() -> None:
            fill_hints(systems)
            hints.setEnabled(True)
            find.setEnabled(bool(anking))
            if reload_button.isEnabled() and not state["rows"]:
                headline.setText("Matches from an earlier Find are saved. Click Reload to see what the AI kept, "
                                 "or Find matches to start again.")

        mw.taskman.run_on_main(ready)

    threading.Thread(target=load, name="aiconnector-anking-load", daemon=True).start()
    deck_changed()
    watcher = QTimer(dialog)
    watcher.timeout.connect(watch_cache)
    watcher.start(WATCH_MS)
    dialog.finished.connect(lambda _r: watcher.stop())
    dialog.resize(940, 620)
    # Not modal: the AI sidebar in Anki's main window must stay usable (to sign in, and to watch the AI work).
    # The call still returns only once the window is closed.
    loop = QEventLoop()
    dialog.finished.connect(lambda _r: loop.quit())
    dialog.show()
    loop.exec()
