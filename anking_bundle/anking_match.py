"""anking_match - library for the Anki add-on. Pure Python standard library (no numpy, no openpyxl, no network).

Given the Text fields of the cards in a selected deck, find the matching AnKing Step 1 v12 notes.
Matching is random card -> AnKing only. This module only READS its bundled index; it never touches Anki.

    from anking_match import AnKingIndex
    idx = AnKingIndex.load('anking_index.bin.gz')
    results = idx.match_cards(texts)                      # texts = list of Text-field strings (HTML ok)
    sel = idx.select(results, min_score=0.35, top_k=3)    # -> {'note_ids': [...], 'per_card': [...], 'unmatched': [...]}
    # add-on then moves the cards of sel['note_ids'] into the subdeck.

Optional: systems=['Cardio','Renal'] limits the search (hint); default routes each card automatically.
AnKing note ids are Anki NOTE ids (int). One note can have several cards; the add-on decides which cards to move.

Speed/memory: inverted index (cardbreakdown.GlobalIndex) with one global idf; the bundle ships the precomputed index, so
loading is a read of typed arrays (no per-card rebuild) and a search touches only notes that share a feature with the card.
"""
import os, sys, json, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cardbreakdown as cb

BUNDLE_FILE = 'anking_index.bin.gz'
DUP_SLACK = 4                  # extra hits searched per card, so dropping a note indexed twice still leaves top_k notes
ALL_BITS = (1 << 32) - 1      # mask of a note that is always searched (untagged note whose system could not be inferred)

def _key(m):
    """'Category::normalised name' key of a main idea (matches the keys in entity_systems)."""
    return m['category'] + '::' + cb.norm_key(m['name'])

class AnKingIndex:
    """AnKing Step 1 index + lexicon + router. load() -> match_cards() -> select(). Read-only; no Anki access."""
    def __init__(self, gi, meta):
        """Use AnKingIndex.load(). gi = cardbreakdown.GlobalIndex, meta = dict stored beside it in the bundle."""
        self.gi, self.meta = gi, meta
        self.B = cb.Breakdowner(meta['lexicon'], meta['idf'])
        self.ent = meta['entity_systems']
        self.systems = meta['systems']                    # ordered list of the real (tagged) system names; bit i = systems[i]
        self.counts = meta['system_counts']

    @classmethod
    def load(cls, path):
        """Read the bundle (anking_index.bin.gz). ~0.3 s."""
        gi, meta = cb.GlobalIndex.load(path)
        return cls(gi, meta)

    def list_systems(self):
        """[(system_name, n_cards)] of the real tagged systems, for the multi-select hint popup."""
        return [(s, self.counts[s]) for s in self.systems]

    def route(self, q, max_sys=2):
        """Likely systems for a query breakdown q from entity->system counts: score(sys)=sum count(entity,sys)/(total+1);
        keep systems >= 0.5 x best, max 2. Returns ([(system, score)], confidence); ([], 0.0) if nothing is recognised."""
        sc = collections.Counter(); known = 0
        for m in q['main_ideas']:
            if m['category'] == 'Symptom/Finding': continue
            c = self.ent.get(_key(m))
            if not c: continue
            known += 1; tot = sum(c.values())
            for s, n in c.items(): sc[s] += n / (tot + 1)
        if not sc: return [], 0.0
        top = sc.most_common(); best = top[0][1]
        return [(s, round(v, 3)) for s, v in top if v >= 0.5 * best][:max_sys], round(best / known, 3)

    def _mask(self, syss):
        """Bitmask for a list of system names (None/[] -> None = search every note)."""
        if not syss: return None
        bad = [s for s in syss if s not in self.systems]
        if bad: raise ValueError(f'unknown systems {bad}; available {self.systems}')
        return sum(1 << self.systems.index(s) for s in syss)

    def match_cards(self, texts, systems=None, top_k=5, progress=None):
        """For each text: route (or use the systems hint), break down, score against AnKing. One dict per card:
            {"systems": searched, "routing": [(sys, score)], "confidence", "breakdown": one-line str, "clean_text", "n_main",
             "matches": [{note_id, score, system, tagged, structured, jaccard, text}]}
        system for an untagged note is the INFERRED one and tagged is False."""
        hint = list(systems) if systems else None
        hmask = self._mask(hint)
        out = []
        for i, t in enumerate(texts):
            q = self.B.breakdown(t); routed, conf = [], None
            if hint: syss, mask = hint, hmask
            else:
                routed, conf = self.route(q); syss = [s for s, _ in routed]
                mask = self._mask(syss) if syss else None        # nothing recognised: search everything
                if not syss: syss = list(self.systems)
            gi = self.gi
            # A few notes are indexed twice (under two systems): keep each note once, at its best score, so a card's
            # top_k slots hold top_k different notes.
            ms, seen = [], set()
            for d, c, s, j, tx in gi.search(q, mask, top_k + DUP_SLACK):
                if int(gi.ids[d]) in seen: continue
                seen.add(int(gi.ids[d]))
                ms.append({'note_id': int(gi.ids[d]), 'score': round(c, 3), 'system': self.systems[gi.sysc[d]] if gi.sysc[d] >= 0 else 'Unassigned',
                           'tagged': bool(gi.tagged[d]), 'structured': round(s, 3), 'jaccard': round(j, 3), 'text': round(tx, 3)})
            ms = ms[:top_k]
            out.append({'systems': syss, 'routing': routed, 'confidence': conf, 'breakdown': cb.format_breakdown(q),
                        'clean_text': q['clean_text'], 'n_main': len(q['main_ideas']), 'matches': ms})
            if progress: progress(i + 1, len(texts))
        return out

    @staticmethod
    def select(results, min_score=0.35, top_k=3, rel_margin=0.15):
        """Pick AnKing notes for the subdeck. Per deck card keep matches with score >= min_score, within rel_margin of that card's best,
        max top_k. Defaults are PROVISIONAL (untuned) - tune on labeled pairs.
        Returns {"note_ids" (best score first), "scores", "per_card" (ids per input card), "unmatched" (indices of cards with no pick)}."""
        best = {}; per = []; unmatched = []
        for i, r in enumerate(results):
            ms = r['matches']
            if not ms or ms[0]['score'] < min_score: unmatched.append(i); per.append([]); continue
            top = ms[0]['score']
            keep = [m for m in ms if m['score'] >= min_score and m['score'] >= top - rel_margin][:top_k]
            per.append([m['note_id'] for m in keep])
            for m in keep:
                if m['note_id'] not in best or m['score'] > best[m['note_id']]: best[m['note_id']] = m['score']
        ids = [n for n, _ in sorted(best.items(), key=lambda x: -x[1])]
        return {'note_ids': ids, 'scores': best, 'per_card': per, 'unmatched': unmatched}

def export_bundle(root, out_path):
    """Build the add-on index from the project folders (run via `python3 code/anking_pipeline.py bundle`) and write it to out_path.
    Notes: every tagged system's cards (de-duplicated by note id; a note in two systems is searchable under both) + the untagged pool
    (searchable under its inferred systems; 'Unassigned' ones always). One global idf over all of them."""
    core = os.path.join(root, '_core')
    systems = sorted(d for d in os.listdir(root) if not d.startswith(('_', '.')) and os.path.isfile(os.path.join(root, d, 'data', 'breakdown.json')))
    bit = {s: i for i, s in enumerate(systems)}
    docs, at, counts = [], {}, {}
    for s in systems:
        bds = json.load(open(os.path.join(root, s, 'data', 'breakdown.json'), encoding='utf-8')); counts[s] = len(bds)
        for b in bds:
            if b['id'] in at: docs[at[b['id']]]['mask'] |= 1 << bit[s]; continue
            at[b['id']] = len(docs); docs.append({'id': b['id'], 'bd': b, 'mask': 1 << bit[s], 'sys': bit[s], 'tagged': True})
    up = os.path.join(root, '_Untagged', 'data')
    if os.path.exists(os.path.join(up, 'breakdown.json')):
        inf = json.load(open(os.path.join(up, 'inferred_systems.json')))
        for b in json.load(open(os.path.join(up, 'breakdown.json'), encoding='utf-8')):
            if b['id'] in at: continue
            ss = [x for x in inf.get(b['id'], []) if x in bit]
            docs.append({'id': b['id'], 'bd': b, 'mask': sum(1 << bit[x] for x in ss) if ss else ALL_BITS, 'sys': bit[ss[0]] if ss else -1, 'tagged': False})
    gi = cb.GlobalIndex.build(docs)
    meta = {'lexicon': json.load(open(os.path.join(core, 'lexicon.json'), encoding='utf-8')), 'idf': json.load(open(os.path.join(core, 'idf.json'))),
            'entity_systems': json.load(open(os.path.join(core, 'entity_systems.json'), encoding='utf-8')),
            'systems': systems, 'system_counts': counts, 'notes': len(docs)}
    gi.save(out_path, meta)
    return out_path
