"""Card deletion and note type changes ask the person in Anki first; anything else doesn't. Run from the repo root."""
exec(open(__file__.replace("test_confirm.py", "test_safety.py")).read().split('print("== raw access")')[0])

def check(label, cond):                     # this file checks plain true/false values
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

answers, asked = [], []
def ask(app, title, details, can_undo):
    asked.append({"app": app, "title": title, "details": details, "undo": can_undo})
    return answers.pop(0) if answers else False          # nobody answered: Deny
tools.ask_change = ask

def note(front, deck="Default", nt="Basic"):
    m = col.models.by_name(nt); x = col.new_note(m); x[list(x.keys())[0]] = front
    col.add_note(x, col.decks.id(deck)); return x
bio = [note(f"Mitochondria {i}", "Biology::Cells") for i in range(4)]
keep = note("Keep me", "Spanish")
def count(): return col.db.scalar("select count() from notes")
def call_as(app, name, args):
    return server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}, app)
def result_text(r): return r["result"]["content"][0]["text"]

print("== deleting notes")
before = count()
r = call_as("Claude", "delete_notes", {"note_ids": [n.id for n in bio]})
check("asks before deleting", len(asked) == 1)
a = asked[-1]
check("names the app and says exactly what", a["app"] == "Claude" and a["title"] == "delete 4 notes (4 cards)")
check("says which deck and shows examples", "Biology::Cells" in a["details"] and "Mitochondria 0" in a["details"])
check("says it can be undone", a["undo"] is True)
check("no answer = Deny: nothing deleted, and the AI is told", count() == before and r["result"]["isError"]
      and "said no in Anki" in result_text(r))
answers.append(False)
r = call_as("ChatGPT", "delete_notes", {"query": '"deck:Biology::Cells"'})
check("Deny: nothing deleted", count() == before and "said no" in result_text(r) and asked[-1]["app"] == "ChatGPT")
answers.append(True)
r = call_as("Claude", "delete_notes", {"note_ids": [bio[0].id]})
check("Allow: deleted", count() == before - 1 and not r["result"]["isError"] and asked[-1]["title"] == "delete 1 note (1 card)")
n_asked = len(asked)
r = call_as("Claude", "delete_notes", {"query": "deck:NoSuchDeck"})
check("nothing matches: nothing to ask about", len(asked) == n_asked)

print("== deleting decks")
answers.append(False)
r = call_as("Claude", "delete_decks", {"decks": ["Biology::Cells"]})
check("asks with the deck and its card count", asked[-1]["title"] == "delete 1 deck and the 3 cards in them"
      and "Biology::Cells" in asked[-1]["details"])
check("Deny: deck and cards kept", col.decks.id_for_name("Biology::Cells") and count() == before - 1)

print("== note types")
answers.append(False)
r = call_as("Claude", "update_note_type", {"name": "Basic", "css": ".card{color:red}"})
check("editing a note type asks", asked[-1]["title"] == 'change the note type "Basic"' and "replace its styling" in asked[-1]["details"])
check("Deny: styling unchanged", "color:red" not in col.models.by_name("Basic")["css"])
answers.append(True)
call_as("Claude", "update_note_type", {"name": "Basic", "css": ".card{color:red}"})
check("Allow: styling changed", "color:red" in col.models.by_name("Basic")["css"])
n_asked = len(asked)
r = call_as("Claude", "note_type_fields", {"name": "Basic", "add": ["Extra"]})
check("full-sync change without the user's OK is refused before asking", len(asked) == n_asked and "full sync" in result_text(r).lower())
answers.append(False)
r = call_as("Claude", "note_type_fields", {"name": "Basic", "remove": ["Back"], "confirm_full_sync": True})
check("removing a field asks, says how many notes lose text and that a full sync follows",
      "delete field Back" in asked[-1]["details"] and "notes" in asked[-1]["details"] and "upload your whole collection" in asked[-1]["details"])
check("Deny: field kept", "Back" in [f["name"] for f in col.models.by_name("Basic")["flds"]])
answers.append(False)
r = call_as("Claude", "change_note_type", {"note_ids": [keep.id], "new_note_type": "Cloze", "confirm_full_sync": True})
check("changing a note's type asks, naming both types and emptied fields",
      asked[-1]["title"] == 'change 1 note from "Basic" to "Cloze"' and "emptied" in asked[-1]["details"])
answers.append(False)
r = call_as("Claude", "delete_note_type", {"name": "Basic (and reversed card)", "confirm_full_sync": True})
check("deleting a note type asks", asked[-1]["title"].startswith('delete the note type "Basic (and reversed card)"'))
check("Deny: note type kept", col.models.by_name("Basic (and reversed card)") is not None)

print("== everything else doesn't ask")
n_asked = len(asked)
for name, args in [("add_tags", {"note_ids": [keep.id], "tags": ["x"]}), ("search_notes", {"query": ""}),
                   ("update_notes", {"updates": [{"note_id": keep.id, "fields": {"Front": "Kept"}}]}),
                   ("cards_suspend", {"query": "deck:Spanish"}), ("create_deck", {"name": "New deck"})]:
    r = call_as("Claude", name, args)
    check(f"{name} runs without asking", not r["result"]["isError"])
check("no prompts for those", len(asked) == n_asked)

print("== raw tools (when enabled)")
cfg["enable_raw_access"] = True
answers.append(False)
r = call_as("Claude", "sql_execute", {"sql": "delete from notes"})
check("direct database edits ask, and say they can't be undone", asked[-1]["undo"] is False and "delete from notes" in asked[-1]["details"])
check("Deny: database untouched", count() == before - 1)
answers.append(False)
r = call_as("Claude", "run_python", {"code": "col.remove_notes(col.find_notes(''))"})
check("running code asks and shows the code", "remove_notes" in asked[-1]["details"] and count() == before - 1)
cfg["enable_raw_access"] = False

print("== if Anki can't ask")
tools.ask_change = None
r = call_as("Claude", "delete_notes", {"note_ids": [keep.id]})
check("refused, nothing deleted", r["result"]["isError"] and "couldn't ask" in result_text(r) and count() == before - 1)
tools.ask_change = ask

print("== the app's name comes from its sign-in")
check("local connections are named as such", server.handle.__defaults__ == ("An app on this computer",))

print("== awkward names in the prompt's card counts")
for d in ('Hall "quoted"', "Hall\\back", "A_B", "AxB", "Lab*", "Labrador"):
    note(f"in {d}", d)
for d in ('Hall "quoted"', "Hall\\back", "A_B", "Lab*"):
    answers.append(False)
    r = call_as("Claude", "delete_decks", {"decks": [d]})
    check(f"deck named {d!r}: asks, saying 1 card (no search crash, no AxB/Labrador cards counted)",
          "said no" in result_text(r) and asked[-1]["title"] == "delete 1 deck and the 1 card in them"
          and d in asked[-1]["details"])
answers.append(True)
r = call_as("Claude", "delete_decks", {"decks": ['Hall "quoted"']})
check("Allow: a deck with quotes in its name can be deleted", not r["result"]["isError"]
      and not col.decks.id_for_name('Hall "quoted"'))
for ntn, tn in (("T_1", "C_1"), ("TX1", "CX1")):
    m = col.models.new(ntn); col.models.add_field(m, col.models.new_field("F"))
    for t in (tn, "Other"):
        tt = col.models.new_template(t); tt["qfmt"] = "{{F}}" + t; tt["afmt"] = "a"; col.models.add_template(m, tt)
    col.models.add(m)
    for i in range(2):
        x = col.new_note(col.models.by_name(ntn)); x["F"] = f"v{i}"; col.add_note(x, 1)
answers.append(False)
r = call_as("Claude", "update_note_type", {"name": "T_1", "remove_templates": ["C_1"], "confirm_full_sync": True})
check("removing card type C_1 of T_1 counts only its 2 cards (not TX1's CX1 cards too)",
      "deleting 2 cards" in asked[-1]["details"])

print("== a change that needs confirm_full_sync is refused before asking")
for args, what in (({"name": "T_1", "remove_templates": ["Other"]}, "removing a card type"),
                   ({"name": "T_1", "templates": [{"name": "Third", "front": "{{F}}3", "back": "a"}]}, "adding a card type"),
                   ({"name": "Basic", "sort_field": "Back"}, "a new sort field")):
    n_asked = len(asked)
    answers.append(True)
    r = call_as("Claude", "update_note_type", args)
    answers.clear()
    check(f"update_note_type {what} without confirm_full_sync: refused without asking the person",
          len(asked) == n_asked and r["result"]["isError"] and "confirm_full_sync" in result_text(r))
answers.append(False)
r = call_as("Claude", "update_note_type", {"name": "Basic", "sort_field": "Back", "confirm_full_sync": True})
check("a new sort field with confirm_full_sync asks, and says it needs a full upload",
      len(asked) == n_asked + 1 and "upload your whole collection" in asked[-1]["details"])
n_asked = len(asked)
answers.append(True)
r = call_as("Claude", "delete_decks", {"decks": []})
answers.clear()
check("delete_decks [] is refused without asking the person to \"delete 0 decks\"",
      len(asked) == n_asked and r["result"]["isError"] and "at least one deck" in result_text(r))

print("== change_note_type: the prompt lists the fields the conversion really empties")
opt = note("Opt front", nt="Basic (optional reversed card)")
opt["Back"] = "Opt back"; col.update_note(opt)
to = "Basic (and reversed card)"
answers.append(False)
call_as("Claude", "change_note_type", {"note_ids": [opt.id], "new_note_type": to, "confirm_full_sync": True,
                                       "field_map": {"front": "Front", "back": "Back"}})
check("field_map in other case ({'front': 'Front'}): the prompt doesn't say Front and Back would be emptied",
      "Front" not in asked[-1]["details"] and "Back" not in asked[-1]["details"].split("emptied:")[-1].split("\n")[0]
      and "Add Reverse" in asked[-1]["details"])
for empty in (None, ""):
    answers.append(False)
    call_as("Claude", "change_note_type", {"note_ids": [opt.id], "new_note_type": to, "confirm_full_sync": True,
                                           "field_map": {"Front": "Front", "Back": empty}})
    check(f"field_map Back -> {empty!r}: the prompt says Back would be emptied",
          "emptied" in asked[-1]["details"] and "Back" in asked[-1]["details"].split("emptied:")[-1].split("\n")[0])
answers.append(True)
call_as("Claude", "change_note_type", {"note_ids": [opt.id], "new_note_type": to, "confirm_full_sync": True,
                                       "field_map": {"Front": "Front", "Back": None}})
check("... and Allow does empty Back (what the prompt said)", col.get_note(opt.id)["Back"] == ""
      and col.get_note(opt.id)["Front"] == "Opt front")
answers.clear()

print("== update_note_type: an entry naming a template an earlier entry renamed edits it, it adds nothing")
scm, n_asked = col.db.scalar("select scm from col"), len(asked)
answers.append(True)
r = call_as("Claude", "update_note_type", {"name": "T_1", "templates": [{"name": "C_1", "new_name": "Ask"},
                                                                         {"name": "Ask", "front": "{{F}}Ask"}]})
answers.clear()
t1 = col.models.by_name("T_1")
check("rename C_1 -> Ask, then edit Ask: done without confirm_full_sync (no template is added)",
      not r["result"]["isError"] and [t["name"] for t in t1["tmpls"]] == ["Ask", "Other"]
      and t1["tmpls"][0]["qfmt"] == "{{F}}Ask" and col.db.scalar("select scm from col") == scm)
check("... and the prompt says it edits Ask, not that it adds it or needs a full upload",
      len(asked) == n_asked + 1 and 'edit the card type "Ask"' in asked[-1]["details"]
      and "add the card type" not in asked[-1]["details"] and "upload" not in asked[-1]["details"])
n_asked = len(asked)
answers.append(True)
r = call_as("Claude", "update_note_type", {"name": "T_1", "templates": [{"name": "Ask", "new_name": "C_1"},
                                                                         {"name": "Ask", "front": "{{F}}new", "back": "b"}]})
answers.clear()
check("rename Ask away, then name Ask again: that adds a template, so it's refused before asking",
      len(asked) == n_asked and r["result"]["isError"] and "confirm_full_sync" in result_text(r)
      and [t["name"] for t in col.models.by_name("T_1")["tmpls"]] == ["Ask", "Other"])
print("== delete_decks: a filtered deck only borrows its cards")
for i in range(3): note(f"Borrowed {i}", "Lender")
note("Stays home", "Lender::Kid")
col.sched.set_due_date(col.find_cards("deck:Lender"), "0")
answers.clear()
call_as("Claude", "filtered_deck", {"name": "Trip::Cram", "search": "deck:Lender -deck:Lender::Kid"})
call_as("Claude", "delete_decks", {"decks": ["Trip::Cram"]})
check("deleting a filtered deck: the prompt says 0 cards are deleted (it said 3)",
      asked[-1]["title"] == "delete 1 deck and the 0 cards in them" and "3 cards in a filtered deck will go back" in asked[-1]["details"])
call_as("Claude", "delete_decks", {"decks": ["Trip"]})
check("... the same for its normal parent deck", asked[-1]["title"] == "delete 1 deck and the 0 cards in them" and "3 cards" in asked[-1]["details"])
call_as("Claude", "delete_decks", {"decks": ["Lender", "Trip"]})
check("deleting the home deck too: its 4 cards, borrowed or not, are counted once and none goes back",
      asked[-1]["title"] == "delete 2 decks and the 4 cards in them" and "go back" not in asked[-1]["details"])
for _decks, _n in ((["Trip"], 0), (["Lender"], 4)):
    _b = col.card_count(); answers.append(True); call_as("Claude", "delete_decks", {"decks": _decks}); answers.clear()
    check(f"Allow on {_decks[0]}: exactly the {_n} cards the prompt named are gone", _b - col.card_count() == _n
          and f"the {_n} cards" in asked[-1]["title"])

print("== change_note_type says how many cards it deletes")
answers.clear()
def _nt(name, tmpls, cloze=False):
    m = col.models.new(name); m["type"] = int(cloze)
    for f in ("F", "G"): col.models.add_field(m, col.models.new_field(f))
    for t, f in tmpls:
        tt = col.models.new_template(t); tt["qfmt"] = ("{{cloze:F}}" if cloze else f + " {{" + f + "}}"); tt["afmt"] = "{{cloze:F}}" if cloze else "a"; col.models.add_template(m, tt)
    col.models.add_dict(m)
_nt("Two sided", [("A", "F"), ("B", "G")]); _nt("Turned", [("B", "F"), ("A", "G")]); _nt("Only B", [("B", "G")])
_nt("Only Z", [("Z", "F")]); _nt("Gaps", [("C", "F")], cloze=True)
for _src, _dst, _gone in (("Two sided", "Only B", 1), ("Two sided", "Only Z", 1), ("Two sided", "Turned", 0), ("Two sided", "Gaps", 0),
                          ("Gaps", "Only Z", 2), ("Gaps", "Two sided", 1)):
    _x = col.new_note(col.models.by_name(_src)); _x["F"] = "{{c1::a}} {{c2::b}} {{c3::c}}"; _x["G"] = "g"; col.add_note(_x, 1)
    _was = set(_x.card_ids()); answers.append(True)
    _r = __import__("json").loads(result_text(call_as("Claude", "change_note_type", {"note_ids": [_x.id], "new_note_type": _dst, "confirm_full_sync": True})))
    _lost = len(_was - set(col.get_note(_x.id).card_ids())); _d = asked[-1]["details"]
    check(f"{_src} -> {_dst}: the prompt and the reply name the {_gone} deleted card(s)", _lost == _gone == _r.get("cards_deleted")
          and ((f"{_gone} card{'s' * (_gone > 1)} would be deleted" in _d) if _gone else "deleted" not in _d))
_x = col.new_note(col.models.by_name("Two sided")); _x["F"] = "f"; _x["G"] = "g"; col.add_note(_x, 1); answers.append(True)
_b = next(c.id for c in _x.cards() if c.template()["name"] == "B")
call_as("Claude", "change_note_type", {"note_ids": [_x.id], "new_note_type": "Turned", "confirm_full_sync": True})
check("cards go to the template of the same name, as the description says (it said by position)", col.get_card(_b).template()["name"] == "B"
      and "same name" in tools.TOOLS["change_note_type"].description)

print("== a deck named twice is one deck in the prompt")
answers.clear(); note("twice", "Twice"); _td = col.decks.id_for_name("Twice")
call_as("Claude", "delete_decks", {"decks": ["Twice", "twice", str(_td)]})
check("delete_decks [Twice, twice, its id] asks about 1 deck, named once (it said 3 decks)",
      asked[-1]["title"] == "delete 1 deck and the 1 card in them" and asked[-1]["details"].count("Twice") == 1)

print("== update_note_type: a card type renamed and removed in one call")
answers.clear()
_nt("Renamed away", [("One", "F"), ("Two", "G")])
for _i in range(3):
    _x = col.new_note(col.models.by_name("Renamed away")); _x["F"] = f"f{_i}"; _x["G"] = "g" if _i == 0 else ""; col.add_note(_x, 1)
_x = col.models.by_name("Renamed away")["id"]
for _tpl, _rm, _n, _why in (([{"name": "One", "new_name": "New"}], "New", 3, "by its new name (it said 0 cards)"),
                            ([{"name": "One", "new_name": "Old one"}, {"name": "Two", "new_name": "One"}], "One", 1, "whose name another card type had (it said that one's 3 cards)"),
                            ([{"name": "Extra", "front": "x {{F}}", "back": "b"}], "Extra", 0, "added in the same call (no cards yet)"),
                            ([], "Two", 1, "that isn't renamed")):
    _count = lambda: col.db.scalar("select count() from cards c join notes n on n.id = c.nid where n.mid = ?", _x)
    _b = _count(); answers.append(True)
    call_as("Claude", "update_note_type", {"name": "Renamed away", "templates": _tpl, "remove_templates": [_rm], "confirm_full_sync": True})
    check(f"the prompt counts the cards deleted with a card type {_why}", _b - _count() == _n and f"deleting {_n} card" in asked[-1]["details"])
    if _b != _count(): col.undo()

print("== update_note_type: the sort field given as its index")
answers.clear(); _nt("Sorted", [("A", "F")])
_sort = lambda v, yes: (answers.append(yes), call_as("Claude", "update_note_type", {"name": "Sorted", "sort_field": v, "confirm_full_sync": True}), answers.clear())[1]
_sort("G", True); _n = len(asked)
_sort(0, False)
check("sort_field 0 (the first field) asks first (it was changed without asking)", len(asked) == _n + 1 and 'sort by "F"' in asked[-1]["details"])
check("... and a No leaves the sort field alone", col.models.by_name("Sorted")["sortf"] == 1)
_sort(0, True)
check("... and a Yes changes it", col.models.by_name("Sorted")["sortf"] == 0)
_sort(1, False)
check("an index is shown as the field's name (it said sort by \"1\")", 'sort by "G"' in asked[-1]["details"])

print("== update_note_type: card types that trade names in one call")
answers.clear()
def _trade(templates, **kw):
    _nt("Trade", [("One", "F"), ("Two", "G")]); m = col.models.by_name("Trade")
    x = col.new_note(m); x["F"] = "f"; x["G"] = "g"; col.add_note(x, 1); y = col.new_note(m); y["F"] = "only one"; col.add_note(y, 1)
    answers.append(True); r = call_as("Claude", "update_note_type", {"name": "Trade", "templates": templates, "confirm_full_sync": True, **kw}); answers.clear()
    out = [(t["name"], t["qfmt"]) for t in col.models.by_name("Trade")["tmpls"]]; left = col.db.scalar("select count() from cards where nid in (?, ?)", x.id, y.id)
    col.models.remove(m["id"]); return out, left, asked[-1]["details"]
_swap = [{"name": "One", "new_name": "Two"}, {"name": "Two", "new_name": "One"}]
check("One and Two swap names (nothing changed, though it reported success)", _trade(_swap)[0] == [("Two", "F {{F}}"), ("One", "G {{G}}")])
check("... whichever entry comes first", _trade(_swap[::-1])[0] == [("Two", "F {{F}}"), ("One", "G {{G}}")])
check("a chain One -> Two -> Three renames both", _trade([_swap[0], {"name": "Two", "new_name": "Three"}])[0] == [("Two", "F {{F}}"), ("Three", "G {{G}}")])
check("a second entry's new front goes to the card type that had the name", _trade([_swap[0], {**_swap[1], "front": "new {{G}}"}])[0] == [("Two", "F {{F}}"), ("One", "new {{G}}")])
_o, _l, _d = _trade(_swap[:1], remove_templates=["Two"])
check("One takes the name of the removed Two: Two's 1 card goes, not One's 2, and the prompt says so", (_o, _l) == ([("Two", "F {{F}}")], 2) and "deleting 1 card" in _d)
check("an entry for a card type by its new name still edits it", _trade([{"name": "One", "new_name": "New"}, {"name": "New", "front": "z {{F}}"}])[0][0] == ("New", "z {{F}}"))

print("== another call changes things while the question is on screen")
answers.clear()
def _meanwhile(name, args, do):
    """Ask, let another app's call run while the prompt is open, then click Allow."""
    def prompt(app, title, details, can_undo):
        asked.append({"title": title, "details": details}); tools.ask_change = ask
        assert not call_as("ChatGPT", *do)["result"]["isError"]
        return True
    tools.ask_change = prompt
    try: return call_as("Claude", name, args)["result"]
    finally: tools.ask_change = ask
_junk = [note(f"junk {i}", "Junk") for i in range(3)]; _late = note("precious", "Kept")
for _j in _junk: _j.tags = ["junk"]; col.update_note(_j)
_r = _meanwhile("delete_notes", {"query": "tag:junk"}, ("add_tags", {"note_ids": [_late.id], "tags": ["junk"]}))
check("a note tagged meanwhile isn't deleted: the person said yes to 3 (it deleted 4)", asked[-1]["title"].startswith("delete 3 notes")
      and '"deleted_notes": 3' in _r["content"][0]["text"] and col.find_notes(f"nid:{_late.id}"))
_junk = [note(f"more {i}", "Junk") for i in range(3)]; _late = note("precious too", "Kept")
_r = _meanwhile("delete_decks", {"decks": ["Junk"]}, ("cards_move", {"card_ids": [_late.cards()[0].id], "deck": "Junk"}))
check("a deck that got another card meanwhile isn't deleted", _r["isError"] and "changed while Anki was asking" in _r["content"][0]["text"]
      and col.decks.id_for_name("Junk") and len(col.find_cards("deck:Junk")) == 4)
check("... and the other call's change is still the one to undo", col.undo_status().undo == "AI assistant: cards_move")
answers.append(True); _r = call_as("Claude", "delete_decks", {"decks": ["Junk"]})
check("... asked again, it says 4 cards and deletes them", asked[-1]["title"] == "delete 1 deck and the 4 cards in them" and not col.decks.id_for_name("Junk"))
_nt("Used later", [("A", "F")])
_r = _meanwhile("delete_note_type", {"name": "Used later", "confirm_full_sync": True},
                ("add_notes", {"notes": [{"note_type": "Used later", "fields": {"F": "new"}}]}))
check("a note type that got its first note meanwhile isn't deleted (the prompt said 0 notes)", _r["isError"] and col.models.by_name("Used later") is not None)
_late = note("goes away", "Kept")
_r = _meanwhile("delete_decks", {"decks": ["Kept"]}, ("rename_deck", {"deck": "Kept", "new_name": "Renamed"}))
check("a deck renamed meanwhile: refused, nothing deleted", _r["isError"] and "Nothing was changed" in _r["content"][0]["text"] and col.find_notes(f"nid:{_late.id}"))
_r = _meanwhile("delete_decks", {"decks": ["Renamed"]}, ("add_tags", {"note_ids": [_late.id], "tags": ["elsewhere"]}))
check("a change that doesn't touch what was asked about doesn't get in the way", not _r["isError"] and not col.decks.id_for_name("Renamed"))

# The same words for other cards: one card leaves the deck and another arrives while the question is on screen.
_out, _in = note("goes", "Swap"), note("arrives", "Elsewhere")
def _swap(name, args, *steps):
    def prompt(app, title, details, can_undo):
        asked.append({"title": title, "details": details}); tools.ask_change = lambda *a: True
        for s in steps: assert not call_as("ChatGPT", *s)["result"]["isError"]
        return True
    tools.ask_change = prompt
    try: return call_as("Claude", name, args)["result"]
    finally: tools.ask_change = ask
_r = _swap("delete_decks", {"decks": ["Swap"]}, ("cards_move", {"card_ids": [_out.cards()[0].id], "deck": "Elsewhere"}),
           ("cards_move", {"card_ids": [_in.cards()[0].id], "deck": "Swap"}))
check("a deck with another card in it than when Anki asked isn't deleted (still 1 card: it was)", _r["isError"] and "changed while Anki was asking" in _r["content"][0]["text"]
      and col.find_notes(f"nid:{_in.id}"))
call_as("Claude", "create_note_type", {"name": "Two cards", "fields": ["P", "Q"], "templates": [{"name": "One", "front": "{{P}}", "back": "x"}, {"name": "Two", "front": "{{Q}}", "back": "x"}]})
_r = _swap("update_note_type", {"name": "Two cards", "remove_templates": ["Two"], "confirm_full_sync": True},
           ("update_note_type", {"name": "Two cards", "templates": [{"name": "One", "new_name": "Two"}, {"name": "Two", "new_name": "One"}]}))
check("a card type whose name went to another one meanwhile isn't removed", _r["isError"] and [t["qfmt"] for t in col.models.by_name("Two cards")["tmpls"]] == ["{{P}}", "{{Q}}"])
call_as("Claude", "create_note_type", {"name": "Swap from", "fields": ["F", "Keep", "Drop"], "templates": [{"name": "One", "front": "{{F}}", "back": "x"}]})
call_as("Claude", "create_note_type", {"name": "Swap to", "fields": ["F", "Keep"], "templates": [{"name": "One", "front": "{{F}}", "back": "x"}]})
_s = note("swapped", nt="Swap from"); _s["Keep"], _s["Drop"] = "precious", "junk"; col.update_note(_s)
_ren = lambda a, b: ("note_type_fields", {"name": "Swap from", "rename": {a: b}, "confirm_full_sync": True})
_r = _swap("change_note_type", {"note_ids": [_s.id], "new_note_type": "Swap to", "confirm_full_sync": True}, _ren("Keep", "tmp"), _ren("Drop", "Keep"), _ren("tmp", "Drop"))
check("change_note_type: a field whose name went to another one meanwhile isn't emptied", _r["isError"] and "precious" in col.get_note(_s.id).fields)
_r = _swap("update_note_type", {"name": "Basic", "css": ".card{color:blue}"}, ("add_notes", {"notes": [{"fields": {"Front": "meanwhile"}, "note_type": "Basic", "deck": "Default"}]}))
check("a note added meanwhile doesn't get in the way of a styling change", not _r["isError"] and "blue" in col.models.by_name("Basic")["css"])

print(f"\n{ok} passed, {fail} failed")
col.close()
sys.exit(1 if fail else 0)
