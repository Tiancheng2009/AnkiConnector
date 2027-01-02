exec(open(__file__.replace("test_grammar.py","test_safety.py")).read().split('print("== raw access")')[0])
def add(front, back, due_days=None, nt="Basic"):
    m = col.models.by_name(nt); note = col.new_note(m)
    keys = list(note.keys()); note[keys[0]] = front
    if len(keys) > 1: note[keys[1]] = back
    col.add_note(note, 1)
    if due_days is not None: col.sched.set_due_date([c.id for c in note.cards()], str(due_days))
    return note
t1 = add("Teh heart has four chambres.", "<b>Myocardail</b> infarction affects the <i>hart</i> muscle. ACE inhibtors.", 1)
t2 = add("{{c1::Hepatocytes::liver cels}} make bile. See [sound:teh.mp3] <img src=\"teh.png\">", "", 1, "Cloze")
later = add("Teh later card", "x", 5)
for i in range(3): add(f"note {i} uses dyspnoea and colour", "y")   # established spellings
add("one note mentions the drug metoprolol", "z")
add("Myocardial and inhibitors appear here", "z")
G = lambda fixes: call("grammar_fix_words", {"fixes": fixes})
fx = lambda nid, field, w, r, med=False: {"note_id": nid, "field": field, "word": w, "replacement": r, "medical": med}

print("== off by default")
check("grammar tools hidden when off", lambda: None if not ({"grammar_check_cards","grammar_fix_words"} & names()) else 1/0)
check("grammar_check_cards refused when off", lambda: call("grammar_check_cards", {}), "Grammar check is off")
check("grammar_fix_words refused when off", lambda: G([]), "Grammar check is off")
cfg["grammar_check"] = True
check("grammar tools listed when on", lambda: None if {"grammar_check_cards","grammar_fix_words"} <= names() else 1/0)
check("instructions mention grammar when on", lambda: None if "Grammar check is on" in server.instructions() else 1/0)

print("== reading tomorrow's cards")
r = check("lists only notes due tomorrow", lambda: call("grammar_check_cards", {}))
ids = {x["note_id"] for x in r["notes"]}
check("includes both tomorrow notes, not the later one", lambda: (ids == {t1.id, t2.id}) or 1/0)
check("markup stripped from text", lambda: ("<b>" not in r["notes"][0]["fields"]["Back"]) or 1/0)

print("== applying fixes")
due_before = {c.id: (c.due, c.ivl) for c in t1.cards()}
r = G([fx(t1.id,"Front","Teh","The"), fx(t1.id,"Front","chambres","chambers"),
       fx(t1.id,"Back","hart","heart"), fx(t1.id,"Back","Myocardail","Myocardial", True)])
check("4 typo fixes applied", lambda: (len(r["applied"]) == 4) or 1/0)
t1.load()
check("front fixed, structure intact", lambda: (t1["Front"] == "The heart has four chambers.") or 1/0)
check("back fixed, HTML intact", lambda: (t1["Back"] == "<b>Myocardial</b> infarction affects the <i>heart</i> muscle. ACE inhibtors.") or 1/0)
check("scheduling untouched", lambda: ({c.id: (c.due, c.ivl) for c in t1.cards()} == due_before) or 1/0)
check("medical fix confirmed by other notes applied", lambda: G([fx(t1.id,"Back","inhibtors","inhibitors", True)])["applied"] or 1/0)

print("== refusals")
def refused(label, fixes, reason):
    check(label, lambda: G(fixes)["refused"][0]["reason"], None)
    rr = G(fixes)["refused"]; ok_ = rr and reason in rr[0]["reason"]
    print(("   PASS" if ok_ else "   FAIL") + f" reason contains '{reason}': {rr[0]['reason'] if rr else rr}")
    globals()["ok"] += bool(ok_); globals()["fail"] += not ok_
refused("multi-word replacement", [fx(t1.id,"Front","heart","cardiac organ")], "single word")
refused("rewording (too different)", [fx(t1.id,"Front","four","several")], "too different")
refused("left->right style meaning change", [fx(t1.id,"Front","heart","lung")], "too different")
refused("abbreviation", [fx(t1.id,"Back","ACE","ACT")], "abbreviation")
refused("note not due tomorrow", [fx(later.id,"Front","Teh","The")], "due tomorrow")
refused("medical 3-edit fix", [fx(t2.id,"Text","Hepatocytes","Hepatozitez", True)], "limit 2")
refused("unconfirmed medical 1-letter change needs the user", [fx(t2.id,"Text","Hepatocytes","Hepatocites", True)], "ask the user")
t2.load(); check("correct medical term left alone", lambda: ("Hepatocytes" in t2["Text"]) or 1/0)
r = G([dict(fx(t2.id,"Text","Hepatocytes","Hepatocites", True), user_confirmed=True)])
check("applies once the user confirmed", lambda: r["applied"] or 1/0)
G([dict(fx(t2.id,"Text","Hepatocites","Hepatocytes", True), user_confirmed=True)])
t3 = add("Patient has dyspnoea and the drug metoprolol", "", 1)
refused("spelling used in 3 other notes (non-medical)", [fx(t3.id,"Front","dyspnoea","dyspnea")], "intentional")
refused("medical spelling used in 1 other note", [fx(t3.id,"Front","metoprolol","metoprolo", True)], "ask the user")
refused("word not present", [fx(t1.id,"Front","banana","bananas")], "not found")
r = G([fx(str(t3.id),"Front","Patient","Patients")])
check("note_id given as a string is accepted like other tools", lambda: (r["applied"] and not r["refused"]) or 1/0)
G([fx(t3.id,"Front","Patients","Patient")])
refused("non-numeric note_id", [fx("abc","Front","Patient","Patients")], "due tomorrow")

print("== protected markup")
r = G([fx(t2.id,"Text","teh","the")])
t2.load()
check("sound/img names untouched", lambda: ('[sound:teh.mp3]' in t2["Text"] and 'src="teh.png"' in t2["Text"]) or 1/0)
check("nothing editable -> refused", lambda: ("not found" in r["refused"][0]["reason"]) or 1/0)
r = G([fx(t2.id,"Text","cels","cells")])
t2.load()
check("cloze hint is protected", lambda: ("liver cels" in t2["Text"]) or 1/0)
check("log written", lambda: os.path.getsize(os.path.join(ADDON,"user_files","grammar_log.jsonl")) or 1/0)
print("== one malformed fix must not crash the batch")
t4 = add("Teh quick fox", "", 1)
r = check("list field, list note_id, non-object entry are refused per fix", lambda: G([
    fx(t4.id, ["Front"], "Teh", "The"), fx([t4.id], "Front", "Teh", "The"), "oops", fx(t4.id, "Front", "Teh", "The")]))
check("the good fix in the same batch still applied", lambda: (len(r["applied"]) == 1 and len(r["refused"]) == 3) or 1/0)
t4.load(); check("good fix saved", lambda: (t4["Front"] == "The quick fox") or 1/0)
print("== words with vowel signs, joiners and decomposed accents")
t5 = add("कमी है, कम है; می\u200cخواهم می", "", 1)
r = G([fx(t5.id, "Front", "कम", "कन")]); t5.load()
check("only the whole word is replaced, not the front of कमी", lambda: (r["applied"][0]["occurrences"] == 1 and t5["Front"].startswith("कमी है, कन है")) or 1/0)
r = G([fx(t5.id, "Front", "می", "نی")]); t5.load()
check("nor the part of a word before a zero-width non-joiner", lambda: (t5["Front"].endswith("می\u200cخواهم نی")) or 1/0)
nfd = lambda s: __import__("unicodedata").normalize("NFD", s)
m = col.models.new("Größe type"); col.models.add_field(m, col.models.new_field("Größe")); _t = col.models.new_template("c")
_t["qfmt"] = "{{Größe}}"; _t["afmt"] = "x"; col.models.add_template(m, _t); col.models.add_dict(m)
t6 = add("a naïev reader", "", 1, "Größe type")
r = G([fx(t6.id, nfd("Größe"), nfd("naïev"), nfd("naïve"))]); t6.load()
check("word and field typed in decomposed Unicode are found", lambda: (t6["Größe"] == "a naïve reader") or 1/0)
print("== a cloze on several cards at once ({{c1,2::...}})")
t7 = add("The {{c1,2::teh liver}} makes {{c3,10::biile::teh hint}}", "", 1, "Cloze")
_f = lambda: next(n for n in tools.call("grammar_check_cards", {"limit": 0})["notes"] if n["note_id"] == t7.id)["fields"]["Text"]
check("grammar_check_cards shows its text (it was dropped, leaving '{{c1,2')", lambda: (_f() == "The teh liver makes biile") or 1/0)
r = G([fx(t7.id, "Text", "teh", "the"), fx(t7.id, "Text", "biile", "bile")]); t7.load()
check("and grammar_fix_words fixes it, leaving markers and hint alone", lambda: (t7["Text"] == "The {{c1,2::the liver}} makes {{c3,10::bile::teh hint}}") or 1/0)
print("== image occlusion shapes, comments, styles and quoted attributes are markup")
_occ = "{{c1::image-occlusion:rect:left=.1:top=.2:oi=1}}<br>{{c1,2::image-occlusion:text:left=.1:text=Femur:scale=1}}"
_io = next(x["name"] for x in col.models.all() if any(f["name"] == "Occlusion" for f in x["flds"]))
_mk = lambda nt, **f: (lambda n: ([n.__setitem__(k, v) for k, v in f.items()], col.add_note(n, 1), col.sched.set_due_date([c.id for c in n.cards()], "1"), n)[-1])(col.new_note(col.models.by_name(nt)))
t8 = _mk(_io, Occlusion=_occ, Header="The femur bonne")
_html = '<!-- a > wrod --><style>.wrod{color:red}</style><img alt="a > wrod" src="wrod.png">[anki:tts lang=en_US]wrod word[/anki:tts] x="wrod" <b>wrod</b>'
t9 = _mk("Basic", Front="markup in quotes", Back=_html)
_seen = {n["note_id"]: n["fields"] for n in tools.call("grammar_check_cards", {"limit": 0})["notes"]}
check("grammar_check_cards leaves out the occlusion shapes (it listed 'image-occlusion:rect:left=.1...' as text)", lambda: _seen[t8.id] == {"Header": "The femur bonne"} or 1/0)
r = G([fx(t8.id, "Occlusion", "rect", "react"), fx(t8.id, "Occlusion", "scale", "scales"), fx(t8.id, "Header", "bonne", "bone")]); t8.load()
check("grammar_fix_words can't break a shape ('rect' became 'react'), and still fixes the header", lambda: (t8["Occlusion"], t8["Header"], len(r["refused"])) == (_occ, "The femur bone", 2) or 1/0)
r = G([fx(t9.id, "Back", "wrod", "word"), fx(t9.id, "Back", "lang", "land")]); t9.load()
check("only text outside comments, styles, quoted attributes and [anki:] tags is fixed (src became word.png)", lambda: t9["Back"] == '<!-- a > wrod --><style>.wrod{color:red}</style><img alt="a > wrod" src="wrod.png">[anki:tts lang=en_US]word word[/anki:tts] x="word" <b>word</b>' or 1/0)
check("an unfinished tag with many quotes doesn't hang the check", lambda: (lambda s: tools._plain("<" + 'a="b" ' * 3000) and __import__("time").time() - s < 5)(__import__("time").time()) or 1/0)
print("== the medical mark in another shape still counts")
for _k, _v in (("medical", "true"), ("medical", 1), ("medical", "True"), ("medical", "yes")):
    t10 = add("pain over the ileum here", "", 1)
    r = G([{**fx(t10.id, "Front", "ileum", "ilium"), _k: _v}]); t10.load()
    check(f"{_k}={_v!r} keeps the medical checks on (the unconfirmed fix was applied)", lambda: (r["applied"] == [] and "medical spelling can't be confirmed" in r["refused"][0]["reason"] and "ileum" in t10["Front"]) or 1/0)
    col.remove_notes([t10.id])
t10 = add("a plian word and anothr", "", 1)
for _k in ("Medical", "is_medical"):
    check(f"a fix with the unknown key {_k} is refused, naming it", lambda: "unknown key " + _k in G([{"note_id": t10.id, "field": "Front", "word": "plian", "replacement": "plain", _k: True}])["refused"][0]["reason"] or 1/0)
check("medical false, 'false' or null is an ordinary fix, and a refused entry can be sent back", lambda: [len(G([f])["applied"]) for f in (
    {**fx(t10.id, "Front", "plian", "plain"), "medical": "false"}, {**fx(t10.id, "Front", "anothr", "another"), "medical": None, "reason": "x"})] == [1, 1] or 1/0)

print("== a capital letter on its own")
for i in range(3): add(f"Lisbon is a city {i}", "Crohn disease")
for i in range(3): add(f"the word river {i}", "x")
t11 = add("we flew to lisbon", "treat crohn disease by the River", 1)
r = G([fx(t11.id, "Front", "lisbon", "Lisbon"), fx(t11.id, "Back", "crohn", "Crohn", True)]); t11.load()
check("lisbon -> Lisbon applied, as 3 other notes write it (they counted as uses of 'lisbon')", lambda: (t11["Front"] == "we flew to Lisbon") or 1/0)
check("... and the medical crohn -> Crohn, confirmed by the other notes", lambda: (t11["Back"].startswith("treat Crohn")) or 1/0)
t12 = add("a river runs", "a nile cruise", 1)
r = G([fx(t12.id, "Front", "river", "River"), fx(t12.id, "Back", "nile", "Nile", True)])["refused"]
check("a spelling 3 other notes really use is still left alone", lambda: ("'river' is spelled this way in 3 other" in r[0]["reason"]) or 1/0)
check("a medical capital no other note has still needs the user", lambda: ("can't be confirmed" in r[1]["reason"]) or 1/0)

print("== words right after a web address")
t13 = add("See https://a.org/somthing<br>Somthing cat, www.b.org/x&nbsp;flwer", '<a href="https://c.org/recieve">https://c.org/recieve?a=1&amp;b=recieve</a><div>recieve it</div>', 1)
_shown = next(x for x in call("grammar_check_cards", {"limit": 0})["notes"] if x["note_id"] == t13.id)["fields"]
check("they are shown (\"Somthing\", \"flwer\" and the next line's first word were left out)", lambda: _shown == {"Front": "See Somthing cat, flwer", "Back": "recieve it"} or 1/0)
r = G([fx(t13.id, "Front", "Somthing", "Something"), fx(t13.id, "Front", "somthing", "something"), fx(t13.id, "Front", "flwer", "flower"), fx(t13.id, "Back", "recieve", "receive")]); t13.load()
check("... and can be fixed, while the addresses stay as they are", lambda: (t13["Front"], t13["Back"]) == ("See https://a.org/somthing<br>Something cat, www.b.org/x&nbsp;flower",
      '<a href="https://c.org/recieve">https://c.org/recieve?a=1&amp;b=recieve</a><div>receive it</div>') or 1/0)

print("== Anki's preference 'Ignore accents in search'")
from anki.config import Config
for i in range(3): add(f"Sjögren syndrome {i}", "a résumé of it")
t14 = add("dry eyes in Sjogrn", "my resumé", 1)
_acc = lambda: [x["reason"].split(";")[0] for x in G([fx(t14.id, "Front", "Sjogrn", "Sjogren", True), fx(t14.id, "Back", "resumé", "resume")])["refused"]]
_off = _acc(); t14.load(); t14["Back"] = "my resumé"; col.update_note(t14)
col.set_config_bool(Config.Bool.IGNORE_ACCENTS_IN_SEARCH, True); _on = _acc(); t14.load()
col.set_config_bool(Config.Bool.IGNORE_ACCENTS_IN_SEARCH, False)
check("'Sjögren' in other notes doesn't confirm the medical spelling 'Sjogren' (it was applied)", lambda: "Sjogrn" in t14["Front"] and "isn't used in any other note" in _on[0] or 1/0)
check("'résumé' in 3 other notes isn't a use of 'resumé', so that fix still goes through", lambda: t14["Back"] == "my resume" or 1/0)
check("the answers are the same with the preference off and on", lambda: _off == _on and len(_on) == 1 or 1/0)

print(f"\n{ok} passed, {fail} failed")
col.close()
sys.exit(1 if fail else 0)
