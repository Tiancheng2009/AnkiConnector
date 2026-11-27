# Find matching AnKing cards: from a SapBERT cutoff to a match chance

The two problems: at SapBERT 0.70 most cards got their right AnKing card, but with many unrelated cards to prune;
and some right cards only appeared below 0.70, so finding them meant hunting for a lower cutoff by hand. A fixed
"top 3 per card" didn't help either: many cards have more than three right AnKing cards.

## What the research says

- **SapBERT was trained on entity names, not sentences.** It learns that two *names* mean the same concept; the
  authors list sentence-level use as future work ([SapBERT](https://arxiv.org/pdf/2010.11784)). Two cards about the
  same drug score high even when they test different facts, and a reworded right card can score low. Running "the
  real SapBERT" doesn't change this: the cloud service already runs the full model on every card, and the AnKing
  vectors come from that same model.
- **One fixed cutoff can't fit every query.** Dense-retrieval scores only make sense relative to their own query
  ([Elastic on minimum scores](https://www.elastic.co/search-labs/blog/semantic-precision-minimum-score)); the gap
  to the best score separates good results from bad better than the score itself
  ([The Magnitude Mirage](https://arxiv.org/pdf/2609.15578); ranked-list truncation for dense retrieval,
  [ACL Findings 2025](https://preview.aclanthology.org/landing_page/2025.findings-acl.402.pdf)).
- **Retrieve, then rerank with a cross-encoder.** A cross-encoder reads both texts together and improves on SapBERT
  alone ([Glasgow MSc thesis, 2024](https://theses.gla.ac.uk/85080/4/2024WangMSc%28R%29.pdf)). MedCPT's cross-encoder was
  trained on 18M PubMed search pairs ([MedCPT](https://arxiv.org/pdf/2307.00589),
  [model](https://huggingface.co/ncbi/MedCPT-Cross-Encoder)).
- **Hubs.** Some items are near-neighbours of many queries. Comparing each match with its local neighbourhood corrects
  for this ([CSLS, Conneau et al. 2018](https://arxiv.org/pdf/1710.04087);
  [hubness in cross-modal retrieval](https://arxiv.org/pdf/2310.11612)).

## What was built

1. The cloud service compares each card with all of AnKing using SapBERT, as before.
2. **New:** each card's top 10 matches go back to the service with their AnKing text from the user's own deck, and
   MedCPT's cross-encoder scores each pair. The service still stores nothing.
3. **New:** each match gets a **match chance** (0-1) from a logistic regression on eight signals:
   - SapBERT's score, and its gap and rank against the card's best match;
   - MedCPT's score, gap and rank;
   - whether this card is the AnKing note's closest card in the deck (mutual best match), by SapBERT and by MedCPT.
4. Matches are kept from match chance 0.15, as many per card as reach it, with no top-N cap. Matches already in
   another subdeck start ticked from 0.50. Both cutoffs are still in Advanced.
5. A service without the reranker answers 409, and the add-on falls back to a SapBERT-only match chance (and says so).

## Evidence

Hand-judged pairs for 368 cards:
- **IIH Exam 2 Weeks 4-7** (189 cards): Sessions 41, 55, 64 and 73.
- **SFoM** (179 cards): S11, S34 and S79.

For each card, every candidate in either list below was judged by asking "does studying this AnKing card cover the
card's fact (not just its topic)?":
- SapBERT's top 8 with a score of 0.60 or more;
- MedCPT's top 5 among SapBERT's top 50.

That is 3,362 pairs, 488 of them true matches. The weights were fitted on one set and judged on the other, so
neither set's numbers come from its own fit.

| IIH (fit on SFoM) | shown | wrong | true matches kept | cards finding one |
|---|---|---|---|---|
| SapBERT ≥ 0.70 (old default) | 974 | 717 | 74% | 134/152 |
| SapBERT ≥ 0.65 | 2,355 | 2,047 | 89% | 147/152 |
| SapBERT ≥ 0.70, top 3 per card | 428 | 230 | 57% | 126/152 |
| **match chance ≥ 0.15 (new default)** | **471** | **234** | **69%** | **136/152** |
| match chance ≥ 0.50 | 205 | 45 | 46% | 112/152 |
| SapBERT-only match chance ≥ 0.15 (old service) | 457 | 245 | 61% | 129/152 |

| SFoM (fit on IIH) | shown | wrong | true matches kept | cards finding one |
|---|---|---|---|---|
| SapBERT ≥ 0.70 (old default) | 599 | 493 | 74% | 66/83 |
| **match chance ≥ 0.15** | **293** | **193** | **70%** | **69/83** |

End to end, the add-on's own client (`sapbert_client.run`) was run against a local copy of the service (real
SapBERT, the MedCPT model built by `export_onnx.py --medcpt`, a whole-AnKing index), one Find per deck. On IIH it
showed 524 matches (265 wrong, 75% of true matches kept, 144/152 cards). Those are the final weights, fitted on both
sets, so this run checks the shipped code rather than giving a held-out score.

Which ingredient does what (IIH, at the old default's recall): SapBERT plus each card's own gap and rank cut wrong
matches from 717 to 526; MedCPT alone to 450; MedCPT with gap and rank to 341; everything together to 311; plus mutual
best match to 300. Reranking each card's top 10 found as many as reranking its top 20 or 50.

## Limits

- **The labels are Claude's judgements, not yours.** One judge, one pass, under the definition above. Your old AnKing
  subdecks weren't used as answers (you called them rough).
- **Recall only counts what was judged.** True matches outside the judged lists weren't counted. A spot check of 30
  unjudged pairs at SapBERT 0.70 or above found about 2 partial matches.
- **The SFoM detail decks are hard for everyone.** S11, for example, has ETC minutiae that AnKing doesn't cover, so
  precision there stays low.
- **Speed:** MedCPT reads about 55 pairs/s per vCPU. On the current `standard-2` container that is about 0.2 s per
  card: about 20 s for a 100-card session deck, and several minutes for a whole 2,400-card exam deck.

Refit with `python scripts/fit_match_chance.py <judged file>` (format in the script). The judged file holds no card
text, but it lives outside the repository like the other labelled data.
