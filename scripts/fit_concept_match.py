"""Fit and test the concept check's weights (anking_concept.WEIGHTS, BIAS, MIN_SCORE) on hand-labelled pairs.

    python scripts/fit_concept_match.py <tuning pairs.json> <test pairs.json>

Each file is a list of {"a_text": your card's text, "b_text": the AnKing card's Text field, "index": the first
pass's score, "same": true/false, "card": an id shared by the pairs of one of your cards}. "same" means studying the
AnKing card covers your card's fact, not only its topic. Card text stays out of the repository (it is the user's own
and AnKing's), so the labelled files live outside it.

Fits a logistic regression on the tuning pairs with the add-on's own (int8) vectors, picks MIN_SCORE as the score
that keeps 95% of the true tuning pairs, and reports, once, how it does on the test pairs. Needs numpy and
scikit-learn (development only; the add-on needs neither).
"""
import importlib
import json
import math
import os
import sys
import types

import numpy as np
from sklearn.linear_model import LogisticRegression

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("claude_anki_mcp")
pkg.__path__ = [ROOT]
sys.modules["claude_anki_mcp"] = pkg
ac = importlib.import_module("claude_anki_mcp.anking_concept")
ae = importlib.import_module("claude_anki_mcp.anking_embed")


def features(matcher, pairs):
    rows = []
    for p in pairs:
        s = matcher.score(p["a_text"], p["b_text"], p["index"])
        rows.append([s["pubmedbert"], s["sapbert"], p["index"]])
    return np.array(rows)


def average_precision(scores, labels):
    ranked = sorted(zip(scores, labels), key=lambda x: -x[0])
    hits, total = 0, 0.0
    for i, (_, label) in enumerate(ranked, 1):
        if label:
            hits += 1
            total += hits / i
    return total / max(1, sum(labels))


def end_to_end(pairs, scores, minimum, top_k):
    by_card = {}
    for p, s in zip(pairs, scores):
        by_card.setdefault(p["card"], []).append((s, p["same"]))
    kept = [x for v in by_card.values() for x in sorted(v, key=lambda t: -t[0])[:top_k] if x[0] >= minimum]
    tp = sum(label for _, label in kept)
    found = sum(any(l for s, l in sorted(v, key=lambda t: -t[0])[:top_k] if s >= minimum) for v in by_card.values())
    return {"kept": len(kept), "precision": round(tp / max(1, len(kept)), 3),
            "recall": round(tp / max(1, sum(p["same"] for p in pairs)), 3),
            "cards_found": f"{found}/{sum(any(l for _, l in v) for v in by_card.values())}"}


def main(tune_path, test_path):
    tune, test = json.load(open(tune_path)), json.load(open(test_path))
    matcher = ac.ConceptMatcher()
    x_tune, x_test = features(matcher, tune), features(matcher, test)
    y_tune = [p["same"] for p in tune]
    mu, sd = x_tune.mean(0), x_tune.std(0) + 1e-9
    clf = LogisticRegression(C=0.3, class_weight="balanced", max_iter=1000).fit((x_tune - mu) / sd, y_tune)
    weights = clf.coef_[0] / sd
    bias = float(clf.intercept_[0] - (clf.coef_[0] * mu / sd).sum())
    logit = lambda x: x @ weights + bias  # noqa: E731
    true_logits = sorted((v for v, y in zip(logit(x_tune), y_tune) if y), reverse=True)
    cut = true_logits[max(0, int(round(0.95 * len(true_logits))) - 1)]
    minimum = 1 / (1 + math.exp(-cut))
    prob = lambda x: 1 / (1 + np.exp(-logit(x)))  # noqa: E731
    print("WEIGHTS =", {"pubmedbert": round(float(weights[0]), 3), "sapbert": round(float(weights[1]), 3),
                        "index": round(float(weights[2]), 3)}, "BIAS =", round(bias, 3), "MIN_SCORE =", round(minimum, 3))
    for name, pairs, x in (("tuning", tune, x_tune), ("test", test, x_test)):
        labels = [p["same"] for p in pairs]
        print(f"{name}: AP first pass {average_precision([p['index'] for p in pairs], labels):.3f}, "
              f"concept check {average_precision(list(prob(x)), labels):.3f}; "
              f"today {end_to_end(pairs, [p['index'] for p in pairs], -1, 3)}; "
              f"with the check {end_to_end(pairs, list(prob(x)), minimum, 3)}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
