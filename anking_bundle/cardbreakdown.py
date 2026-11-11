#!/usr/bin/env python3
"""cardbreakdown.py - rule-based breakdown of Anki card text into main ideas + <=3 details,
plus similarity scoring between cards.

Usage (CLI; needs ../_core/lexicon.json + idf.json, i.e. run `anking_pipeline.py build` first):
  python3 cardbreakdown.py breakdown cards.json out.json      # cards.json = [{"id":..,"text":..}, ...]
  python3 cardbreakdown.py compare "card text A" "card text B"

Pipeline: parse_card (clean text + cloze spans) -> Breakdowner.breakdown (lexicon hits, rule fallbacks, details)
          -> Similarity/Matcher (random card vs AnKing breakdowns only).

Library:
  from cardbreakdown import Breakdowner, Similarity
"""
import re, json, math, sys, os, unicodedata, collections, array, heapq, gzip

HERE = os.path.dirname(os.path.abspath(__file__))

# ----------------------------------------------------------------------------------------
# text cleaning
# ----------------------------------------------------------------------------------------
CLOZE_RE = re.compile(r'\{\{c\d+::(.*?)\}\}', re.S)

def strip_html(t):
    """Remove HTML tags/entities from a card field, returning plain text."""
    t = re.sub(r'<[^>]+>', ' ', t)
    t = t.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
    return t

def parse_card(raw):
    """raw Text field -> (clean text with cloze answers revealed, [(start, end, answer)] cloze spans in that text, stem = clean text with answers blanked)."""
    t = strip_html(raw)
    t = re.sub(r'\\\(.*?\\\)', ' ', t)        # latex
    def norm(s): return re.sub(r'\s+', ' ', s)
    # collapse whitespace per piece and record cloze offsets in the normalised text
    clozes_n = []
    last = 0
    pieces_text = []
    for m in CLOZE_RE.finditer(t):
        pieces_text.append(('t', t[last:m.start()]))
        pieces_text.append(('c', m.group(1).split('::')[0].strip()))
        last = m.end()
    pieces_text.append(('t', t[last:]))
    clean_n = ''
    for kind, s in pieces_text:
        s = re.sub(r'\s+', ' ', s)
        if kind == 'c':
            clozes_n.append((len(clean_n), len(clean_n) + len(s), s))
        clean_n += s
    # expand cloze answers that are only part of a word (e.g. "{{c1::hypo}}glycemia") to the whole word
    exp = []
    for s, e, a in clozes_n:
        s2, e2 = s, e
        while s2 > 0 and clean_n[s2 - 1].isalnum(): s2 -= 1
        while e2 < len(clean_n) and clean_n[e2].isalnum(): e2 += 1
        a2 = clean_n[s2:e2] if (s2, e2) != (s, e) else a
        # mnemonic letters: "P rominent occiput" -> "Prominent occiput"
        a2 = re.sub(r'^([A-Za-z]) (?=[a-z])', r'\1', a2)
        exp.append((s2, e2, a2))
    stem_chars = list(clean_n)
    for s_, e_, _a in exp:
        for i in range(s_, e_): stem_chars[i] = ' '
    stem = norm(''.join(stem_chars)).strip()
    return clean_n, exp, stem

def norm_key(s):
    """Canonical lowercase key for a term (Unicode-normalised, hyphens as spaces, etc.) used to compare entity names."""
    s = unicodedata.normalize('NFKC', s).lower()
    s = s.replace('-', ' ').replace('‑', ' ')
    s = re.sub(r'[^\w\s\'+,/αβγδκ]', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    s = re.sub(r'\b([a-z])\s(\d)\b', r'\1\2', s)
    return s

# ----------------------------------------------------------------------------------------
# lexicon
# ----------------------------------------------------------------------------------------
TYPE_MAP = {'Disease': 'Disease', 'Enzyme': 'Enzyme', 'Protein': 'Protein', 'Gene': 'Gene', 'Drug': 'Drug',
            'Vitamin': 'Vitamin/Cofactor', 'Cofactor': 'Vitamin/Cofactor', 'Process': 'Process', 'Pathway': 'Pathway',
            'Structure': 'Structure', 'RNA': 'Molecule', 'Metabolite': 'Molecule', 'Molecule': 'Molecule',
            'Technique': 'Technique', 'Cell type': 'Structure', 'Kinetics': 'Enzyme kinetics',
            'Mnemonic': 'Mnemonic', 'Finding': 'Symptom/Finding', 'Genetic code': 'Genetics concept',
            'Antibody': 'Protein'}

QUALIFIERS = {'order', 'steps', 'sequence', 'list', 'active', 'storage', 'oxidized', 'reduced', 'additional', 'specific', 'general', 'early', 'late', 'mild',
              'severe', 'primary', 'secondary', 'classic', 'examples', 'type', 'liver', 'muscle', 'dna', 'rna', 'lysosomal', 'eukaryote',
              'prokaryote', 'eukaryotic', 'prokaryotic', 'cytosolic', 'mitochondrial', 'hepatic', 'polyol pathway enzyme', 'enzyme'}
# entities whose bare name is too generic to match as a word; give explicit aliases instead
ALIAS_OVERRIDES = {
    ('Inheritance', 'Mitochondrial'): ['mitochondrial inheritance', 'maternal inheritance', 'mitochondrial inheritance pattern'],
    ('Disease', 'Cancer'): ['cancer', 'malignancy', 'malignancies'],
    ('Genetics concept', 'Linkage'): ['linkage disequilibrium', 'linkage equilibrium', 'genetic linkage', 'LOD score', 'LOD'],
    ('Molecule', 'Glutathione (oxidized)'): ['oxidized glutathione', 'GSSG'],
    ('Molecule', 'Glutathione (reduced)'): ['reduced glutathione', 'GSH'],
}
GENERIC_ALIAS = {'the', 'and', 'for', 'cell', 'cells', 'type', 'both', 'yes', 'no', 'one', 'two', 'high', 'low',
                 'liver', 'kidney', 'heart', 'brain', 'muscle', 'mitochondrial', 'active', 'storage', 'oxidized', 'reduced',
                 'dominant', 'recessive', 'process', 'general', 'specific'}

def _strip_paren(s):
    """Drop a trailing parenthetical, e.g. "Digoxin (Lanoxin)" -> "Digoxin"."""
    return re.sub(r'\s*\([^)]*\)\s*', ' ', s).strip()

def build_lexicon(files):
    """Parse hand-written lexicon source files into [{"category","name","aliases":[...]}].
        Row formats:  M|Category|Name|details   creates entity (Category, Name). NOTE: only columns 1-2 are read; the details column is ignored.
                                                 "A / B" names become separate entities; a trailing "(additional)" is dropped.
                      S|Name|syn1; syn2|Type     adds synonyms to the existing entity that matches Name/any synonym (else creates one).
        Aliases are expanded from parentheticals ("Name (ABC)" -> Name, ABC); generic/short aliases (<3 chars, GENERIC_ALIAS) are dropped."""
    ents = collections.OrderedDict()   # (cat, name) -> set(aliases)
    def ensure(cat, name):
        return ents.setdefault((cat, name), set([name]))
    syn_rows = []
    for f in files:
        for line in open(f, encoding='utf-8'):
            line = line.rstrip('\n')
            if not line: continue
            t = line.split('|')
            if t[0] == 'M':
                cat, name = t[1], re.sub(r'\s*\(additional\)$', '', t[2]).strip()
                pieces = [p.strip() for p in re.split(r'\s/\s', name) if p.strip()]
                if len(pieces) > 1 and all(len(p.split()) <= 4 for p in pieces) and not name.startswith('Apoptosis'):
                    for p in pieces: ensure(cat, p)
                else:
                    ensure(cat, name)
            elif t[0] == 'S':
                syn_rows.append(t)
    def index():
        idx = collections.defaultdict(list)
        for (c, n), al in ents.items():
            for a in {n, _strip_paren(n)} | set(al):
                idx[a.lower().strip()].append((c, n))
        return idx
    for t in syn_rows:
        name, syns, typ = t[1].strip(), t[2], (t[3] if len(t) > 3 else '')
        cat = TYPE_MAP.get(typ.strip(), None)
        syn_list = [s.strip() for s in syns.split('; ')
                    if s.strip() and s.count('(') == s.count(')') and not s.strip().startswith('(')]
        idx = index()
        key = None
        for cand in [name] + syn_list:
            for k in (cand.lower(), _strip_paren(cand).lower()):
                hits = [h for h in idx.get(k, []) if cat is None or h[0] == cat or h[0] in ('Disease', 'Enzyme', 'Protein', 'Drug')]
                if hits: key = hits[0]; break
            if key: break
        if key is None:
            key = (cat or 'Unclassified', name)
            ensure(*key)
        al = ents[key]; al.add(name)
        for s in syn_list: al.add(s)
    # alias expansion
    lex = []
    for (cat, name), al in ents.items():
        out = set()
        for a in al:
            for piece in re.split(r'\s/\s', a):
                piece = piece.strip()
                out.add(piece)
                m = re.match(r'^(.*?)\s*\((.*?)\)$', piece)
                if m:
                    inner = m.group(2).strip()
                    if inner.lower() not in QUALIFIERS:
                        out.add(m.group(1).strip())
                        if 2 <= len(inner) <= 14 and not inner.lower().startswith(('e.g', 'i.e')): out.add(inner)
        mt = re.match(r'^Type (I{1,3}|IV|IIa|IIb) hyperlipoproteinemia$', name)
        if mt:
            out |= {f'Type {mt.group(1)} familial dyslipidemia', f'Type {mt.group(1)} dyslipidemia', f'Type {mt.group(1)} lipoproteinemia'}
        if (cat, name) in ALIAS_OVERRIDES:
            out = set(ALIAS_OVERRIDES[(cat, name)])
        out = {o for o in out if len(o) >= 3 and o.lower() not in GENERIC_ALIAS}
        if out:
            lex.append({'category': cat, 'name': name, 'aliases': sorted(out)})
    return lex

# ----------------------------------------------------------------------------------------
# heuristics
# ----------------------------------------------------------------------------------------
STOP = set('''a an the of in on at to for from by with without as is are was were be been being this that these those
it its their his her he she they them we you i or and but if then than so such not no yes do does did done can could may
might must shall should will would what which who whom whose when where why how whether also only both either neither each
every any all some most more less least many much other another same different following given about between into onto over
under up down out off again further once here there very just via per among within during before after above below
associated characterized characterised presents present presenting presentation known called referred refers described
describes defined define cause causes caused causing result results resulting lead leads leading form forms formed
formation include includes including involved involve involves required require requires needed need uses use used using
common commonly usually often typically generally normally primarily mainly major main one two three four five first second
accumulate accumulates accumulation source sources energy defects defect release released allowing allow presence broken break breaks extreme serious sensitivity inability help helps assemble prevent prevents given birth few minutes seconds second hours days often important primary secondary severe prolonged complication complications
takes take converted converts convert transported transport inhibits inhibited inhibit binding bind binds bound bring brings
regulates regulated regulate necessary addition classically mild chronic acute far away product products precursor
precursors presents manifests manifest cause caused remembered mnemonic findings finding below above higher lower
greater smaller larger shorter longer ultimately directly indirectly rapidly slowly several multiple certain
third final initial step steps type types class classes kind form forms pathology pathologies disease diseases condition
conditions disorder disorders syndrome mode inheritance function functions role effect effects increase increased decrease
decreased level levels amount compared compare compared normal found occur occurs occurring occurred occurrence
produce produces produced producing make makes made making via due like e.g i.e etc eg ie name named term terms
substance molecule molecules enzyme enzymes protein proteins gene genes cell cells organ organs tissue tissues
substrate substrates reaction reactions process processes pathway pathways site sites area areas part parts
specific specifically significant significantly relatively approximately about likely possible possibly
patient patients person people individuals individual body human humans'''.split())

# keep a few words even though in STOP for typing purposes (not used as keywords)
SYMPTOM_PHRASES = [
    r'intellectual disabilit\w*', r'developmental delay', r'growth retardation', r'hearing loss', r'muscle cramps?',
    r'muscle weakness', r'muscle wasting', r'night blindness', r'peripheral neuropath\w*', r'corneal clouding',
    r'cherry[- ]red (?:spot|macula)\w*', r'metabolic acidosis', r'lactic acidosis', r'hemolytic anemia',
    r'megaloblastic anemia', r'sideroblastic anemia', r'macrocytic anemia', r'normocytic anemia', r'fasting hypoglycemia',
    r'hypoketotic hypoglycemia', r'poor feeding', r'failure to thrive', r'optic atrophy', r'avascular necrosis',
    r'blue sclerae', r'recurrent fractures?', r'easy bruising', r'cleft (?:lip|palate)', r'single palmar crease',
    r'epicanthal folds', r'rocker[- ]bottom feet', r'precocious puberty', r'caf[eé][- ]au[- ]lait spots?',
    r'high[- ]pitched cry', r'ragged red fibers', r'black urine', r'bitot spots', r'corkscrew hair', r'swollen gums',
    r'xerosis cutis', r'impaired vision', r'blurred vision', r'central vision loss', r'exercise intolerance',
    r'second[- ]wind', r'myoglobinuria', r'hyperextensible skin', r'hypermobile joints', r'orthostatic hypotension',
    r'high anion gap', r'musty odor', r'ocular lens subluxation', r'lens subluxation', r'lens dislocation'
]
SYMPTOM_WORDS = (r'\b\w*(?:megaly|plegia|paresis|algia|dynia|penia|cytosis|trophy|spasm|uria|itis|pathy)\b|'
                 r'\b(?:hyper|hypo)\w{4,}\b|'
                 r'\b(?:edema|jaundice|cataracts?|ataxia|seizures?|hypotonia|hypertonia|weakness|fatigue|pain|fever|rash|'
                 r'dermatitis|xanthomas?|angiokeratomas?|dementia|blindness|cramps|vomiting|diarrhea|nausea|lethargy|coma|'
                 r'cirrhosis|hepatomegaly|splenomegaly|bruising|bleeding|hemorrhages?|tremor|asterixis|fractures?|'
                 r'acidosis|alkalosis|hypohidrosis|rhabdomyolysis|infertility|hypogonadism|obesity|hyperphagia|microcephaly|'
                 r'polydactyly|nystagmus|ophthalmoplegia|glossitis|stomatitis|cheilosis|alopecia|keratomalacia|nyctalopia|'
                 r'anosmia|dysgeusia|tetany|dysautonomia|ptosis|kyphosis|scoliosis|osteoporosis|arrhythmia|thrombosis|'
                 r'hypopigmentation|hyperpigmentation|insufficiency|polyneuropathy|hypotension|hypertension|eczema|tachycardia|bradycardia|dyspnea|cyanosis|ascites|pancreatitis|'
                 r'gout|hepatosplenomegaly|anemia|neuropathy|cardiomyopathy|hepatomegaly|nephrolithiasis)\b')
SYMPTOM_RE = re.compile('(?:' + '|'.join(SYMPTOM_PHRASES) + ')|(?:' + SYMPTOM_WORDS + ')', re.I)
NOT_SYMPTOM = re.compile(r'^(?:hyperglycemia|hypoglycemia|hyperammonemia)$', re.I)  # allowed but handled by lexicon first

CAT_RULES = [
    ('Disease', r'(?:syndrome|disease|disorder|anemia|deficien\w*|itis|osis|emia|oma|pathy|plasia|dystrophy|ataxia|cancer|leukemia|lymphoma|infection|poisoning|toxicity|dysplasia|sepsis|angina|infarction|stenosis|aneurysm|dissection|arteritis|regurgitation|hypertension|hypotension|failure|tetralogy|fibrillation|flutter|tachycardia|bradycardia|shock|ischemia|thrombosis|embolism|vasculitis|polyangiitis|apnea|acidosis|alkalosis|fever|insufficiency|nephropathy|rickets|neutropenia)$'),
    ('Drug', r'(?:mycin|cillin|azole|statin|olol|pril|sartan|mab|vir|navir|tinib|platin|oxacin|cycline|barbital|azepam|caine|dipine|thiazide|terol|setron|rifa\w+|steroid\w*|inhibitors?)$'),
    ('Vitamin/Cofactor', r'^(?:vitamin\s?[a-k]\d*|thiamine|riboflavin|niacin|folate|folic acid|biotin|cobalamin|pyridox\w+|ascorb\w+|tocopherol|retinol|coenzyme \w+|cofactor)$'),
    ('Technique', r'(?:blot|pcr|assay|electrophoresis|sequencing|microscopy|stain|test|elisa|fish|cytometry|karyotyp\w+|microarray\w*|screen\w*)$'),
    ('Pathway', r'(?:cycle|pathway|synthesis|oxidation|metabolism|glycolysis|gluconeogenesis|shunt|degradation|catabolism|cascade|glycogenesis|glycogenolysis|ketogenesis|lipolysis)$'),
    ('Process', r'(?:replication|transcription|translation|splicing|repair|recombination|methylation|phosphorylation|transport|signaling|differentiation|processing|modification|glycosylation|acetylation)$'),
    ('Enzyme', r'(?:[a-z]{3,}ase|synthetase|lyase|oxidase|reductase|kinase|polymerase|ligase|helicase|transferase|dehydrogenase|carboxylase|phosphatase|mutase|isomerase|hydroxylase|decarboxylase|lipase|nuclease|peptidase|protease|amidotransferase)s?$'),
    ('Structure', r'(?:ribosome|mitochondri\w+|nucle\w+|membrane|reticulum|golgi|lysosome|peroxisome|cilia|cilium|filament\w*|chromosome\w*|chromatin|organelle|vesicle|endosome|plasmid|microtubule\w*)$'),
    ('Protein', r'(?:protein|factor|receptor|globin|collagen|hormone|transporter|channel|antibod\w+|ferritin|transferrin|actin|tubulin|keratin|elastin)s?$'),
    ('Genetics concept', r'(?:inheritance|dominant|recessive|penetrance|expressivity|mutation|heterozygous|homozygous|linkage|imprinting|mosaicism|heteroplasmy|pleiotropy|codominance|anticipation|translocation|nondisjunction)$'),
    ('Amino acid', r'^(?:glycine|alanine|valine|leucine|isoleucine|proline|phenylalanine|tryptophan|methionine|serine|threonine|cysteine|tyrosine|asparagine|glutamine|aspartate|glutamate|lysine|arginine|histidine)$'),
    ('Molecule', r'(?:acid|ose|ine|ate|ide|coa|atp|nadh?p?h?|fadh2?|adp|gtp|ppi|glutathione|cholesterol|urea|ammonia|lactate|pyruvate|citrate|bilirubin|heme|iron|zinc|copper)$'),
]
CAT_RULES = [(c, re.compile(p, re.I)) for c, p in CAT_RULES]

# Extra rules for non-biochemistry sections (applied only after the base rules fail)
EXTRA_CAT_RULES = [
    ('Disease', r'(?:iasis|itis|osis|oma|omas|pemphigus|pemphigoid|keratosis|acne|rosacea|vitiligo|albinism|impetigo|cellulitis|eczema|urticaria|alopecia|nevus|nevi|ulcers?|carcinoma|sarcoma|hernia|polyps?|cysts?|abscess|fractures?|dislocation|sprain|tumou?rs?|neoplasms?|atresia|hypoplasia|agenesis|malformation|fistula|diverticul\w+|obstruction|perforation|hemorrhage|hematoma|edema|infarcts?|necrosis|sclerosis|cirrhosis|hepatitis|pneumonia|asthma|copd|emphysema|tuberculosis|sarcoidosis|lupus|arthritis|gout|osteoporosis|myopathy|neuropathy|dementia|epilepsy|stroke|migraine|schizophrenia|depression|psychosis|mania|autism|adhd|ptsd|ocd|anorexia|bulimia|insomnia|narcolepsy|delirium|amnesia|anomaly|torsion|prolapse|reflux|colic|hyperplasia|metaplasia|atrophy|hypertrophy|gangrene|cholelithiasis|lithiasis|stones?|varices|varicocele|hydrocele|phimosis|endometriosis|fibroids?|leiomyoma|mole)$'),
    ('Hormone/Mediator', r'(?:hormone|insulin|glucagon|cortisol|aldosterone|estrogen|estradiol|progesterone|testosterone|prolactin|oxytocin|vasopressin|adh|acth|tsh|fsh|lh|pth|calcitonin|thyroxine|somatostatin|gastrin|secretin|cholecystokinin|renin|angiotensin(?: ii)?|erythropoietin|melatonin|leptin|ghrelin|epinephrine|norepinephrine|dopamine|serotonin|histamine|bradykinin|prostaglandins?|leukotrienes?|cytokines?|interleukin[- ]?\d*|interferon\w*|tnf\S*|nitric oxide)$'),
    ('Receptor', r'receptors?$'),
    ('Cell', r'(?:cyte|cytes|blast|blasts|phage|phages|cells?|neurons?|platelets?|neutrophils?|eosinophils?|basophils?|monocytes?|astrocytes?|oligodendrocytes?|microglia|osteoclasts?|osteoblasts?|hepatocytes?|podocytes?|keratinocytes?|melanocytes?)$'),
    ('Microbe', r'(?:aureus|pyogenes|coli|pneumoniae|pylori|influenzae|tuberculosis|difficile|burgdorferi|pallidum|jejuni|typhi|coccus|cocci|bacter\w*|bacillus|bacilli|virus|viruses|spp\.?|monas|ella|vibrio|clostridi\w+|streptococc\w+|staphylococc\w+|plasmodium|candida|aspergillus|fungus|fungi|parasites?|helminths?|chlamydia\w*|rickettsia\w*|treponema|mycobacteri\w+|hsv|hiv|ebv|cmv|hpv|hbv|hcv|vzv|e\. coli|s\. aureus|s\. pyogenes|h\. pylori)$'),
    ('Drug', r'(?:blockers?|agonists?|antagonists?|diuretics?|anticoagulants?|antidepressants?|antipsychotics?|antiarrhythmics?|opioids?|nsaids?|antibiotics?|antivirals?|antifungals?|vaccines?|zide|zepam|pine|zosin|afil|gliptin|glitazone|gliflozin|parin|xaban|tidine|prazole|triptan|profen|oxetine|pramine|triptyline|apine|idone|curonium|stigmine|lamide|dronate|vudine|ciclovir|cycline|penem|bactam|floxacin|conazole|fungin|ximab|zumab|umab|nib|lol|dil|tide|tecan)$'),
    ('Technique', r'(?:biopsy|scan|ultrasound|angiography|ecg|ekg|mri|culture|smear|x-ray|radiograph\w*|endoscopy|colonoscopy|cystoscopy|manometry|spirometry|imaging|angiogram|catheterization|dialysis|surgery|resection|ectomy|otomy|plasty|scopy)$'),
    ('Structure', r'(?:artery|arteries|vein|veins|nerve|nerves|muscle|muscles|ligament|tendon|gland|bone|duct|lobe|nucleus|nuclei|tract|valve|ventricle|atrium|fascia|plexus|ganglion|ganglia|sinus|canal|foramen|fissure|gyrus|sulcus|cortex|capsule|node|vessel|sphincter|cavity|space|trunk|bundle|fossa|septum|epithelium|layer|zone|tube|tubule|loop|cord|root|arch|lobule|nodes?|membrane|junction|joint|cartilage|lamina|medulla|pons|cerebellum|thalamus|hypothalamus|hippocampus|amygdala|ureter|urethra|bladder|kidney|liver|spleen|pancreas|stomach|esophagus|colon|rectum|ovary|testis|uterus|cervix|prostate|lung|bronchus|bronchi|alveol\w+|trachea|larynx|pharynx|aorta|heart|brain|skin|dermis|epidermis)$'),
    ('Physiology', r'(?:pressure|flow|volume|resistance|compliance|clearance|filtration|reabsorption|secretion|output|capacity|potential|reflex|gradient|contraction|relaxation|conduction|perfusion|ventilation|diffusion|osmolality|osmolarity|tone|rate|cycle)$'),
]
EXTRA_CAT_RULES = [(c, re.compile(p, re.I)) for c, p in EXTRA_CAT_RULES]
GENE_TOKEN = re.compile(r'^[A-Z][A-Z0-9]{2,7}\d[A-Z0-9]*$')
ENZ_NOT = {'disease', 'phase', 'base', 'increase', 'decrease', 'release', 'case', 'purchase', 'database', 'diastase', 'ease', 'lease', 'response'}
ATTR_CATS = {'Inheritance', 'Genetics concept', 'Mnemonic'}
ENTITY_PRIORITY = ['Disease', 'Gene', 'Enzyme', 'Pathway', 'Process', 'Protein', 'Drug', 'Technique', 'Vitamin/Cofactor',
                   'Structure', 'Chromosome', 'Genetics concept', 'Inheritance', 'Enzyme kinetics', 'Physiology', 'Signaling',
                   'Amino acid', 'Lipid concept', 'Molecule', 'Microbe', 'Receptor', 'Hormone/Mediator', 'Cell', 'Skin lesion', 'Histologic feature', 'Hypersensitivity', 'Environmental factor', 'Concept', 'Mnemonic', 'Symptom/Finding', 'Unclassified']

def guess_category(term, ctx=''):
    """Rule-based category guess (Drug, Disease, Gene/Protein...) for a term NOT in the lexicon, from suffixes/context."""
    t = term.strip()
    if not t: return 'Unclassified'
    if GENE_TOKEN.match(t) or re.search(r'\b' + re.escape(t) + r'\s+gene\b', ctx):
        return 'Gene'
    t = re.sub(r'[\s\-]*(?:[0-9]+|[IVX]+|[A-D])$', '', t).strip() or t     # transferase-1, kinase II, hexosaminidase A
    for cat, rx in CAT_RULES:
        if rx.search(t):
            if cat == 'Enzyme' and t.lower().split()[-1] in ENZ_NOT: continue
            if cat == 'Molecule' and len(t.split()) >= 2 and not re.search(r'acid$', t, re.I): continue
            return cat
    for cat, rx in EXTRA_CAT_RULES:
        if rx.search(t): return cat
    return 'Unclassified'

YESNO = re.compile(r'^(?:yes|no)\W*$', re.I)
NUMERIC = re.compile(r'^[\d\W%]+(?:\s*(?:mg/dl|%|nm|kcal|atp|hours?|days?|years?|months?|s|cm|cm)\b)?$', re.I)

# ----------------------------------------------------------------------------------------
# Breakdowner
# ----------------------------------------------------------------------------------------
class Breakdowner:
    """Turns one card's raw Text field into main ideas (category + canonical name) with <=3 details each, synonyms collapsed."""
    def __init__(self, lexicon, idf=None, max_main=5, max_details=3):
        """lexicon = list from build_lexicon; idf = {word: idf} used to rank keyphrase details; caps per card."""
        self.lex = lexicon
        self.max_main = max_main
        self.max_details = max_details
        self.idf = idf or {}
        self.default_idf = max(self.idf.values()) if self.idf else 6.0
        self._compile()

    # ---- lexicon matching
    def _compile(self):
        """Pre-index lexicon names/aliases for longest-first matching."""
        ci, cs, self.alias2ent = [], [], {}
        for e in self.lex:
            for a in e['aliases']:
                if '(' in a or ')' in a: continue      # paren forms never match normalised text; the stripped alias is also present
                k = norm_key(a)
                if len(k) < 3: continue
                acronym = (a.upper() == a and len(a) <= 5 and re.search(r'[A-Z]', a))
                if acronym: cs.append(a)
                else: ci.append(k)
                self.alias2ent.setdefault(('cs' if acronym else 'ci', a if acronym else k), (e['category'], e['name']))
        # letter+digit variants: CPT1 -> CPT-1 / CPT 1 ; "cpt1" -> "cpt 1"
        extra_cs, extra_ci = [], []
        for a in list(cs):
            m = re.match(r'^([A-Za-z]+)(\d+[A-Za-z]?)$', a)
            if m:
                for v in (m.group(1) + '-' + m.group(2), m.group(1) + ' ' + m.group(2)):
                    extra_cs.append(v); self.alias2ent.setdefault(('cs', v), self.alias2ent[('cs', a)])
        for a in list(ci):
            v = re.sub(r'([a-z])(\d)', r'\1 \2', a)
            if v != a:
                extra_ci.append(v); self.alias2ent.setdefault(('ci', v), self.alias2ent[('ci', a)])
        cs += extra_cs; ci += extra_ci
        ci = sorted(set(ci), key=len, reverse=True); cs = sorted(set(cs), key=len, reverse=True)
        self.rx_ci = re.compile(r'(?<![\w])(' + '|'.join(re.escape(x).replace(r'\ ', r'\s+') for x in ci) + r')(?:s|es)?(?![\w])') if ci else None
        self.rx_cs = re.compile(r'(?<![\w])(' + '|'.join(re.escape(x) for x in cs) + r')(?:s)?(?![\w])') if cs else None

    def _normalise_with_map(self, s):
        """Lowercase, hyphen->space, other punctuation->space. Replacements are 1:1, so offsets in the result equal offsets in the input (no map needed)."""
        s2 = s.lower().replace('-', ' ').replace('‑', ' ')
        s2 = re.sub(r'[^\w\s\'+,/αβγδκ]', ' ', s2)
        return s2

    def lex_matches(self, clean):
        """Find non-overlapping lexicon hits in the card text, longest name first."""
        spans = []
        norm = self._normalise_with_map(clean)
        if self.rx_ci:
            for m in self.rx_ci.finditer(norm):
                ent = self.alias2ent.get(('ci', m.group(1)))
                if ent: spans.append((m.start(), m.end(), ent, m.group(1)))
        if self.rx_cs:
            for m in self.rx_cs.finditer(clean):
                ent = self.alias2ent.get(('cs', m.group(1)))
                if ent: spans.append((m.start(), m.end(), ent, m.group(1)))
        spans.sort(key=lambda x: (-(x[1] - x[0]), x[0]))
        chosen = []
        for s in spans:
            if all(s[1] <= c[0] or s[0] >= c[1] for c in chosen): chosen.append(s)
        return sorted(chosen, key=lambda x: x[0])

    # ---- keyword helpers
    def words(self, s):
        """Word tokens, case preserved (currently unused by breakdown())."""
        return [w for w in re.findall(r"[A-Za-zα-ωΑ-Ω][A-Za-zα-ωΑ-Ω0-9'\-]*", s)]

    def kw_phrases(self, stem, blocked_spans, offset_map=None):
        """Keyphrases from the stem (cloze answers blanked): runs of non-stopwords (runs >3 words cut into bigrams).
        Returns [(idf_score, char_pos, phrase)]; score = summed word idf / sqrt(n words). blocked_spans/offset_map are accepted but unused."""
        toks = [(m.group(0), m.start(), m.end()) for m in re.finditer(r"[A-Za-zα-ωΑ-Ω][A-Za-zα-ωΑ-Ω0-9'\-]*", stem)]
        keep = []
        for w, s, e in toks:
            lw = w.lower()
            if lw in STOP or len(lw) < 3: keep.append(None)
            else: keep.append((w, s, e))
        phrases = []
        i = 0
        while i < len(keep):
            if keep[i] is None: i += 1; continue
            j = i
            while j + 1 < len(keep) and keep[j + 1] is not None and keep[j + 1][1] - keep[j][2] <= 2: j += 1
            run = [keep[k] for k in range(i, j + 1)]
            if len(run) > 3:     # break long runs into bigrams
                for k in range(0, len(run) - 1, 2):
                    chunk = run[k:k + 2]
                    phrases.append((' '.join(c[0] for c in chunk), chunk[0][1]))
            else:
                phrases.append((' '.join(c[0] for c in run), run[0][1]))
            i = j + 1
        scored = []
        for p, pos in phrases:
            sc = sum(self.idf.get(w.lower(), self.default_idf) for w in p.split()) / (len(p.split()) ** 0.5)
            scored.append((sc, pos, p))
        return scored

    def split_answer(self, ans):
        """Split a cloze answer on commas / "and" / ";" / " - " into separate terms (only if 2-6 parts, each <=5 words, answer >12 chars; yes/no kept whole)."""
        a = ans.strip(' .;:,-')
        if YESNO.match(a): return [a.rstrip('!. ')]
        parts = [p.strip(' .;:-') for p in re.split(r',\s*(?:and\s+)?|\s+and\s+|;\s*|\s+-\s+', a) if p.strip(' .;:-')]
        if 2 <= len(parts) <= 6 and all(len(p.split()) <= 5 for p in parts) and len(a) > 12:
            return parts
        return [a]

    def clean_term(self, a):
        """Drop a trailing parenthetical and surrounding punctuation from a cloze answer term."""
        a = re.sub(r'\s*\([^)]*\)\s*$', '', a).strip(' .;:,*')
        return a

    # ---- main entry
    def breakdown(self, raw):
        """MAIN ENTRY. raw Text field -> {"clean_text", "main_ideas":[{category,name,source,details:[{text,type}]}]}.
        Main-idea sources, tried in order:
          lexicon      longest-first alias hits (all of them)
          rule-entity  only if no non-attribute lexicon hit: n-grams whose last word fits a category suffix rule (max 2)
          fallback     only if still no entity inside a cloze: first term-like cloze answer
          keyword      last resort: top IDF keyphrase of the stem
        Then: rank (in-cloze first, ENTITY_PRIORITY, position), keep max_main (5), add one "Symptom/Finding: clinical features" idea
        (rule-detected symptoms, so up to 6 ideas). Details = other cloze answers + overflow ideas + IDF keyphrases, each attached to the
        nearest main idea by character distance, max max_details (3) per idea, de-duplicated."""
        clean, clozes, stem = parse_card(raw)
        lm = self.lex_matches(clean)
        cloze_spans = [(s, e) for s, e, _ in clozes]
        def in_cloze(sp):  # span overlaps cloze
            return any(sp[0] < ce and sp[1] > cs for cs, ce in cloze_spans)
        # ---------------- lexicon main ideas
        ents = collections.OrderedDict()
        for s, e, ent, al in lm:
            d = ents.setdefault(ent, {'category': ent[0], 'name': ent[1], 'positions': [], 'cloze': False, 'source': 'lexicon'})
            d['positions'].append((s, e))
            if in_cloze((s, e)): d['cloze'] = True
        main = list(ents.values())
        lex_spans = [(s, e) for s, e, _, _ in lm]
        # ---------------- rule-based entities (unseen terms): n-grams whose last word matches a category suffix rule
        if not [m for m in main if m['category'] not in ATTR_CATS]:
            toks = [(mm.group(0), mm.start(), mm.end()) for mm in re.finditer(r"[A-Za-z\u03b1-\u03c9][A-Za-z\u03b1-\u03c9'\-]*(?:\s?\d+)?", clean)]
            cands = []
            for i in range(len(toks)):
                for L in (4, 3, 2, 1):
                    seg = toks[i:i + L]
                    if len(seg) < L: continue
                    first = seg[0][0].lower()
                    if first in STOP or seg[-1][0].lower() in STOP: continue
                    if any(w[0].lower() in STOP for w in seg[1:-1]) and L > 2: continue
                    phrase = clean[seg[0][1]:seg[-1][2]]
                    cat = guess_category(phrase, clean)
                    if cat in ('Unclassified', 'Molecule', 'Genetics concept', 'Amino acid'): continue
                    if any(seg[0][1] < e and seg[-1][2] > s for s, e in lex_spans): continue
                    if SYMPTOM_RE.fullmatch(phrase.lower()) and cat == 'Disease' and len(seg) == 1 and phrase.lower().endswith(('emia','uria')): continue
                    cands.append((seg[0][1], seg[-1][2], phrase, cat, L)); break
            # prefer longer phrases, non overlapping
            cands.sort(key=lambda x: (-(x[1] - x[0]), x[0]))
            chosen = []
            for c in cands:
                if all(c[1] <= d[0] or c[0] >= d[1] for d in chosen): chosen.append(c)
            chosen.sort(key=lambda x: (not any(x[0] < ce and x[1] > cs for cs, ce in cloze_spans), ENTITY_PRIORITY.index(x[3]) if x[3] in ENTITY_PRIORITY else 99, x[0]))
            for s_, e_, ph, cat, L in chosen[:2]:
                ph2 = re.sub(r'\s+', ' ', ph).strip()
                main.append({'category': cat, 'name': ph2, 'positions': [(s_, e_)], 'cloze': in_cloze((s_, e_)), 'source': 'rule-entity'})
                lex_spans.append((s_, e_))

        # ---------------- symptom candidates (words/phrases in whole clean text, not inside lexicon spans)
        symp = []
        for m in SYMPTOM_RE.finditer(clean):
            if any(m.start() < e and m.end() > s for s, e in lex_spans): continue
            w = m.group(0)
            if w.lower() in ('hypo', 'hyper'): continue
            symp.append((m.start(), w.lower(), any(m.start() < ce and m.end() > cs for cs, ce in cloze_spans)))
        # also feature lists after cue phrases
        cue = re.compile(r'(?:presents? with|characterized by|associated with|manifests? as|may cause|causes?|results? in)\s+([^.?\[\]]{3,200})', re.I)
        for m in cue.finditer(clean):
            chunk = m.group(1)
            for item in re.split(r',\s*(?:and\s+)?|\s+and\s+', chunk):
                item = item.strip(' ;:.')
                if 3 <= len(item) <= 40 and SYMPTOM_RE.search(item) and not any(item.lower() == x[1] for x in symp) and not any(item.lower() in clean[ls:le].lower() or clean[ls:le].lower() in item.lower() for ls, le in lex_spans):
                    symp.append((m.start(1) + chunk.find(item), item.lower(), False))
        # dedupe (keep first occurrence of normalised string), cloze first then position
        seen = set(); sy = []
        for pos, w, inc in sorted(symp, key=lambda x: (not x[2], x[0])):
            k = re.sub(r'\W', '', w)
            if k in seen or any(k in s2 or s2 in k for s2 in seen if len(s2) > 5 and len(k) > 5): continue
            seen.add(k); sy.append(w)
        sy = [re.sub(r'^(?:a|an|the)\s+', '', x) for x in sy]
        symptom_idea = None
        if sy:
            symptom_idea = {'category': 'Symptom/Finding', 'name': 'clinical features', 'source': 'rule',
                            'details': [{'text': x, 'type': 'Symptom/Finding'} for x in sy[:self.max_details]]}

        # ---------------- fallback main idea from cloze answers when no lexicon entity is in a cloze
        sym_set = {x for x in sy}
        has_entity_in_cloze = any(m['category'] not in ATTR_CATS for m in main)
        fallback_pool = []
        for s, e, ans in clozes:
            for part in self.split_answer(ans):
                p = self.clean_term(part)
                if not p or YESNO.match(p) or NUMERIC.match(p) or len(p.split()) > 6 or len(p) < 3: continue
                if p.lower() in STOP: continue
                if SYMPTOM_RE.fullmatch(p.lower()) or p.lower() in sym_set: continue
                if any(p.lower() in n['name'].lower() or n['name'].lower() in p.lower() for n in main): continue
                fallback_pool.append((s, p))
        fb = []
        def termlike(p):
            return len(p.split()) <= 4 and not re.search(r"\b(will|is|are|has|have|to|the|of|by|from|with|be)\b", p.lower())
        if not has_entity_in_cloze:
            for idx_p, (s, p) in enumerate(fallback_pool):
                if termlike(p):
                    cat = guess_category(p, clean)
                    fb.append({'category': cat, 'name': p, 'positions': [(s, s + len(p))], 'cloze': True, 'source': 'fallback'})
                    break
        main_all = main + fb
        if not main_all and not symptom_idea:
            # last resort: top keyword of stem
            kws = sorted(self.kw_phrases(stem, []), reverse=True)
            if kws:
                p = kws[0][2]
                main_all = [{'category': guess_category(p, clean), 'name': p, 'positions': [], 'cloze': False, 'source': 'keyword'}]

        # rank + cap main ideas
        def rank(m):
            pr = ENTITY_PRIORITY.index(m['category']) if m['category'] in ENTITY_PRIORITY else 99
            return (not m['cloze'], pr, m['positions'][0][0] if m['positions'] else 0)
        main_all.sort(key=rank)
        overflow = main_all[self.max_main:]
        main_all = main_all[:self.max_main]
        if symptom_idea and len(main_all) >= self.max_main:
            overflow += [main_all.pop()]  # make room for symptom idea
        for m in main_all: m['details'] = []

        # ---------------- details pool
        pool = []   # (pos, text, type, priority)
        used_terms = {norm_key(m['name']) for m in main_all}
        for m in main_all:
            for a in self.alias_set(m): used_terms.add(a)
        used_words0 = {w for t_ in used_terms for w in t_.split()}
        for s, e, ans in clozes:
            for part in self.split_answer(ans):
                p = self.clean_term(part)
                if not p or len(p) < 2: continue
                low = norm_key(p)
                if low in used_terms or p.lower() in sym_set: continue
                if set(low.split()) and set(low.split()) <= used_words0: continue
                if SYMPTOM_RE.fullmatch(p.lower()): continue
                if YESNO.match(p):
                    kws = sorted(self.kw_phrases(stem, []), reverse=True)
                    lead = kws[0][2] if kws else 'statement'
                    pool.append((s, f'{lead}: {p.lower()}', 'Yes/No', 0)); continue
                if NUMERIC.match(p) or re.match(r'^\d', p):
                    pool.append((s, p, 'Value', 0)); continue
                typ = guess_category(p, clean)
                pool.append((s, p, typ, 0))
        for o in overflow:
            if norm_key(o['name']) not in used_terms:
                pool.append((o['positions'][0][0] if o['positions'] else 0, o['name'], o['category'], 1))
        # stem keywords
        blocked = lex_spans
        if main_all:
            kw = self.kw_phrases(stem, blocked)
            used_words = {w for m in main_all for w in norm_key(m['name']).split()}
            for m in main_all: used_words |= {w for a in self.alias_set(m) for w in a.split()}
            def overlaps(p):
                ws = set(norm_key(p).split())
                return bool(ws) and len(ws & used_words) / len(ws) >= 0.5
            kw = [(sc, pos, p) for sc, pos, p in kw
                  if norm_key(p) not in used_terms and not SYMPTOM_RE.search(p) and not overlaps(p)
                  and not any(norm_key(p) in u or u in norm_key(p) for u in used_terms if len(u) > 3)]
            kw.sort(reverse=True)
            for sc, pos, p in kw[:6]:
                pool.append((pos, p, 'Keyword', 2 if sc > 5 else 3))
        # assign details to nearest main idea (by character distance in clean text), cap per idea
        def dist(m, pos):
            if not m['positions']: return 10**6
            return min(abs(pos - s) for s, e in m['positions'])
        pool.sort(key=lambda x: (x[3], x[0]))
        for pos, text, typ, pr in pool:
            if not main_all: break
            cand = sorted(main_all, key=lambda m: (dist(m, pos), ))
            for m in cand:
                if len(m['details']) < self.max_details and not any(norm_key(d['text']) == norm_key(text) for d in m['details']):
                    m['details'].append({'text': text, 'type': typ}); break

        result = []
        for m in main_all:
            result.append({'category': m['category'], 'name': m['name'], 'source': m['source'], 'details': m['details'][:self.max_details]})
        if symptom_idea: result.append(symptom_idea)
        return {'clean_text': clean, 'main_ideas': result}

    def alias_set(self, m):
        """norm_key'd aliases of the lexicon entity behind main idea m (so aliases are not repeated as details). Cached."""
        if not hasattr(self, '_alias_cache'):       # built once: (category, name) -> {norm_key(alias)}
            self._alias_cache = {}
            for e in self.lex:
                self._alias_cache.setdefault((e['category'], e['name']), set()).update(norm_key(a) for a in e['aliases'])
        return set(self._alias_cache.get((m['category'], m['name']), ()))

def format_breakdown(bd):
    """One-line human-readable string of a breakdown."""
    parts = []
    for m in bd['main_ideas']:
        d = '; '.join(x['text'] for x in m['details'])
        parts.append(f"{m['category']}: {m['name']}" + (f" [{d}]" if d else ''))
    return ' | '.join(parts)

# ----------------------------------------------------------------------------------------
# Similarity
# ----------------------------------------------------------------------------------------
def tokens_text(clean):
    """Word tokens of the cleaned text (stopwords removed) for the text-cosine score."""
    return [w.lower() for w in re.findall(r"[A-Za-zα-ωΑ-Ω][A-Za-zα-ωΑ-Ω0-9']+", clean) if w.lower() not in STOP]

def struct_features(bd):
    """Weighted feature dict from a breakdown: main ideas, category::name, details, detail words."""
    f = collections.Counter()
    for m in bd['main_ideas']:
        if m['category'] == 'Symptom/Finding':
            f['cat::Symptom/Finding'] += 0.5
            for d in m['details']: f['sym::' + norm_key(d['text'])] += 2.0
            continue
        f['mi::' + m['category'] + '::' + norm_key(m['name'])] += 3.0
        f['cat::' + m['category']] += 0.5
        for d in m['details']:
            f['d::' + norm_key(d['text'])] += 1.0
            for w in norm_key(d['text']).split():
                if w not in STOP and len(w) > 2: f['dw::' + w] += 0.3
    return f

class Similarity:
    """TF-IDF cosine on (a) raw text and (b) structured breakdown, plus main-idea Jaccard and a combined score."""
    def __init__(self, breakdowner):
        """Holds document-frequency tables; call fit() on the AnKing breakdowns before comparing."""
        self.bd = breakdowner
        self.df_t = collections.Counter(); self.df_s = collections.Counter(); self.N = 0

    def fit(self, bds):
        """Learn document frequencies from a list of breakdowns."""
        self.N = len(bds)
        for b in bds:
            self.df_t.update(set(tokens_text(b['clean_text'])))
            self.df_s.update(set(struct_features(b).keys()))
        return self

    def idf(self, df, k):
        """Smoothed inverse document frequency of feature k."""
        return math.log((1 + self.N) / (1 + df.get(k, 0))) + 1.0

    def vec_text(self, b):
        """TF-IDF vector of the card text."""
        c = collections.Counter(tokens_text(b['clean_text']))
        return {k: (1 + math.log(v)) * self.idf(self.df_t, k) for k, v in c.items()}

    def vec_struct(self, b):
        """TF-IDF vector of the structured breakdown features."""
        return {k: v * self.idf(self.df_s, k) for k, v in struct_features(b).items()}

    @staticmethod
    def cos(a, b):
        """Cosine similarity of two sparse dict vectors."""
        if not a or not b: return 0.0
        dot = sum(v * b.get(k, 0) for k, v in a.items())
        na = math.sqrt(sum(v * v for v in a.values())); nb = math.sqrt(sum(v * v for v in b.values()))
        return dot / (na * nb) if na and nb else 0.0

    @staticmethod
    def jaccard(a, b):
        """Jaccard overlap of two sets."""
        a, b = set(a), set(b)
        return len(a & b) / len(a | b) if (a | b) else 0.0

    def compare(self, b1, b2, weights=(0.5, 0.3, 0.2)):
        """Combined score = 0.5*structured cosine + 0.3*main-idea Jaccard + 0.2*text cosine (weights untuned)."""
        mi1 = {m['category'] + '::' + norm_key(m['name']) for m in b1['main_ideas'] if m['category'] != 'Symptom/Finding'}
        mi2 = {m['category'] + '::' + norm_key(m['name']) for m in b2['main_ideas'] if m['category'] != 'Symptom/Finding'}
        s = self.cos(self.vec_struct(b1), self.vec_struct(b2))
        j = self.jaccard(mi1, mi2)
        t = self.cos(self.vec_text(b1), self.vec_text(b2))
        comb = weights[0] * s + weights[1] * j + weights[2] * t
        return {'structured_cosine': round(s, 3), 'main_idea_jaccard': round(j, 3), 'text_cosine': round(t, 3), 'combined': round(comb, 3)}

class Matcher:
    """Compare ONE new (random) card against the stored AnKing breakdowns. Never scores AnKing vs AnKing."""
    def __init__(self, breakdowner, anking_breakdowns, weights=(0.5, 0.3, 0.2)):
        """Precompute vectors for the AnKing breakdowns once; match() then scores one card against all of them."""
        self.B = breakdowner
        self.S = Similarity(breakdowner).fit(anking_breakdowns)
        self.items = anking_breakdowns
        self.weights = weights
        self.vs = [self.S.vec_struct(b) for b in anking_breakdowns]
        self.vt = [self.S.vec_text(b) for b in anking_breakdowns]
        self.mi = [{m['category'] + '::' + norm_key(m['name']) for m in b['main_ideas'] if m['category'] != 'Symptom/Finding'}
                   for b in anking_breakdowns]

    def match(self, raw_text, top_k=5):
        """Break down raw_text and return (query_breakdown, top_k AnKing matches with scores)."""
        q = self.B.breakdown(raw_text)
        qs, qt = self.S.vec_struct(q), self.S.vec_text(q)
        qmi = {m['category'] + '::' + norm_key(m['name']) for m in q['main_ideas'] if m['category'] != 'Symptom/Finding'}
        res = []
        for i, b in enumerate(self.items):
            s = Similarity.cos(qs, self.vs[i]); j = Similarity.jaccard(qmi, self.mi[i]); t = Similarity.cos(qt, self.vt[i])
            comb = self.weights[0] * s + self.weights[1] * j + self.weights[2] * t
            res.append((comb, s, j, t, i))
        res.sort(reverse=True)
        return q, [{'combined': round(c, 3), 'structured_cosine': round(s, 3), 'main_idea_jaccard': round(j, 3),
                    'text_cosine': round(t, 3), 'anking_id': self.items[i].get('id'),
                    'anking_breakdown': format_breakdown(self.items[i]), 'anking_text': self.items[i]['clean_text'][:160]}
                   for c, s, j, t, i in res[:top_k]]


# ----------------------------------------------------------------------------------------
# GlobalIndex: the fast, production matcher (inverted index, ONE global idf over all AnKing notes)
# ----------------------------------------------------------------------------------------
def _mi_keys(bd):
    """Set of 'Category::normalised name' keys of a breakdown's main ideas (symptom summary excluded)."""
    return {m['category'] + '::' + norm_key(m['name']) for m in bd['main_ideas'] if m['category'] != 'Symptom/Finding'}

class _Space:
    """One feature space (structured / text / main-idea keys) of the index: vocab + idf + postings (+ per-doc entries for very common features)."""
    def __init__(self):
        self.vocab = {}                      # feature string -> feature id
        self.names = []                      # feature id -> feature string
        self.idf = array.array('f')          # feature id -> idf
        self.dense = bytearray()             # 1 if feature is "dense" (df > DENSE_FRAC*N): kept per-document, not in postings
        self.off = array.array('I', [0])     # postings: off[f]..off[f+1] into pdoc/pw
        self.pdoc = array.array('I'); self.pw = array.array('f')
        self.doff = array.array('I', [0])    # dense entries per doc: doff[d]..doff[d+1] into dfid/dw
        self.dfid = array.array('I'); self.dw = array.array('f')

class GlobalIndex:
    """Fast matcher: score = 0.5*structured cosine + 0.3*main-idea Jaccard + 0.2*text cosine, same definition as Similarity/Matcher,
    but (1) ONE idf fitted on ALL AnKing notes, so scores do not change with which systems are searched, and
    (2) inverted index: only notes sharing >=1 non-dense feature with the query are scored (~ms per card instead of a scan of every note).
    Document weights are stored L2-normalised, so cosine = dot product. A system filter is a bitmask test on each note.
    Stdlib only; arrays are compact typed arrays (low memory). Build once with GlobalIndex.build(); persist with save()/load()."""
    DENSE_FRAC = 0.02
    WEIGHTS = (0.5, 0.3, 0.2)
    MAGIC = b'AKIX1'

    # ---------------- build
    @classmethod
    def build(cls, docs):
        """docs = [{'id': int note id, 'bd': breakdown dict, 'mask': int bitmask of systems it may be searched under,
        'sys': int primary system code, 'tagged': bool}]. Returns a GlobalIndex."""
        self = cls(); N = self.N = len(docs)
        self.ids = array.array('q', [int(d['id']) for d in docs]); self.mask = array.array('I', [d['mask'] for d in docs])
        self.sysc = array.array('b', [d['sys'] for d in docs]); self.tagged = array.array('B', [1 if d['tagged'] else 0 for d in docs])
        feats = {'s': [struct_features(d['bd']) for d in docs],
                 't': [{k: 1 + math.log(v) for k, v in collections.Counter(tokens_text(d['bd']['clean_text'])).items()} for d in docs],
                 'm': [{k: 1.0 for k in _mi_keys(d['bd'])} for d in docs]}
        self.milen = array.array('I', [len(x) for x in feats['m']])
        self.sp = {}
        for name, vecs in feats.items():
            sp = self.sp[name] = _Space(); df = collections.Counter()
            for v in vecs: df.update(v.keys())
            sp.names = sorted(df); sp.vocab = {f: i for i, f in enumerate(sp.names)}
            sp.idf = array.array('f', [math.log((1 + N) / (1 + df[f])) + 1.0 for f in sp.names])
            cut = self.DENSE_FRAC * N if name != 'm' else N + 1          # main-idea keys are never dense
            sp.dense = bytearray(1 if df[f] > cut else 0 for f in sp.names)
            post = collections.defaultdict(list); dense_rows = []
            for d, v in enumerate(vecs):
                if name == 'm': w = {sp.vocab[f]: 1.0 for f in v}; nrm = 1.0
                else:
                    w = {sp.vocab[f]: x * sp.idf[sp.vocab[f]] for f, x in v.items()}; nrm = math.sqrt(sum(x * x for x in w.values())) or 1.0
                row = []
                for fid, x in w.items():
                    if sp.dense[fid]: row.append((fid, x / nrm))
                    else: post[fid].append((d, x / nrm))
                dense_rows.append(row)
            for fid in range(len(sp.names)):
                for d, x in post.get(fid, ()): sp.pdoc.append(d); sp.pw.append(x)
                sp.off.append(len(sp.pdoc))
            for row in dense_rows:
                for fid, x in row: sp.dfid.append(fid); sp.dw.append(x)
                sp.doff.append(len(sp.dfid))
        return self

    # ---------------- query
    def _prep(self, sp, vec, raw_idf=None):
        """Query side of one space: -> (sparse [(fid, w)], dense {fid: w}, L2 norm). Unseen features count toward the norm only."""
        sparse, dense, n2 = [], {}, 0.0
        unseen_idf = math.log(1 + self.N) + 1.0
        for f, v in vec.items():
            fid = sp.vocab.get(f)
            if fid is None: n2 += (v * unseen_idf) ** 2; continue
            w = v * sp.idf[fid]; n2 += w * w
            if sp.dense[fid]: dense[fid] = w
            else: sparse.append((fid, w))
        return sparse, dense, math.sqrt(n2)

    def _acc(self, sp, sparse, allowed):
        """Sum query weight x doc weight over postings -> {doc: dot}. allowed = system bitmask or None."""
        acc = {}; get = acc.get; off, pdoc, pw, mask = sp.off, sp.pdoc, sp.pw, self.mask
        for fid, w in sparse:
            for k in range(off[fid], off[fid + 1]):
                d = pdoc[k]
                if allowed is not None and not (mask[d] & allowed): continue
                acc[d] = get(d, 0.0) + w * pw[k]
        return acc

    def search(self, bd, allowed=None, top_k=5):
        """Score one query breakdown against all allowed notes. -> [(doc_index, combined, structured, jaccard, text)] best first.
        Only notes sharing at least one non-dense feature with the query can appear (a note matching on nothing is not a match)."""
        S, T, M = self.sp['s'], self.sp['t'], self.sp['m']
        ss, sd, sn = self._prep(S, struct_features(bd))
        ts, td, tn = self._prep(T, {k: 1 + math.log(v) for k, v in collections.Counter(tokens_text(bd['clean_text'])).items()})
        qmi = _mi_keys(bd); mids = [M.vocab[k] for k in qmi if k in M.vocab]
        a_s = self._acc(S, ss, allowed); a_t = self._acc(T, ts, allowed)
        inter = {}
        for fid in mids:
            for k in range(M.off[fid], M.off[fid + 1]):
                d = M.pdoc[k]
                if allowed is not None and not (self.mask[d] & allowed): continue
                inter[d] = inter.get(d, 0) + 1
        w0, w1, w2 = self.WEIGHTS; nq = len(qmi); out = []
        for d in set(a_s) | set(a_t) | set(inter):
            ds = a_s.get(d, 0.0); dt = a_t.get(d, 0.0)
            if sd:
                for k in range(S.doff[d], S.doff[d + 1]):
                    w = sd.get(S.dfid[k]); ds += w * S.dw[k] if w else 0.0
            if td:
                for k in range(T.doff[d], T.doff[d + 1]):
                    w = td.get(T.dfid[k]); dt += w * T.dw[k] if w else 0.0
            s = ds / sn if sn else 0.0; t = dt / tn if tn else 0.0
            i = inter.get(d, 0); j = i / (nq + self.milen[d] - i) if i else 0.0
            out.append((w0 * s + w1 * j + w2 * t, d, s, j, t))
        return [(d, c, s, j, t) for c, d, s, j, t in heapq.nlargest(top_k, out)]

    # ---------------- persistence (single gzip file: JSON header + raw typed arrays; no pickle)
    def _blobs(self):
        b = [('ids', self.ids), ('mask', self.mask), ('sysc', self.sysc), ('tagged', self.tagged), ('milen', self.milen)]
        for n, sp in self.sp.items():
            b += [(f'{n}.idf', sp.idf), (f'{n}.dense', array.array('B', sp.dense)), (f'{n}.off', sp.off), (f'{n}.pdoc', sp.pdoc), (f'{n}.pw', sp.pw),
                  (f'{n}.doff', sp.doff), (f'{n}.dfid', sp.dfid), (f'{n}.dw', sp.dw)]
        return b

    def save(self, path, meta):
        """Write the index plus a JSON-able meta dict (lexicon, idf, routing counts, system names...) to path (.gz)."""
        blobs = self._blobs()
        head = {'version': 1, 'N': self.N, 'meta': meta, 'names': {n: sp.names for n, sp in self.sp.items()},
                'blobs': [(k, a.typecode, len(a)) for k, a in blobs]}
        hb = json.dumps(head, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        with gzip.open(path, 'wb', compresslevel=6) as f:
            f.write(self.MAGIC + len(hb).to_bytes(4, 'little') + hb)
            for k, a in blobs:
                if sys.byteorder == 'big': a = array.array(a.typecode, a); a.byteswap()
                f.write(a.tobytes())

    @classmethod
    def load(cls, path):
        """Read a file written by save(). -> (GlobalIndex, meta)."""
        with gzip.open(path, 'rb') as f:
            if f.read(5) != cls.MAGIC: raise ValueError('not an AnKing index file (or old format: re-run `anking_pipeline.py bundle`)')
            head = json.loads(f.read(int.from_bytes(f.read(4), 'little')).decode('utf-8'))
            arr = {}
            for k, tc, n in head['blobs']:
                a = array.array(tc); a.frombytes(f.read(n * a.itemsize))
                if sys.byteorder == 'big': a.byteswap()
                arr[k] = a
        self = cls(); self.N = head['N']
        self.ids, self.mask, self.sysc, self.tagged, self.milen = (arr[k] for k in ('ids', 'mask', 'sysc', 'tagged', 'milen'))
        self.sp = {}
        for n, names in head['names'].items():
            sp = self.sp[n] = _Space(); sp.names = names; sp.vocab = {f: i for i, f in enumerate(names)}
            sp.idf = arr[f'{n}.idf']; sp.dense = bytearray(arr[f'{n}.dense']); sp.off = arr[f'{n}.off']; sp.pdoc = arr[f'{n}.pdoc']; sp.pw = arr[f'{n}.pw']
            sp.doff = arr[f'{n}.doff']; sp.dfid = arr[f'{n}.dfid']; sp.dw = arr[f'{n}.dw']
        return self, head['meta']

# ----------------------------------------------------------------------------------------
def load_default(lex_path=None, idf_path=None):
    """Build a Breakdowner from lexicon.json / idf.json. Paths default to next to this file, else ../_core/ (project layout)."""
    def find(name):
        for d in (HERE, os.path.join(os.path.dirname(HERE), '_core')):
            if os.path.exists(os.path.join(d, name)): return os.path.join(d, name)
        return None
    lex_path = lex_path or find('lexicon.json'); idf_path = idf_path or find('idf.json')
    if not lex_path: raise FileNotFoundError('lexicon.json not found: pass lex_path or run anking_pipeline.py build')
    lex = json.load(open(lex_path, encoding='utf-8'))
    idf = json.load(open(idf_path, encoding='utf-8')) if idf_path and os.path.exists(idf_path) else {}
    return Breakdowner(lex, idf)

if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'breakdown':
        B = load_default()
        cards = json.load(open(sys.argv[2], encoding='utf-8'))
        out = []
        for c in cards:
            bd = B.breakdown(c['text']); bd['id'] = c.get('id'); out.append(bd)
        json.dump(out, open(sys.argv[3], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    elif cmd == 'compare':
        B = load_default(); S = Similarity(B)
        a, b = B.breakdown(sys.argv[2]), B.breakdown(sys.argv[3])
        S.fit([a, b]) if not os.path.exists(os.path.join(HERE, 'corpus_df.json')) else None
        print(format_breakdown(a)); print(format_breakdown(b)); print(S.compare(a, b))
    else:
        print(__doc__)
