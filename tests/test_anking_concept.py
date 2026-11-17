"""Find matching AnKing cards, pass 2: the concept check (anking_concept.py, anking_embed.py) and how the finder uses
it. No Anki needed, only the bundled files. Run from the repo root.

These are sanity checks, not the evaluation: the weights were fitted and tested on hand-labelled pairs from real
decks with scripts/fit_concept_match.py (results in anking_concept.py's docstring)."""
import importlib, math, os, sys, tempfile, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
af = importlib.import_module("claude_anki_mcp.anking_finder")
ac = importlib.import_module("claude_anki_mcp.anking_concept")
ae = importlib.import_module("claude_anki_mcp.anking_embed")
cache_mod = importlib.import_module("claude_anki_mcp.anking_cache")
cache_mod.PATH = os.path.join(tempfile.mkdtemp(), "anking_matches.json")

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

print("== what a card's answer is (shown to the AI)")
check("cloze answers are grouped by cloze number", ac.cloze_answers("{{c1::Digoxin}} blocks {{c2::Na/K ATPase}} and "
      "{{c1::raises::hint}} calcium") == [["Digoxin", "raises"], ["Na/K ATPase"]])
check("cloze note: the clozes", ac.note_answers([("Text", "{{c1::Lithium}} causes DI"), ("Extra", "x")]) == [["Lithium"]])
check("basic note: the Back field, as plain text",
      ac.note_answers([("Front", "Drug for absence seizures?"), ("Back", "<b>Ethosuximide</b>")]) == [["Ethosuximide"]])
check("Dictionary Entry and other types: the second field",
      ac.note_answers([("Term", "MCD"), ("Definition", "minimal change disease")]) == [["minimal change disease"]])
check("nothing that looks like an answer: none", ac.note_answers([("Front", "just a note")]) == [])
check("answers as one short line", ac.answer_text([["a", "b"], ["c"]]) == "a; b | c" and len(ac.answer_text([["x" * 500]])) == 120)
check("card text with clozes revealed, no HTML", ac.reveal("<b>{{c1::Lithium::drug}}</b>&nbsp;causes DI") == "Lithium causes DI")

print("== the embedding models")
check("both model files ship with the add-on", ae.available() and set(ae.MODELS) == {"pubmedbert", "sapbert"})
t = time.time(); pm, sp = ae.load("pubmedbert"), ae.load("sapbert"); load_s = time.time() - t
check(f"they load quickly ({load_s:.2f}s), once", load_s < 3 and ae.load("pubmedbert") is pm)
# Token ids from each model's own tokenizer (Hugging Face tokenizers, unknown tokens dropped like Model2Vec does).
REF = {"pubmedbert": {"Digoxin inhibits the Na+/K+ ATPase": [28815, 7042, 1920, 4049, 15, 19, 53, 15, 9444],
                      "Café-au-lait spots (NF1) — IL-6 & TNF-α": [20250, 1021, 17, 5759, 17, 25463, 1031, 10950, 12, 19387,
                                                                13, 230, 2614, 17, 26, 10, 4705, 17, 160]},
       "sapbert": {"Digoxin inhibits the Na+/K+ ATPase": [28812, 7039, 1917, 4046, 12, 16, 50, 12, 9441],
                   "Café-au-lait spots (NF1) — IL-6 & TNF-α": [20247, 1018, 14, 5756, 14, 25460, 1028, 10947, 9, 19384, 10,
                                                             227, 2611, 14, 23, 7, 4702, 14, 157]}}
for name, model in (("pubmedbert", pm), ("sapbert", sp)):
    check(f"{name}: the plain-Python tokenizer gives the model's own token ids (accents, punctuation, Greek letters)",
          all(model.token_ids(s) == ids for s, ids in REF[name].items()))
    v = model.embed("Minimal change disease")
    check(f"{name}: a text's vector has length 1 and {model.dim} numbers", len(v) == 256 and abs(sum(x * x for x in v) - 1) < 1e-6)
    check(f"{name}: no words, no vector", model.embed("   \t ") is None and ae.cosine(None, v) == 0.0)

print("== the concept check")
M = ac.ConceptMatcher()
SAME = [("another part of the same fact clozed", "{{c1::Digoxin}} inhibits the Na+/K+ ATPase",
         "Digoxin inhibits the {{c1::Na+/K+ ATPase}} in cardiac myocytes", 0.6),
        ("a basic card and a cloze", "What enzyme is deficient in PKU? Phenylalanine hydroxylase",
         "PKU is due to deficiency of {{c1::phenylalanine hydroxylase}}", 0.5),
        ("the same fact in other words", "Fructose is converted to fructose 1-phosphate by fructokinase",
         "Fructose is converted into {{c1::fructose-1-phosphate}} by the enzyme {{c2::fructokinase}}", 0.6)]
DIFF = [("same drug, another fact", "{{c1::Digoxin}} inhibits the Na+/K+ ATPase", "Digoxin toxicity causes {{c1::blurry yellow vision}}", 0.5),
        ("same disease, another fact", "What enzyme is deficient in PKU? Phenylalanine hydroxylase",
         "Patients with PKU must avoid the artificial sweetener {{c1::aspartame}}", 0.5),
        ("shared words only", "What does eosin stain? Basic structures (proteins, cytoplasm) pink",
         "Major structural proteins of coronavirus include {{c1::S, M, E, and N}}", 0.54)]
for label, a, b, idx in SAME:
    s = M.score(a, b, idx)
    check(f"kept: {label} ({s['score']:.2f})", s["score"] >= ac.MIN_SCORE)
for label, a, b, idx in DIFF:
    s = M.score(a, b, idx)
    check(f"dropped: {label} ({s['score']:.2f})", s["score"] < ac.MIN_SCORE)
s = M.score("Spironolactone can cause {{c1::hyperkalemia}}", "Loop diuretics can cause {{c1::hypokalemia}}", 0.5)
check(f"known limit: opposite findings look alike to embeddings ({s['score']:.2f}); the AI check judges those", 0 <= s["score"] <= 1)
check("the score is the fitted logistic model", math.isclose(s["score"], 1 / (1 + math.exp(-(ac.BIAS + ac.WEIGHTS["index"] * 0.5
      + ac.WEIGHTS["pubmedbert"] * s["pubmedbert"] + ac.WEIGHTS["sapbert"] * s["sapbert"]))), abs_tol=2e-3))
check("no score (nothing compared): the pair is kept", ac.keep(None))

print("== the finder's second pass")
results = [{"matches": [{"note_id": 11, "score": 0.8, "system": "Renal"}, {"note_id": 12, "score": 0.7, "system": "Cardio"},
                        {"note_id": 13, "score": 0.6, "system": "Renal"}, {"note_id": 14, "score": 0.6, "system": "Renal"}]},
           {"matches": [{"note_id": 21, "score": 0.5, "system": "Endocrine"}]},
           {"matches": []}]
found = {"results": results, "best_systems": [],
         "selection": {"note_ids": [11, 12, 13, 14, 21], "per_card": [[11, 12, 13, 14], [21], []], "unmatched": [2], "scores": {}}}
texts = ["{{c1::Lithium}} can cause nephrogenic diabetes insipidus", "{{c1::Ethosuximide}} is the drug of choice for absence seizures",
         "nothing"]
lookup = {11: "Lithium can cause {{c1::hypothyroidism}} and goiter",                    # same drug, other fact: dropped
          12: "{{c1::Lithium}} causes {{c2::nephrogenic diabetes insipidus}}",          # the same fact: kept, first
          13: "Nephrogenic diabetes insipidus can be caused by {{c1::lithium}}",        # the same fact: kept
          21: "{{c1::Valproate}} can cause neural tube defects in pregnancy"}           # other drug, other fact: dropped
# 14 is not in the AnKing deck: no text, so no score; kept on its index score, after the scored ones
refined = af.refine_by_concept(found, texts, lookup, M)
sel = refined["selection"]
check("pairs that test something else are dropped, the same concept kept, best first",
      sel["per_card"][0][:2] in ([12, 13], [13, 12]) and 11 not in sel["per_card"][0])
check("a candidate with no text to compare is kept, after the scored ones", sel["per_card"][0][-1] == 14)
check("at most TOP_K per card", all(len(p) <= af.TOP_K for p in sel["per_card"]))
check("a card whose candidates all test something else ends up unmatched, and says why",
      sel["unmatched"] == [1, 2] and refined["concept_unmatched"] == [1] and refined["concept_dropped"] == 2)
check("the fitting systems are recounted from what's kept", dict(refined["best_systems"]) in ({"Cardio": 1}, {"Renal": 1}))
check("scores are kept per pair", refined["concept_scores"][(0, 12)]["score"] > 0.9 and refined["concept_scores"][(0, 14)] is None)
fallback = af.refine_by_concept(found, texts, lookup, None)
check("without the model files: the index order is kept, nothing dropped",
      fallback["selection"]["per_card"][0] == [11, 12, 13] and fallback["concept_dropped"] == 0)
check("the summary says how many the concept check removed",
      "concept check removed 2 matches" in af.summary_text([("Cardio", 1)], 3, 2, 3, 3, 2))
check("the Concept match column", af.concept_cell(None) == "" and af.concept_cell({"score": 0.5}) == "0.50"
      and "Concept match" in af.COLUMNS)

print("== the AI sees the answers and the score")
answers = [ac.cloze_answers(t) for t in texts]
cards = af.cache_cards([1, 2, 3], texts, results, sel["per_card"], lookup, answers, refined["concept_scores"])
first = next(a for a in cards[0]["anking"] if a["note_id"] == 12)
check("each side carries its answer and the pair its concept score",
      cards[0]["your_note"]["answer"] == "Lithium" and first["answer"] == "Lithium | nephrogenic diabetes insipidus"
      and first["concept_match"] > 0.9 and len(cards) == 1)
cache = cache_mod.build("Pharm", "/c.anki2", cards)
item = cache_mod.view(cache)["items"][0]
check("the AI's view shows your answer, each AnKing answer and the score",
      item["your_answer"] == "Lithium" and all("anking_answer" in a and "concept_match" in a for a in item["anking_notes"]))
check("the rebuilt table shows the score", cache_mod.rows(cache)[0][3] != "")
check("a cache from before the concept check still reads (blank column)",
      cache_mod.rows(cache_mod.build("P", "/c", [{"your_note": {"note_id": 1, "text": "a"},
                                                  "anking": [{"note_id": 2, "text": "b", "score": 0.5}]}]))[0][3] == "")

print("== speed")
many = [f"Card {i}: the drug lithium can cause nephrogenic diabetes insipidus by blocking ADH in the collecting duct" for i in range(300)]
t = time.time(); M2 = ac.ConceptMatcher()
for i, text in enumerate(many):
    M2.score(text, many[(i * 7) % 300], 0.5)
per = (time.time() - t) / 300
check(f"scoring a new pair takes ~{per * 1000:.1f} ms in plain Python", per < 0.05)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
