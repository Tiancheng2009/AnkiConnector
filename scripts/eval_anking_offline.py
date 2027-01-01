"""Judge the OFFLINE AnKing matcher the way a first-year cramming a deck would: two decks of typical M1 cards (one used
to tune, one held out), each card's AnKing matches judged by hand ("if I suspend my card and study this AnKing card
instead, do I still learn my fact?"), scored for the shipped settings and for Cram picks. Results and method:
reports/anking-cram-eval.md.

    python scripts/eval_anking_offline.py

No collection and no network: the AnKing text isn't shipped, so each AnKing note stands in as the words the bundled
index holds for it (the concept check's embeddings are word averages, so word order barely matters to them). Re-judge
TRUTH after the AnKing index changes: the note ids are AnKing Step 1 v12's.
"""
import importlib.util, os, sys, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Deck 1: IIH (micro, immuno, heme, pharm) and SFoM (biochem, genetics) cards, plus 2 lecture-only cards.
DECK1 = [
 # --- Pharm
 ("{{c1::Digoxin}} inhibits the {{c2::Na+/K+ ATPase}}, increasing intracellular calcium in cardiac myocytes"),
 ("{{c1::Vancomycin}} binds {{c2::D-Ala-D-Ala}} to block peptidoglycan synthesis"),
 ("Rapid infusion of vancomycin causes {{c1::red man syndrome}} (histamine release); prevent with antihistamines and slow infusion"),
 ("{{c1::Aminoglycosides}} are toxic to the {{c2::kidney}} and {{c3::ear}} (nephrotoxicity, ototoxicity)"),
 ("{{c1::Isoniazid}} causes peripheral neuropathy; prevent with {{c2::vitamin B6 (pyridoxine)}}"),
 ("{{c1::Rifampin}} turns body fluids {{c2::red-orange}} and is a CYP450 {{c3::inducer}}"),
 ("{{c1::Penicillin}} binds {{c2::penicillin-binding proteins (transpeptidases)}} and blocks cell wall cross-linking"),
 ("Warfarin overdose is reversed with {{c1::vitamin K}} and {{c2::fresh frozen plasma / PCC}}"),
 ("{{c1::Heparin}} activates {{c2::antithrombin}}, which inactivates thrombin and factor Xa"),
 ("Which antibiotic class causes tendon rupture? {{c1::Fluoroquinolones}}"),
 # --- Micro
 ("Staph aureus is {{c1::coagulase}} positive; Staph epidermidis is coagulase negative"),
 ("{{c1::Streptococcus pyogenes}} M protein can cause {{c2::rheumatic fever}} via molecular mimicry"),
 ("Clostridium {{c1::botulinum}} toxin blocks release of {{c2::acetylcholine}} at the NMJ, causing flaccid paralysis"),
 ("Clostridium tetani toxin blocks release of {{c1::GABA and glycine}} from Renshaw cells → spastic paralysis"),
 ("{{c1::Plasmodium falciparum}} causes cerebral malaria and has banana-shaped gametocytes"),
 ("Ring-enhancing brain lesions in an HIV patient with CD4 <100: {{c1::Toxoplasma gondii}}"),
 ("{{c1::Mycobacterium tuberculosis}} is cultured on {{c2::Lowenstein-Jensen}} agar"),
 ("Bacteria {{c1::don't}} have sterols in their cell membrane (except Mycoplasma)"),
 ("Gram-negative outer membrane contains {{c1::LPS (endotoxin)}} whose toxic part is {{c2::lipid A}}"),
 # --- Immuno
 ("{{c1::IgA}} is the main antibody in mucosal secretions and crosses epithelium via secretory component"),
 ("Bruton agammaglobulinemia is caused by a defect in {{c1::BTK (tyrosine kinase)}} and is X-linked"),
 ("{{c1::C5-C9}} deficiency → recurrent {{c2::Neisseria}} infections"),
 ("Type {{c1::IV}} hypersensitivity is T-cell mediated (e.g. PPD test, contact dermatitis)"),
 ("MHC class {{c1::I}} presents to CD8+ T cells; MHC class {{c2::II}} presents to CD4+ T cells"),
 ("{{c1::Neutrophils}} are the first cells recruited in acute inflammation"),
 ("Innate immunity receptors that recognize PAMPs are called {{c1::pattern recognition receptors (TLRs)}}"),
 # --- Heme
 ("Iron deficiency anemia: {{c1::increased}} TIBC and {{c2::decreased}} ferritin"),
 ("{{c1::Vitamin B12}} deficiency causes megaloblastic anemia with {{c2::increased methylmalonic acid}}"),
 ("Sickle cell disease: glutamic acid → {{c1::valine}} at position 6 of β-globin"),
 ("Hereditary spherocytosis has an increased {{c1::MCHC}} and positive osmotic fragility test"),
 ("G6PD deficiency shows {{c1::Heinz bodies}} and {{c2::bite cells}} after oxidant stress"),
 ("{{c1::von Willebrand}} disease: increased bleeding time and increased PTT"),
 # --- SFoM biochem / genetics
 ("Rate-limiting enzyme of glycolysis: {{c1::phosphofructokinase-1 (PFK-1)}}"),
 ("Rate-limiting enzyme of cholesterol synthesis: {{c1::HMG-CoA reductase}}"),
 ("Lesch-Nyhan syndrome: deficiency of {{c1::HGPRT}}; presents with self-mutilation and hyperuricemia"),
 ("PKU is caused by deficiency of {{c1::phenylalanine hydroxylase}}; patients have a musty body odor"),
 ("Down syndrome quad screen: {{c1::↑ hCG}}, {{c1::↑ inhibin}}, ↓ AFP, ↓ estriol"),
 ("Cystic fibrosis is caused by a {{c1::ΔF508}} deletion in the CFTR gene on chromosome {{c2::7}}"),
 ("{{c1::Cyanide}} inhibits complex {{c2::IV}} (cytochrome c oxidase) of the ETC"),
 ("Scurvy is caused by vitamin {{c1::C}} deficiency → impaired {{c2::hydroxylation of proline and lysine}} in collagen"),
 # --- RFU / lecture-only (AnKing shouldn't cover these)
 ("Dr. Sun's lecture: the three learning objectives of Session 2 are to describe bacterial structure, compare Gram stains, and list virulence factors"),
 ("At RFU, the IIH Exam 2 covers Sessions 41 through 73"),
]

# Deck 2 (held out): autonomics, cardio/renal physiology, endocrine, neuro, GI, genetics, histology.
DECK2 = [
 ("{{c1::Atropine}} is a muscarinic antagonist used to treat {{c2::organophosphate}} poisoning"),
 ("{{c1::Pralidoxime}} regenerates acetylcholinesterase after organophosphate poisoning"),
 ("Bethanechol is used for {{c1::urinary retention}} (postoperative, neurogenic ileus)"),
 ("{{c1::Propranolol}} is a nonselective β-blocker; avoid in {{c2::asthma}}"),
 ("Epinephrine at low doses has predominantly {{c1::β}} effects; at high doses {{c2::α1}} effects predominate"),
 ("Loop diuretics (furosemide) inhibit the {{c1::Na-K-2Cl}} cotransporter in the thick ascending limb"),
 ("Thiazides cause hyper{{c1::calcemia}}, hyperglycemia, hyperlipidemia and hyperuricemia"),
 ("Spironolactone is a {{c1::aldosterone receptor}} antagonist that can cause {{c2::gynecomastia}}"),
 ("ACE inhibitors cause a dry {{c1::cough}} due to increased {{c2::bradykinin}}"),
 ("The {{c1::SA node}} is the normal pacemaker of the heart"),
 ("Frank-Starling: increased {{c1::preload}} (end-diastolic volume) increases stroke volume"),
 ("Cardiac output = {{c1::stroke volume × heart rate}}"),
 ("{{c1::Juxtaglomerular}} cells secrete renin in response to decreased renal perfusion"),
 ("ADH acts on {{c1::V2}} receptors in the collecting duct to insert {{c2::aquaporin-2}} channels"),
 ("Graves disease is caused by antibodies that {{c1::stimulate the TSH receptor}}"),
 ("Cortisol is synthesized in the zona {{c1::fasciculata}} of the adrenal cortex"),
 ("Type 1 diabetes: autoimmune destruction of pancreatic {{c1::β cells}}; associated with HLA-DR3/DR4"),
 ("{{c1::Insulin}} increases GLUT4 translocation in skeletal muscle and adipose tissue"),
 ("Parkinson disease: loss of dopaminergic neurons in the {{c1::substantia nigra pars compacta}}"),
 ("Broca aphasia: {{c1::nonfluent}} speech with intact comprehension; lesion in inferior frontal gyrus"),
 ("Myasthenia gravis: autoantibodies against the postsynaptic {{c1::nicotinic ACh receptor}}"),
 ("Multiple sclerosis CSF shows {{c1::oligoclonal bands}}"),
 ("H. pylori produces {{c1::urease}} and is a risk factor for gastric adenocarcinoma and MALT lymphoma"),
 ("Celiac disease: antibodies to {{c1::tissue transglutaminase}}; villous atrophy in the duodenum"),
 ("Gastric parietal cells secrete {{c1::HCl}} and {{c2::intrinsic factor}}"),
 ("Marfan syndrome is caused by a defect in {{c1::fibrillin-1}}; autosomal dominant"),
 ("Fragile X syndrome is a {{c1::CGG}} trinucleotide repeat expansion in FMR1"),
 ("Huntington disease is a {{c1::CAG}} repeat disorder showing anticipation"),
 ("Simple squamous epithelium lines the {{c1::alveoli}} and blood vessels (endothelium)"),
 ("Our anatomy lab practical is in Room 204 on Friday"),
]

TRUTH1 = {
0:{1472487477564,1471224713065,1472487509113}, 1:{1505341800984,1505341981329},
2:{1505343825105,1505343486874,1505343931425,1505343884890,1505343399768,1514429990469},
3:{1506035509098,1506035044324,1514458295721,1512767812125}, 4:{1503257963974,1503255018933,1503257589065},
5:{1503259819464,1506797025455}, 6:{1503600789007,1489092893676,1503603239057,1503682232653},
7:{1488765299956,1545591304230,1488765296661}, 8:{1474340567887,1474340703084,1488767918819,1474340691384},
9:{1508431984265,1568255515184}, 10:{1484871806725,1500748339748,1484872971571}, 11:{1503089543399,1484704852145},
12:{1506178675789,1550694279673,1506178038643,1524841370613,1506177884336},
13:{1506125777271,1506125720122,1506125601303,1506125081830}, 14:{1509844636315}, 15:{1403023387767,1509811202989},
16:{1503250389966}, 17:{1500402206974,1516130459979}, 18:{1500571431321,1500403894345,1500571400832,1500403730274},
19:{1487117255825}, 20:{1487727571098,1487727589236,1487727578609,1487727581060}, 21:{1487727812574,1501968263352},
22:{1487207242473,1487207218837}, 23:{1487115889320,1487116831797}, 24:{1479267358567,1487639081947},
25:{1487639996379,1520299562982}, 26:{1478834131777,1478834126947,1669246109517,1581533368733},
27:{1555543521871,1478898380831}, 28:{1478915927092}, 29:{1516756304923,1478915886305}, 30:{1478995145279,1478995187528},
31:{1473995681855,1473995687424}, 32:{1474164553998}, 33:{1475982656325},
34:{1476498910246,1476498925943,1476498904745,1476498925942,1504364006610}, 35:{1476328197612,1476328234149},
36:{1463944280705}, 37:{1474670490438}, 38:{1474253537182,1474253531615}, 39:{1476583833764,1468250319201,1476583846055},
40:set(), 41:set(),
}

TRUTH2 = {
0:{1485382232847,1485382222368,1496511618237}, 1:{1496511618237,1550966823741,1485382213384,1485382218297},
2:set(),  # AnKing's bethanechol card is for ileus, not urinary retention: no card tests my fact
3:{1578763814214}, 4:{1477011798304,1477011808646}, 5:{1475023258287,1475023249022},
6:{1475784462835,1475791212125,1475791218107,1475791201574}, 7:{1475803214768,1475803210175},
8:{1474686384532,1474686391197}, 9:{1470875818432,1470945494610}, 10:{1471274352443},
11:{1471224777726}, 12:{1475704272711,1475704284898}, 13:{1463844524624,1475101613908,1463844517299},
14:{1462038209306,1462038188179,1462038253501}, 15:{1462049687559,1462049653810},
16:{1487983956917,1584129194060,1552217716570}, 17:{1462128186045,1462809232452},
18:{1481857841364,1481162425409,1481857835449,1483845023339}, 19:{1481514003114,1481514021316,1481514027447,1481513318381},
20:{1488418525490,1555755601961,1485382132418}, 21:{1481836393029}, 22:{1517779075936,1510261296535,1578934707798,1482275983368},
23:{1538598327673,1482359407331,1482359352102}, 24:{1482030311506}, 25:{1470793765181,1468531918216,1470793810006,1470790711337},
26:{1470793824126,1470793844592,1470793816352}, 27:{1481857909036,1481857907047},
28:set(), 29:set(),
}

def load_finder():
    pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules.setdefault("claude_anki_mcp", pkg)
    spec = importlib.util.spec_from_file_location("claude_anki_mcp.anking_finder", os.path.join(ROOT, "anking_finder.py"))
    af = importlib.util.module_from_spec(spec); sys.modules[spec.name] = af; spec.loader.exec_module(af)
    return af


def note_words(af) -> dict[int, str]:
    """Each AnKing note's words, read back out of the bundled index (its inverted text index)."""
    gi = af.load_index().gi
    words: dict[int, list] = {}
    sp = gi.sp["t"]
    for fid, name in enumerate(sp.names):
        for k in range(sp.off[fid], sp.off[fid + 1]):
            words.setdefault(int(gi.ids[sp.pdoc[k]]), []).append((sp.pw[k], name))
    for d in range(gi.N):
        for j in range(sp.doff[d], sp.doff[d + 1]):
            words.setdefault(int(gi.ids[d]), []).append((sp.dw[j], sp.names[sp.dfid[j]]))
    return {n: " ".join(w for _, w in sorted(v, reverse=True)) for n, v in words.items()}


def score(af, cards: list[str], truth: dict[int, set], lookup: dict[int, str], matcher) -> dict:
    """covered = cards with a true match kept; wrong = kept matches testing another fact; cram_* = Cram picks."""
    ref = af.refine_by_concept(af.find_matches(cards), cards, lookup, matcher)
    per = ref["selection"]["per_card"]
    kept = sum(len(p) for p in per)
    wrong = sum(n not in truth[i] for i, p in enumerate(per) for n in p)
    movable = {n for p in per for n in p}
    picks, _ = af.cram_picks(ref, movable)
    cram_right = sum(bool(p) and p[0] in truth[i] for i, p in enumerate(per))
    cram_wrong = sum(bool(p) and p[0] not in truth[i] for i, p in enumerate(per))
    return {"answerable": sum(bool(t) for t in truth.values()), "covered": sum(bool(truth[i] & set(p)) for i, p in enumerate(per)),
            "kept": kept, "wrong": wrong, "duplicates": sum(len(p) - len(set(p)) for p in per),
            "cram_picks": len(picks), "cram_right": cram_right, "cram_wrong": cram_wrong}


def main() -> int:
    af = load_finder()
    lookup, matcher = note_words(af), af.concept_matcher()
    if matcher is None:
        print("The concept check's embedding files are missing (anking_bundle/embed_*.bin.gz).")
        return 1
    for name, cards, truth in (("deck 1 (tuning)", DECK1, TRUTH1), ("deck 2 (held out)", DECK2, TRUTH2)):
        r = score(af, cards, truth, lookup, matcher)
        print(f"{name}: covered {r['covered']}/{r['answerable']}, kept {r['kept']}, wrong {r['wrong']} "
              f"({1 - r['wrong'] / max(1, r['kept']):.0%} right), duplicates {r['duplicates']} | Cram picks: "
              f"{r['cram_picks']} AnKing notes, right fact {r['cram_right']}/{r['answerable']}, wrong {r['cram_wrong']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
