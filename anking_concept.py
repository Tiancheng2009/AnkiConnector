"""The second matching pass of Find matching AnKing cards: do two cards test the same concept? (no Anki, no Qt)

The first pass (anking_bundle/, a keyword and entity index) finds AnKing notes on the same topic as each of your
cards. Many share the topic but test a different fact. This pass scores every candidate pair with two medical
text-embedding models (anking_embed.py: PubMedBERT embeddings and SapBERT, both static, offline, plain Python) and
the first pass's own score, keeps pairs that look like the same concept and ranks them, best first.

How it was chosen, on hand-labelled pairs from real decks (each pair judged "studying the AnKing card covers your
card's fact", not just "same topic"): weights fitted on 246 pairs from SFoM Exam 1/2, then tested once on 262
held-out pairs from an IIH deck.
  - Comparing whole cards (question and answer together) beat comparing answers alone, for every model: many
    answers ("Decreases", "Bone marrow.") only mean something with their question.
  - Ranking quality on the held-out pairs (average precision; 0.18 is random): first-pass score 0.28, word and
    synonym tables 0.27, PubMedBERT 0.53, SapBERT 0.51, the combination below 0.62 (the same as running the full
    SapBERT transformer, 0.62).
  - At MIN_SCORE, end to end (keep the best TOP_K per card), the held-out matches to review fell from 152 to 85,
    precision rose from 24% to 42%, and as many cards (23 of 27) still had their true match.
The fit is a logistic regression: score = sigmoid(BIAS + sum of WEIGHTS x feature). Embeddings rate related but
different concepts (hyper- vs hypokalemia) as close, so this ranks and filters; the optional AI check still judges.
"""

from __future__ import annotations

import math
import re
from typing import Any

from . import anking_embed

# Fitted on the SFoM pairs (scripts/fit_concept_match.py). Features: cosine of the two cards' PubMedBERT vectors,
# cosine of their SapBERT vectors, and the first pass's score.
WEIGHTS = {"pubmedbert": 5.408, "sapbert": 7.601, "index": 1.976}
BIAS = -7.985
MIN_SCORE = 0.324     # sigmoid of the logit that kept 95% of the true SFoM pairs

CLOZE_RE = re.compile(r"\{\{c(\d+)::(.*?)(?:::[^}]*)?\}\}", re.S)


# ---------------------------------------------------------------- text and answers

def strip_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    return (text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
            .replace("&uarr;", "↑").replace("&darr;", "↓"))


def reveal(text: str) -> str:
    """The card text with the cloze answers filled in, as plain text."""
    return re.sub(r"\s+", " ", CLOZE_RE.sub(lambda m: m.group(2), strip_html(text))).strip()


def cloze_answers(text: str) -> list[list[str]]:
    """The cloze answers of a card, one group per cloze number (c1, c2 ...: each number is its own card)."""
    groups: dict[int, list[str]] = {}
    for m in CLOZE_RE.finditer(strip_html(text)):
        answer = re.sub(r"\s+", " ", m.group(2)).strip()
        if answer:
            groups.setdefault(int(m.group(1)), []).append(answer)
    return [groups[n] for n in sorted(groups)]


def note_answers(fields: list[tuple[str, str]]) -> list[list[str]]:
    """The answer(s) of one of your notes, from its fields: the clozes if it has any, else its Back/Answer field,
    else its second field (Dictionary Entry: Definition). [] when there is nothing that looks like an answer."""
    for _, value in fields:
        groups = cloze_answers(value)
        if groups:
            return groups
    names = [n.lower() for n, _ in fields]
    for want in ("back", "answer"):
        if want in names:
            back = reveal(fields[names.index(want)][1])
            return [[back]] if back else []
    if len(fields) >= 2:
        second = reveal(fields[1][1])
        return [[second]] if second else []
    return []


def answer_text(groups: list[list[str]], limit: int = 120) -> str:
    """The answers as one short line, for the AI: groups split by ' | '."""
    text = " | ".join("; ".join(g) for g in groups)
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ---------------------------------------------------------------- the score

class ConceptMatcher:
    """Scores (your card, AnKing card) pairs. Create one per Find: it caches each text's vectors."""

    def __init__(self, models: dict[str, Any] | None = None):
        self.models = models or {name: anking_embed.load(name) for name in anking_embed.MODELS}
        self._vectors: dict[tuple[str, str], list[float] | None] = {}

    def vector(self, name: str, text: str) -> list[float] | None:
        key = (name, text)
        if key not in self._vectors:
            self._vectors[key] = self.models[name].embed(reveal(text))
        return self._vectors[key]

    def score(self, a_text: str, b_text: str, index_score: float) -> dict:
        """{"score": 0-1, the chance the two cards test the same concept, plus each model's cosine}."""
        out: dict[str, float] = {}
        logit = BIAS + WEIGHTS["index"] * float(index_score or 0)
        for name in anking_embed.MODELS:
            cos = anking_embed.cosine(self.vector(name, a_text), self.vector(name, b_text))
            out[name] = round(cos, 3)
            logit += WEIGHTS[name] * cos
        out["score"] = round(1 / (1 + math.exp(-logit)), 3)
        return out


def keep(score: dict | None, minimum: float = MIN_SCORE) -> bool:
    """Whether a pair passes (no score, e.g. no text to compare: it passes)."""
    return score is None or score["score"] >= minimum
