"""Fit and check the match chance's weights (sapbert_client.CHANCE_WEIGHTS / CHANCE_BIAS, and the SapBERT-only
SAPBERT_ONLY_WEIGHTS / SAPBERT_ONLY_BIAS used when the service has no reranker) on hand-judged matches.

    python scripts/fit_match_chance.py labelled_matches.json

labelled_matches.json is a list of the user's cards, each {"set": "tune" or "test", "deck": the deck it was matched
from, "matches": [{"note_id", "score": SapBERT cosine, "medcpt": the service's cross-encoder score, "same": true when
studying the AnKing card covers the card's fact, not only its topic}, ...best SapBERT first]}: the service's answers
for one Find per deck, judged by hand. Card text stays out of the repository (it is the user's own and AnKing's), so the
judged file lives outside it.

Fits a logistic regression on the features sapbert_client.chance_features computes (so the add-on and the fit can't
drift apart): on "tune" judged on "test", the other way round, then on everything (the weights to paste into
sapbert_client.py). Compared with the old fixed SapBERT cutoff at each set's own numbers. Needs numpy and
scikit-learn (development only; the add-on needs neither).
"""
import importlib.util
import json
import os
import sys

import numpy as np
from sklearn.linear_model import LogisticRegression

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("sapbert_client", os.path.join(ROOT, "sapbert_client.py"))
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)


def rows(cards, use_medcpt):
    """(set, card number, feature dict, same) for each card's top matches; card ranks per deck, like one Find."""
    out, decks = [], {}
    for i, c in enumerate(cards):
        decks.setdefault(c["deck"], []).append(i)
    for idx in decks.values():
        feats = sc.chance_features([cards[i] for i in idx], use_medcpt)
        for i, r in zip(idx, feats):
            out += [(cards[i]["set"], i, m["_f"], bool(m["same"])) for m in r["matches"]]
    return out


def fit(rs, names):
    x = np.array([[f[n] for n in names] for _, _, f, _ in rs])
    y = np.array([s for *_, s in rs])
    mu, sd = x.mean(0), x.std(0) + 1e-9
    m = LogisticRegression(max_iter=5000).fit((x - mu) / sd, y)
    w = m.coef_[0] / sd
    return dict(zip(names, (round(float(v), 4) for v in w))), round(float(m.intercept_[0] - (m.coef_[0] * mu / sd).sum()), 4)


def report(cards, rs, chance, cutoff, label):
    total = sum(m["same"] for c in cards for m in c["matches"])
    hit = [(i, s) for (_, i, f, s), p in zip(rs, chance) if p >= cutoff]
    tp = sum(s for _, s in hit)
    have = {i for i, c in enumerate(cards) if any(m["same"] for m in c["matches"])}
    print(f"  {label}: shown {len(hit)}, wrong {len(hit) - tp}, true matches kept {tp / max(1, total):.0%}, "
          f"cards finding one {len({i for i, s in hit if s})}/{len(have)}")


def main(path):
    cards = json.load(open(path, encoding="utf-8"))
    for use_medcpt, names in ((True, list(sc.CHANCE_WEIGHTS)), (False, list(sc.SAPBERT_ONLY_WEIGHTS))):
        print("== with the cross-encoder" if use_medcpt else "== SapBERT only (service without the reranker)")
        rs = rows(cards, use_medcpt)
        for train, test in (("tune", "test"), ("test", "tune")):
            w, b = fit([r for r in rs if r[0] == train], names)
            part = [c if c["set"] == test else {**c, "matches": []} for c in cards]
            sub = [r for r in rs if r[0] == test]
            chance = [1 / (1 + np.exp(-(b + sum(w[n] * f[n] for n in names)))) for _, _, f, _ in sub]
            print(f" fitted on {train}, judged on {test}:")
            report(part, sub, chance, sc.MIN_SCORE, f"match chance {sc.MIN_SCORE}+")
            old = [m for c in part for m in c["matches"] if m["score"] >= 0.70]
            print(f"  old SapBERT 0.70+: shown {len(old)}, wrong {sum(not m['same'] for m in old)}")
        print(" all judged cards (paste into sapbert_client.py):", *fit(rs, names))


if __name__ == "__main__":
    main(sys.argv[1])
