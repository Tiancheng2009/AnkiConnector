"""The second matching pass of Find matching AnKing cards: do the two cards have the same ANSWER? (no Anki, no Qt)

The first pass (anking_bundle/, a keyword and entity index) finds AnKing notes on the same topic as each of your
cards. Many of those share the topic but test a different fact: your card asks for the drug, theirs for its side
effect. This pass looks at what each card actually asks you to recall, its answer, and keeps a pair only when the
answers are about the same concept.

What counts as a card's answer:
  cloze note    the cloze deletions, grouped by number (c1, c2 ... are separate cards, so each group is one answer)
  basic note    the Back field
  other types   the second field
A card with no answer we can find gets no answer score (None), and the pass leaves its pairs alone.

How two answers are compared. Embedding models (BERTScore, BEM, SapBERT) are what research uses for concept-level
similarity, but the add-on is offline and standard-library only, so this follows the older knowledge-based recipe
(Mihalcea et al. 2006; Mohler & Mihalcea 2009) that those models grew out of:
  1. Normalise each answer into concept features, so different wordings of one concept become the SAME feature:
     - lexicon entities from the AnKing index (its aliases collapse synonyms: "MCD" and "minimal change disease"
       are one entity, like a UMLS concept id)
     - common abbreviations and symbols (MI, PE, TB, Na+, the up/down arrows)
     - organ adjectives to their organ (renal -> kidney, hepatic -> liver)
     - electrolyte words to their ion (hyperkalemia -> potassium, raised)
     - word stems (plurals, British spelling)
     - direction: raised (hyper-, increased, high, the up arrow) or lowered (hypo-, decreased, deficiency)
  2. Score with soft alignment, like BERTScore: each feature of one answer looks for its best match in the other
     (1.0 the same concept, CLASS_SIM for two drugs of one class, such as lisinopril and enalapril), weighted by how
     rare the word is (idf). Coverage both ways, combined as F1.
  3. Answer in context: AnKing often clozes a different part of the same fact ("{{Digoxin}} inhibits the Na/K
     ATPase" vs "Digoxin inhibits the {{Na/K ATPase}}"). So we also check whether each card's answer appears
     anywhere in the other card, both ways (geometric mean, so both have to hold), at CROSS_WEIGHT.
  4. Opposite directions on the same thing ("hyperkalemia" vs "hypokalemia", "increased" vs "decreased") are
     a different fact: the score is cut to CONTRADICTION of itself.

The thresholds are provisional (tuned on hand-made pairs, not on labelled AnKing data); the AI check that follows
(anking_cache.py) is still the judge of whether a pair is the same concept.
"""

from __future__ import annotations

import math
import re
from typing import Any, Callable

ANSWER_MIN = 0.25     # pairs whose answer score is below this are dropped before the AI check
CLASS_SIM = 0.6       # similarity of two different members of one drug class
CROSS_WEIGHT = 0.9    # the answer-in-context score counts a little less than answers that match directly
CONTRADICTION = 0.15  # a pair with opposite directions keeps this share of its score
ENTITY_WEIGHT = 1.5   # a lexicon entity outweighs a single word
IN_ENTITY_WORD = 0.3  # words inside an entity still count a little (partial names: "minimal change")
DIRECTION_WEIGHT = 0.5

CLOZE_RE = re.compile(r"\{\{c(\d+)::(.*?)(?:::[^}]*)?\}\}", re.S)

STOP = set("""a an the of in on at to for from by with without as is are was were be been being this that these
those it its their his her they them or and but if then than so not no do does did can could may might must should
will would what which who whom whose when where why how also only both either each every any all some most more less
other another same such about between into over under via due because e g i eg ie etc usually often typically most
common commonly called known seen found used use using patient patients type types cause causes caused""".split())

# Abbreviations that mean one thing in medicine (case-sensitive, whole words). Ambiguous ones (RA, MS, CO) are left out.
ABBREVIATIONS = {
    "MI": "myocardial infarction", "PE": "pulmonary embolism", "TB": "tuberculosis", "DI": "diabetes insipidus",
    "CF": "cystic fibrosis", "DM": "diabetes mellitus", "T1DM": "type 1 diabetes mellitus",
    "T2DM": "type 2 diabetes mellitus", "HTN": "hypertension", "BP": "blood pressure", "HR": "heart rate",
    "AF": "atrial fibrillation", "AFib": "atrial fibrillation", "CAD": "coronary artery disease",
    "CHF": "congestive heart failure", "HF": "heart failure", "UTI": "urinary tract infection",
    "RBC": "red blood cell", "RBCs": "red blood cells", "WBC": "white blood cell", "WBCs": "white blood cells",
    "Hb": "hemoglobin", "Hgb": "hemoglobin", "PTH": "parathyroid hormone", "ADH": "antidiuretic hormone",
    "GFR": "glomerular filtration rate", "CNS": "central nervous system", "GI": "gastrointestinal",
    "ACEi": "ace inhibitor", "ACEI": "ace inhibitor", "ACEIs": "ace inhibitors", "CCB": "calcium channel blocker",
    "CCBs": "calcium channel blockers", "PPI": "proton pump inhibitor", "PPIs": "proton pump inhibitors",
    "SSRI": "selective serotonin reuptake inhibitor", "SSRIs": "selective serotonin reuptake inhibitors",
    "TCA": "tricyclic antidepressant", "TCAs": "tricyclic antidepressants", "MAOI": "monoamine oxidase inhibitor",
    "MAOIs": "monoamine oxidase inhibitors", "NSAID": "nsaid", "NSAIDs": "nsaids", "ARB": "angiotensin receptor blocker",
    "ARBs": "angiotensin receptor blockers", "AKI": "acute kidney injury", "CKD": "chronic kidney disease",
    "SLE": "systemic lupus erythematosus", "DVT": "deep vein thrombosis", "Tx": "treatment", "tx": "treatment",
    "Dx": "diagnosis", "dx": "diagnosis", "Sx": "symptoms", "sx": "symptoms", "MOA": "mechanism", "w/": "with",
    "AD": "autosomal dominant", "AR": "autosomal recessive", "XLR": "x linked recessive", "XLD": "x linked dominant",
}
ABBREVIATION_RE = re.compile(r"(?<![\w/])(" + "|".join(re.escape(a) for a in sorted(ABBREVIATIONS, key=len, reverse=True))
                             + r")(?![\w/])")
SYMBOLS = [(re.compile(p), r) for p, r in [
    (r"↑|⬆|&uarr;", " increased "), (r"↓|⬇|&darr;", " decreased "), (r"\bNa\+", " sodium "), (r"\bK\+", " potassium "),
    (r"\bCa(?:2\+|\+\+|\+2)", " calcium "), (r"\bMg(?:2\+|\+\+)", " magnesium "), (r"\bCl-", " chloride "),
    (r"\bHCO3-?", " bicarbonate "), (r"\bFe(?:2\+|3\+)?(?=\W|$)", " iron "), (r"\bβ[- ]?", " beta "), (r"\bα[- ]?", " alpha "),
]]
# Vitamins go by number and by name; both become the name (case-insensitive, whole phrases).
VITAMINS = [(re.compile(p, re.I), r) for p, r in [
    (r"\bvit(?:amin|\.)? ?b ?12\b|\b(?:cyano|hydroxo|methyl)?cobalamin\b", " cobalamin "),
    (r"\bvit(?:amin|\.)? ?b ?9\b|\bfolic acid\b|\bfolate\b", " folate "), (r"\bvit(?:amin|\.)? ?b ?1\b", " thiamine "),
    (r"\bvit(?:amin|\.)? ?b ?2\b", " riboflavin "), (r"\bvit(?:amin|\.)? ?b ?3\b|\bnicotinic acid\b", " niacin "),
    (r"\bvit(?:amin|\.)? ?b ?5\b|\bpantothenate\b", " pantothenic acid "), (r"\bvit(?:amin|\.)? ?b ?6\b|\bpyridox\w+", " pyridoxine "),
    (r"\bvit(?:amin|\.)? ?b ?7\b", " biotin "), (r"\bvit(?:amin|\.)? ?c\b|\bascorbic acid\b|\bascorbate\b", " ascorbic acid "),
    (r"\bvit(?:amin|\.)? ?a\b|\bretin(?:ol|al)\b", " retinol "), (r"\bvit(?:amin|\.)? ?e\b|\btocopherol\b", " tocopherol "),
    (r"\bvit(?:amin|\.)? ?k\b|\bphylloquinone\b", " vitamin k "),
    (r"\bvit(?:amin|\.)? ?d\b|\b(?:chole|ergo)calciferol\b|\bcalcitriol\b", " vitamin d "),
]]
# Different words for one concept (whole words, lower case). The right side is the canonical form.
WORD_SYNONYMS = {
    "renal": "kidney", "kidneys": "kidney", "nephric": "kidney", "hepatic": "liver", "cardiac": "heart",
    "pulmonary": "lung", "lungs": "lung", "gastric": "stomach", "cerebral": "brain", "cutaneous": "skin",
    "dermal": "skin", "ocular": "eye", "ophthalmic": "eye", "osseous": "bone", "splenic": "spleen",
    "pancreatic": "pancreas", "intestinal": "intestine", "enteric": "intestine", "bowel": "intestine",
    "colonic": "colon", "vascular": "vessel", "arterial": "artery", "venous": "vein", "thyroidal": "thyroid",
    "adrenals": "adrenal", "uterine": "uterus", "ovarian": "ovary", "testicular": "testis", "testes": "testis",
    "prostatic": "prostate", "esophageal": "esophagus", "duodenal": "duodenum", "biliary": "bile",
    "kalemia": "potassium", "natremia": "sodium", "calcemia": "calcium", "magnesemia": "magnesium",
    "phosphatemia": "phosphate", "chloremia": "chloride", "glycemia": "glucose", "uricemia": "uric",
    "lipidemia": "lipid", "cholesterolemia": "cholesterol", "thermia": "temperature", "tension": "pressure",
    "volemia": "volume", "kalaemia": "potassium", "natraemia": "sodium", "glycaemia": "glucose",
    "medication": "drug", "medications": "drug", "drugs": "drug", "therapy": "treatment", "tumour": "tumor",
    "anaemia": "anemia", "oedema": "edema", "haemorrhage": "hemorrhage", "oestrogen": "estrogen",
}
RAISE = {"increased", "increase", "increases", "increasing", "elevated", "elevation", "high", "higher", "raised",
         "excess", "excessive", "overproduction", "hyper", "upregulated", "greater", "more", "gain"}
LOWER = {"decreased", "decrease", "decreases", "decreasing", "low", "lower", "reduced", "reduction", "diminished",
         "deficiency", "deficient", "lack", "lacking", "absent", "loss", "hypo", "downregulated", "less", "fewer",
         "underproduction", "insufficiency", "depleted", "depletion"}
# Drug classes from name stems, and the class names themselves: "lisinopril" and "ACE inhibitors" share a class.
CLASS_STEMS = [(re.compile(r"\w+" + s + r"s?\b"), c) for s, c in [
    ("pril", "ace inhibitor"), ("sartan", "angiotensin receptor blocker"), ("olol", "beta blocker"),
    ("alol", "beta blocker"), ("dipine", "calcium channel blocker"), ("statin", "statin"),
    ("prazole", "proton pump inhibitor"), ("tidine", "h2 blocker"), ("azepam", "benzodiazepine"),
    ("azolam", "benzodiazepine"), ("tinib", "tyrosine kinase inhibitor"), ("cycline", "tetracycline"),
    ("cillin", "penicillin"), ("floxacin", "fluoroquinolone"), ("conazole", "azole antifungal"),
    ("gliflozin", "sglt2 inhibitor"), ("gliptin", "dpp4 inhibitor"), ("glitazone", "thiazolidinedione"),
    ("xaban", "factor xa inhibitor"), ("triptan", "triptan"), ("terol", "beta agonist"),
    ("dronate", "bisphosphonate"), ("setron", "5ht3 antagonist"), ("curonium", "neuromuscular blocker"),
    ("stigmine", "cholinesterase inhibitor"), ("thiazide", "thiazide"), ("ciclovir", "antiviral"),
    ("navir", "protease inhibitor"), ("mab", "monoclonal antibody"), ("parin", "heparin"),
    ("platin", "platinum agent"), ("asone", "corticosteroid"), ("olone", "corticosteroid"), ("isone", "corticosteroid"),
]]
CLASS_NAMES = [(re.compile(p), c) for p, c in [
    (r"\bace inhibitors?\b", "ace inhibitor"), (r"\bangiotensin (?:ii )?receptor blockers?\b", "angiotensin receptor blocker"),
    (r"\bbeta[- ]?blockers?\b", "beta blocker"), (r"\bcalcium channel blockers?\b", "calcium channel blocker"),
    (r"\bstatins?\b", "statin"), (r"\bproton pump inhibitors?\b", "proton pump inhibitor"),
    (r"\bh2 (?:receptor )?(?:blockers?|antagonists?)\b", "h2 blocker"), (r"\bbenzodiazepines?\b", "benzodiazepine"),
    (r"\btetracyclines?\b", "tetracycline"), (r"\bpenicillins?\b", "penicillin"), (r"\bfluoroquinolones?\b", "fluoroquinolone"),
    (r"\bsglt2 inhibitors?\b", "sglt2 inhibitor"), (r"\bdpp ?4 inhibitors?\b", "dpp4 inhibitor"),
    (r"\bthiazolidinediones?\b", "thiazolidinedione"), (r"\bbisphosphonates?\b", "bisphosphonate"),
    (r"\b(?:cortico)?steroids?\b|\bglucocorticoids?\b", "corticosteroid"), (r"\bthiazides?\b", "thiazide"),
    (r"\bselective serotonin reuptake inhibitors?\b", "ssri"), (r"\b(?:fluoxetine|paroxetine|sertraline|citalopram|escitalopram|fluvoxamine)\b", "ssri"),
    (r"\bmonoclonal antibod(?:y|ies)\b", "monoclonal antibody"), (r"\bheparins?\b", "heparin"),
    (r"\bloop diuretics?\b|\b(?:furosemide|bumetanide|torsemide|ethacrynic acid)\b", "loop diuretic"),
    (r"\baminoglycosides?\b|\b(?:gentamicin|tobramycin|amikacin|streptomycin|neomycin)\b", "aminoglycoside"),
    (r"\bmacrolides?\b|\b(?:erythromycin|azithromycin|clarithromycin)\b", "macrolide"),
    (r"\bcephalosporins?\b|\bcef\w+|\bceph\w+", "cephalosporin"),
    (r"\btricyclic antidepressants?\b|\b(?:amitriptyline|nortriptyline|imipramine|desipramine|clomipramine|doxepin)\b", "tca"),
]]


# ---------------------------------------------------------------- what a card's answer is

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
    """The answer(s) of one of your notes, from its fields: the clozes if it has any, else its Back field (a basic
    card), else its second field. [] when there is nothing that looks like an answer."""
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
    """The answers as one short line, for the AI and the results table: groups split by ' | '."""
    text = " | ".join("; ".join(g) for g in groups)
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ---------------------------------------------------------------- concept features

def stem(word: str) -> str:
    """Light stemmer: plurals and British spellings (the same word in both cards), not Porter (keeps drug names)."""
    w = word.lower().strip("'")
    if len(w) > 4:
        w = w.replace("aem", "em")      # anaemia, haemorrhage
    if len(w) > 4:
        if w.endswith("ies"):
            w = w[:-3] + "y"
        elif w.endswith(("sses", "xes", "ches", "shes")):
            w = w[:-2]
        elif w.endswith("s") and not w.endswith(("ss", "us", "is", "ys")):
            w = w[:-1]
    return w


class AnswerMatcher:
    """Turns answers into concept features and scores two cards by their answers. Create one per Find (it keeps
    a cache of the texts it has seen). lex_matches(text) -> [(start, end, (category, name), alias)] is the AnKing
    index's lexicon matcher; idf = {word: idf}. Both are optional (without them: words and the tables above only)."""

    def __init__(self, lex_matches: Callable[[str], list] | None = None, idf: dict[str, float] | None = None):
        self.lex_matches = lex_matches
        self.idf = idf or {}
        self.max_idf = max(self.idf.values()) if self.idf else 10.0
        self._seen: dict[str, dict] = {}
        self._classes: dict[str, set] = {}

    @classmethod
    def from_index(cls, index: Any) -> "AnswerMatcher":
        """Use the lexicon and word idf of a loaded anking_match.AnKingIndex."""
        return cls(index.B.lex_matches, index.meta.get("idf"))

    def _entity_classes(self, name: str) -> set:
        """The drug classes of a lexicon entity (by its name), worked out once per entity."""
        if name not in self._classes:
            low = name.lower()
            self._classes[name] = {c for rx, c in CLASS_NAMES + CLASS_STEMS if rx.search(low)}
        return self._classes[name]

    def _word_weight(self, w: str) -> float:
        idf = self.idf.get(w)
        return 1.0 if idf is None else max(0.2, min(1.0, idf / self.max_idf * 1.25))

    def features(self, text: str) -> dict:
        """{"f": {feature: weight}, "classes": {feature: {drug classes}}, "signs": {"+", "-"}, "content": bool}."""
        if text in self._seen:
            return self._seen[text]
        raw = re.sub(r"\s+", " ", text).strip()
        feats: dict[str, float] = {}
        classes: dict[str, set] = {}
        signs: set[str] = set()

        expanded = ABBREVIATION_RE.sub(lambda m: " " + ABBREVIATIONS[m.group(1)] + " ", raw)
        for rx, rep in SYMBOLS + VITAMINS:
            expanded = rx.sub(rep, expanded)
        expanded = re.sub(r"\s+", " ", expanded).strip()
        lower = expanded.lower()

        # Drug classes mentioned anywhere in the answer (by name or by stem).
        found_classes = {c for rx, c in CLASS_NAMES if rx.search(lower)} | {c for rx, c in CLASS_STEMS if rx.search(lower)}

        # Lexicon entities: the synonym-collapsed concept ids (matched on the expanded text, so both cards go
        # through the same abbreviation and vitamin tables first).
        covered: list[tuple[int, int]] = []
        if self.lex_matches:
            try:
                hits = self.lex_matches(expanded)
            except Exception:  # noqa: BLE001 - a lexicon problem must not stop the match
                hits = []
            for start, end, (_category, name), _alias in hits:
                key = "e:" + re.sub(r"\s*\([^)]*\)", "", name).lower().strip()
                feats[key] = ENTITY_WEIGHT
                ent_classes = self._entity_classes(name)
                if ent_classes:
                    classes[key] = ent_classes
                covered.append((start, end))

        # Words: stems, synonyms, direction (hyper-/hypo- and direction words).
        content = False
        for m in re.finditer(r"[a-zα-ω0-9][a-zα-ω0-9'+]*", lower):
            word = m.group(0)
            if word in RAISE:
                signs.add("+"); continue
            if word in LOWER:
                signs.add("-"); continue
            prefix = re.match(r"^(hyper|hypo)(\w{4,})$", word)
            if prefix:
                signs.add("+" if prefix.group(1) == "hyper" else "-")
                word = prefix.group(2)
            word = WORD_SYNONYMS.get(word, word)
            if word in STOP or (len(word) < 3 and not word.isdigit()):
                continue
            s = WORD_SYNONYMS.get(stem(word), stem(word))
            inside = any(a <= m.start() < b for a, b in covered)
            weight = self._word_weight(s) * (IN_ENTITY_WORD if inside else 1.0)
            feats["w:" + s] = max(feats.get("w:" + s, 0.0), weight)
            content = True
        for c in found_classes:
            feats.setdefault("k:" + c, 0.5)
        if signs:
            for s in signs:
                feats["d:" + s] = DIRECTION_WEIGHT
        out = {"f": feats, "classes": classes, "signs": signs, "content": content or bool(found_classes)}
        self._seen[text] = out
        return out

    # ---------------------------------------------------------------- scoring

    @staticmethod
    def _coverage(a: dict, b: dict) -> float:
        """How much of a's features b covers (soft alignment, weighted). Same feature: 1. An entity whose drug class
        b also has: CLASS_SIM."""
        total = sum(a["f"].values())
        if not total:
            return 0.0
        b_classes: set = set()
        for cs in b["classes"].values():
            b_classes |= cs
        b_classes |= {f[2:] for f in b["f"] if f.startswith("k:")}
        got = 0.0
        for f, w in a["f"].items():
            if f in b["f"]:
                got += w
            elif a["classes"].get(f, set()) & b_classes:
                got += w * CLASS_SIM
        return got / total

    @classmethod
    def _f1(cls, a: dict, b: dict) -> float:
        p, r = cls._coverage(a, b), cls._coverage(b, a)
        return 2 * p * r / (p + r) if p + r else 0.0

    @staticmethod
    def _opposite(a: dict, b: dict) -> bool:
        """Opposite directions on the same thing: one raised, the other lowered, and something else in common (or
        both answers are a direction and nothing else)."""
        if len(a["signs"]) != 1 or len(b["signs"]) != 1 or a["signs"] == b["signs"]:
            return False
        shared = {f for f in a["f"] if f in b["f"] and not f.startswith("d:")}
        return bool(shared) or (not a["content"] and not b["content"])

    def score(self, a_text: str, a_answers: list[list[str]], b_text: str, b_answers: list[list[str]]) -> dict | None:
        """Answer similarity of card A and card B, 0..1, or None when either has no answer to compare.
        Returns {"score", "answer" (answers vs answers), "cross" (answers found in the other card), "opposite"}."""
        if not a_answers or not b_answers:
            return None
        a_groups = [self.features(" ; ".join(g)) for g in a_answers]
        b_groups = [self.features(" ; ".join(g)) for g in b_answers]

        best_answer, opposite_at_best = 0.0, False
        any_opposite = False
        for ga in a_groups:
            for gb in b_groups:
                s = self._f1(ga, gb)
                opp = self._opposite(ga, gb)
                any_opposite |= opp
                if opp:
                    s *= CONTRADICTION
                if s > best_answer:
                    best_answer, opposite_at_best = s, opp
        cross = 0.0
        if best_answer < CROSS_WEIGHT:      # otherwise the answers match better than context ever could
            a_in_b = max(self._coverage(g, self.features(reveal(b_text))) for g in a_groups)
            if a_in_b:
                b_in_a = max(self._coverage(g, self.features(reveal(a_text))) for g in b_groups)
                cross = math.sqrt(a_in_b * b_in_a) * CROSS_WEIGHT
        # Opposite answers aren't rescued by appearing in each other's text (they're about the same thing).
        if any_opposite and best_answer < cross:
            cross *= CONTRADICTION
        total = max(best_answer, cross)
        return {"score": round(total, 3), "answer": round(best_answer, 3), "cross": round(cross, 3),
                "opposite": any_opposite and (opposite_at_best or total == cross)}


def keep(score: dict | None, minimum: float = ANSWER_MIN) -> bool:
    """Whether a pair passes the answer check (no answer to compare: it passes)."""
    return score is None or score["score"] >= minimum

