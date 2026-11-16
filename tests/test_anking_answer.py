"""Find matching AnKing cards, pass 2: the answer check (anking_answer.py) and how the finder uses it. No Anki needed,
only the bundled AnKing index (for its lexicon). Run from the repo root.

The pairs below are hand-made, not labelled AnKing data: they pin down what the check must keep (the same answer in
other words, or another part of the same fact clozed) and what it must drop (same topic, different answer)."""
import importlib, os, sys, tempfile, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
af = importlib.import_module("claude_anki_mcp.anking_finder")
aa = importlib.import_module("claude_anki_mcp.anking_answer")
cache_mod = importlib.import_module("claude_anki_mcp.anking_cache")
cache_mod.PATH = os.path.join(tempfile.mkdtemp(), "anking_matches.json")

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

print("== what a card's answer is")
check("cloze answers are grouped by cloze number (each number is its own card)",
      aa.cloze_answers("{{c1::Digoxin}} blocks {{c2::Na/K ATPase}} and {{c1::raises::hint}} calcium")
      == [["Digoxin", "raises"], ["Na/K ATPase"]])
check("cloze note: the clozes", aa.note_answers([("Text", "{{c1::Lithium}} causes DI"), ("Extra", "x")]) == [["Lithium"]])
check("basic note: the Back field, as plain text",
      aa.note_answers([("Front", "Drug for absence seizures?"), ("Back", "<b>Ethosuximide</b>")]) == [["Ethosuximide"]])
check("other note types: the second field", aa.note_answers([("Term", "MCD"), ("Meaning", "minimal change")]) == [["minimal change"]])
check("nothing that looks like an answer: none", aa.note_answers([("Front", "just a note")]) == [])
check("answers as one short line for the AI", aa.answer_text([["a", "b"], ["c"]]) == "a; b | c"
      and len(aa.answer_text([["x" * 500]])) == 120)
check("light stemmer: plurals and British spelling, drug names left alone",
      [aa.stem(w) for w in ("arteries", "anaemia", "statins", "glucose", "lisinopril", "status")]
      == ["artery", "anemia", "statin", "glucose", "lisinopril", "status"])

M = af.answer_matcher()
def score(a, b):
    a_answers = aa.cloze_answers(a) or aa.note_answers([("Front", a.split("||")[0]), ("Back", a.split("||")[-1])])
    return M.score(a, a_answers, b, aa.cloze_answers(b))

print("== the same concept: kept")
SAME = [
    ("another part of the same fact clozed", "{{c1::Digoxin}} inhibits the Na+/K+ ATPase",
     "Digoxin inhibits the {{c1::Na+/K+ ATPase}} in cardiac myocytes"),
    ("abbreviation (lexicon alias)", "Most common cause of nephrotic syndrome in children: {{c1::minimal change disease}}",
     "{{c1::MCD}} is the most common nephrotic syndrome in kids"),
    ("abbreviation (built-in table)", "{{c1::Lithium}} can cause nephrogenic diabetes insipidus",
     "{{c1::Lithium}} causes {{c2::nephrogenic DI}}"),
    ("a drug and its class", "{{c1::ACE inhibitors}} cause a dry cough", "{{c1::Lisinopril}} can cause {{c2::cough}} via bradykinin"),
    ("hypo- prefix vs 'low' + the ion", "Primary hyperaldosteronism causes {{c1::hypokalemia}}",
     "Conn syndrome leads to {{c1::low potassium}} and hypertension"),
    ("hyper- prefix vs 'elevated'", "Spironolactone can cause {{c1::hyperkalemia}}",
     "{{c1::Elevated}} potassium is a side effect of spironolactone"),
    ("vitamin number vs name, British spelling", "{{c1::Vitamin B12}} deficiency causes megaloblastic anemia",
     "Megaloblastic anaemia with neuro signs: {{c1::cobalamin}} deficiency"),
    ("basic card's Back vs a cloze", "What enzyme is deficient in PKU?||Phenylalanine hydroxylase",
     "PKU is due to deficiency of {{c1::phenylalanine hydroxylase}}"),
    ("one of several cloze cards matches", "Statins inhibit {{c1::HMG-CoA reductase}}",
     "{{c1::Atorvastatin}} inhibits {{c2::HMG-CoA reductase}}"),
]
for label, a, b in SAME:
    r = score(a, b)
    check(f"kept: {label} ({r['score']:.2f})", r["score"] >= aa.ANSWER_MIN)

print("== same topic, different answer: dropped")
DIFF = [
    ("another drug for the same disease", "Drug of choice for absence seizures: {{c1::ethosuximide}}",
     "{{c1::Valproate}} treats absence and myoclonic seizures"),
    ("another finding of the same disease", "Primary hyperaldosteronism causes {{c1::hypokalemia}}",
     "Primary hyperaldosteronism causes {{c1::hypertension}} with low renin"),
    ("same drug, another fact", "{{c1::Digoxin}} inhibits the Na+/K+ ATPase", "Digoxin toxicity causes {{c1::blurry yellow vision}}"),
    ("opposite direction (hyper vs hypo)", "Spironolactone can cause {{c1::hyperkalemia}}", "Loop diuretics cause {{c1::hypokalemia}}"),
    ("same question, other population", "Nephrotic syndrome in children: {{c1::minimal change disease}}",
     "Nephrotic syndrome in adults: most common is {{c1::membranous nephropathy}}"),
    ("same drug class, another fact", "{{c1::ACE inhibitors}} cause a dry cough",
     "ACE inhibitors are contraindicated in {{c1::bilateral renal artery stenosis}}"),
    ("related disease, another answer", "{{c1::Lithium}} can cause nephrogenic diabetes insipidus",
     "Central DI is treated with {{c1::desmopressin}}"),
    ("same disease, sign vs treatment", "Treatment of DKA: {{c1::insulin}} and fluids", "DKA presents with {{c1::Kussmaul}} respirations"),
    ("opposite direction (words)", "PTH {{c1::increases}} serum calcium", "Calcitonin {{c1::decreases}} serum calcium"),
]
for label, a, b in DIFF:
    r = score(a, b)
    check(f"dropped: {label} ({r['score']:.2f})", r["score"] < aa.ANSWER_MIN)
r = score("Spironolactone can cause {{c1::hyperkalemia}}", "Loop diuretics cause {{c1::hypokalemia}}")
check("opposite directions are reported as such", r["opposite"])
r = score("Spironolactone can cause {{c1::hyperkalemia}}", "Insulin treats {{c1::hyperkalemia}} quickly")
check("known limit: the same answer in another fact passes this check (the AI check judges it)", r["score"] >= aa.ANSWER_MIN)
check("no answer on one side: no score, and the pair is kept", M.score("x", [], "{{c1::y}}", [["y"]]) is None
      and aa.keep(None))
plain_m = aa.AnswerMatcher()
check("works without the index too (words and tables only)",
      plain_m.score("{{c1::Vitamin B12}}", [["Vitamin B12"]], "{{c1::cobalamin}}", [["cobalamin"]])["score"] == 1.0)

print("== the finder's second pass")
results = [{"matches": [{"note_id": 11, "score": 0.8, "system": "Renal"}, {"note_id": 12, "score": 0.7, "system": "Cardio"},
                        {"note_id": 13, "score": 0.6, "system": "Renal"}, {"note_id": 14, "score": 0.6, "system": "Renal"}]},
           {"matches": [{"note_id": 21, "score": 0.5, "system": "Endocrine"}]},
           {"matches": []}]
found = {"results": results, "best_systems": [],
         "selection": {"note_ids": [11, 12, 13, 14, 21], "per_card": [[11, 12, 13, 14], [21], []], "unmatched": [2], "scores": {}}}
texts = ["{{c1::Lithium}} can cause nephrogenic diabetes insipidus", "{{c1::Ethosuximide}} for absence seizures", "nothing"]
answers = [aa.cloze_answers(t) for t in texts]
lookup = {11: "Lithium causes {{c1::hypothyroidism}}",                 # same drug, other fact: dropped
          12: "{{c1::Lithium}} causes {{c2::nephrogenic DI}}",          # same answer: kept, ranked first
          13: "Nephrogenic DI is caused by {{c1::lithium}} toxicity",   # same answer: kept
          21: "{{c1::Valproate}} treats absence seizures"}              # another drug: dropped -> card unmatched
# 14 is not in the AnKing deck: no text, so no answer score; kept on its index score
refined = af.refine_by_answer(found, texts, answers, lookup, M)
sel = refined["selection"]
check("pairs with a different answer are dropped, the same answer kept, best answer first",
      sel["per_card"][0][:2] == [12, 13] and 11 not in sel["per_card"][0])
check("a candidate with no text to compare is kept, after the scored ones", sel["per_card"][0] == [12, 13, 14])
check("at most TOP_K per card", all(len(p) <= af.TOP_K for p in sel["per_card"]))
check("a card whose candidates all have another answer ends up unmatched, and says why",
      sel["unmatched"] == [1, 2] and refined["answer_unmatched"] == [1] and refined["answer_dropped"] == 2)
check("the fitting systems are recounted from what's kept", dict(refined["best_systems"]) == {"Cardio": 1})
check("answer scores are kept per pair", refined["answers"][(0, 12)]["score"] == 1.0 and refined["answers"][(0, 14)] is None)
check("the summary says how many the answer check removed",
      "answer check removed 2 matches" in af.summary_text([("Cardio", 1)], 3, 2, 3, 3, 2))
check("the answer column", af.answer_cell(None) == "" and af.answer_cell({"score": 0.5}) == "0.50")

print("== the AI sees the answers")
cards = af.cache_cards([1, 2, 3], texts, results, sel["per_card"], lookup, answers, refined["answers"])
check("each side carries its answer and the pair its answer score",
      cards[0]["your_note"]["answer"] == "Lithium" and cards[0]["anking"][0]["answer"] == "Lithium | nephrogenic DI"
      and cards[0]["anking"][0]["answer_match"] == 1.0 and len(cards) == 1)
cache = cache_mod.build("Pharm", "/c.anki2", cards)
item = cache_mod.view(cache)["items"][0]
check("the AI's view shows your answer, each AnKing answer and the score",
      item["your_answer"] == "Lithium" and item["anking_notes"][0] == {"pair": 1, "anking_note": "Lithium causes nephrogenic DI",
      "anking_answer": "Lithium | nephrogenic DI", "answer_match": 1.0})
check("the rebuilt table shows the answer score", cache_mod.rows(cache)[0][3] == "1.00")
check("a cache from before the answer check still reads (no answers, blank column)",
      cache_mod.rows(cache_mod.build("P", "/c", [{"your_note": {"note_id": 1, "text": "a"},
                                                  "anking": [{"note_id": 2, "text": "b", "score": 0.5}]}]))[0][3] == "")
check("the request to the AI asks it to compare the answers", "compare the answers first" in af.ai_request("Pharm", 3))

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
