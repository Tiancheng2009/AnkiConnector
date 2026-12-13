# Find matching AnKing cards, judged by a first-year cramming a deck

The question a first-year asks before suspending a card of theirs for an AnKing match: **"If I study this AnKing card
instead of mine, will I still learn my fact?"** A wrong match does real harm: Move to subdeck suspends your card, and the
AnKing card tests something else, so the fact is silently lost. A missing match does less harm, since your card just stays
unsuspended. Cramming also means fewer cards: one AnKing card per fact beats three.

## How it was tested

- **Two decks of typical M1 cards** (cloze and basic, the way students write them), 72 cards in all:
  - **Deck 1, used for tuning** (42 cards): IIH-style micro, immunology, heme and pharm, SFoM-style biochem and genetics,
    plus 2 lecture-only cards ("Session 2's learning objectives", "Exam 2 covers Sessions 41-73").
  - **Deck 2, held out** (30 cards): autonomics, cardio and renal physiology, endocrine, neuro, GI, genetics, histology,
    plus 1 lecture-only card.
- **The offline matcher** (bundled index plus concept check), exactly as the window runs it.
- **The AnKing text isn't in the repository**, so each AnKing note stands in as the words the bundled index holds for it
  (for example "digoxin, glycosides, atpase, pump, inhibition, na, cardiac"). The concept check averages word embeddings,
  so losing the word order barely changes its scores. Those words were also enough to judge each pair by hand.
- **Each card was judged against its top 12 index candidates**, and the index was also searched by keyword for true
  matches the candidates missed.
- **Re-run:** `python scripts/eval_anking_offline.py`.
- **Not tested here:** the online matcher (SapBERT plus MedCPT in the cloud). Its reranker reads the real AnKing text,
  which isn't available here. `reports/anking-match-chance.md` covers it on 368 real cards.

## What a first-year would notice (before the changes)

1. **A high-yield fact goes missing while a wrong card is offered.** For "Digoxin inhibits the Na+/K+ ATPase", the
   kept match was "digoxin has antiarrhythmic properties". That's the same drug but a different fact: suspend your card
   and you lose the mechanism. The right AnKing card ("cardiac glycosides exert their effect by Na+/K+ pump
   inhibition") was the index's 5th candidate, but it was never scored. Its index score was under the pass-1 floor of
   0.35, so the concept check never saw it.
2. **"Which antibiotic class causes tendon rupture? Fluoroquinolones" found nothing.** The right card was the index's
   #1 candidate, also below the 0.35 floor. Question-style cards ("Which...?") score low on the index because the
   answer is a single word.
3. **Three matches per card is too many for cramming.** The 2nd and 3rd matches are mostly same-topic, different-fact
   cards:
   - aminoglycoside nephro/ototoxicity → a cisplatin card;
   - P. falciparum gametocytes → falciparum treatment cards;
   - TB on Lowenstein-Jensen → cord factor and pyrazinamide cards.

   Selecting everything shown means studying them and suspending your card on their strength.
4. **The same AnKing card twice for one card.** For example, the Down syndrome quad-screen note appeared on two rows of
   the same card. 41 AnKing notes are indexed twice (under two systems), and both copies took a slot.
5. **Lecture-only cards were handled well.** "Room 204 on Friday" and "Session 2 objectives" got no match: the concept
   check scored every candidate about 0.00.
6. **Where AnKing doesn't have the fact, it shows.** Ring-enhancing lesions in HIV → Toxoplasma: the true card exists but
   the index didn't put it in the top 8. Instead it offered Toxoplasma prophylaxis cards.

## Results

| Offline, all matches shown | Deck 1: facts covered | Deck 1: wrong matches | Deck 2 (held out): facts covered | Deck 2: wrong matches |
|---|---|---|---|---|
| Before (floor 0.35, top 3) | 35/40 | 22 of 83 (73% right), 1 duplicate | 26/27 | 14 of 67 (79% right) |
| **Now (no floor, top 2, no duplicates)** | **37/40** | **15 of 77 (81% right)** | **27/27** | **7 of 54 (87% right)** |
| **Cram picks (one per card)** | **37/40** | **2 of 39 (95% right)** | **27/27** | **1 of 28 (96% right)** |

"Facts covered" counts cards where a true match is kept. Lecture-only cards and cards AnKing doesn't cover
aren't counted as answerable. On both decks, the new defaults cover more facts *and* show fewer wrong matches.

## What changed

- **No index floor before the concept check.** All 8 index candidates per card are scored. The sweep showed the floor,
  not the margin, was what hid true matches:

  | Index floor | Deck 1 covered | Deck 2 covered |
  |---|---|---|
  | 0.35 | 35 | 26 |
  | 0.25 | 36 | 27 |
  | 0 | 37 | 27 |

  The concept check's score drops the extra junk. A candidate it can't score (no AnKing text in your collection, or no
  model files) still needs the old 0.35 (`UNSCORED_MIN`).
- **Top 2 per card instead of 3.** Keeping 3 added no covered facts on either deck, only wrong matches.
- **Each AnKing note appears at most once per card** (fix in `anking_bundle/anking_match.py`).
- **New: Cram picks.** One click selects each card's single surest AnKing match and unselects the rest. Cards without a
  sure match stay unsuspended for you to study. Nothing moves until Move to subdeck.
  - Offline, "surest" means the best concept match.
  - Online, it means the best match, and only if its match chance is 0.50 or more. On IIH, 8 in 10 matches at 0.50 were
    right.
  - On these decks, Cram picks chose the right AnKing card for 64 of 67 facts. The 3 misses:
    - **Toxoplasma:** picked a prophylaxis card for the ring-enhancing lesions card.
    - **MHC classes:** picked an "MHC II expressed on APCs" card.
    - **Bethanechol:** picked the ileus card for a urinary-retention card.

## Limits

- **The judgements are Claude's, as a first-year would make them, not yours.** Deck 1 was judged before the settings
  were chosen. Deck 2 was written afterwards and judged from its candidates.
- **The decks are typical M1 cards, not your own exam decks.** Your IIH and SFoM decks have more lecture-specific
  detail, which AnKing covers less often.
- **The 0.50 online threshold for Cram picks comes from the match-chance study.** It wasn't re-measured here, because
  the online reranker needs the real AnKing text.
