exec(open(__file__.replace("test_edge.py", "test_safety.py")).read().split('print("== raw access")')[0])
"""Edge cases and safety checks: dispatch, JSON-RPC, HTTP auth, SQL, FSRS, targets, media, schema changes."""
import base64, http.client, json, re, socket, threading, requests
from http.server import ThreadingHTTPServer

def raises(fn):
    """Passes when fn raises anything (for errors that come from Anki's backend, whose text may change)."""
    try:
        fn()
    except Exception:
        return True
    raise AssertionError("expected an error")
def mk(front, back="b", deck=1, nt="Basic", tags=()):
    note = col.new_note(col.models.by_name(nt)); note[list(note.keys())[0]] = front
    if len(note.keys()) > 1: note[list(note.keys())[1]] = back
    note.tags = list(tags); col.add_note(note, deck); return note
n_count = lambda: col.db.scalar("select count() from notes")
col.decks.id("Other"); e1 = mk("edge one", tags=["edge"]); e2 = mk("edge two", tags=["edge"]); e1c = e1.cards()[0].id

print("== dispatch")
check("unknown tool refused", lambda: call("nope", {}), "Unknown tool")
check("empty tool name refused", lambda: call("", {}), "Unknown tool")
check("tool names are case-sensitive", lambda: call("COUNT", {"query": ""}), "Unknown tool")
mw.col = None
check("no open profile refused", lambda: call("count", {"query": ""}), "No Anki profile")
mw.col = col
mw.visible = False
check("hidden window blocks writes too", lambda: call("add_tags", {"note_ids": [e1.id], "tags": ["x"]}), "not open")
cfg["enable_raw_access"] = True
check("hidden window blocks raw tools even when enabled", lambda: call("run_python", {"code": "1"}), "not open")
cfg["enable_raw_access"] = False
mw.visible = True
check("missing required argument raises", lambda: raises(lambda: call("count", {})))
call("add_tags", {"note_ids": [e1.id], "tags": ["undo_me"]})
check("each write is one named undo step", lambda: (col.undo_status().undo == "AI assistant: add_tags") or 1/0)
call("undo", {})
check("undo reverts that tool call", lambda: ("undo_me" not in col.get_note(e1.id).tags) or 1/0)

print("== raw access config is strict")
for val in (1, "true", None, [True], {"on": True}):
    cfg["enable_raw_access"] = val
    check(f"enable_raw_access={val!r} keeps run_python off", lambda: call("run_python", {"code": "1"}), "disabled")
cfg["enable_raw_access"] = False
mw.addonManager = types.SimpleNamespace(getConfig=lambda k: None)
check("missing config -> raw access off", lambda: call("sql_execute", {"sql": "delete from notes"}), "disabled")
check("missing config -> no edit restriction", lambda: (tools.edit_allowlist() is None) or 1/0)
mw.addonManager = types.SimpleNamespace(getConfig=lambda k: dict(cfg))

print("== sql_query edge cases")
q = lambda sql, **kw: call("sql_query", {"sql": sql, **kw})
check("mixed case + whitespace + trailing ';' accepted", lambda: q("  SeLeCt 1 ;  ")["rows"] == [[1]] or 1/0)
check("comment before DELETE refused", lambda: q("/* hi */ delete from notes"), "one SELECT")
check("'selectx' prefix refused", lambda: q("selectx from notes"), "one SELECT")
check("ATTACH refused", lambda: q("attach database '/tmp/x.db' as x"), "one SELECT")
check("PRAGMA refused", lambda: q("pragma query_only = off"), "one SELECT")
check("semicolon inside a literal refused (conservative)", lambda: q("select ';'"), "one SELECT")
check("WITH ... INSERT refused by SQLite", lambda: q("with x as (select 1) insert into tags values ('t', 0, 0, 0)"), "syntax error")
check("WITH ... UPDATE refused by SQLite", lambda: q("with x as (select 1) update notes set flds = 'x'"), "syntax error")
check("closing the subquery early can't add a write", lambda: q("with x as (select 1) select * from x) delete from notes --"), "syntax error")
check("WITH queries still work", lambda: q("with recursive c(n) as (select 1 union all select n + 1 from c where n < 3) select n from c")["rows"] == [[1], [2], [3]] or 1/0)
check("query_only switched off after a query", lambda: (col.db.scalar("pragma query_only") == 0) or 1/0)
call("add_tags", {"note_ids": [e1.id], "tags": ["undo_survives_sql"]})
q("select count() from notes")
check("sql_query SELECT keeps Anki's undo history", lambda: (col.undo_status().undo == "AI assistant: add_tags") or 1/0)
q("with x as (select 1) select * from x")
check("sql_query WITH keeps Anki's undo history", lambda: (col.undo_status().undo == "AI assistant: add_tags") or 1/0)
call("undo", {})
raises(lambda: q("select * from no_such_table"))
check("query_only switched off after a failing query", lambda: (col.db.scalar("pragma query_only") == 0) or 1/0)
check("placeholders work", lambda: q("select ? + ?", args=[2, 3])["rows"] == [[5]] or 1/0)
r = q("select id from notes", limit=1)
check("limit trims rows, row_count is the full count", lambda: (len(r["rows"]) == 1 and r["row_count"] == n_count()) or 1/0)
check("limit 0 returns all rows", lambda: len(q("select id from notes", limit=0)["rows"]) == n_count() or 1/0)
check("notes table unharmed", lambda: (n_count() >= 3) or 1/0)

print("== FSRS stays read-only")
uo = lambda changes: call("update_deck_options", {"deck": "Default", "changes": changes})
check("case-insensitive key match", lambda: uo({"DesiredRetention": 0.7}), "read-only")
check("deeply nested key refused", lambda: uo({"a": {"b": {"c": {"fsrsWeights": [1]}}}}), "read-only")
check("ignoreRevlogsBeforeDate refused", lambda: uo({"ignoreRevlogsBeforeDate": "2020-01-01"}), "read-only")
check("historicalRetention refused", lambda: uo({"historicalRetention": 0.5}), "read-only")
before = col.decks.config_dict_for_deck_id(1)["new"]["perDay"]
check("mixed allowed + FSRS change refused as a whole", lambda: uo({"new": {"perDay": 77}, "desiredRetention": 0.5}), "read-only")
check("allowed part not applied when refused", lambda: (col.decks.config_dict_for_deck_id(1)["new"]["perDay"] == before) or 1/0)
flags_before = col.get_card(e1c).flags
check("cards_edit mixed flags + memory_state refused", lambda: call("cards_edit", {"card_ids": [e1c], "set": {"flags": 3, "memory_state": None}}), "read-only")
check("card unchanged after refused cards_edit", lambda: (col.get_card(e1c).flags == flags_before) or 1/0)
check("cards_edit unknown attribute refused", lambda: call("cards_edit", {"card_ids": [e1c], "set": {"bogus": 1}}), "no attribute")
check("cards_edit FSRS via query target refused", lambda: call("cards_edit", {"query": "tag:edge", "set": {"memory_state": None}}), "read-only")
check("set_deck_preset unknown deck refused", lambda: call("set_deck_preset", {"decks": ["Nope"], "preset": "X"}), "Deck not found")

print("== targets never default to the whole collection")
total = n_count()
check("delete_notes with nothing refused", lambda: call("delete_notes", {}), "Pass note_ids")
check("delete_notes with empty query refused", lambda: call("delete_notes", {"query": ""}), "Pass note_ids")
check("delete_notes with [] ids and empty query refused", lambda: call("delete_notes", {"note_ids": [], "query": ""}), "Pass note_ids")
check("notes intact", lambda: (n_count() == total) or 1/0)
check("cards_suspend with nothing refused", lambda: call("cards_suspend", {}), "Pass card_ids")
check("cards_forget with empty query refused", lambda: call("cards_forget", {"query": ""}), "Pass card_ids")
check("find_replace with no targets refused", lambda: call("find_replace", {"search": "a", "replacement": "b"}), "Pass note_ids")
check("add_tags with no targets refused", lambda: call("add_tags", {"tags": ["x"]}), "Pass note_ids")
check("card_ids win over query", lambda: call("cards_flag", {"card_ids": [e1c], "query": "deck:*", "flag": 2})["cards"] == 1 or 1/0)
check("non-numeric note id refused", lambda: raises(lambda: call("delete_notes", {"note_ids": ["1 or 1=1"]})))
check("review_history rejects SQL in card ids", lambda: raises(lambda: call("review_history", {"card_ids": ["1) or (1=1"]})))
check("notes still intact", lambda: (n_count() == total) or 1/0)
_gh = mk("ghost card"); _ghc = _gh.cards()[0].id; col.remove_notes([_gh.id])
check("cards_move with an unknown card id refused", lambda: call("cards_move", {"card_ids": [e1c, _ghc], "deck": "Other"}), "Card not found")
check("known card not moved by the refused call", lambda: (col.get_card(e1c).did == 1) or 1/0)
check("cards_flag with an unknown card id refused", lambda: call("cards_flag", {"card_ids": [e1c, _ghc], "flag": 1}), "Card not found")
check("unsuspend of an unknown card id: clear error, not a corrupt-database one", lambda: call("cards_suspend", {"card_ids": [_ghc], "suspend": False}), "Card not found")
check("cards_edit of an unknown card id: clear error", lambda: call("cards_edit", {"card_ids": [_ghc], "set": {"flags": 0}}), "Card not found")
check("delete_notes with an unknown note id refused", lambda: call("delete_notes", {"note_ids": [e2.id, _gh.id]}), "Note not found")
check("known note not deleted by the refused call", lambda: (n_count() == total) or 1/0)
check("add_tags with an unknown note id refused", lambda: call("add_tags", {"note_ids": [e1.id, _gh.id], "tags": ["x"]}), "Note not found")
check("change_note_type with an unknown note id: clear error", lambda: call("change_note_type", {"note_ids": [_gh.id], "new_note_type": "Basic", "confirm_full_sync": True}), "Note not found")
check("a card id given twice counts once", lambda: call("cards_flag", {"card_ids": [e1c, str(e1c)], "flag": 0})["cards"] == 1 or 1/0)

print("== decks")
check("empty deck name refused", lambda: call("get_deck_options", {"deck": ""}), "required")
check("missing deck refused", lambda: call("get_deck_options", {"deck": None}), "required")
check("unknown numeric deck id not found", lambda: call("get_deck_options", {"deck": "987654321"}), "Deck not found")
check("delete_decks unknown deck refused", lambda: call("delete_decks", {"decks": ["Default", "No Such Deck"]}), "Deck not found")
check("Default deck survives a refused delete", lambda: (col.decks.id_for_name("Default") == 1) or 1/0)
check("rename_deck unknown deck refused", lambda: call("rename_deck", {"deck": "Ghost", "new_name": "X"}), "Deck not found")
cur = col.decks.get_current_id()
call("get_due_cards", {"deck": "Other"})
check("get_due_cards restores the current deck", lambda: (col.decks.get_current_id() == cur) or 1/0)
call("add_tags", {"note_ids": [e1.id], "tags": ["undo_survives_due"]})
call("get_due_cards", {"deck": "Other"})
check("get_due_cards for another deck keeps the last write as the undo step", lambda: (col.undo_status().undo == "AI assistant: add_tags") or 1/0)
call("undo", {})
check("undo after get_due_cards reverts the write and keeps the deck", lambda: ("undo_survives_due" not in col.get_note(e1.id).tags and col.decks.get_current_id() == cur) or 1/0)
raises(lambda: call("get_due_cards", {"deck": "Ghost"}))
check("current deck unchanged after unknown deck", lambda: (col.decks.get_current_id() == cur) or 1/0)
check("create_deck is idempotent", lambda: call("create_deck", {"name": "A::B"})["deck_id"] == call("create_deck", {"name": "A::B"})["deck_id"] or 1/0)
check("create_deck on a case twin reports the existing deck's real name", lambda: call("create_deck", {"name": "a::b"})["name"] == "A::B" or 1/0)
check("filtered_deck named like a normal deck gets a clear error", lambda: call("filtered_deck", {"name": "other", "search": "deck:Other"}), "is a normal deck")
check("list_decks glob filter is case-insensitive", lambda: [d["name"] for d in call("list_decks", {"filter": "a::*"})] == ["A::B"] or 1/0)

print("== notes")
an = lambda notes, **kw: call("add_notes", {"notes": notes, **kw})
check("unknown note type -> per-note error", lambda: an([{"note_type": "Nope", "fields": {"Front": "x"}}])["added"] == 0 or 1/0)
check("unknown field -> per-note error", lambda: "not in note type" in an([{"fields": {"Bogus": "x"}}])["results"][0]["error"] or 1/0)
check("empty first field refused", lambda: "empty" in an([{"fields": {"Front": ""}}])["results"][0]["error"] or 1/0)
check("duplicate refused by default", lambda: "Duplicate" in an([{"fields": {"Front": "edge one"}}])["results"][0]["error"] or 1/0)
check("duplicate added with allow_duplicates", lambda: an([{"fields": {"Front": "edge one"}}], allow_duplicates=True)["added"] == 1 or 1/0)
check("one bad note doesn't block the good one", lambda: an([{"fields": {"Bogus": "x"}}, {"fields": {"Front": "good one"}}])["added"] == 1 or 1/0)
r = an([{"deck": "Edge::New", "fields": {"Front": "deck made"}}])
check("missing deck is created", lambda: (col.decks.id_for_name("Edge::New") is not None and r["added"] == 1) or 1/0)
r = an([{"fields": {"Front": "Ünïcødé 🧠 中文 <script>alert(1)</script>"}}])
check("unicode and HTML stored verbatim", lambda: col.get_note(r["results"][0]["note_id"])["Front"].startswith("Ünïcødé 🧠 中文 <script>") or 1/0)
check("update of missing note refused", lambda: call("update_notes", {"updates": [{"note_id": 1, "fields": {"Front": "x"}}]}), "Note not found")
check("bad second update blocks the first", lambda: call("update_notes", {"updates": [{"note_id": e1.id, "fields": {"Front": "CHANGED"}}, {"note_id": e2.id, "fields": {"Nope": "x"}}]}), "has no field")
check("first note unchanged", lambda: (col.get_note(e1.id)["Front"] == "edge one") or 1/0)
call("update_notes", {"updates": [{"note_id": e2.id, "tags": ["a", "b"], "add_tags": ["c"], "remove_tags": ["a"]}]})
check("tags replace, add and remove", lambda: (sorted(col.get_note(e2.id).tags) == ["b", "c"]) or 1/0)
call("update_notes", {"updates": [{"note_id": e2.id, "tags": "exam bio", "add_tags": "new", "remove_tags": "bio"}]})
check("update_notes tags given as a string are words, not letters", lambda: (sorted(col.get_note(e2.id).tags) == ["exam", "new"]) or 1/0)
_st = an([{"fields": {"Front": "string tags"}, "tags": "exam"}])["results"][0]["note_id"]
check("add_notes tags given as a string are words, not letters", lambda: (col.get_note(_st).tags == ["exam"]) or 1/0)
call("update_notes", {"updates": [{"note_id": e2.id, "tags": ["b", "c"]}]})
check("get_notes unknown id refused", lambda: call("get_notes", {"note_ids": [123]}), "Note not found")
check("get_notes non-numeric id refused", lambda: call("get_notes", {"note_ids": ["abc"]}), "Note not found")
check("get_cards unknown id refused", lambda: call("get_cards", {"card_ids": [123]}), "Card not found")
check("search_notes offset past the end is empty", lambda: call("search_notes", {"query": "", "offset": 10_000})["returned"] == 0 or 1/0)
check("search_notes limit 0 returns all", lambda: call("search_notes", {"query": "", "limit": 0})["returned"] == n_count() or 1/0)
check("invalid search syntax raises", lambda: raises(lambda: call("search_notes", {"query": 'deck:"unterminated'})))
raises(lambda: call("search_cards", {"query": "", "order": "c.id; drop table notes"}))
check("order-by injection can't drop tables", lambda: (col.db.scalar("select count() from notes") > 0) or 1/0)
sc_order = lambda o: [c["note_id"] for c in call("search_cards", {"query": f"nid:{e1.id},{e2.id}", "order": o, "limit": 0})["cards"]]
by_sfld = sorted([e1.id, e2.id], key=lambda nid: col.get_note(nid).fields[0])
check("search_cards order 'n.sfld' sorts by sort field", lambda: sc_order("n.sfld") == by_sfld or 1/0)
check("search_cards order 'n.sfld desc' reverses it", lambda: sc_order("n.sfld desc") == by_sfld[::-1] or 1/0)
check("search_cards order 'c.ivl desc' (documented example) works", lambda: len(sc_order("c.ivl desc")) == 2 or 1/0)
check("search_cards order with a leading 'order by' works", lambda: sc_order("ORDER BY n.sfld desc") == by_sfld[::-1] or 1/0)

print("== limit 0 = all, unbury/unsuspend leave the other state alone")
bulk = [mk(f"bulk {i}", tags=["bulk"]) for i in range(55)]
check("search_notes limit 0 returns all (documented)", lambda: call("search_notes", {"query": "tag:bulk", "limit": 0})["returned"] == 55 or 1/0)
check("search_cards limit 0 returns all (documented)", lambda: call("search_cards", {"query": "tag:bulk", "limit": 0})["returned"] == 55 or 1/0)
check("search_notes default limit is 50", lambda: call("search_notes", {"query": "tag:bulk"})["returned"] == 50 or 1/0)
check("negative offset counts as 0 (search_cards)", lambda: call("search_cards", {"query": "tag:bulk", "offset": -1, "limit": 0})["returned"] == 55 or 1/0)
check("negative offset counts as 0 (search_notes)", lambda: call("search_notes", {"query": "tag:bulk", "offset": -3, "limit": 2})["returned"] == 2 or 1/0)
_m = call("store_media", {"filename": "real.txt", "data_base64": "aGk="})["filename"]
_r = call("delete_media", {"filenames": [_m, "never-existed.txt"]})
check("delete_media counts only files that existed", lambda: _r["trashed"] == 1 and _r["not_found"] == ["never-existed.txt"] or 1/0)
_m = call("store_media", {"filename": "twice.txt", "data_base64": "aGk="})["filename"]
open(os.path.join(tmp, "profile", "outside.txt"), "w").write("x")
_r = call("delete_media", {"filenames": [_m, _m, "../outside.txt"]})
check("delete_media counts a file named twice once, and a ../ path as not found", lambda: _r["trashed"] == 1 and _r["not_found"] == ["../outside.txt"] or 1/0)
check("file outside the media folder untouched", lambda: os.path.exists(os.path.join(tmp, "profile", "outside.txt")) or 1/0)
import unicodedata
_nfd = unicodedata.normalize("NFD", "café.txt")
call("store_media", {"filename": _nfd, "data_base64": "aGk="})
check("get_media finds a file by the decomposed (NFD) name it was stored with", lambda: call("get_media", {"filename": _nfd})["data_base64"] == "aGk=" or 1/0)
check("delete_media trashes it by that name too", lambda: call("delete_media", {"filenames": [_nfd]})["trashed"] == 1 or 1/0)
bc = bulk[0].cards()[0].id
call("cards_suspend", {"card_ids": [bc]})
call("cards_bury", {"card_ids": [bc], "bury": False})
check("unbury does not unsuspend", lambda: col.get_card(bc).queue == -1 or 1/0)
call("cards_suspend", {"card_ids": [bc], "suspend": False}); call("cards_bury", {"card_ids": [bc]})
call("cards_suspend", {"card_ids": [bc], "suspend": False})
check("unsuspend does not unbury", lambda: col.get_card(bc).queue == -3 or 1/0)
call("cards_bury", {"card_ids": [bc], "bury": False})
check("unbury releases a buried card", lambda: col.get_card(bc).queue == 0 or 1/0)

print("== schema changes need confirm_full_sync=true exactly")
for val in (None, "yes", 1, "true"):
    kw = {} if val is None else {"confirm_full_sync": val}
    check(f"delete_note_type confirm={val!r} refused", lambda: call("delete_note_type", {"name": "Basic", **kw}), "full sync")
check("Basic note type still there", lambda: (col.models.by_name("Basic") is not None) or 1/0)
check("change_note_type unconfirmed refused", lambda: call("change_note_type", {"note_ids": [e1.id], "new_note_type": "Cloze"}), "full sync")
_cz = mk("{{c1::mixed}} cloze", "extra", nt="Cloze")
check("change_note_type refuses notes of different types", lambda: call("change_note_type", {"note_ids": [e1.id, _cz.id], "new_note_type": "Basic (type in the answer)", "confirm_full_sync": True}), "different note types")
check("mixed-type notes left unchanged", lambda: (col.get_note(_cz.id).note_type()["name"], col.get_note(e1.id).note_type()["name"]) == ("Cloze", "Basic") or 1/0)
col.remove_notes([_cz.id])
check("note_type_fields unconfirmed refused", lambda: call("note_type_fields", {"name": "Basic", "add": ["X"]}), "full sync")
check("field not added", lambda: ("X" not in col.models.field_names(col.models.by_name("Basic"))) or 1/0)
check("adding a template unconfirmed refused", lambda: call("update_note_type", {"name": "Basic", "templates": [{"name": "New", "front": "{{Back}}", "back": "x"}]}), "full sync")
check("removing a template unconfirmed refused", lambda: call("update_note_type", {"name": "Basic", "remove_templates": ["Card 1"]}), "full sync")
check("CSS edit needs no confirmation", lambda: call("update_note_type", {"name": "Basic", "css": ".card{color:red}"}))
_ren = lambda front: {"name": "Basic", "templates": [{"name": "Card 1", "new_name": "Front Side", "front": front}], "confirm_full_sync": True}
check("template rename works", lambda: call("update_note_type", _ren("{{Front}}"))["templates"] == ["Front Side"] or 1/0)
check("repeating the rename is refused, not turned into a new template", lambda: call("update_note_type", _ren("{{Front}} {{Back}}")), "No template named Card 1")
check("still one template after the repeated rename", lambda: [t["name"] for t in col.models.by_name("Basic")["tmpls"]] == ["Front Side"] or 1/0)
call("update_note_type", {"name": "Basic", "templates": [{"name": "Front Side", "new_name": "Card 1"}]})
check("template name in other case edits that template without confirmation", lambda: call("update_note_type", {"name": "Basic", "templates": [{"name": "card 1", "back": "{{FrontSide}}<hr id=answer>{{Back}}!"}]})["templates"] == ["Card 1"] or 1/0)
check("the edit reached Card 1", lambda: col.models.by_name("Basic")["tmpls"][0]["afmt"].endswith("{{Back}}!") or 1/0)
check("unknown sort_field: clear error", lambda: call("update_note_type", {"name": "Basic", "sort_field": "back"}), "No field named back")
check("refused field change (rename + unknown remove)", lambda: call("note_type_fields", {"name": "Basic", "rename": {"Back": "Answer"}, "remove": ["Ghost"], "confirm_full_sync": True}), "No field named Ghost")
check("refused note type change (rename + unknown template)", lambda: call("update_note_type", {"name": "Basic", "new_name": "Renamed", "remove_templates": ["Ghost"], "confirm_full_sync": True}), "No template named Ghost")
call("update_note_type", {"name": "Basic", "css": ".card{color:blue}"})
col.models._clear_cache()
check("a later edit doesn't save the refused changes", lambda: (col.models.by_name("Basic") is not None and col.models.field_names(col.models.by_name("Basic")) == ["Front", "Back"]) or 1/0)
check("delete unknown note type -> not found", lambda: call("delete_note_type", {"name": "Ghost", "confirm_full_sync": True}), "Note type not found")
check("remove unknown field -> clear error", lambda: call("note_type_fields", {"name": "Basic", "remove": ["Ghost"], "confirm_full_sync": True}), "No field named")
check("create_note_type works", lambda: call("create_note_type", {"name": "EdgeNT", "fields": ["Q", "A"], "templates": [{"name": "C1", "front": "{{Q}}", "back": "{{A}}"}]}))
_twin = call("create_note_type", {"name": "EdgeNT", "fields": ["Q", "A"], "templates": [{"name": "C1", "front": "{{Q}}", "back": "{{A}}"}]})
check("create_note_type with a taken name reports the name Anki gave it", lambda: _twin["name"] == col.models.get(_twin["id"])["name"] != "EdgeNT" or 1/0)
check("get_note_type returns templates", lambda: call("get_note_type", {"name": "EdgeNT"})["templates"][0]["front"] == "{{Q}}" or 1/0)

print("== cards")
for bad in (0, 5, -1):
    check(f"answer_card rating {bad} refused", lambda: call("answer_card", {"card_id": e1c, "rating": bad}), "rating must be 1-4")
check("answer_card unknown card refused", lambda: call("answer_card", {"card_id": 1, "rating": 3}), "Card not found")
check("cards_set_due bad spec raises", lambda: raises(lambda: call("cards_set_due", {"card_ids": [e1c], "days": "abc"})))
call("cards_suspend", {"card_ids": [e1c]})
check("suspend", lambda: (col.get_card(e1c).queue == -1) or 1/0)
call("cards_suspend", {"card_ids": [e1c], "suspend": False})
check("unsuspend", lambda: (col.get_card(e1c).queue != -1) or 1/0)
call("cards_bury", {"card_ids": [e1c]})
check("bury", lambda: (col.get_card(e1c).queue == -3) or 1/0)
call("cards_bury", {"card_ids": [e1c], "bury": False})
check("unbury", lambda: (col.get_card(e1c).queue >= 0) or 1/0)
call("answer_card", {"card_id": e1c, "rating": 3})
check("answer_card writes a review log entry", lambda: len(call("review_history", {"card_ids": [e1c]})) >= 1 or 1/0)
call("cards_forget", {"card_ids": [e1c]})
check("cards_forget resets to new", lambda: (col.get_card(e1c).type == 0) or 1/0)

print("== tags")
call("rename_tag", {"old": "edge", "new": "edgy"})
check("rename_tag renames everywhere", lambda: ("edgy" in col.get_note(e1.id).tags and "edge" not in col.tags.all()) or 1/0)
check("list_tags glob is case-insensitive", lambda: call("list_tags", {"filter": "EDG*"}) == ["edgy"] or 1/0)
check("list_tags with counts", lambda: call("list_tags", {"filter": "edgy", "with_counts": True})[0]["notes"] >= 1 or 1/0)
for t in ("lit_x", "litax", "lit*y", "litbby", "lit\\z", 'lit"q'):
    mk("tag literal " + t, tags=[t])
lit_counts = lambda: {d["tag"]: d["notes"] for d in call("list_tags", {"filter": "lit*", "with_counts": True})}
check("list_tags counts treat _ * \\ \" in tag names literally",
      lambda: lit_counts() == {"lit_x": 1, "litax": 1, "lit*y": 1, "litbby": 1, "lit\\z": 1, 'lit"q': 1} or 1/0)
check("clear_unused_tags runs", lambda: call("clear_unused_tags", {}))

print("== media")
mdir = col.media.dir()
check("get_media can't escape via ../", lambda: call("get_media", {"filename": "../collection.anki2"}), "No media file")
check("get_media ignores absolute paths", lambda: call("get_media", {"filename": "/etc/passwd"}), "No media file")
r = call("store_media", {"filename": "../../escape.png", "data_base64": base64.b64encode(b"x").decode()})
check("store_media keeps traversal names inside media", lambda: ("/" not in r["filename"] and not os.path.exists(os.path.join(tmp, "escape.png"))) or 1/0)
check("store_media without a source refused", lambda: call("store_media", {"filename": "a.png"}), "Pass data_base64")
b64 = lambda data: call("store_media", {"filename": "b64.png", "data_base64": data})
media_bytes = lambda name: open(os.path.join(col.media.dir(), name), "rb").read()
sig = b"\x89PNG\r\n\x1a\n\xfb\xff"; enc = base64.b64encode(sig).decode()
check("invalid base64 characters refused (not stored as empty)", lambda: b64("@@@"), "not valid base64")
check("junk after valid base64 refused", lambda: b64(enc + "!!"), "not valid base64")
check("junk inside base64 refused", lambda: b64(enc[:4] + "#" + enc[4:]), "not valid base64")
check("impossible length refused", lambda: b64("abcde"), "not valid base64")
check("padding only refused", lambda: b64("===="), "empty file")
check("data: URL prefix accepted", lambda: media_bytes(b64("data:image/png;base64," + enc)["filename"]) == sig or 1/0)
check("line-wrapped base64 accepted", lambda: media_bytes(b64(enc[:4] + "\n" + enc[4:] + "\n")["filename"]) == sig or 1/0)
check("URL-safe base64 decoded intact", lambda: media_bytes(b64(base64.urlsafe_b64encode(sig).decode())["filename"]) == sig or 1/0)
check("missing padding accepted", lambda: media_bytes(b64(enc.rstrip("="))["filename"]) == sig or 1/0)
check("store_media missing file refused", lambda: call("store_media", {"filename": "a.png", "path": "/no/such/file.png"}), "No file at")
check("store_media directory refused", lambda: call("store_media", {"filename": "a.png", "path": tmp}), "No file at")
up = os.path.join(os.path.dirname(tmp), os.path.basename(tmp) + "_UP.PNG"); open(up, "wb").write(b"x")
check("upper-case extension allowed", lambda: call("store_media", {"filename": "up.png", "path": up}))
check("add-on folder files refused", lambda: call("store_media", {"filename": "i.png", "path": os.path.join(ADDON, "assets", "icon.png")}), "add-on folders")
check("media folder file refused (inside Anki data)", lambda: call("store_media", {"filename": "c.png", "path": os.path.join(mdir, r["filename"])}), "Anki's data")
sm = lambda url: call("store_media", {"filename": "x.png", "url": url})
check("userinfo trick to localhost refused", lambda: sm("http://example.com@127.0.0.1/x.png"), "private network")
check("IPv6 loopback refused", lambda: sm("http://[::1]/x.png"), "private network")
check("0.0.0.0 refused", lambda: sm("http://0.0.0.0/x.png"), "private network")
check("cloud metadata address refused", lambda: sm("http://169.254.169.254/latest/meta-data"), "private network")
check("decimal-encoded loopback refused", lambda: sm("http://2130706433/x.png"), "private network")
check("localhost name refused", lambda: sm("http://localhost:8767/mcp"), "private network")
check("carrier-grade NAT range refused", lambda: sm("http://100.64.0.1/x.png"), "private network")
check("ftp:// refused", lambda: sm("ftp://example.com/x.png"), "http(s)")
check("URL without host refused", lambda: sm("http:///x.png"), "http(s)")
# Fake DNS + HTTP so redirect and size limits are tested offline.
real_gai, real_get = socket.getaddrinfo, requests.get
socket.getaddrinfo = lambda host, *a, **k: [(2, 1, 6, "", ("127.0.0.1" if host in ("127.0.0.1", "localhost") else "93.184.216.34", 80))]
class Resp:
    def __init__(self, loc=None, size=1): self.is_redirect, self.headers, self.raw = bool(loc), {"Location": loc}, types.SimpleNamespace(read=lambda n, decode_content=True: b"x" * min(size, n))
    def raise_for_status(self): pass
requests.get = lambda url, **k: Resp(loc="http://127.0.0.1/secret")
check("redirect to localhost refused", lambda: sm("http://public.example/x.png"), "private network")
requests.get = lambda url, **k: Resp(loc="http://public.example/again")
check("redirect loop stops", lambda: sm("http://public.example/x.png"), "Too many redirects")
tools.MAX_MEDIA_BYTES, real_max = 10, tools.MAX_MEDIA_BYTES
requests.get = lambda url, **k: Resp(size=11)
check("oversized download refused", lambda: sm("http://public.example/x.png"), "larger than")
requests.get = lambda url, **k: Resp(size=10)
check("download at the size limit accepted", lambda: sm("http://public.example/x.png")["bytes"] == 10 or 1/0)
big = os.path.join(os.path.dirname(tmp), os.path.basename(tmp) + "_big.png"); open(big, "wb").write(b"x" * 11)
check("oversized local file refused", lambda: call("store_media", {"filename": "b.png", "path": big}), "larger than")
tools.MAX_MEDIA_BYTES, socket.getaddrinfo, requests.get = real_max, real_gai, real_get
call("delete_media", {"filenames": ["up.png"]})
check("delete_media removes the file from media", lambda: ("up.png" not in os.listdir(mdir)) or 1/0)
check("list_media pattern", lambda: all(f.endswith(".png") for f in call("list_media", {"pattern": "*.PNG"})["files"]) or 1/0)

print("== backups before destructive tools")
bdir = mw.pm.backupFolder(); os.makedirs(bdir, exist_ok=True); nb = lambda: len(os.listdir(bdir)) if os.path.isdir(bdir) else 0
tools._last_backup = 0; b0 = nb()
call("delete_notes", {"note_ids": [an([{"fields": {"Front": "bk1"}}])["results"][0]["note_id"]]})
check("destructive call takes a backup", lambda: (nb() > b0) or 1/0)
b1 = nb()
call("delete_notes", {"note_ids": [an([{"fields": {"Front": "bk2"}}])["results"][0]["note_id"]]})
check("no second backup within 10 minutes", lambda: (nb() == b1) or 1/0)

print("== restrict_edits edge cases")
cfg.update(restrict_edits=True, allowed_edit_tools=["*"])
check("'*' is not a wildcard", lambda: call("add_tags", {"note_ids": [e1.id], "tags": ["z"]}), "not one of the editing tools")
cfg["allowed_edit_tools"] = []
check("empty allowlist -> instructions say none", lambda: ("may use are: none" in server.instructions()) or 1/0)
cfg["allowed_edit_tools"] = ["count", "add_tags"]
check("read tools in the allowlist aren't listed as edits", lambda: ("may use are: add_tags." in server.instructions()) or 1/0)
cfg.update(restrict_edits=False)
cfg.pop("allowed_edit_tools")

print("== tool specs")
specs_all = tools.all_specs()
check("required args are declared properties", lambda: all(set(s["inputSchema"]["required"]) <= set(s["inputSchema"]["properties"]) for s in specs_all) or 1/0)
check("destructive tools are never read-only", lambda: all(not s["annotations"]["readOnlyHint"] for s in specs_all if s["annotations"]["destructiveHint"]) or 1/0)
check("tool names are snake_case", lambda: all(re.fullmatch(r"[a-z][a-z_]*", s["name"]) for s in specs_all) or 1/0)
check("deleting tools are marked destructive", lambda: {"delete_notes", "delete_decks", "delete_note_type", "delete_media", "cards_forget", "sql_execute"} <= {s["name"] for s in specs_all if s["annotations"]["destructiveHint"]} or 1/0)
check("every tool has a description", lambda: all(len(s["description"]) > 10 for s in specs_all) or 1/0)

print("== JSON-RPC")
h = server.handle
check("non-object request -> -32600", lambda: h("x")["error"]["code"] == -32600 or 1/0)
check("notification gets no reply", lambda: (h({"method": "notifications/initialized"}) is None) or 1/0)
check("id 0 is a request, not a notification", lambda: h({"id": 0, "method": "ping"})["result"] == {} or 1/0)
check("unknown method -> -32601", lambda: h({"id": 1, "method": "evil"})["error"]["code"] == -32601 or 1/0)
check("unknown protocol version -> newest supported", lambda: h({"id": 1, "method": "initialize", "params": {"protocolVersion": "1999-01-01"}})["result"]["protocolVersion"] == server.PROTOCOL_VERSIONS[0] or 1/0)
check("supported older version echoed", lambda: h({"id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}})["result"]["protocolVersion"] == "2024-11-05" or 1/0)
check("tools/list matches visible tools", lambda: len(h({"id": 1, "method": "tools/list"})["result"]["tools"]) == len(tools.specs()) or 1/0)
r = h({"id": 1, "method": "tools/call", "params": {"name": "nope"}})["result"]
check("unknown tool is a tool error, not a crash", lambda: (r["isError"] and "Unknown tool" in r["content"][0]["text"]) or 1/0)
r = h({"id": 1, "method": "tools/call", "params": {"name": "run_python", "arguments": {"code": "1"}}})["result"]
check("ToolError has no traceback", lambda: (r["isError"] and "Traceback" not in r["content"][0]["text"]) or 1/0)
r = h({"id": 1, "method": "tools/call", "params": {"name": "count", "arguments": None}})["result"]
check("unexpected error names its type", lambda: (r["isError"] and "KeyError" in r["content"][0]["text"]) or 1/0)
mx, server.MAX_TEXT = server.MAX_TEXT, 20
r = h({"id": 1, "method": "tools/call", "params": {"name": "search_notes", "arguments": {"query": ""}}})["result"]
server.MAX_TEXT = mx
check("long output is truncated with a hint", lambda: ("truncated" in r["content"][0]["text"]) or 1/0)
check("JSON encoder handles sets and bytes", lambda: json.dumps({"s": {1}, "b": b"hi"}, default=server._default) == '{"s": [1], "b": "hi"}' or 1/0)

print("== token file")
real_uf, ufdir = server.user_files, os.path.join(tmp, "uf"); os.makedirs(ufdir)
server.user_files = lambda: ufdir
t1 = server._load_token()
check("token generated when missing", lambda: (len(t1) >= 32) or 1/0)
check("token persists across restarts", lambda: (server._load_token() == t1) or 1/0)
open(os.path.join(ufdir, "token.txt"), "w").write("  \n")
check("blank token file is replaced", lambda: (len(server._load_token()) >= 32) or 1/0)
server.user_files = real_uf

print("== header checks")
H = server.Handler.__new__(server.Handler); server._token = "tok"; H.client_address = ("127.0.0.1", 1)
def auth(**hdr):
    H.headers = {"Host": "127.0.0.1:8767", "Authorization": "Bearer tok", **hdr}
    H.headers = {k: v for k, v in H.headers.items() if v is not None}
    return H._authorized()
check("missing token rejected", lambda: (not auth(Authorization=None)) or 1/0)
check("wrong token rejected", lambda: (not auth(Authorization="Bearer nope")) or 1/0)
check("token prefix rejected", lambda: (not auth(Authorization="Bearer to")) or 1/0)
check("token without 'Bearer' rejected", lambda: (not auth(Authorization="tok")) or 1/0)
check("foreign Host rejected (DNS rebinding)", lambda: (not auth(Host="evil.com:8767")) or 1/0)
check("lookalike Host rejected", lambda: (not auth(Host="127.0.0.1.evil.com")) or 1/0)
check("missing Host rejected", lambda: (not auth(Host=None)) or 1/0)
check("localhost Host accepted", lambda: auth(Host="localhost:8767") or 1/0)
check("browser Origin rejected", lambda: (not auth(Origin="https://evil.com")) or 1/0)
check("even a null Origin rejected", lambda: (not auth(Origin="null")) or 1/0)
H.client_address = ("::1", 1); check("IPv6 loopback peer accepted", lambda: auth() or 1/0)
H.client_address = ("127.0.0.2", 1); check("other 127.x peer rejected", lambda: (not auth()) or 1/0)

print("== real HTTP server")
httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler); port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
def post(body, path="/mcp", token="tok", method="POST", raw=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    data = raw if raw is not None else json.dumps(body).encode()
    c.request(method, path, body=data if method == "POST" else None,
              headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    resp = c.getresponse(); out = resp.read(); c.close()
    return resp.status, (json.loads(out) if out else None), resp
check("wrong path -> 404", lambda: post({}, path="/admin")[0] == 404 or 1/0)
check("GET -> 405", lambda: post(None, method="GET")[0] == 405 or 1/0)
check("bad token -> 401", lambda: post({"id": 1, "method": "ping"}, token="bad")[0] == 401 or 1/0)
check("malformed JSON -> 400 parse error", lambda: post(None, raw=b"{not json")[1]["error"]["code"] == -32700 or 1/0)
check("invalid UTF-8 -> 400", lambda: post(None, raw=b"\xff\xfe\xfa")[0] == 400 or 1/0)
check("notification -> 202", lambda: post({"jsonrpc": "2.0", "method": "notifications/initialized"})[0] == 202 or 1/0)
check("batch -> list of replies", lambda: len(post([{"id": 1, "method": "ping"}, {"method": "x"}, {"id": 2, "method": "ping"}])[1]) == 2 or 1/0)
check("trailing slash path works", lambda: post({"id": 1, "method": "ping"}, path="/mcp/")[1]["result"] == {} or 1/0)
check("tool call over HTTP", lambda: "notes" in json.loads(post({"id": 1, "method": "tools/call", "params": {"name": "count", "arguments": {"query": ""}}})[1]["result"]["content"][0]["text"]) or 1/0)
httpd.shutdown(); httpd.server_close()

print(f"\n{ok} passed, {fail} failed")
col.close()
sys.exit(1 if fail else 0)
