exec(open(__file__.replace("test_edge.py", "test_safety.py")).read().split('print("== raw access")')[0])
"""Edge cases and safety checks: dispatch, JSON-RPC, HTTP auth, SQL, FSRS, targets, media, schema changes."""
import base64, http.client, json, re, socket, threading, time, unicodedata, requests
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
call("add_tags", {"note_ids": [e1.id], "tags": ["keep_me"]})
check("refused write fails", lambda: call("add_tags", {"note_ids": [999], "tags": ["x"]}), "not found")
check("a refused write leaves no undo step of its own", lambda: (col.undo_status().undo == "AI assistant: add_tags") or 1/0)
call("undo", {})
check("undo after them reverts the last real change", lambda: ("keep_me" not in col.get_note(e1.id).tags) or 1/0)
call("add_tags", {"note_ids": [e1.id], "tags": ["keep_me2"]})
check("refused store_media fails", lambda: call("store_media", {"filename": "a.png"}), "Pass data_base64")
check("refused store_media (missing file) fails", lambda: call("store_media", {"filename": "a.png", "path": "/no/such/file.png"}), "No file at")
check("refused media writes leave no undo step of their own", lambda: (col.undo_status().undo == "AI assistant: add_tags") or 1/0)
call("undo", {})
check("undo after them reverts the last real change", lambda: ("keep_me2" not in col.get_note(e1.id).tags) or 1/0)

_tn = col.new_note(col.models.by_name("Basic")); _tn["Front"] = "tagtype"; col.add_note(_tn, 1)
check("update_notes add_tags [None] refused, no 'None' tag", lambda: call("update_notes", {"updates": [{"note_id": _tn.id, "add_tags": [None]}]}), "must be text")
check("add_notes tags [True] refused as one failed note", lambda: "must be text" in call("add_notes", {"notes": [{"fields": {"Front": "tagtype2"}, "tags": [True]}]})["results"][0].get("error", "") or 1/0)
check("no tag named None or True was made", lambda: ({"None", "True"} & set(col.tags.all())) == set() or 1/0)
check("a numeric tag is still stored as text", lambda: call("update_notes", {"updates": [{"note_id": _tn.id, "add_tags": [2026]}]}) and "2026" in col.get_note(_tn.id).tags or 1/0)

_ac = col.new_note(col.models.by_name("Basic")); _ac["Front"] = "secs"; col.add_note(_ac, 1)
check("answer_card negative seconds refused clearly", lambda: call("answer_card", {"card_id": _ac.cards()[0].id, "rating": 3, "seconds": -1}), "seconds must be")
check("answer_card huge seconds refused clearly", lambda: call("answer_card", {"card_id": _ac.cards()[0].id, "rating": 3, "seconds": 10**9}), "seconds must be")
check("answer_card with sane seconds still works", lambda: call("answer_card", {"card_id": _ac.cards()[0].id, "rating": 3, "seconds": 30}))
_secs = lambda: col.db.scalar("select time from revlog where cid=? order by id desc limit 1", _ac.cards()[0].id)
call("answer_card", {"card_id": _ac.cards()[0].id, "rating": 3, "seconds": 0})
check("answer_card seconds 0 records 0 seconds, like \"0\" (not the default 10)", lambda: _secs() < 1000 or 1/0)
call("answer_card", {"card_id": _ac.cards()[0].id, "rating": 3})
check("answer_card without seconds still records the default 10", lambda: _secs() == 10000 or 1/0)
_uc = col.update_card; col.update_card = lambda *x, **k: (time.sleep(0.2), _uc(*x, **k))[1]   # a slow computer
call("answer_card", {"card_id": _ac.cards()[0].id, "rating": 3, "seconds": 20}); del col.update_card
check("... and the time Anki takes to save isn't added to it (20 seconds were logged as 20.2)", lambda: 20000 <= _secs() < 20100 or 1/0)
_rc = [c.id for c in _ac.cards()]
check("cards_reposition negative start refused clearly", lambda: call("cards_reposition", {"card_ids": _rc, "start": -5}), "start must be")
check("cards_reposition negative step refused clearly", lambda: call("cards_reposition", {"card_ids": _rc, "step": -1}), "step must be")
check("cards_reposition huge start refused clearly", lambda: call("cards_reposition", {"card_ids": _rc, "start": 2**32}), "start must be")
check("cards_reposition sane numbers still work", lambda: call("cards_reposition", {"card_ids": _rc, "start": 5, "step": 2}))
check("get_due_cards negative limit refused clearly", lambda: call("get_due_cards", {"limit": -1}), "limit must be")
check("get_due_cards huge limit refused clearly", lambda: call("get_due_cards", {"limit": 2**32}), "limit must be")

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
check("limit -1 returns all rows, not all but the last", lambda: len(q("select id from notes", limit=-1)["rows"]) == n_count() or 1/0)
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
check("set_deck_preset with no decks refused clearly", lambda: call("set_deck_preset", {"decks": [], "preset": "Brand new"}), "at least one deck")
check("set_deck_preset counts a deck named twice once", lambda: call("set_deck_preset", {"decks": ["Default", "default", "1"], "preset": "Default"})["decks"] == 1 or 1/0)
_pra = call("set_deck_preset", {"decks": ["Default"], "preset": "Prä"})["preset_id"]
check("set_deck_preset with the preset named in NFD uses it, not a look-alike second 'Prä'", lambda: call("set_deck_preset", {"decks": ["Default"], "preset": unicodedata.normalize("NFD", "Prä")})["preset_id"] == _pra and [c["name"] for c in col.decks.all_config()].count("Prä") == 1 or 1/0)
call("set_deck_preset", {"decks": ["Default"], "preset": "Default"}); col.decks.remove_config(_pra)
_npre = len(col.decks.all_config())
check("set_deck_preset with a preset id from get_deck_options uses that preset, not a new one named '1'", lambda: call("set_deck_preset", {"decks": ["Default"], "preset": 1})["preset_id"] == 1 and call("set_deck_preset", {"decks": ["Default"], "preset": " 1 "})["preset_id"] == 1 and len(col.decks.all_config()) == _npre or 1/0)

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
call("add_tags", {"query": "deck:*", "tags": ["fr_probe"]})
check("find_replace invalid regex refused", lambda: call("find_replace", {"query": "deck:*", "search": "(", "replacement": "x", "regex": True}), "Invalid regular expression")
check("... and keeps Anki's undo history", lambda: (col.undo_status().undo == "AI assistant: add_tags") or 1/0)
_fr = col.get_note(col.find_notes("")[0]).fields[:]
for _s in ("", None):
    check(f"find_replace empty search {_s!r} refused", lambda: call("find_replace", {"query": "deck:*", "search": _s, "replacement": "Z"}), "not empty")
check("find_replace empty search leaves every field alone", lambda: col.get_note(col.find_notes("")[0]).fields == _fr or 1/0)
_nn = len(col.find_notes(""))
for _q in (" ", "\t\n ", "\x00", " \x00\x00 "):   # Anki drops NUL, so "\x00" is an empty search too: every note
    check(f"delete_notes blank query {_q!r} refused", lambda: call("delete_notes", {"query": _q}), "non-empty query")
    check(f"cards_suspend blank query {_q!r} refused", lambda: call("cards_suspend", {"query": _q}), "non-empty query")
    check(f"add_tags blank query {_q!r} refused", lambda: call("add_tags", {"query": _q, "tags": ["blank_q"]}), "non-empty query")
check("blank query suspended and tagged nothing", lambda: not col.find_cards("is:suspended") and not col.find_notes("tag:blank_q") or 1/0)
check("blank query deleted no notes", lambda: len(col.find_notes("")) == _nn or 1/0)
check("find_replace valid regex still works", lambda: call("find_replace", {"query": "deck:*", "search": "(zzzz)", "replacement": "${1}", "regex": True})["notes_changed"] == 0 or 1/0)
_fr_all = {i: col.get_note(i).fields[:] for i in col.find_notes("")}
for _q in ("deck:no_such_deck_xyz", "-"):   # Anki's find_and_replace reads no note ids as "every note"
    check(f"find_replace with a query matching nothing ({_q!r}) changes 0 notes", lambda: call("find_replace", {"query": _q, "search": "e", "replacement": "E"})["notes_changed"] == 0 or 1/0)
check("... and no note in the collection was rewritten", lambda: {i: col.get_note(i).fields for i in col.find_notes("")} == _fr_all or 1/0)
for _r in (None, 42, ["a"], True):   # Anki read null as "" and deleted every match
    check(f"find_replace replacement {_r!r} refused", lambda: call("find_replace", {"query": "deck:*", "search": "e", "replacement": _r}), "replacement must be text")
check("... and no field lost its matches", lambda: {i: col.get_note(i).fields for i in col.find_notes("")} == _fr_all or 1/0)
check('find_replace replacement "" still deletes matches', lambda: call("find_replace", {"query": "deck:*", "search": "zzqq", "replacement": ""})["notes_changed"] == 0 or 1/0)
check("update_notes fields as a string gets a clear error", lambda: call("update_notes", {"updates": [{"note_id": _tn.id, "fields": "Front"}]}), "fields must be an object")
check("add_notes fields as a list gets a clear error", lambda: call("add_notes", {"notes": [{"deck": "Default", "note_type": "Basic", "fields": ["x"]}]})["results"][0]["error"].startswith("fields must be an object") or 1/0)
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
check("change_note_type with note_ids [] asks for a note id, not for a 'query' it doesn't take", lambda: call("change_note_type", {"note_ids": [], "new_note_type": "Basic", "confirm_full_sync": True}), "Pass at least one note id in note_ids")
check("a card id given twice counts once", lambda: call("cards_flag", {"card_ids": [e1c, str(e1c)], "flag": 0})["cards"] == 1 or 1/0)
for _fl in (-1, 8, 2**32, 10**30, 2.9, "2.9", "red", None):
    check(f"cards_flag flag {_fl} is refused clearly (not Anki's bare 'Value out of range')", lambda _fl=_fl: call("cards_flag", {"card_ids": [e1c], "flag": _fl}), "flag must be 0-7")
check("cards_flag flag 7 still works", lambda: call("cards_flag", {"card_ids": [e1c], "flag": 7})["flag"] == 7 and col.get_card(e1c).user_flag() == 7 or 1/0)
check("cards_flag takes \"3\" and 3.0 as 3", lambda: [call("cards_flag", {"card_ids": [e1c], "flag": f})["flag"] for f in ("3", 3.0)] == [3, 3] and col.get_card(e1c).user_flag() == 3 or 1/0)
call("cards_flag", {"card_ids": [e1c], "flag": 0})

print("== decks")
check("empty deck name refused", lambda: call("get_deck_options", {"deck": ""}), "required")
check("missing deck refused", lambda: call("get_deck_options", {"deck": None}), "required")
check("unknown numeric deck id not found", lambda: call("get_deck_options", {"deck": "987654321"}), "Deck not found")
check("delete_decks unknown deck refused", lambda: call("delete_decks", {"decks": ["Default", "No Such Deck"]}), "Deck not found")
check("Default deck survives a refused delete", lambda: (col.decks.id_for_name("Default") == 1) or 1/0)
_dd = col.decks.id("Dup Deck")
check("delete_decks counts one deck named twice (other case, and by id) once", lambda: call("delete_decks", {"decks": ["Dup Deck", "dup deck", str(_dd)]})["deleted_decks"] == 1 or 1/0)
check("rename_deck unknown deck refused", lambda: call("rename_deck", {"deck": "Ghost", "new_name": "X"}), "Deck not found")
cur = col.decks.get_current_id()
call("get_due_cards", {"deck": "Other"})
call("add_tags", {"note_ids": [e1.id], "tags": ["undo_a"]}); call("add_tags", {"note_ids": [e1.id], "tags": ["undo_b"]})
call("undo", {})
check("get_due_cards for another deck works right after an undo", lambda: call("get_due_cards", {"deck": "Other"}))
check("... and leaves the earlier write as the undo step", lambda: (col.undo_status().undo == "AI assistant: add_tags") or 1/0)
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
_decks0 = sorted(d.name for d in col.decks.all_names_and_ids())
check("filtered_deck order 99 is refused (Anki would store it)", lambda: call("filtered_deck", {"name": "Odd order", "search": "deck:Default", "order": 99}), "order must be 0-8")
check("filtered_deck order -1 is refused", lambda: call("filtered_deck", {"name": "Odd order", "search": "deck:Default", "order": -1}), "order must be 0-8")
check("filtered_deck order2 9 is refused clearly (not a raw SQL error)", lambda: call("filtered_deck", {"name": "Odd order", "search": "deck:Default", "search2": "is:new", "order2": 9}), "order must be 0-8")
check("filtered_deck limit -5 is refused clearly", lambda: call("filtered_deck", {"name": "Odd order", "search": "deck:Default", "limit": -5}), "limit must be 1 or more")
check("filtered_deck limit 10**10 is refused clearly (not Anki's bare 'Value out of range')", lambda: call("filtered_deck", {"name": "Odd order", "search": "deck:Default", "limit": 10**10}), "at most 99999")
check("filtered_deck limit2 2**33 is refused clearly", lambda: call("filtered_deck", {"name": "Odd order", "search": "deck:Default", "search2": "is:new", "limit2": 2**33}), "at most 99999")
check("... and no filtered deck was made", lambda: sorted(d.name for d in col.decks.all_names_and_ids()) == _decks0 or 1/0)
call("add_tags", {"note_ids": [e1.id], "tags": ["undo_survives_fd"]})
check("filtered_deck matching no cards is refused", lambda: call("filtered_deck", {"name": "Empty room", "search": "deck:NoSuchDeck"}), "No cards matched")
check("... and the earlier write is still the undo step (Anki's refusal would clear the undo history)", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
call("undo", {})
check("... which undo then reverts", lambda: "undo_survives_fd" not in col.get_note(e1.id).tags or 1/0)
call("add_tags", {"note_ids": [e1.id], "tags": ["undo_survives_fd2"]})
check("filtered_deck with a good search and a bad search2 is refused before Anki sees it", lambda: call("filtered_deck", {"name": "Odd order", "search": "deck:Default", "search2": "deck:(", "limit2": 5}), "Invalid search")
check("... and the earlier write is still the undo step (Anki's refusal would clear the undo history)", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
check("... and no filtered deck was made", lambda: sorted(d.name for d in col.decks.all_names_and_ids()) == _decks0 or 1/0)
call("undo", {})
_r8 = check("filtered_deck order 8 (relative overdueness, as described) works", lambda: call("filtered_deck", {"name": "Overdue first", "search": "deck:Default", "order": 8}))
check("... stored as Anki's relative overdueness (Anki's own 8 is FSRS retrievability: a raw SQL error that wiped Undo)", lambda: col.sched.get_or_create_filtered_deck(_r8["deck_id"]).config.search_terms[0].order == 10 or 1/0)
if _r8:
    call("undo", {})   # take the cards back home for the checks below
call("add_tags", {"note_ids": [e1.id], "tags": ["undo_survives_fd8"]})
for _s8, _o8 in (("note:Basic", {"order": 8}), ("deck:Default", {"search2": "tag:undo_survives_fd8", "order2": 8})):
    check(f"filtered_deck order 8 with a search that reads notes ({_s8} {_o8}) is refused clearly (Anki's 'ambiguous column name: data')", lambda: call("filtered_deck", {"name": "Overdue notes", "search": _s8, **_o8}), "relative overdueness")
    check("... and the earlier write is still the undo step (Anki's SQL error would clear the undo history)", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
check("... and no filtered deck was made", lambda: col.decks.id_for_name("Overdue notes") is None or 1/0)
call("undo", {})
_rall = check("filtered_deck with search \"\" (the whole collection, like \" \") works, not 'No cards matched'", lambda: call("filtered_deck", {"name": "Everything", "search": "", "limit": 2}))
check("... and holds 2 cards", lambda: _rall["cards"] == 2 or 1/0)
if _rall:
    call("undo", {})   # take the cards back home for the checks below
_fd = call("filtered_deck", {"name": 'Inbox "*"', "search": "deck:Default"})["deck_id"]
check("updating a filtered deck with the cards it already holds still works", lambda: call("filtered_deck", {"name": 'Inbox "*"', "search": "deck:Default"})["cards"] > 0 or 1/0)
_r = call("add_notes", {"notes": [{"deck": 'Inbox "*"', "fields": {"Front": "posted to a filtered deck"}}]})
check("add_notes into a filtered deck is refused clearly", lambda: _r["added"] == 0 and "filtered deck" in _r["results"][0]["error"] or 1/0)
check("... and the note didn't land in Default", lambda: not col.find_notes('"Front:posted to a filtered deck"') or 1/0)
_cram = mk("cram me", deck=col.decks.id_for_name("Other"))
call("add_tags", {"note_ids": [e1.id], "tags": ["undo_survives_kid"]})
check("create_deck inside a filtered deck is refused clearly", lambda: call("create_deck", {"name": 'inbox "*"::Kid'}), "can't have child decks")
check("rename_deck into a filtered deck is refused clearly", lambda: call("rename_deck", {"deck": "Other", "new_name": 'Inbox "*"::Other'}), "can't have child decks")
check("cards_move to a new deck inside a filtered deck is refused clearly", lambda: call("cards_move", {"card_ids": [e1c], "deck": 'Inbox "*"::Kid'}), "can't have child decks")
check("filtered_deck inside a filtered deck is refused clearly", lambda: call("filtered_deck", {"name": 'inbox "*"::Cram', "search": "deck:Other"}), "can't have child decks")
_r = call("add_notes", {"notes": [{"deck": 'Inbox "*"::Kid::G', "fields": {"Front": "kid of a filtered deck"}}]})
check("add_notes to a new deck inside a filtered deck is refused", lambda: _r["added"] == 0 and "can't have child decks" in _r["results"][0]["error"] or 1/0)
check("... and the earlier write is still the undo step (Anki's refusal would clear the undo history)", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
call("undo", {})
check("... which undo then reverts", lambda: "undo_survives_kid" not in col.get_note(e1.id).tags or 1/0)
col.remove_notes([_cram.id])
_held = len(col.find_cards(f"did:{_fd}"))
for _act in ("delete", "", None, 5):
    check(f"filtered_deck_action action {_act!r} is refused (it used to empty the deck)", lambda _act=_act: call("filtered_deck_action", {"deck": 'Inbox "*"', "action": _act}), "must be 'rebuild' or 'empty'")
check("... and the filtered deck still holds its cards", lambda: len(col.find_cards(f"did:{_fd}")) == _held > 0 or 1/0)
check("filtered_deck_action reads ' Rebuild ' as rebuild, not empty", lambda: call("filtered_deck_action", {"deck": 'Inbox "*"', "action": " Rebuild "})["action"] == "rebuild" and len(col.find_cards(f"did:{_fd}")) == _held or 1/0)
call("add_tags", {"note_ids": [e1.id], "tags": ["undo_survives_fda"]})
check("filtered_deck_action rebuild on a normal deck is refused clearly", lambda: call("filtered_deck_action", {"deck": "Other", "action": "rebuild"}), "not a filtered deck")
check("filtered_deck_action empty on a normal deck is refused clearly", lambda: call("filtered_deck_action", {"deck": "Default", "action": "empty"}), "not a filtered deck")
check("gui_show with an unknown screen is refused (Anki would raise AttributeError)", lambda: call("gui_show", {"screen": "stats"}), "screen must be")
check("... also when it is not text", lambda: call("gui_show", {"screen": None}), "screen must be")
check("... and the earlier write is still the undo step (Anki's own refusal clears the undo history)", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
call("undo", {})
_conf0 = col.decks.all_config()
check("get_deck_options on a filtered deck is refused clearly", lambda: call("get_deck_options", {"deck": _fd}), "has no options preset")
check("update_deck_options on a filtered deck is refused clearly", lambda: call("update_deck_options", {"deck": 'inbox "*"', "changes": {"new": {"perDay": 7}}}), "has no options preset")
check("set_deck_preset on a filtered deck is refused clearly", lambda: call("set_deck_preset", {"decks": ["Default", _fd], "preset": "FD preset"}), "has no options preset")
check("... and no preset was changed or added", lambda: col.decks.all_config() == _conf0 or 1/0)
col.decks.remove([_fd])
_d1 = col.decks.id("1")
check("cards_move to a deck named '1' moves there, not to Default (id 1)", lambda: call("cards_move", {"card_ids": [e1c], "deck": "1"})["deck"] == "1" and col.get_card(e1c).did == _d1 or 1/0)
check("rename_deck '1' renames that deck, not Default", lambda: call("rename_deck", {"deck": "1", "new_name": "Chapter 1"})["deck_id"] == _d1 and col.decks.name(1) == "Default" or 1/0)
check("deck id 1 given as a number is still Default", lambda: call("cards_move", {"card_ids": [e1c], "deck": 1})["deck"] == "Default" or 1/0)
col.decks.remove([_d1])
_decks0 = sorted(d.name for d in col.decks.all_names_and_ids())
check("cards_move to a deck id that doesn't exist is refused", lambda: call("cards_move", {"card_ids": [e1c], "deck": 1700000000000}), "Deck not found")
_r = call("add_notes", {"notes": [{"deck": 1700000000001, "fields": {"Front": "stale deck id"}}, {"deck": True, "fields": {"Front": "deck true"}},
                                  {"deck": ["Other"], "fields": {"Front": "deck list"}}, {"deck": 5.5, "fields": {"Front": "deck float"}}]})
check("add_notes with a stale deck id, True, a list or 5.5 as deck adds nothing", lambda: _r["added"] == 0 or 1/0)
check("... and creates no deck named after the value", lambda: sorted(d.name for d in col.decks.all_names_and_ids()) == _decks0 or 1/0)
_other = col.decks.id_for_name("Other")
check("cards_move to a deck id with stray spaces moves there", lambda: call("cards_move", {"card_ids": [e1c], "deck": f" {_other} "})["deck"] == "Other" and col.get_card(e1c).did == _other or 1/0)
check("cards_move to a full-width digit '１' doesn't pick Default (id 1)", lambda: call("cards_move", {"card_ids": [e1c], "deck": "１"})["deck"] != "Default" or 1/0)
check("... and the spaced id made no deck named after it", lambda: str(_other) not in {d.name for d in col.decks.all_names_and_ids()} or 1/0)
col.set_deck([e1c], 1); col.decks.remove([col.decks.id_for_name("１")])
check("deck id given as 1.0 is still Default", lambda: call("cards_move", {"card_ids": [e1c], "deck": 1.0})["deck"] == "Default" or 1/0)
_huge = str(10**30)
check("get_deck_options with a deck id beyond 64 bits is 'not found' (not Anki's bare 'Value out of range')", lambda: call("get_deck_options", {"deck": 10**30}), "Deck not found")
check("rename_deck with a 2**64 deck id as text is 'not found'", lambda: call("rename_deck", {"deck": str(2**64), "new_name": "x"}), "Deck not found")
check("get_note_type with a note type id beyond 64 bits is 'not found'", lambda: call("get_note_type", {"name": _huge}), "Note type not found")
check("cards_move to a deck named with 31 digits creates that deck (created if missing)", lambda: call("cards_move", {"card_ids": [e1c], "deck": _huge})["deck"] == _huge or 1/0)
check("... and get_due_cards finds it by that name", lambda: call("get_due_cards", {"deck": _huge})["cards"][0]["card_id"] == e1c or 1/0)
col.set_deck([e1c], 1); col.decks.remove([col.decks.id_for_name(_huge)])
check("list_decks glob filter is case-insensitive",lambda: [d["name"] for d in call("list_decks", {"filter": "a::*"})] == ["A::B"] or 1/0)
call("create_deck", {"name": "Straße"}); call("create_deck", {"name": "ΟΔΟΣ"})
check("list_decks filter finds a deck by the name Anki treats as the same (STRASSE, οδοσ)", lambda: [d["name"] for d in call("list_decks", {"filter": "STRASSE"})] + [d["name"] for d in call("list_decks", {"filter": "οδοσ"})] == ["Straße", "ΟΔΟΣ"] or 1/0)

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
_two = call("update_notes", {"updates": [{"note_id": e2.id, "fields": {"Back": "both kept"}}, {"note_id": str(e2.id), "add_tags": ["d"]}]})
check("two updates for one note keep both changes", lambda: (col.get_note(e2.id)["Back"], sorted(col.get_note(e2.id).tags)) == ("both kept", ["b", "c", "d"]) or 1/0)
check("two updates for one note count one note", lambda: _two["updated"] == 1 or 1/0)
_two = call("update_notes", {"updates": [{"note_id": float(e2.id), "fields": {"Back": "float kept"}}, {"note_id": f" {e2.id}", "add_tags": ["e"]}]})
check("two updates for one note with a float and a padded id keep both changes", lambda: (col.get_note(e2.id)["Back"], "e" in col.get_note(e2.id).tags, _two["updated"]) == ("float kept", True, 1) or 1/0)
call("update_notes", {"updates": [{"note_id": e2.id, "fields": {"Back": "b"}, "tags": ["b", "c"]}]})
check("get_notes unknown id refused", lambda: call("get_notes", {"note_ids": [123]}), "Note not found")
check("get_notes non-numeric id refused", lambda: call("get_notes", {"note_ids": ["abc"]}), "Note not found")
check("get_cards unknown id refused", lambda: call("get_cards", {"card_ids": [123]}), "Card not found")
check("search_notes offset past the end is empty", lambda: call("search_notes", {"query": "", "offset": 10_000})["returned"] == 0 or 1/0)
check("search_notes limit 0 returns all", lambda: call("search_notes", {"query": "", "limit": 0})["returned"] == n_count() or 1/0)
check("search_notes fields ['front'] returns the Front field (field names ignore case)", lambda: call("search_notes", {"query": f"nid:{e1.id}", "fields": ["front"]})["notes"][0]["fields"] == {"Front": "edge one"} or 1/0)
_gr = call("create_note_type", {"name": "Units", "fields": ["Größe"], "templates": [{"name": "C", "front": "{{Größe}}", "back": "x"}]})["id"]
_grn = mk("big", nt="Units")
check("search_notes fields given in NFD ('Größe' decomposed) returns that field", lambda: call("search_notes", {"query": f"nid:{_grn.id}", "fields": [unicodedata.normalize("NFD", "Größe")]})["notes"][0]["fields"] == {"Größe": "big"} or 1/0)
_grn2 = mk("big", nt="Units")
import anki.lang; anki.lang.set_lang("en")  # real Anki always sets a language; find_dupes needs one
check("find_duplicates with the field named in NFD finds the twins (Anki failed with a bare KeyError)", lambda: call("find_duplicates", {"field": unicodedata.normalize("NFD", "Größe"), "query": "note:Units"}) == [{"value": "big", "note_ids": sorted([_grn.id, _grn2.id])}] or 1/0)
check("find_duplicates with the field as 'GRÖSSE' (Anki's search folds ß to SS) finds the twins, no bare KeyError", lambda: call("find_duplicates", {"field": "GRÖSSE", "query": "note:Units"}) == [{"value": "big", "note_ids": sorted([_grn.id, _grn2.id])}] or 1/0)
check("... and across the whole collection too", lambda: {"value": "big", "note_ids": sorted([_grn.id, _grn2.id])} in call("find_duplicates", {"field": "grösse"}) or 1/0)
_tw = [mk("<b>dupe twin</b>"), mk("dupe twin")]
check("find_duplicates 'front' still groups Basic notes like Anki (HTML stripped)", lambda: [(d["value"], d["note_ids"]) for d in call("find_duplicates", {"field": "front", "query": "note:Basic"})] == [(v, list(n)) for v, n in col.find_dupes("Front", "note:Basic")] and ("dupe twin", sorted(x.id for x in _tw)) in [(d["value"], sorted(d["note_ids"])) for d in call("find_duplicates", {"field": "front"})] or 1/0)
col.remove_notes([x.id for x in _tw])
_gra = call("add_notes", {"notes": [{"note_type": "Units", "fields": {unicodedata.normalize("NFD", "Größe"): "nfd"}}]})["results"][0]
check("add_notes with a field named in NFD fills that field (was refused: 'Größe' not in note type, has ['Größe'])", lambda: col.get_note(_gra["note_id"])["Größe"] == "nfd" or 1/0)
check("update_notes with a field named in NFD edits that field", lambda: call("update_notes", {"updates": [{"note_id": _grn.id, "fields": {unicodedata.normalize("NFD", "Größe"): "huge"}}]}) and col.get_note(_grn.id)["Größe"] == "huge" or 1/0)
col.remove_notes([_grn.id, _grn2.id] + ([_gra["note_id"]] if "note_id" in _gra else [])); col.models.remove(_gr)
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
_fm = mk("map front", "map back")
_cnt = lambda fmap: call("change_note_type", {"note_ids": [_fm.id], "new_note_type": "Basic (and reversed card)", "field_map": fmap, "confirm_full_sync": True})
check("field_map with an unknown field name is refused", lambda: _cnt({"Front": "Front", "Bak": "Back"}), "no field named Bak")
check("refused field_map left the note alone", lambda: (col.get_note(_fm.id).note_type()["name"], col.get_note(_fm.id)["Back"]) == ("Basic", "map back") or 1/0)
check("field_map naming one field twice (other case) is refused", lambda: _cnt({"Front": "Back", "front": "Front"}), "maps Front twice")
check("field_map mapping two fields into one is refused", lambda: _cnt({"Front": "Front", "Back": "Front"}), "into Front")
check("refused clashing field_maps left the note alone", lambda: (col.get_note(_fm.id).note_type()["name"], dict(col.get_note(_fm.id).items())) == ("Basic", {"Front": "map front", "Back": "map back"}) or 1/0)
_cnt({"front": "Front", "back": "BACK"})
check("field_map names in other case map those fields (text kept)", lambda: dict(col.get_note(_fm.id).items()) == {"Front": "map front", "Back": "map back"} or 1/0)
col.remove_notes([_fm.id])
check("note_type_fields unconfirmed refused", lambda: call("note_type_fields", {"name": "Basic", "add": ["X"]}), "full sync")
check("field not added", lambda: ("X" not in col.models.field_names(col.models.by_name("Basic"))) or 1/0)
check("adding a template unconfirmed refused", lambda: call("update_note_type", {"name": "Basic", "templates": [{"name": "New", "front": "{{Back}}", "back": "x"}]}), "full sync")
check("removing a template unconfirmed refused", lambda: call("update_note_type", {"name": "Basic", "remove_templates": ["Card 1"]}), "full sync")
check("CSS edit needs no confirmation", lambda: call("update_note_type", {"name": "Basic", "css": ".card{color:red}"}))
check("update_note_type css that isn't text is refused (Anki would save it as empty CSS)", lambda: call("update_note_type", {"name": "Basic", "css": 5}), "css must be text")
check("... and the CSS is kept", lambda: (col.models._clear_cache(), col.models.by_name("Basic")["css"])[1] == ".card{color:red}" or 1/0)
check("create_note_type css that isn't text is refused", lambda: call("create_note_type", {"name": "CssNum", "fields": ["A"], "templates": [{"name": "C", "front": "{{A}}", "back": "x"}], "css": ["a"]}), "css must be text")
_ren = lambda front: {"name": "Basic", "templates": [{"name": "Card 1", "new_name": "Front Side", "front": front}], "confirm_full_sync": True}
check("template rename works", lambda: call("update_note_type", _ren("{{Front}}"))["templates"] == ["Front Side"] or 1/0)
check("repeating the rename is refused, not turned into a new template", lambda: call("update_note_type", _ren("{{Front}} {{Back}}")), "No template named Card 1")
check("still one template after the repeated rename", lambda: [t["name"] for t in col.models.by_name("Basic")["tmpls"]] == ["Front Side"] or 1/0)
call("update_note_type", {"name": "Basic", "templates": [{"name": "Front Side", "new_name": "Card 1"}]})
check("template name in other case edits that template without confirmation", lambda: call("update_note_type", {"name": "Basic", "templates": [{"name": "card 1", "back": "{{FrontSide}}<hr id=answer>{{Back}}!"}]})["templates"] == ["Card 1"] or 1/0)
check("the edit reached Card 1", lambda: col.models.by_name("Basic")["tmpls"][0]["afmt"].endswith("{{Back}}!") or 1/0)
check("rename, then an entry for the old name, unconfirmed: refused (it would add a template)", lambda: call("update_note_type", {"name": "Basic", "templates": [{"name": "Card 1", "new_name": "Ask"}, {"name": "card 1", "front": "{{Front}}?"}]}), "full sync")
check("still just Card 1 after the refused rename-and-edit", lambda: [t["name"] for t in col.models.by_name("Basic")["tmpls"]] == ["Card 1"] or 1/0)
_rev = "Basic (and reversed card)"
check("renaming a template onto its sibling's name in other case is refused (Anki would rename the sibling 'Card 2+')", lambda: call("update_note_type", {"name": _rev, "templates": [{"name": "Card 1", "new_name": "card 2"}]}), "Two templates would be named")
check("two renames onto one name (case and space twins) are refused too", lambda: call("update_note_type", {"name": _rev, "templates": [{"name": "Card 1", "new_name": "X"}, {"name": "Card 2", "new_name": "x "}]}), "Two templates would be named")
check("... and both templates keep their names", lambda: (col.models._clear_cache(), [t["name"] for t in col.models.by_name(_rev)["tmpls"]])[1] == ["Card 1", "Card 2"] or 1/0)
check("renaming a template to its own name in other case still works", lambda: call("update_note_type", {"name": _rev, "templates": [{"name": "Card 2", "new_name": "card 2"}]})["templates"] == ["Card 1", "card 2"] or 1/0)
call("update_note_type", {"name": _rev, "templates": [{"name": "card 2", "new_name": "Card 2"}]})
check("unknown sort_field: clear error", lambda: call("update_note_type", {"name": "Basic", "sort_field": "back"}), "No field named back")
call("update_note_type", {"name": "Basic", "sort_field": "Back", "confirm_full_sync": True})
_sf = call("get_note_type", {"name": "Basic"})["sort_field"]
call("update_note_type", {"name": "Basic", "sort_field": "Front", "confirm_full_sync": True})
check("sort_field echoed from get_note_type (an index) is accepted", lambda: call("update_note_type", {"name": "Basic", "sort_field": _sf, "confirm_full_sync": True}) and col.models.by_name("Basic")["sortf"] == _sf == 1 or 1/0)
call("update_note_type", {"name": "Basic", "sort_field": "Back", "confirm_full_sync": True})
check("sort_field 0 sets the first field (not ignored)", lambda: call("update_note_type", {"name": "Basic", "sort_field": 0, "confirm_full_sync": True}) and col.models.by_name("Basic")["sortf"] == 0 or 1/0)
_scm = col.db.scalar("select scm from col")
check("changing sort_field without confirm_full_sync is refused (Anki marks it a schema change)", lambda: call("update_note_type", {"name": "Basic", "sort_field": "Back"}), "confirm_full_sync=true")
check("... and the sort field and schema stamp are unchanged", lambda: col.models.by_name("Basic")["sortf"] == 0 and col.db.scalar("select scm from col") == _scm or 1/0)
check("setting the sort field it already has needs no confirmation", lambda: call("update_note_type", {"name": "Basic", "sort_field": "Front"}) and col.db.scalar("select scm from col") == _scm or 1/0)
check("sort_field index past the last field: clear error", lambda: call("update_note_type", {"name": "Basic", "sort_field": 5}), "No field named 5")
check("refused field change (rename + unknown remove)", lambda: call("note_type_fields", {"name": "Basic", "rename": {"Back": "Answer"}, "remove": ["Ghost"], "confirm_full_sync": True}), "No field named Ghost")
check("refused note type change (rename + unknown template)", lambda: call("update_note_type", {"name": "Basic", "new_name": "Renamed", "remove_templates": ["Ghost"], "confirm_full_sync": True}), "No template named Ghost")
call("create_note_type", {"name": "OneTmpl", "fields": ["A"], "templates": [{"name": "Only", "front": "{{A}}", "back": "x"}]})
call("add_tags", {"note_ids": [n.id], "tags": ["before_last_tmpl"]})
check("removing the only template: clear refusal, not Anki's bare Exception", lambda: call("update_note_type", {"name": "OneTmpl", "remove_templates": ["Only"], "confirm_full_sync": True}), "at least one card template")
check("... template kept and the earlier write is still the undo step", lambda: [t["name"] for t in col.models.by_name("OneTmpl")["tmpls"]] == ["Only"] and col.undo_status().undo == "AI assistant: add_tags" or 1/0)
check("removing it while adding another in the same call works", lambda: call("update_note_type", {"name": "OneTmpl", "templates": [{"name": "Next", "front": "{{A}}!", "back": "y"}], "remove_templates": ["Only"], "confirm_full_sync": True})["templates"] == ["Next"] or 1/0)
call("update_note_type", {"name": "Basic", "css": ".card{color:blue}"})
col.models._clear_cache()
check("a later edit doesn't save the refused changes", lambda: (col.models.by_name("Basic") is not None and col.models.field_names(col.models.by_name("Basic")) == ["Front", "Back"]) or 1/0)
check("delete unknown note type -> not found", lambda: call("delete_note_type", {"name": "Ghost", "confirm_full_sync": True}), "Note type not found")
check("remove unknown field -> clear error", lambda: call("note_type_fields", {"name": "Basic", "remove": ["Ghost"], "confirm_full_sync": True}), "No field named")
check("adding a field that exists (other case) refused, not added as 'back+'", lambda: call("note_type_fields", {"name": "Basic", "add": ["back"], "confirm_full_sync": True}), "already has a field named back")
check("renaming onto another field's name refused", lambda: call("note_type_fields", {"name": "Basic", "rename": {"Back": "FRONT"}, "confirm_full_sync": True}), "already has a field")
check("the same new field twice in one add refused", lambda: call("note_type_fields", {"name": "Basic", "add": ["Extra", "Extra"], "confirm_full_sync": True}), "already has a field named Extra")
check("reposition to -1 refused (Python would put it before the last field)", lambda: call("note_type_fields", {"name": "Basic", "reposition": {"Front": -1}, "confirm_full_sync": True}), "can go to 0-1")
check("reposition past the end refused", lambda: call("note_type_fields", {"name": "Basic", "reposition": {"Front": 9}, "confirm_full_sync": True}), "can go to 0-1")
check("reposition to 0.9 refused (int() would move the field to 0)", lambda: call("note_type_fields", {"name": "Basic", "reposition": {"Back": 0.9}, "confirm_full_sync": True}), "whole-number position")
check("reposition to true refused (it isn't position 1)", lambda: call("note_type_fields", {"name": "Basic", "reposition": {"Back": True}, "confirm_full_sync": True}), "whole-number position")
check("reposition to null refused clearly, not a raw TypeError", lambda: call("note_type_fields", {"name": "Basic", "reposition": {"Back": None}, "confirm_full_sync": True}), "whole-number position")
check("fields unchanged after those refusals", lambda: col.models.field_names(col.models.by_name("Basic")) == ["Front", "Back"] or 1/0)
check("reposition to 1.0 or \"1\" still works", lambda: [call("note_type_fields", {"name": "Basic", "reposition": {"Front": p}, "confirm_full_sync": True})["fields"] for p in (1.0, "0")] == [["Back", "Front"], ["Front", "Back"]] or 1/0)
check("reposition to a real index still works", lambda: call("note_type_fields", {"name": "Basic", "reposition": {"Front": 1}, "confirm_full_sync": True})["fields"] == ["Back", "Front"] or 1/0)
call("note_type_fields", {"name": "Basic", "reposition": {"Front": 0}, "confirm_full_sync": True})
check("a field's own name in other case is still a rename", lambda: call("note_type_fields", {"name": "Basic", "rename": {"Back": "back"}, "confirm_full_sync": True})["fields"] == ["Front", "back"] or 1/0)
call("note_type_fields", {"name": "Basic", "rename": {"back": "Back"}, "confirm_full_sync": True})
check("create_note_type works", lambda: call("create_note_type", {"name": "EdgeNT", "fields": ["Q", "A"], "templates": [{"name": "C1", "front": "{{Q}}", "back": "{{A}}"}]}))
_twin = call("create_note_type", {"name": "EdgeNT", "fields": ["Q", "A"], "templates": [{"name": "C1", "front": "{{Q}}", "back": "{{A}}"}]})
check("create_note_type with a taken name reports the name Anki gave it", lambda: _twin["name"] == col.models.get(_twin["id"])["name"] != "EdgeNT" or 1/0)
check("get_note_type returns templates", lambda: call("get_note_type", {"name": "EdgeNT"})["templates"][0]["front"] == "{{Q}}" or 1/0)
_ntid = col.models.by_name("EdgeNT")["id"]
check("get_note_type by an id with stray spaces finds it (as deck ids do)", lambda: call("get_note_type", {"name": f" {_ntid} "})["name"] == "EdgeNT" or 1/0)
check("get_note_type by an id given as <id>.0 finds it", lambda: call("get_note_type", {"name": float(_ntid)})["name"] == "EdgeNT" or 1/0)
call("add_tags", {"note_ids": [e1.id], "tags": ["undo_survives_nt"]})
_nts0 = sorted(n.name for n in col.models.all_names_and_ids())
check("create_note_type with no field on a template's front is refused clearly", lambda: call("create_note_type", {"name": "NoField", "fields": ["Q"], "templates": [{"name": "C", "front": "plain", "back": "x"}]}), "Anki refuses this note type")
check("create_note_type with no fields is refused clearly", lambda: call("create_note_type", {"name": "NoFields", "fields": [], "templates": [{"name": "C", "front": "x", "back": "y"}]}), "Anki refuses this note type")
check("create_note_type with one field named twice is refused (Anki would save the second as 'A+')", lambda: call("create_note_type", {"name": "TwinF", "fields": ["A", "a"], "templates": [{"name": "C", "front": "{{A}}", "back": "x"}]}), "Two fields are named a")
check("... also when the twin is NFD or has spaces", lambda: call("create_note_type", {"name": "TwinF2", "fields": ["Größe", unicodedata.normalize("NFD", " Größe ")], "templates": [{"name": "C", "front": "{{Größe}}", "back": "x"}]}), "Two fields are named")
check("create_note_type with one template named twice is refused (Anki would save 'C+')", lambda: call("create_note_type", {"name": "TwinT", "fields": ["A", "B"], "templates": [{"name": "C", "front": "{{A}}", "back": "x"}, {"name": "c ", "front": "{{B}}", "back": "x"}]}), "Two templates are named c ")
check("update_note_type making a front with no field is refused clearly", lambda: call("update_note_type", {"name": "EdgeNT", "templates": [{"name": "C1", "front": "plain"}]}), "Anki refuses this note type")
check("note_type_fields removing every field is refused clearly", lambda: call("note_type_fields", {"name": "EdgeNT", "remove": ["Q", "A"], "confirm_full_sync": True}), "Anki refuses this note type")
check("... and no note type was added or changed", lambda: sorted(n.name for n in col.models.all_names_and_ids()) == _nts0 and col.models.by_name("EdgeNT")["tmpls"][0]["qfmt"] == "{{Q}}" or 1/0)
check("... and the earlier write is still the undo step (Anki's own refusal clears the undo history)", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
call("undo", {})
_d = lambda s: unicodedata.normalize("NFD", s)
call("note_type_fields", {"name": "EdgeNT", "add": ["Größe"], "confirm_full_sync": True})
check("adding a field's decomposed (NFD) twin is refused, not added as 'Größe+'", lambda: call("note_type_fields", {"name": "EdgeNT", "add": [_d("Größe")], "confirm_full_sync": True}), "already has a field named")
check("a field named in NFD is found for a rename", lambda: call("note_type_fields", {"name": "EdgeNT", "rename": {_d("Größe"): "Size"}, "confirm_full_sync": True})["fields"] == ["Q", "A", "Size"] or 1/0)
call("note_type_fields", {"name": "EdgeNT", "remove": ["Size"], "confirm_full_sync": True})
call("update_note_type", {"name": "EdgeNT", "templates": [{"name": "C1", "new_name": "Kärtchen"}]})
check("a template named in NFD edits that template (no new 'Kärtchen+')", lambda: call("update_note_type", {"name": "EdgeNT", "templates": [{"name": _d("Kärtchen"), "front": "{{Q}}!"}]})["templates"] == ["Kärtchen"] or 1/0)
check("a template named with a stray space edits that template too", lambda: call("update_note_type", {"name": "EdgeNT", "templates": [{"name": "Kärtchen ", "front": "{{Q}}"}], "confirm_full_sync": True})["templates"] == ["Kärtchen"] or 1/0)
call("update_note_type", {"name": "EdgeNT", "templates": [{"name": "Kärtchen", "new_name": "C1"}], "new_name": "EdgeNTé"})
check("get_note_type finds a note type named in NFD", lambda: call("get_note_type", {"name": _d("EdgeNTé")})["name"] == "EdgeNTé" or 1/0)
call("update_note_type", {"name": "EdgeNTé", "new_name": "EdgeNT"})

print("== cards")
for bad in (0, 5, -1):
    check(f"answer_card rating {bad} refused", lambda: call("answer_card", {"card_id": e1c, "rating": bad}), "rating must be 1-4")
check("answer_card unknown card refused", lambda: call("answer_card", {"card_id": 1, "rating": 3}), "Card not found")
check("cards_set_due bad spec raises", lambda: raises(lambda: call("cards_set_due", {"card_ids": [e1c], "days": "abc"})))
call("cards_set_due", {"card_ids": [e1c], "days": "100000000"})   # Anki accepts it: due past the year 9999
check("get_cards on a card due past the year 9999 works (no due_date, no OverflowError)", lambda: (lambda c: "due_date" not in c and c["due_in_days"] == 100000000)(call("get_cards", {"card_ids": [e1c]})[0]) or 1/0)
check("... and search_cards including that card works", lambda: call("search_cards", {"query": f"cid:{e1c}"})["returned"] == 1 or 1/0)
call("undo", {})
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
rv = mk("rv", deck=1); rvc = rv.cards()[0].id; col.db.execute("update cards set type=2, queue=2, due=?, ivl=10 where id=?", col.sched.today, rvc)
check("cards_reposition counts only the new cards it moved", lambda: call("cards_reposition", {"card_ids": [rvc, e1c], "start": 5}) == {"repositioned": 1} or 1/0)
col.db.execute("update cards set type=2, queue=2, due=?, ivl=10, reps=1 where id=?", col.sched.today, rvc)
check("study_stats days '0' (a string) means the default 1 day, like 0", lambda: call("study_stats", {"days": "0"})["reviews"] == call("study_stats", {"days": 0})["reviews"] >= 1 or 1/0)
check("study_stats query \" \" (blank) is the whole collection, no raw SearchError",
      lambda: call("study_stats", {"query": " "})["card_counts"] == call("study_stats", {})["card_counts"] or 1/0)
check("study_stats refuses negative days", lambda: call("study_stats", {"days": -3}), "days must be 1 or more")
check("study_stats with a huge window (10**12 days) works, no raw TypeError", lambda: call("study_stats", {"days": 10**12})["reviews"] >= 0 or 1/0)
check("review_history with a limit beyond 64 bits works, no raw DBError", lambda: isinstance(call("review_history", {"query": "deck:*", "limit": 2**63}), list) or 1/0)
check("review_history with a limit below -64 bits works, no raw TypeError", lambda: isinstance(call("review_history", {"query": "deck:*", "limit": -2**64}), list) or 1/0)
check("add_notes writes a number as text", lambda: col.get_note(call("add_notes", {"notes": [{"fields": {"Front": "num", "Back": 42}}]})["results"][0]["note_id"])["Back"] == "42" or 1/0)
check("add_notes refuses a list field clearly", lambda: call("add_notes", {"notes": [{"fields": {"Front": "lst", "Back": ["a"]}}]})["results"][0]["error"].startswith("Field 'Back' must be text") or 1/0)
check("update_notes writes a number as text", lambda: (call("update_notes", {"updates": [{"note_id": e2.id, "fields": {"Back": 7.5}}]}), col.get_note(e2.id)["Back"] == "7.5")[1] or 1/0)
check("update_notes refuses None clearly", lambda: call("update_notes", {"updates": [{"note_id": e2.id, "fields": {"Back": None}}]}), "must be text")
check("add_notes refuses true as a field, not the text 'True'", lambda: call("add_notes", {"notes": [{"fields": {"Front": "boolfield", "Back": True}}]})["results"][0]["error"].startswith("Field 'Back' must be text") or 1/0)
check("update_notes refuses false as a field, not the text 'False'", lambda: call("update_notes", {"updates": [{"note_id": e2.id, "fields": {"Back": False}}]}), "must be text")
check("... and the field still holds what it had", lambda: col.get_note(e2.id)["Back"] == "7.5" or 1/0)
# Anki's default deck (id 1) is "Standard" in a German collection, or renamed by the person: a note with no deck goes there,
# not into a new deck named "Default".
_d1 = col.decks.get(1); _d1_name = _d1["name"]; _d1["name"] = "Inbox"; col.decks.save(_d1)
_nodeck = call("add_notes", {"notes": [{"fields": {"Front": "nodeck-standard"}}]})["results"][0]
check("add_notes with no deck uses the default deck (id 1) when it's been renamed", lambda: col.get_note(_nodeck["note_id"]).cards()[0].did == 1 or 1/0)
check("... and makes no new deck named Default", lambda: col.decks.id_for_name("Default") is None or 1/0)
_d1 = col.decks.get(1); _d1["name"] = _d1_name; col.decks.save(_d1)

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
_cafe = mk("tag café", tags=["café", "caféx"]).id
_tnfd = lambda t: unicodedata.normalize("NFD", t)
call("remove_tags", {"note_ids": [_cafe], "tags": [_tnfd("caféx")]})
check("remove_tags finds a tag given in decomposed Unicode (NFD)", lambda: "caféx" not in col.get_note(_cafe).tags or 1/0)
check("rename_tag finds a tag given in NFD", lambda: call("rename_tag", {"old": _tnfd("café"), "new": "coffee"})["notes_changed"] == 1 or 1/0)
call("update_notes", {"updates": [{"note_id": _cafe, "remove_tags": [_tnfd("coffee")], "add_tags": [_tnfd("thé")]}]})
check("update_notes remove_tags in NFD removes, add_tags is stored as NFC", lambda: col.get_note(_cafe).tags == ["thé"] or 1/0)
_mods = lambda: col.db.all("select id, mod, usn from notes")
_m0 = _mods()
check("rename_tag with a blank old tag is refused", lambda: call("rename_tag", {"old": " ", "new": "x"}), "old is blank")
check("rename_tag with an empty old tag is refused", lambda: call("rename_tag", {"old": "", "new": "x"}), "old is blank")
call("add_tags", {"note_ids": [e1.id], "tags": ["undo_survives_tag"]})
check("rename_tag to a name with a space is refused", lambda: call("rename_tag", {"old": "undo_survives_tag", "new": "a b"}), "can't contain spaces")
check("rename_tag to an empty name is refused", lambda: call("rename_tag", {"old": "undo_survives_tag", "new": ""}), "new is blank")
check("... and the earlier write is still the undo step (Anki's refusal would clear the undo history)", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
call("undo", {})
check("... which undo then reverts", lambda: "undo_survives_tag" not in col.get_note(e1.id).tags or 1/0)
check("... and no note was rewritten", lambda: _mods() == _m0 or 1/0)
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
tools.MAX_MEDIA_BYTES = real_max
def serve(body): requests.get = lambda url, **k: types.SimpleNamespace(is_redirect=False, headers={}, raise_for_status=lambda: None, raw=types.SimpleNamespace(read=lambda n, decode_content=True: body))
_mf0 = sorted(os.listdir(mdir))
serve(b"")
check("an empty download is refused (it was stored as a picture of 0 bytes)", lambda: sm("http://public.example/x.png"), "is empty")
for _page in (b"<!DOCTYPE html><html>Please sign in</html>", b"\n <html lang='en'>", b"<!-- x --><!doctype html>"):
    serve(_page)
    check(f"a web page instead of the picture is refused ({_page[:15]})", lambda: sm("http://public.example/x.png"), "gave a web page")
for _page in (b'<?xml version="1.0"?>\n<!DOCTYPE html><html>Sign in</html>', b"<head><title>Login</title></head>", b'<?xml version="1.0"?><Error><Code>AccessDenied</Code></Error>',
              b'{"error": "not found"}', "<!DOCTYPE html><html>".encode("utf-16"), b" \r\n "):
    serve(_page)
    check(f"an error message instead of the picture is refused ({_page[:22]})", lambda: sm("http://public.example/x.png"), "not the file itself")
check("... and none of them left a file", lambda: sorted(os.listdir(mdir)) == _mf0 or 1/0)
for _ext, _body in ((".mp3", b"\xff\xfb\x90\0"), (".mp3", b"ID3\4"), (".aac", b"\xff\xf1P"), (".jpg", b"\xff\xd8\xff\xe0"), (".woff2", b"wOF2"), (".pdf", b"%PDF-1.7")):
    serve(_body)
    check(f"a real {_ext} ({_body!a}) is still stored from a URL", lambda: call("store_media", {"filename": "realfile" + _ext, "url": "http://public.example/f"})["bytes"] == len(_body) or 1/0)
serve(b'{"a": 1}')
check("... but JSON asked for as .json is stored", lambda: call("store_media", {"filename": "d.json", "url": "http://public.example/d"})["bytes"] == 8 or 1/0)
serve(b"<!DOCTYPE html><html>Hi</html>")
check("a web page asked for as .html is still stored", lambda: call("store_media", {"filename": "page.html", "url": "http://public.example/p"})["bytes"] == 30 or 1/0)
serve(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>")
check("an SVG picture is still stored", lambda: call("store_media", {"filename": "x.svg", "url": "http://public.example/x.svg"})["bytes"] == 46 or 1/0)
tools.MAX_MEDIA_BYTES = 10
_e0 = os.path.join(os.path.dirname(tmp), os.path.basename(tmp) + "_empty.png"); open(_e0, "wb").close()
check("an empty local file is refused", lambda: call("store_media", {"filename": "e.png", "path": _e0}), "is empty"); os.remove(_e0)
big = os.path.join(os.path.dirname(tmp), os.path.basename(tmp) + "_big.png"); open(big, "wb").write(b"x" * 11)
check("oversized local file refused", lambda: call("store_media", {"filename": "b.png", "path": big}), "larger than")
tools.MAX_MEDIA_BYTES, socket.getaddrinfo, requests.get = real_max, real_gai, real_get
for bad in ("", "/", "*"):  # Anki cleans these to nothing and then fails to write the media folder itself
    check(f"store_media name {bad!r} refused plainly", lambda: call("store_media", {"filename": bad, "data_base64": "eA=="}), "not a usable file name")
for bad in ("", ".", "..", "a/"):  # these all point at the media folder itself
    check(f"get_media name {bad!r} is 'No media file'", lambda: call("get_media", {"filename": bad}), "No media file")
call("add_tags", {"note_ids": [nid0], "tags": ["emptylist"]}) if (nid0 := col.find_notes("")[0]) else None
for tname, targs, msg in (("update_notes", {"updates": []}, "at least one update"), ("delete_decks", {"decks": []}, "at least one deck"),
                          ("delete_media", {"filenames": []}, "at least one file name")):
    check(f"{tname} with an empty list is refused", lambda: call(tname, targs), msg)
    check(f"{tname} refusal leaves the earlier write undoable", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
col.db.execute("update notes set mod = 1, usn = 0")
call("add_tags", {"note_ids": [nid0], "tags": ["emptytags"]})   # a raw SQL write clears undo: a fresh probe write
_rt_before = col.db.all("select id, mod, usn from notes order by id")
for _rt in ([], [""], [" "], ""):
    check(f"remove_tags tags {_rt!r} is refused (Anki would rewrite every note and remove nothing)", lambda: call("remove_tags", {"query": "deck:*", "tags": _rt}), "at least one tag")
check("... no note was rewritten (mod/usn unchanged, nothing to sync)", lambda: col.db.all("select id, mod, usn from notes order by id") == _rt_before or 1/0)
check("... and the earlier write is still the undo step", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
col.db.execute("update cards set mod = 1 where id = ?", e1c); _e1c_mod = col.db.first("select mod, usn from cards where id=?", e1c)
call("add_tags", {"note_ids": [nid0], "tags": ["emptyobject"]})   # a raw SQL write clears undo: a fresh probe write
for tname, targs, msg in (("cards_edit", {"card_ids": [e1c], "set": {}}, "at least one attribute"),
                          ("update_deck_options", {"deck": "Default", "changes": {}}, "no option to change"),
                          ("update_deck_options", {"deck": "Default", "changes": {"id": 1, "mod": 5}}, "no option to change"),
                          ("update_deck_options", {"deck": "Default", "changes": {"new": {}, "rev": {}}}, "no option to change")):
    check(f"{tname} with nothing to change is refused", lambda: call(tname, targs), msg)
    check(f"{tname} refusal leaves the earlier write undoable", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
check("cards_edit with nothing to set leaves the card unmodified (no sync)", lambda: col.db.first("select mod, usn from cards where id=?", e1c) == _e1c_mod or 1/0)
call("delete_media", {"filenames": ["up.png"]})
check("delete_media removes the file from media", lambda: ("up.png" not in os.listdir(mdir)) or 1/0)
check("list_media pattern", lambda: all(f.endswith(".png") for f in call("list_media", {"pattern": "*.PNG"})["files"]) or 1/0)
check("list_media limit -1 lists every file, not all but the last", lambda: (lambda r: len(r["files"]) == r["total"] == len(os.listdir(mdir)) > 0)(call("list_media", {"limit": -1})) or 1/0)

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
# Half an emoji (an unpaired surrogate, valid JSON escape "\ud83d"): Anki can't encode it, and a reply echoing it
# couldn't be encoded at all, so the app got no answer.
half = lambda name, args: post({"id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
r = half("get_media", {"filename": "pic\ud83d.png"})
check("half-emoji file name: a reply, refused plainly", lambda: r[0] == 200 and r[1]["result"]["isError"] and "broken character" in r[1]["result"]["content"][0]["text"] or 1/0)
r = half("search_notes", {"query": "heart \ud83d"})
check("half-emoji query: a plain refusal, not a raw UnicodeEncodeError", lambda: "query contains a broken character" in r[1]["result"]["content"][0]["text"] or 1/0)
r = half("add_notes", {"notes": [{"deck": "Default", "note_type": "Basic", "fields": {"Front": "ok", "Back": "x\udc00"}}]})
check("half-emoji inside a note: refused naming where it is", lambda: "notes[0].fields.Back contains a broken character" in r[1]["result"]["content"][0]["text"] or 1/0)
check("... and nothing was added", lambda: col.find_notes("Front:ok") == [] or 1/0)
check("half-emoji tool name still gets a reply", lambda: half("nope\ud83d", {})[1]["result"]["isError"] or 1/0)
check("half-emoji method name still gets -32601", lambda: post({"id": 1, "method": "x\ud83d"})[1]["error"]["code"] == -32601 or 1/0)
_deep = b"[" * 100_000 + b"]" * 100_000   # too deep for Python's JSON reader: a RecursionError, not a ValueError
def _answered(fn, status):
    """fn() gives this HTTP status; a dropped connection is a plain failure."""
    try: return fn() == status
    except (http.client.HTTPException, OSError, RecursionError, TypeError): return False
check("JSON nested too deep -> 400 (the connection was dropped without a reply)", lambda: _answered(lambda: post(None, raw=_deep)[0], 400) or 1/0)
check("a token with a non-ASCII character -> 401 (no reply either)", lambda: _answered(lambda: post({"id": 1, "method": "ping"}, token="ték")[0], 401) or 1/0)
remote = load("remote")
va, remote._valid_access, remote.handle_mcp = remote._valid_access, (lambda auth: "An app"), server.handle
r = remote.handle_request({"base": "https://r/u/i", "relay": "https://r", "id": "i"}, {"path": "/mcp", "method": "POST", "headers": {"Authorization": "Bearer x"},
                          "body": base64.b64encode(json.dumps({"id": 1, "method": "x\ud83d"}).encode()).decode()})
_relayed = lambda path: remote.handle_request({"base": "https://r/u/i", "relay": "https://r", "id": "i"}, {"path": path, "method": "POST", "headers": {}, "raw": _deep})[0]
check("relay path: JSON nested too deep -> 400 for a message and for an app's registration", lambda: _answered(lambda: _relayed("/mcp"), 400) and _answered(lambda: _relayed("/register"), 400) or 1/0)
remote._valid_access = va
check("relay path: half-emoji method name still gets a JSON reply", lambda: r[0] == 200 and json.loads(r[2])["error"]["code"] == -32601 or 1/0)
httpd.shutdown(); httpd.server_close()

print("== borrowed cards keep their home due date")
import datetime
bd = col.decks.id("EdgeBorrowHome"); bcs = [mk(f"borrow {i}", deck=bd).cards()[0].id for i in range(2)]
call("cards_set_due", {"card_ids": bcs, "days": "5"})
col.db.execute("update cards set type=3, queue=3, due=?, left=1001 where id=?", col.sched.today + 2, bcs[1])   # day learning
call("filtered_deck", {"name": "EdgeBorrowCram", "search": "deck:EdgeBorrowHome", "limit": 10})
bget = {c["card_id"]: c for c in call("get_cards", {"card_ids": bcs})}
check("get_cards: a review card in a filtered deck is due in 5 days (its home day), not 1753",
      lambda: bget[bcs[0]]["deck"] == "EdgeBorrowCram" and bget[bcs[0]]["due_in_days"] == 5
      and bget[bcs[0]]["due_date"] == (datetime.date.today() + datetime.timedelta(days=5)).isoformat() or 1/0)
check("get_cards: a day-learning card in a filtered deck is due in 2 days", lambda: bget[bcs[1]]["due_in_days"] == 2 or 1/0)
check("search_cards agrees", lambda: {c["card_id"]: c["due_in_days"] for c in call("search_cards", {"query": "deck:EdgeBorrowCram"})["cards"]} == {bcs[0]: 5, bcs[1]: 2} or 1/0)
blc = mk("borrow learning", deck=bd).cards()[0].id; call("answer_card", {"card_id": blc, "rating": 1})   # learning: due is a time
call("filtered_deck", {"name": "EdgeBorrowCram2", "search": f"cid:{blc}", "limit": 10})
check("get_cards: a learning card in a filtered deck shows its home due time, not 1969",
      lambda: (lambda c: c["queue"] == "learning" and c["due_date"][:10] == datetime.date.fromtimestamp(col.card_stats_data(blc).due_date).isoformat())(call("get_cards", {"card_ids": [blc]})[0]) or 1/0)
# With FSRS, Anki keeps difficulty in the revlog's factor column (100-1100; card info shows "D:42%"), not an ease.
col.set_config("fsrs", True)
fsc = mk("fsrs history").cards()[0].id; call("answer_card", {"card_id": fsc, "rating": 3})
fsh = call("review_history", {"card_ids": [fsc]})[0]; fsf = col.db.scalar("select factor from revlog where cid=?", fsc)
check("review_history: an FSRS review shows its difficulty as Anki's card info does, not as an ease of 0.2",
      lambda: 100 < fsf <= 1100 and "ease" not in fsh and fsh["difficulty"] == round((fsf - 100) / 1000, 3) or 1/0)
col.set_config("fsrs", False)
check("review_history: an SM-2 review still shows its ease", lambda: call("review_history", {"card_ids": [e1c]})[0].get("ease") in (None, 2.5) and all("difficulty" not in r for r in call("review_history", {"card_ids": [e1c]})) or 1/0)

print("== update_notes: tags null means not given")
_nt = mk("null tags"); call("update_notes", {"updates": [{"note_id": _nt.id, "tags": ["keep", "me"]}]})
call("update_notes", {"updates": [{"note_id": _nt.id, "fields": {"Back": "new"}, "tags": None}]})
check("update_notes with tags null keeps the note's tags (it erased them all)", lambda: (lambda n: (n["Back"], sorted(n.tags)) == ("new", ["keep", "me"]))(col.get_note(_nt.id)) or 1/0)
call("update_notes", {"updates": [{"note_id": _nt.id, "tags": []}]})
check("... and tags [] still removes them all", lambda: col.get_note(_nt.id).tags == [] or 1/0)

print("== list filters find names typed in decomposed Unicode")
_nfd = lambda s: __import__("unicodedata").normalize("NFD", s)
call("create_deck", {"name": "Crème Brûlée"}); call("add_tags", {"note_ids": [_nt.id], "tags": ["crème::brûlée", "Weißbrot"]})
call("store_media", {"filename": "crème.txt", "data_base64": "YWJj"})
check("list_decks filter in NFD finds the deck", lambda: [d["name"] for d in call("list_decks", {"filter": _nfd("crème*")})] == ["Crème Brûlée"] or 1/0)
check("list_tags filter in NFD finds the tag", lambda: call("list_tags", {"filter": _nfd("crème::*")}) == ["crème::brûlée"] or 1/0)
check("list_media pattern in NFD finds the file", lambda: call("list_media", {"pattern": _nfd("crème*")})["files"] == ["crème.txt"] or 1/0)
check("list_tags filter folds ß like list_decks (Anki files WEISSBROT under Weißbrot)", lambda: call("list_tags", {"filter": "WEISSBROT"}) == ["Weißbrot"] or 1/0)
check("a filter without the accent still doesn't match", lambda: call("list_decks", {"filter": "Creme*"}) == [] or 1/0)

print("== a limit of zero sent as text")
check("review_history limit \"0\" is the default, as 0 is (it returned no entries)", lambda: len(call("review_history", {"card_ids": [e1c], "limit": "0"})) == len(call("review_history", {"card_ids": [e1c], "limit": 0})) > 0 or 1/0)

print("== cards_edit sets stored attributes only")
_ce = [mk(f"edit attr {i}").cards()[0].id for i in range(2)]; _cerow = lambda: col.db.all("select * from cards order by id")
_ceb = _cerow()
for _k in ("user_flag", "question", "note", "timer_started", "col", "_x", "userFlag", "isEmpty", "a", "Flags"):
    check(f"cards_edit set {_k} refused (it said edited and changed nothing)", lambda: call("cards_edit", {"card_ids": [_ce[0]], "set": {_k: 3}}), "attribute")
check("cards_edit set id refused (it overwrote the other card)", lambda: call("cards_edit", {"card_ids": [_ce[0]], "set": {"id": _ce[1]}}), "not a card attribute that can be set")
check("... and no card changed", lambda: _cerow() == _ceb or 1/0)
check("cards_edit still sets every scheduling attribute", lambda: call("cards_edit", {"card_ids": [_ce[0]], "set": {"due": 4, "ivl": 3, "factor": 2100, "reps": 2, "lapses": 1, "left": 0, "queue": 2, "type": 2, "odue": 0, "odid": 0, "flags": 2, "custom_data": ""}})["edited"] == 1 and col.db.first("select due, ivl, factor, reps, lapses, queue, type, flags from cards where id=?", _ce[0]) == [4, 3, 2100, 2, 1, 2, 2, 2] or 1/0)

print("== list_media lists files, not folders")
os.makedirs(os.path.join(col.media.dir(), "a_subfolder"), exist_ok=True)
check("list_media leaves out a subfolder of the media folder", lambda: "a_subfolder" not in (r := call("list_media", {"limit": -1}))["files"] and r["total"] == len(r["files"]) > 0 or 1/0)
os.rmdir(os.path.join(col.media.dir(), "a_subfolder"))

print("== sql_query: a WITH query ending in a comment")
check("sql_query WITH ... -- comment works (raw 'incomplete input' error)", lambda: call("sql_query", {"sql": "with x as (select 1 a) select a from x -- the answer"})["rows"] == [[1]] or 1/0)
check("... and a write behind a WITH is still refused", lambda: call("sql_query", {"sql": "with x as (select 1) delete from notes -- x"}), "syntax error")
check("... also with a comment that tries to close the bracket", lambda: call("sql_query", {"sql": "with x as (select 1) select 1) -- x"}), "syntax error")

print("== change_note_type field_map typed in decomposed Unicode")
call("create_note_type", {"name": "Maß", "fields": ["Größe", "Länge"], "templates": [{"name": "c", "front": "{{Größe}}", "back": "x"}]})
_mz = mk("12", "34", nt="Maß")
check("field_map keys and values in NFD find their fields (was: 'has no field named Größe (has Größe)')", lambda: call("change_note_type", {"note_ids": [mk("56", "78").id], "new_note_type": "Maß", "field_map": {"Front": _nfd("Länge"), "Back": _nfd("GrößE")}, "confirm_full_sync": True})["converted"] == 1 and col.db.scalar("select count() from notes where flds = '78\x1f56'") == 1 or 1/0)
check("... on the old note type's side too", lambda: call("change_note_type", {"note_ids": [_mz.id], "new_note_type": "Basic", "field_map": {_nfd("Größe"): "Back", _nfd("Länge"): "Front"}, "confirm_full_sync": True}) and col.get_note(_mz.id).fields == ["34", "12"] or 1/0)

print("== cards_bury doesn't claim suspended cards")
_bs = [mk(f"bury or suspend {i}").cards()[0].id for i in range(3)]; call("cards_suspend", {"card_ids": _bs[:2]})
check("cards_bury counts only the card it buried and says 2 stay suspended (it said 3 buried)", lambda: call("cards_bury", {"card_ids": _bs}) == {"cards": 1, "buried": True, "left_suspended": 2} and [col.get_card(c).queue for c in _bs] == [-1, -1, -3] or 1/0)
check("without suspended cards the reply is as before", lambda: call("cards_bury", {"card_ids": _bs[2:]}) == {"cards": 1, "buried": True} or 1/0)

print("== unknown keys in note, update and template objects")
_uk = mk("unknown keys", "back", tags=["kept"]); _un = n_count(); _q0 = col.models.by_name("Basic")["tmpls"][0]["qfmt"]
check("add_notes with deckName/modelName is refused, not put in Default as Basic", lambda: "deckName, modelName" in call("add_notes", {"notes": [{"deckName": "Spanish", "modelName": "Cloze", "fields": {"Front": "hola"}}]})["results"][0]["error"] and n_count() == _un or 1/0)
check("update_notes with a misspelled key refused (it said updated and changed nothing)", lambda: call("update_notes", {"updates": [{"note_id": _uk.id, "add_tags": ["x"]}, {"note_id": _uk.id, "Tags": ["y"]}]}), "Unknown key in an update: Tags")
check("... and no other update in the list was applied", lambda: col.get_note(_uk.id).tags == ["kept"] or 1/0)
check("update_note_type templates with qfmt/afmt refused (it said edited and changed nothing)", lambda: call("update_note_type", {"name": "Basic", "templates": [{"name": "Card 1", "qfmt": "NEW {{Front}}"}]}), "Unknown key in a template: qfmt")
check("... the template is as it was", lambda: col.models.by_name("Basic")["tmpls"][0]["qfmt"] == _q0 or 1/0)
check("create_note_type templates with an unknown key refused", lambda: call("create_note_type", {"name": "UK", "fields": ["F"], "templates": [{"name": "c", "front": "{{F}}", "back": "x", "css": "y"}]}), "Unknown key in a template: css")
check("a note read with get_notes can still be sent back to update_notes and add_notes", lambda: call("update_notes", {"updates": call("get_notes", {"note_ids": [_uk.id]})})["updated"] == 1 and call("add_notes", {"notes": call("get_notes", {"note_ids": [_uk.id]}), "allow_duplicates": True})["added"] == 1 or 1/0)

print("== gui_answer takes 1-4 only")
_pressed = []; mw.state = "review"; mw.reviewer = types.SimpleNamespace(state="answer", _answerCard=_pressed.append)
for _r in (2.9, 0, 5, -1):
    check(f"gui_answer rating {_r} refused, as answer_card refuses it (Anki would grade it Easy)", lambda: call("gui_answer", {"rating": _r}), "rating must be 1-4")
check("... and nothing was pressed", lambda: _pressed == [] or 1/0)
check("gui_answer 1-4 still press that button", lambda: [call("gui_answer", {"rating": r}) for r in (1, 2, 3, "4")] and _pressed == [1, 2, 3, 4] or 1/0)
del mw.state, mw.reviewer

print("== gui_add_cards says when the deck or note type isn't there")
_opened = []; aqt.dialogs = types.SimpleNamespace(open=lambda *a: _opened.append(types.SimpleNamespace(notetype_chooser=types.SimpleNamespace(), deck_chooser=types.SimpleNamespace())) or _opened[-1])
mk("for the study room", deck=col.decks.id("Source")); call("filtered_deck", {"name": "Study room", "search": "deck:Source"})
check("gui_add_cards with an unknown deck refused (it said 'Add window opened.')", lambda: call("gui_add_cards", {"deck": "No such deck"}), "Deck not found")
check("... with an unknown note type", lambda: call("gui_add_cards", {"note_type": "No such type"}), "Note type not found")
check("... with a filtered deck, as add_notes refuses it", lambda: call("gui_add_cards", {"deck": "Study room"}), "filtered deck")
check("... and no window was opened", lambda: _opened == [] or 1/0)
check("gui_add_cards presets a real deck and note type", lambda: call("gui_add_cards", {"deck": "source", "note_type": "Cloze"}) and (_opened[-1].deck_chooser.selected_deck_id, _opened[-1].notetype_chooser.selected_notetype_id) == (col.decks.id_for_name("Source"), col.models.id_for_name("Cloze")) or 1/0)
check("gui_add_cards with neither still opens", lambda: call("gui_add_cards", {}) == "Add window opened." and len(_opened) == 2 or 1/0)
del aqt.dialogs

print("== get_media never sends half a file")
_gm = lambda n: server._call_tool({"name": "get_media", "arguments": {"filename": n}}, "test")
for _n, _size in (("small.mp3", 590_000), ("large.mp3", 700_000)):
    call("store_media", {"filename": _n, "data_base64": base64.b64encode(os.urandom(_size)).decode()})
check("a file that fits the reply comes back whole", lambda: base64.b64decode(json.loads(_gm("small.mp3")["content"][0]["text"])["data_base64"]) == open(os.path.join(col.media.dir(), "small.mp3"), "rb").read() or 1/0)
check("a bigger one is refused (its base64 was cut off in the middle)", lambda: _gm("large.mp3")["isError"] and "too big to send (700,000 bytes" in _gm("large.mp3")["content"][0]["text"] or 1/0)

print("== update_notes with another note type")
_wt = mk("wrong type", "back", tags=["kept"])
check("update_notes with another note_type is refused (it said updated and left the type as it was)", lambda: call("update_notes", {"updates": [{"note_id": _wt.id, "add_tags": ["x"]}, {"note_id": _wt.id, "note_type": "Cloze"}]}), "change_note_type")
check("... an unknown one too", lambda: call("update_notes", {"updates": [{"note_id": _wt.id, "note_type": "No such type"}]}), "Note type not found")
check("... and nothing was applied", lambda: col.get_note(_wt.id).tags == ["kept"] or 1/0)
check("the note's own type, by name, id or null, is still accepted", lambda: [call("update_notes", {"updates": [{"note_id": _wt.id, "note_type": t, "tags": ["ok"]}]}) for t in ("Basic", _wt.mid, None)] and col.get_note(_wt.id).tags == ["ok"] or 1/0)

print("== a preset can't take another preset's name")
for _d2, _p2 in (("Preset deck A", "Prä One"), ("Preset deck B", "Preset Two")):
    call("create_deck", {"name": _d2}); call("set_deck_preset", {"decks": [_d2], "preset": _p2})
_pn = lambda: sorted(c["name"] for c in col.decks.all_config()); _pn0 = _pn()
for _n2 in ("Prä One", _nfd("Prä One")):
    check("update_deck_options renaming a preset onto another's name is refused (it left two with one name)", lambda: call("update_deck_options", {"deck": "Preset deck B", "changes": {"name": _n2, "new": {"perDay": 3}}}), "already named")
check("... and nothing was changed", lambda: _pn() == _pn0 and col.decks.config_dict_for_deck_id(col.decks.id("Preset deck B"))["new"]["perDay"] != 3 or 1/0)
check("its own name sent back, and a free name, still work", lambda: call("update_deck_options", {"deck": "Preset deck B", "changes": {"name": "Preset Two", "new": {"perDay": 4}}}) and call("update_deck_options", {"deck": "Preset deck B", "changes": {"name": "Preset Three"}})["preset"] == "Preset Three" and "Preset Three" in _pn() or 1/0)

print("== tags named like Anki's tag: search words")
_kw = {"none": 2, "none::kid": 1, "re:^z": 1, "re:[": 1, "nc:café": 1, 're:a"b': 1}   # "none" counts its child too
for _t in _kw:
    call("add_notes", {"notes": [{"fields": {"Front": f"kw {_t}", "Back": "b"}, "tags": [_t]}]})
_untagged = col.find_notes("tag:none")
_kwc = lambda: {d["tag"]: d["notes"] for d in call("list_tags", {"with_counts": True}) if d["tag"] in _kw}
check("list_tags counts work with a tag named 're:[' (Anki's regex parser failed the whole list)", lambda: _kwc())
check("a tag named 'none' is counted, not the untagged notes; 're:' and 'nc:' tags are counted literally", lambda: len(_untagged) > 2 and _kwc() == _kw or 1/0)

print("== find_duplicates on a field named like a search keyword")
_kf = ["Word", "Tag", "Added", "Is", "Flag", "Note", "nid", "has-cd"]
call("create_note_type", {"name": "Keyword fields", "fields": _kf, "templates": [{"name": "C", "front": "{{Word}}", "back": "x"}]})
_kn = [call("add_notes", {"notes": [{"note_type": "Keyword fields", "fields": {f: "same" for f in _kf}}], "allow_duplicates": True})["results"][0]["note_id"] for _ in range(2)]
for _f in _kf:
    check(f"find_duplicates finds twins in a field named {_f}", lambda: call("find_duplicates", {"field": _f, "query": "note:Keyword*"}) == [{"value": "same", "note_ids": _kn}] or 1/0)
check("... also with an OR query, and an unknown field finds nothing", lambda: call("find_duplicates", {"field": "tag", "query": f"nid:{_kn[0]} OR nid:{_kn[1]}"}) == [{"value": "same", "note_ids": _kn}] and call("find_duplicates", {"field": "No such"}) == [] or 1/0)

print("== a deck option of the wrong type that Python calls equal")
call("create_deck", {"name": "Typed options"}); call("set_deck_preset", {"decks": ["Typed options"], "preset": "Typed"})
_to = lambda ch: call("update_deck_options", {"deck": "Typed options", "changes": ch})
_tc = lambda: {k: v for k, v in col.decks.config_dict_for_deck_id(col.decks.id("Typed options")).items() if k != "mod"}
_to({"new": {"perDay": 7, "delays": [3, 30, 300], "order": 0, "bury": False}, "rev": {"perDay": 77, "ease4": 1.5}, "lapse": {"delays": [25], "mult": 0.3, "leechFails": 4}})
_tb = _tc()
check("whole-number steps are still stored", lambda: (_tb["new"]["delays"], _tb["lapse"]["delays"], _tb["new"]["perDay"]) == ([3, 30, 300], [25], 7) or 1/0)
for _ch, _why in (({"new": {"bury": 0}}, "it reset the steps, order and daily limit"), ({"rev": {"bury": 0}}, "it reset the review limit"),
                  ({"new": {"perDay": False}}, "it stored 0 new cards a day"), ({"lapse": {"mult": False}}, "it reset the lapse section"),
                  ({"new": {"initialFactor": 2500.0}}, "it reset the new section"), ({"new": {"ints": [True, 4, 0]}}, "a list item")):
    check(f"update_deck_options {_ch} refused ({_why})", lambda: _to(_ch), "can't store")
check("... and every option is as it was", lambda: _tc() == _tb or 1/0)
check("true/false options and whole numbers for decimals still work", lambda: _to({"new": {"bury": True}, "lapse": {"mult": 0}, "rev": {"ease4": 2}}) and (_tc()["new"]["bury"], _tc()["new"]["perDay"], _tc()["lapse"]["mult"], _tc()["rev"]["ease4"]) == (True, 7, 0, 2) or 1/0)

print("== note_type_fields: several fields moved in one call")
import itertools as _it
call("create_note_type", {"name": "Seating", "fields": ["A", "B", "C", "D"], "templates": [{"name": "C", "front": "{{A}}", "back": "x"}]})
_sn = call("add_notes", {"notes": [{"note_type": "Seating", "fields": {f: "text " + f for f in "ABCD"}}]})["results"][0]["note_id"]
_seat = lambda r: call("note_type_fields", {"name": "Seating", "reposition": r, "confirm_full_sync": True})["fields"]
check("{A: 1, B: 2} puts A at 1 and B at 2 (A ended up at 0)", lambda: _seat({"A": 1, "B": 2}) == ["C", "A", "B", "D"] or 1/0)
check("every pair of fields ends up at the two positions asked for, the others keep their order", lambda: all(
    (lambda was, got: got[i] == x and got[j] == y and [f for f in got if f not in (x, y)] == [f for f in was if f not in (x, y)])(call("get_note_type", {"name": "Seating"})["fields"], _seat({x: i, y: j}))
    for x, y in _it.permutations("ABCD", 2) for i, j in ((0, 3), (3, 0), (1, 2), (2, 1))) or 1/0)
check("every full order comes out as asked", lambda: all(_seat({f: i for i, f in reversed(list(enumerate(p)))}) == list(p) for p in _it.permutations("ABCD")) or 1/0)
check("each field keeps its own text", lambda: call("get_notes", {"note_ids": [_sn]})[0]["fields"] == {f: "text " + f for f in "ABCD"} or 1/0)
_was = call("get_note_type", {"name": "Seating"})["fields"]
check("two fields sent to one position refused (the last one won, silently)", lambda: _seat({"A": 2, "B": 2}), "its own position")
check("... and nothing moved", lambda: call("get_note_type", {"name": "Seating"})["fields"] == _was or 1/0)

print("== a field name typed in decomposed Unicode (as copied from a Mac)")
_nfd = lambda s: __import__("unicodedata").normalize("NFD", s)
call("create_note_type", {"name": "Maße", "fields": ["Wort", "Größe"], "templates": [{"name": "C", "front": "{{Wort}}", "back": "x"}]})
_mn = call("add_notes", {"notes": [{"note_type": "Maße", "fields": {"Wort": "big", "Größe": "big"}}]})["results"][0]["note_id"]
check("find_replace finds the field (it changed nothing and said 0)", lambda: call("find_replace", {"note_ids": [_mn], "search": "big", "replacement": "small", "field": _nfd("Größe")}) == {"notes_changed": 1} or 1/0)
check("... and changes only that field", lambda: call("get_notes", {"note_ids": [_mn]})[0]["fields"] == {"Wort": "big", "Größe": "small"} or 1/0)
check("update_note_type sort_field finds it too (it said 'No field named Größe (has Wort, Größe)')", lambda: call("update_note_type", {"name": "Maße", "sort_field": _nfd("Größe"), "confirm_full_sync": True}) and col.models.by_name("Maße")["sortf"] == 1 or 1/0)

print("== first fields with characters Anki drops on saving")
_ctl = lambda v: call("add_notes", {"notes": [{"fields": {"Front": v}}]})["results"][0]
check("a first field with Windows line ends is added", lambda: _ctl("ctl one\r\nctl two")["note_id"])
check("... and the same text again is a duplicate (it was added every time)", lambda: "Duplicate" in _ctl("ctl one\r\nctl two")["error"] or 1/0)
check("... also with plain line ends or a stray control character from a PDF", lambda: all("Duplicate" in _ctl(v)["error"] for v in ("ctl one\nctl two", "ctl one\nctl\x0c two", "ctl\x1f one\nctl two")) or 1/0)
check("a first field of only such characters is empty (it added a blank note)", lambda: all("empty" in _ctl(v)["error"] for v in ("\x00", "\r", "\x1f\x7f")) or 1/0)
_cn = _ctl("ctl\ttab\u200b zero-width")["note_id"]
check("tabs and other characters are kept", lambda: call("get_notes", {"note_ids": [_cn]})[0]["fields"]["Front"] == "ctl\ttab\u200b zero-width" or 1/0)
check("DROPPED_CHARS is exactly what Anki drops", lambda: (lambda n: [setattr(n, "fields", ["x" + "".join(map(chr, range(256))), ""]), col.update_note(n), n.load()] and n["Front"] == ("x" + "".join(map(chr, range(256)))).translate(tools.DROPPED_CHARS))(col.get_note(_cn)) or 1/0)

print("== update_note_type: null for a side that stays as it is")
_side = lambda **t: call("update_note_type", {"name": "Seating", "templates": [{"name": "C", **t}]}) and [(t["front"], t["back"]) for t in call("get_note_type", {"name": "Seating"})["templates"]]
check("front null keeps the front and saves the back (it failed with a raw JsonError)", lambda: _side(front=None, back="new back", new_name=None) == [("{{A}}", "new back")] or 1/0)
check("back null keeps the back and saves the front", lambda: _side(front="{{B}}", back=None) == [("{{B}}", "new back")] or 1/0)
check('back "" still empties it', lambda: _side(back="") == [("{{B}}", "")] or 1/0)

print("== update_notes: tags written with spaces")
_sp = mk("spaced tags", tags=["keep"])
_st = lambda **u: call("update_notes", {"updates": [{"note_id": _sp.id, **u}]}) and sorted(col.get_note(_sp.id).tags)
check("add_tags with a space adds two tags, as Anki splits them", lambda: _st(add_tags=["heart failure"]) == ["failure", "heart", "keep"] or 1/0)
check("remove_tags with the same text removes them (it removed nothing and said updated)", lambda: _st(remove_tags=["heart failure"]) == ["keep"] or 1/0)
check("... also with an ideographic space, or added in the same update", lambda: (_st(add_tags=["x\u3000z"], remove_tags=["x\u3000z"]), _st(add_tags=["a b"], remove_tags=["a"])) == (["keep"], ["b", "keep"]) or 1/0)
check("stray spaces around a tag are ignored", lambda: _st(remove_tags=[" b ", " "]) == ["keep"] or 1/0)
check("the remove_tags tool agrees", lambda: (_st(add_tags=["heart failure"]), call("remove_tags", {"note_ids": [_sp.id], "tags": ["heart failure"]}), col.get_note(_sp.id).tags)[2] == ["keep"] or 1/0)

print("== store_media path on Windows: files on another drive than Anki's data")
import ntpath
def _win(path, base="C:\\Users\\me\\AppData\\Roaming\\Anki2"):
    """_safe_local_path with Windows' path rules; every file exists and no link is followed."""
    was, was_base = tools.os, mw.pm.base
    fake = types.SimpleNamespace(**{n: getattr(ntpath, n) for n in ("splitext", "dirname", "commonpath", "normcase", "sep")},
                                 expanduser=lambda p: p, realpath=lambda p: p, isfile=lambda p: True,
                                 abspath=lambda p: "C:\\Users\\me\\addons\\anki_connector\\tools.py")
    tools.os, mw.pm.base = types.SimpleNamespace(path=fake, sep="\\"), base
    try:
        return tools._safe_local_path(path)
    finally:
        tools.os, mw.pm.base = was, was_base
check("a picture on D: can be stored (it failed with \"Paths don't have the same drive\")", lambda: _win("D:\\Photos\\heart.png") == "D:\\Photos\\heart.png" or 1/0)
check("... and one on a network share or in a folder named almost like Anki's", lambda: _win("\\\\nas\\pics\\a.png") and _win("C:\\Users\\me\\AppData\\Roaming\\Anki2-old\\a.png"))
check("Anki's own folder is still refused, however it is capitalised", lambda: _win("c:\\users\\me\\appdata\\roaming\\ANKI2\\User 1\\collection.media\\a.png"), "Anki's data")
check("... also when Anki's data is a whole drive", lambda: _win("E:\\User 1\\a.png", base="E:\\"), "Anki's data")

print("== filtered_deck: a search whose brackets only balance inside other brackets")
_br = mk("bracket"); call("add_tags", {"note_ids": [_br.id], "tags": ["before_bracket"]})
for _bs in ({"search": "front:bracket) or (front:bracket"}, {"search": "front:bracket", "search2": "front:x) or (front:y"}):
    check(f"{sorted(_bs)[-1]} \"...) or (...\" is refused", lambda: raises(lambda: call("filtered_deck", {"name": "Brackets", **_bs})))
    check("... and keeps the undo history (it was wiped)", lambda: (col.undo_status().undo, col.decks.id_for_name("Brackets")) == ("AI assistant: add_tags", None) or 1/0)
call("undo", {})
check("undo then takes back the change before it", lambda: ("before_bracket" not in col.get_note(_br.id).tags) or 1/0)

print("== field and card type names with characters Anki drops")
call("create_note_type", {"name": "Dropped", "fields": ["Front", "Back"], "templates": [{"name": "Card 1", "front": "{{Front}}", "back": "x"}, {"name": "Card 2", "front": "{{Front}}{{Back}}", "back": "x"}]})
_dn = lambda **k: call("note_type_fields", {"name": "Dropped", "confirm_full_sync": True, **k})
_df = lambda: call("get_note_type", {"name": "Dropped"})
for _dx in ("Back:", "{Back}", '"back"', "#Back", "/Back", "^Back", "Ba:ck"):
    check(f"adding a field {_dx!r} next to Back is refused (it made \"Back+\")", lambda: _dn(add=[_dx]), "already has a field")
    check(f"renaming Front to {_dx!r} is refused (it renamed the real Back to \"Back+\")", lambda: _dn(rename={"Front": _dx}), "already has a field")
check("... and the fields are as they were", lambda: _df()["fields"] == ["Front", "Back"] or 1/0)
check("create_note_type with fields A and A: refused", lambda: call("create_note_type", {"name": "Dr2", "fields": ["A", "A:"], "templates": [{"name": "C", "front": "{{A}}", "back": "x"}]}), "Two fields")
check('create_note_type with card types C and "C" refused', lambda: call("create_note_type", {"name": "Dr2", "fields": ["A", "B"], "templates": [{"name": "C", "front": "{{A}}", "back": "x"}, {"name": '"C"', "front": "{{B}}", "back": "x"}]}), "Two templates")
check('a card type can\'t be renamed onto another with quotes (it became "Card 1+")', lambda: call("update_note_type", {"name": "Dropped", "templates": [{"name": "Card 2", "new_name": '"Card 1"'}]}), "Two templates")
check('... and an entry named "Card 1" with quotes edits Card 1 instead of adding one', lambda: call("update_note_type", {"name": "Dropped", "templates": [{"name": '"Card 1"', "back": "edited"}]}) and [t["back"] for t in _df()["templates"]] == ["edited", "x"] or 1/0)
check("names that are really different still work", lambda: _dn(add=["Ratio: a", "C#", "a/b"])["fields"] == ["Front", "Back", "Ratio a", "C#", "a/b"] or 1/0)
def _drops(ch, pre):
    """Whether Anki takes "Back" with this character in front (or behind) for the field Back."""
    m = col.models.new("probe"); [col.models.add_field(m, col.models.new_field(f)) for f in ("Back", ch + "Back" if pre else "Back" + ch)]
    t = col.models.new_template("C"); t["qfmt"] = "{{Back}}"; col.models.add_template(m, t)
    mid = col.models.add_dict(m).id; got = col.models.get(mid)["flds"][1]["name"]; col.models.remove(mid)
    return got == "Back+" and ch != "+"
check("the characters are exactly the ones Anki drops", lambda: [(c, p) for c in map(chr, range(33, 127)) if not c.isalnum() for p in (0, 1)
      if _drops(c, p) != (tools._field_key(c + "Back" if p else "Back" + c) == "back")] == [] or 1/0)

print("== cards_set_due: more days than Anki can count")
_fd = mk("far due").cards()[0].id
_far = lambda d: call("cards_set_due", {"card_ids": [_fd], "days": d}) and call("get_cards", {"card_ids": [_fd]})[0]["due_in_days"]
_most = 2**31 - 1 - col.sched.today
for _fx in ("3000000000", "1-3000000000", "4294967295!", str(_most + 1)):
    check(f"{_fx} refused (the card came due at once)", lambda: _far(_fx), "at most")
check("the last day that fits, and ordinary ones, still work", lambda: (_far(str(_most)), _far("0"), _far("5!")) == (_most, 0, 5) or 1/0)

print("== answer_card when Anki has already built its study queue")
_qd = col.decks.id("Queue built"); _qc = [mk(f"queued {i}", deck=_qd).cards()[0].id for i in range(4)]
col.decks.select(_qd)
_qdue = lambda: [c["card_id"] for c in call("get_due_cards", {"deck": "Queue built"})["cards"]]
check("get_due_cards lists the four cards in order", lambda: _qdue() == _qc or 1/0)
call("add_tags", {"query": "queued", "tags": ["before_answer"]}); _qdue()
check("a card that isn't the next one can be answered (it was \"not at top of queue\")", lambda: call("answer_card", {"card_id": _qc[2], "rating": 4})["type"] == "review" or 1/0)
check("... as one undo step, with the history kept (it was wiped)", lambda: col.undo_status().undo == "AI assistant: answer_card" or 1/0)
check("... and it has left the queue", lambda: _qdue() == [_qc[0], _qc[1], _qc[3]] or 1/0)
call("undo", {})
check("undo puts the card back as new", lambda: (call("get_cards", {"card_ids": [_qc[2]]})[0]["type"], col.db.scalar("select count() from revlog where cid=?", _qc[2])) == ("new", 0) or 1/0)
check("... and the change before it can still be undone", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
check("the next card, and the same card twice, can be answered too", lambda: _qdue() and [call("answer_card", {"card_id": _qc[0], "rating": r})["reps"] for r in (1, 3)] == [1, 2] or 1/0)
col.decks.select(1)

print("== filtered_deck: a search that finds only buried cards")
_bu = mk("only buried").cards()[0].id; call("cards_bury", {"card_ids": [_bu]})
call("add_tags", {"query": f"cid:{_bu}", "tags": ["before_buried"]})
check("refused before Anki refuses it", lambda: call("filtered_deck", {"name": "Buried only", "search": f"cid:{_bu}"}), "suspended or buried")
check("... and keeps the undo history (it was wiped)", lambda: (col.undo_status().undo, col.decks.id_for_name("Buried only")) == ("AI assistant: add_tags", None) or 1/0)
_bo = mk("not buried").cards()[0].id
check("with another card that isn't buried, that one goes in", lambda: call("filtered_deck", {"name": "Buried only", "search": f"cid:{_bu} or cid:{_bo}"})["cards"] == 1 or 1/0)
call("cards_bury", {"card_ids": [_bo]}); call("add_tags", {"query": f"cid:{_bu}", "tags": ["before_update"]})
check("updating a filtered deck whose cards are all buried: refused too", lambda: call("filtered_deck", {"name": "Buried only", "search": f"cid:{_bo}"}), "suspended or buried")
check("... with the undo history kept", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)

print("== study_stats retention, compared with Anki's own statistics")
import time
_rs = [mk(f"retention {i}").cards()[0].id for i in range(3)]; _rq = "retention"
def _log(entries):
    """Review log entries for these cards: (rating, last interval, factor, type)."""
    col.db.execute(f"delete from revlog where cid in ({','.join(map(str, _rs))})")
    for i, (ease, last, factor, kind) in enumerate(entries):
        col.db.execute("insert into revlog values (?,?,-1,?,5,?,?,3000,?)", int(time.time() * 1000) - 60000 + i, _rs[i % 3], ease, last, factor, kind)
def _anki():
    t = col._backend.graphs(search=_rq, days=1).true_retention.today
    share = lambda p, f: round(p / (p + f), 4) if p + f else None
    return share(t.young_passed, t.young_failed), share(t.mature_passed, t.mature_failed)
_ours = lambda: tuple(call("study_stats", {"query": _rq})[k] for k in ("retention_young", "retention_mature"))
_log([(3, 40, 2500, 1), (1, 40, 2300, 3), (3, 5, 2500, 1), (1, 5, 600, 3)])
check("early reviews in a filtered deck count (retention was 1.0 with half of them failed)", lambda: _ours() == _anki() == (0.5, 0.5) or 1/0)
_log([(3, 40, 2500, 1), (1, 40, 0, 3), (3, 5, 2500, 1), (1, 5, 0, 3)])
check("cramming without rescheduling doesn't", lambda: _ours() == _anki() == (1.0, 1.0) or 1/0)
_log([(e, last, f, k) for k in range(6) for last in (-86400, -600, 0, 1, 20, 21, 60) for f in (0, 600, 2500) for e in ((1, 3, 4) if k < 4 else (0,))])
check("every kind of entry, interval and ease: the same as Anki", lambda: _ours() == _anki() and None not in _ours() or 1/0)
_log([])
check("no reviews: no retention", lambda: _ours() == _anki() == (None, None) or 1/0)

print("== a call Anki has no time for")
import queue
_todo = queue.Queue(); _tm = mw.taskman; mw.taskman = types.SimpleNamespace(run_on_main=_todo.put)
_ran = []
check("Anki busy: the app is told nothing was done", lambda: server.on_main(lambda: _ran.append("late"), timeout=0.05), "Nothing was done")
_todo.get()()
check("... and it isn't done after all once Anki is free (a retried add_notes added the note twice)", lambda: _ran == [] or 1/0)
_go = threading.Event(); _worker = threading.Thread(target=lambda: _todo.get()()); _worker.start()
check("already running when the time is up: the app is told it may still go through", lambda: server.on_main(lambda: (_go.wait(10), _ran.append("slow")), timeout=0.3), "may still go through")
_go.set(); _worker.join(10)
check("... and it does", lambda: _ran == ["slow"] or 1/0)
threading.Thread(target=lambda: _todo.get()()).start()
check("in time: the result comes back", lambda: server.on_main(lambda: 7, timeout=10) == 7 or 1/0)
mw.taskman = _tm

print("== cards_reposition past Anki's highest position")
_rp = [mk(f"position {i}", nt="Basic (and reversed card)") for i in range(3)]; _rc = [c.id for x in _rp for c in x.cards()]
_pos = lambda: [col.get_card(c).due for c in _rc]; _was = _pos(); _top = 2**31 - 1
call("add_tags", {"note_ids": [_rp[0].id], "tags": ["before_position"]})
for _what, _args in (("start", {"start": 2**32 - 1}), ("start, for the last note only", {"start": _top - 1}), ("step", {"step": 2**31})):
    check(f"{_what} too high refused (the positions became negative, so the cards came first)", lambda: call("cards_reposition", {"card_ids": _rc, **_args}), "the highest is 2147483647")
check("... and nothing moved, with the undo history kept", lambda: (_pos(), col.undo_status().undo) == (_was, "AI assistant: add_tags") or 1/0)
check("up to the highest position works (three notes of two cards take three positions)", lambda: call("cards_reposition", {"card_ids": _rc, "start": _top - 2}) and _pos() == [_top - 2, _top - 2, _top - 1, _top - 1, _top, _top] or 1/0)
check("shifting a card there further up refused too", lambda: call("cards_reposition", {"card_ids": _rc[:2], "start": 5, "shift_existing": True}), "the highest is 2147483647")
check("without the shift it's fine", lambda: call("cards_reposition", {"card_ids": _rc, "start": 5, "step": 10}) and _pos() == [5, 5, 15, 15, 25, 25] or 1/0)
check("and an ordinary shift still works", lambda: call("cards_reposition", {"card_ids": _rc[4:], "start": 5, "step": 10, "shift_existing": True}) and _pos() == [25, 25, 35, 35, 5, 5] or 1/0)
call("cards_reposition", {"card_ids": _rc[:2], "start": _top - 20})
check("a shift that ends exactly at the highest position works", lambda: call("cards_reposition", {"card_ids": _rc[4:], "start": 5, "step": 10, "shift_existing": True}) and _pos()[:2] == [_top, _top] or 1/0)
check("... and one position more is refused", lambda: call("cards_reposition", {"card_ids": _rc[4:], "start": 5, "step": 1, "shift_existing": True}), "the highest is 2147483647")

print("== cards_reposition with cards that aren't new")
_nn = [mk(f"in line {i}").cards()[0].id for i in range(3)]; _nr = mk("already learned").cards()[0].id
call("cards_reposition", {"card_ids": _rc, "start": 5}); call("cards_set_due", {"card_ids": [_nr], "days": "5"}); call("cards_reposition", {"card_ids": _nn, "start": 1000, "step": 1})
_line = lambda: [tuple(col.db.first("select due, mod, usn from cards where id = ?", c)) for c in _nn]
col.db.execute(f"update cards set mod = 1 where id in ({','.join(map(str, _nn))})"); _lw = _line()
check("only a review card, with shift_existing: nothing to place, so the new cards stay put (they moved up by 10)", lambda: call("cards_reposition", {"card_ids": [_nr], "start": 0, "step": 10, "shift_existing": True}) == {"repositioned": 0} and _line() == _lw or 1/0)
check("a search that matches nothing: the new cards aren't re-saved (each would sync)", lambda: call("cards_reposition", {"query": "deck:no_such_deck", "start": 0, "step": 10, "shift_existing": True}) == {"repositioned": 0} and _line() == _lw or 1/0)
check("a new and a review card: the others move up by one step, not two", lambda: call("cards_reposition", {"card_ids": [_nr, _nn[0]], "start": 1000, "step": 10, "shift_existing": True}) == {"repositioned": 1} and [x[0] for x in _line()] == [1000, 1011, 1012] or 1/0)

print("== a media file copied into the folder under a decomposed name")
_mac = "gro\u0308\u00dfe foto.txt"; _mf = os.path.join(col.media.dir(), _mac)
with open(_mf, "wb") as f: f.write(b"from a Mac")
check("list_media shows it as it is on the disk", lambda: _mac in call("list_media", {"pattern": "*foto.txt"})["files"] or 1/0)
check("get_media reads it by that name (it said there was no such file)", lambda: base64.b64decode(call("get_media", {"filename": _mac})["data_base64"]) == b"from a Mac" or 1/0)
check("delete_media trashes it by that name", lambda: call("delete_media", {"filenames": [_mac]}) == {"trashed": 1, "not_found": []} and not os.path.exists(_mf) or 1/0)

print("== the automatic backup after switching profiles")
os.makedirs(os.path.join(tmp, "backups"), exist_ok=True); os.makedirs(os.path.join(tmp, "second", "backups"))
_pm = mw.pm; _backups = lambda: len(os.listdir(os.path.join(tmp, "second", "backups")))
call("create_backup", {})
_col2 = Collection(os.path.join(tmp, "second", "collection.anki2"))
mw.col, mw.pm = _col2, types.SimpleNamespace(base=tmp, backupFolder=lambda: os.path.join(tmp, "second", "backups"))
for _f in ("precious", "also precious"):
    _n2 = _col2.new_note(_col2.models.by_name("Basic")); _n2["Front"] = _f; _col2.add_note(_n2, 1)
check("the first deletion in the other profile backs it up (the first profile's backup counted for both)", lambda: call("delete_notes", {"query": "front:precious"})["deleted_notes"] == 1 and _backups() == 1 or 1/0)
check("the next one, within 10 minutes, doesn't again", lambda: call("delete_notes", {"query": "precious"})["deleted_notes"] == 1 and _backups() == 1 or 1/0)
_col2.close(); mw.col, mw.pm = col, _pm

print("== German card types: 'Karte 1' with a no-break space")
anki.lang.set_lang("de")
_de = Collection(os.path.join(tmp, "second", "german.anki2")); mw.col = _de
_dm = lambda: next(m for m in _de.models.all() if len(m["tmpls"]) == 2 and m["type"] == 0 and len(m["flds"]) == 2)
_dn = _dm()["name"]; _dt = lambda: [t["name"] for t in _dm()["tmpls"]]
check("Anki names them with a no-break space", lambda: _dt() == ["Karte\u00a01", "Karte\u00a02"] or 1/0)
_front = "Neu: {{" + _dm()["flds"][0]["name"] + "}}"
check("editing 'Karte 1' edits it (it asked for a full sync to add a second 'Karte 1')", lambda: call("update_note_type", {"name": _dn, "templates": [{"name": "Karte 1", "front": _front}]}) and _dm()["tmpls"][0]["qfmt"] == _front and len(_dt()) == 2 or 1/0)
check("... also with the full sync agreed to (it added one)", lambda: call("update_note_type", {"name": _dn, "templates": [{"name": "Karte 1", "front": _front}], "confirm_full_sync": True}) and len(_dt()) == 2 or 1/0)
check("renaming and removing by that name work too", lambda: call("update_note_type", {"name": _dn, "templates": [{"name": "Karte 1", "new_name": "Vorn"}], "remove_templates": ["Karte 2"], "confirm_full_sync": True})["templates"] == ["Vorn"] or 1/0)
_de.close(); mw.col = col; anki.lang.set_lang("en")

print("== one undo step for a call that saves more than Anki's 30 undo steps")
_u0 = col.note_count(); call("add_tags", {"note_ids": [e1.id], "tags": ["before_many"]})
check("add_notes adds 40 notes to 40 new decks", lambda: call("add_notes", {"notes": [{"deck": f"Many::{i}", "fields": {"Front": f"many {i}"}} for i in range(40)]})["added"] == 40 or 1/0)
check("... as one undo step", lambda: col.undo_status().undo == "AI assistant: add_notes" or 1/0)
check("... which takes them all back, decks too (it took back one note)", lambda: call("undo", {}) and col.note_count() == _u0 and not col.decks.id_for_name("Many::0") or 1/0)
check("... and the earlier write can still be undone", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
check("add_notes where every note is refused leaves no undo step", lambda: call("add_notes", {"notes": [{"fields": {"Front": ""}}] * 3})["added"] == 0 and col.undo_status().undo == "AI assistant: add_tags" or 1/0)
_ud = [col.decks.id(f"Preset deck {i}") for i in range(40)]; call("add_tags", {"note_ids": [e1.id], "tags": ["before_presets"]})
_uc = lambda: {col.decks.get(d)["conf"] for d in _ud}
check("set_deck_preset on 40 decks is one undo step", lambda: call("set_deck_preset", {"decks": _ud, "preset": "Forty"}) and _uc() != {1} and col.undo_status().undo == "AI assistant: set_deck_preset" or 1/0)
check("... which puts all 40 back (it put back one)", lambda: call("undo", {}) and _uc() == {1} and col.undo_status().undo == "AI assistant: add_tags" or 1/0)
col.decks.remove(_ud)

print("== get_due_cards for another deck once Anki has cleared its undo history")
col.decks.select(1); _du = col.decks.id("Due after sync"); mk("due after sync", deck=_du)
call("add_tags", {"note_ids": [e1.id], "tags": ["before_clear"]}); col.db.execute("update cards set mod = mod")   # clears it, as a sync or Check Media does
check("the undo history is empty", lambda: col.undo_status().undo == "" or 1/0)
check("get_due_cards works (it failed with UndoEmpty)", lambda: call("get_due_cards", {"deck": "Due after sync"})["new"] == 1 or 1/0)
check("... and leaves no undo step and the current deck as it was", lambda: col.undo_status().undo == "" and col.decks.get_current_id() == 1 or 1/0)
call("add_tags", {"note_ids": [e1.id], "tags": ["after_clear"]})
check("... also after the next write, which stays the undo step", lambda: call("get_due_cards", {"deck": "Due after sync"}) and col.undo_status().undo == "AI assistant: add_tags" or 1/0)

print("== fields Anki's own Fields window won't delete")
_flds = lambda nt: [f["name"] for f in col.models.by_name(nt)["flds"]]
_rf = lambda nt, **k: call("note_type_fields", {"name": nt, "confirm_full_sync": True, **k})
_c0, _i0 = _flds("Cloze"), _flds("Image Occlusion")
check("deleting Cloze's Text is refused (it left a cloze type that can't make a card)", lambda: _rf("Cloze", remove=["Text"]), "needs the field Text")
check("... also when renamed in the same call", lambda: _rf("Cloze", rename={"Text": "Words"}, remove=["Words"]), "needs the field Words")
check("deleting Image Occlusion's shapes and picture is refused", lambda: _rf("Image Occlusion", remove=["Comments", "Occlusion", "Image"]), "needs the fields Occlusion, Image")
check("... and nothing was deleted or renamed", lambda: (_flds("Cloze"), _flds("Image Occlusion")) == (_c0, _i0) or 1/0)
check("the person isn't asked about it", lambda: tools.describe_change(col, "note_type_fields", {"name": "Cloze", "remove": ["Text"]}), "needs the field Text")
check("a field that isn't needed is still deleted", lambda: "Comments" not in _rf("Image Occlusion", remove=["Comments"])["fields"] or 1/0)

print("== tags given as something other than a list")
_tf = mk("tags false"); call("update_notes", {"updates": [{"note_id": _tf.id, "tags": ["keep", "me"]}]})
for _bad in (False, 0, True, 5, {"a": 1}):
    check(f"update_notes tags {_bad!r} is refused (false and 0 erased the tags)", lambda _bad=_bad: call("update_notes", {"updates": [{"note_id": _tf.id, "tags": _bad}]}), "tags must be a list")
check("... and the tags are still there", lambda: col.get_note(_tf.id).tags == ["keep", "me"] or 1/0)
check("tags [] still clears them", lambda: call("update_notes", {"updates": [{"note_id": _tf.id, "tags": []}]}) and col.get_note(_tf.id).tags == [] or 1/0)

print("== card id 0")
call("add_tags", {"note_ids": [e1.id], "tags": ["before_card_0"]})
check("answer_card of card 0 is refused plainly (it said the database was inconsistent)", lambda: call("answer_card", {"card_id": 0, "rating": 3}), "Card not found: 0")
check("... and the earlier write can still be undone (the undo history was gone)", lambda: col.undo_status().undo == "AI assistant: add_tags" or 1/0)
check("get_cards of card 0 too", lambda: call("get_cards", {"card_ids": [0]}), "Card not found: 0")

print("== styling of a new cloze note type")
_ct = lambda name, **k: call("create_note_type", {"name": name, "fields": ["Text"], "cloze": True, "templates": [{"name": "Cloze", "front": "{{cloze:Text}}", "back": "{{cloze:Text}}"}], **k})
check("without css it gets Anki's cloze styling (the answer wasn't highlighted)", lambda: _ct("Styled cloze") and col.models.by_name("Styled cloze")["css"] == col.models.by_name("Cloze")["css"] and ".cloze" in col.models.by_name("Styled cloze")["css"] or 1/0)
check("css that is given is used as it is", lambda: _ct("Own cloze", css=".card { color: red; }") and col.models.by_name("Own cloze")["css"] == ".card { color: red; }" or 1/0)

print("== queues, names and statistics worked out by one query / one helper")
_q = [mk(f"queue helper {i}").cards()[0].id for i in range(4)]
call("cards_suspend", {"card_ids": [_q[0], _q[3]]}); call("cards_bury", {"card_ids": [_q[1]]})
check("_in_queues keeps the order given and only the wanted queues", lambda: (tools._in_queues(col, _q[::-1], -1), tools._in_queues(col, _q, -2, -3), tools._in_queues(col, [], -1)) == ([_q[3], _q[0]], [_q[1]], []) or 1/0)
check("a mixed unsuspend releases the suspended cards and leaves the buried one", lambda: call("cards_suspend", {"card_ids": _q, "suspend": False}) and [col.get_card(c).queue for c in _q] == [0, -3, 0, 0] or 1/0)
check("_twins finds names Anki would take for an earlier one", lambda: tools._twins(["Größe", "a", "B", " A ", "Gro\u0308ße", "b2"]) == [" A ", "Gro\u0308ße"] or 1/0)
_sc = _q[0]; _now = int(time.time() * 1000)
#        ease, lastIvl, ms, type
_log = [(1, 5, 1000, 1), (3, 5, 2000, 1), (4, 20, 3000, 1), (2, 21, 4000, 1), (1, 90, 5000, 1), (3, 0, 6000, 0), (1, 0, 7000, 0), (3, -60, 8000, 0), (0, 9, 60000, 4)]
for _i, (_e, _l, _ms, _t) in enumerate(_log):
    col.db.execute("insert into revlog values (?,?,0,?,1,?,2500,?,?)", _now - 10**6 - _i, _sc, _e, _l, _ms, _t)
_st = lambda q=f"cid:{_sc}", d=3: {k: v for k, v in call("study_stats", {"days": d, "query": q}).items() if k != "card_counts"}
check("study_stats adds up ratings, time, new cards and young/mature retention (manual reschedules left out)", lambda: _st() == {"days": 3, "reviews": 8, "minutes": 0.6,
      "ratings": {"again": 3, "hard": 1, "good": 3, "easy": 1}, "new_learned": 1, "retention_young": 0.6667, "retention_mature": 0.5} or 1/0)
check("study_stats with no reviews: zeros, and no retention", lambda: _st("front:nothing_like_this") == {"days": 3, "reviews": 0, "minutes": 0.0,
      "ratings": {"again": 0, "hard": 0, "good": 0, "easy": 0}, "new_learned": 0, "retention_young": None, "retention_mature": None} or 1/0)

print("== get_media names a picture by what it is, not by its file name")
_heads = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff\xe0", "image/webp": b"RIFF\x24\0\0\0WEBPVP8 ", "image/gif": b"GIF89a"}
def _sent(name, body):
    got = call("get_media", {"filename": call("store_media", {"filename": name, "data_base64": base64.b64encode(body).decode()})["filename"]})
    return (got.items[0]["mimeType"], base64.b64decode(got.items[0]["data"])) if isinstance(got, tools.Content) else (got["mime"], base64.b64decode(got["data_base64"]))
for _mime, _head in _heads.items():
    for _ext in ("png", "jpg", "webp", "gif"):
        check(f"{_mime} in a .{_ext} file is sent as {_mime}", lambda: _sent(f"label_{_mime[6:]}.{_ext}", _head + b"0" * 20) == (_mime, _head + b"0" * 20) or 1/0)
check("a picture without an extension is sent as a picture", lambda: _sent("labelless", _heads["image/png"] + b"1")[0] == "image/png" or 1/0)
check("a .png that isn't a picture isn't sent as one", lambda: _sent("label_page.png", b"<html>no</html>") == ("application/octet-stream", b"<html>no</html>") or 1/0)
check("other kinds keep the type of their name", lambda: (_sent("label.bmp", b"BM12")[0], _sent("label.mp3", b"ID3")[0], _sent("label.svg", b"<svg/>")[0]) == ("image/bmp", "audio/mpeg", "image/svg+xml") or 1/0)

print("== a deck's own daily limits win over the preset's")
_ol = call("create_deck", {"name": "Own limits"})["deck_id"]; call("set_deck_preset", {"decks": ["Own limits"], "preset": "Own limits preset"})
for _i in range(8): mk(f"own limit {_i}", deck=_ol)
_lim = lambda **k: (lambda d: (d.update(k), col.decks.save(d)))(col.decks.get(_ol))
_per = lambda n, s="new": call("update_deck_options", {"deck": "Own limits", "changes": {s: {"perDay": n}}})
_opt = lambda: call("get_deck_options", {"deck": "Own limits"})
check("without them nothing is said", lambda: "note" not in _per(6) and "own_daily_limits" not in _opt() and call("get_due_cards", {"deck": "Own limits"})["new"] == 6 or 1/0)
_lim(newLimit=3)
check("update_deck_options says the deck's own limit still counts (it just said updated)", lambda: (lambda r: r["own_daily_limits"] == {"new": 3} and "its own daily limit" in r["note"])(_per(7)) or 1/0)
check("... which it does", lambda: call("get_due_cards", {"deck": "Own limits"})["new"] == 3 or 1/0)
check("get_deck_options shows it too", lambda: _opt()["own_daily_limits"] == {"new": 3} or 1/0)
check("a change that isn't about that limit has no note", lambda: "note" not in _per(50, "rev") and "note" not in call("update_deck_options", {"deck": "Own limits", "changes": {"new": {"bury": True}}}) or 1/0)
_lim(newLimit=None, reviewLimitToday={"limit": 4, "today": col.sched.today}, newLimitToday={"limit": 1, "today": col.sched.today - 1})
check("a limit for today only counts today, yesterday's doesn't", lambda: _per(60, "rev")["own_daily_limits"] == {"review_today": 4} and "note" not in _per(7) or 1/0)
_lim(newLimit=0, newLimitToday=None, reviewLimitToday=None)
check("a deck's own limit of 0 is reported too", lambda: _opt()["own_daily_limits"] == {"new": 0} and _per(9)["own_daily_limits"] == {"new": 0} or 1/0)
_lim(newLimit=None, newLimitToday={"limit": 1, "today": col.sched.today})
check("for a limit for today only, the note says so", lambda: "only today" in _per(9)["note"] or 1/0)
_lim(newLimitToday=None)

print("== rename_tag with a space in the old name")
_ra, _rb = mk("rename a", tags=["rheart"]), mk("rename b", tags=["rfailure", "rfailure::acute"])
for _old in ("rheart rfailure", "rheart\u3000rfailure"):
    check(f"rename_tag {_old!a} is refused (it renamed both tags, on every note)", lambda: call("rename_tag", {"old": _old, "new": "hf"}), "one tag at a time")
check("... and both tags are as they were", lambda: (col.get_note(_ra.id).tags, col.get_note(_rb.id).tags) == (["rheart"], ["rfailure", "rfailure::acute"]) or 1/0)
check("spaces around one tag are still fine", lambda: call("rename_tag", {"old": " rheart ", "new": "rhf"})["notes_changed"] == 1 and col.get_note(_ra.id).tags == ["rhf"] or 1/0)

print("== tags with a no-break space (text copied from a web page)")
_nb = "hnb\u00a0failure"
_na, _nc = mk("nbsp a", tags=["hnb"]), mk("nbsp b"); call("add_tags", {"note_ids": [_nc.id], "tags": [_nb, _nb + "::acute", "keep"]})
_ntags = lambda n: col.get_note(n.id).tags
check("list_tags counts the note that has it (it said 0)", lambda: {d["tag"]: d["notes"] for d in call("list_tags", {"filter": "hnb*", "with_counts": True})} == {"hnb": 1, _nb: 1, _nb + "::acute": 1} or 1/0)
check("rename_tag renames it and its children (it changed nothing)", lambda: call("rename_tag", {"old": _nb.upper(), "new": "hf"})["notes_changed"] == 1 and sorted(_ntags(_nc)) == ["hf", "hf::acute", "keep"] or 1/0)
check("... in one undo step", lambda: call("undo", {}) and sorted(_ntags(_nc)) == [_nb, _nb + "::acute", "keep"] or 1/0)
call("remove_tags", {"note_ids": [_na.id], "tags": [_nb]})
check("remove_tags only touches the notes given", lambda: _nb in _ntags(_nc) and _ntags(_na) == ["hnb"] or 1/0)
call("remove_tags", {"note_ids": [_na.id, _nc.id], "tags": [_nb, "nothing"]})
check("remove_tags removes it and its children (it said done and removed nothing), and no look-alike", lambda: (_ntags(_nc), _ntags(_na)) == (["keep"], ["hnb"]) or 1/0)
check("... in one undo step", lambda: call("undo", {}) and len(_ntags(_nc)) == 3 or 1/0)
_ws = mk("ws edge"); _wt = lambda: col.get_note(_ws.id).tags
for _w in ("wsp\n", "\twsp", "wsp\u00a0"):
    call("add_tags", {"note_ids": [_ws.id], "tags": ["wsp", "keepw"]})
    check(f"rename_tag {_w!a}: white space around a tag is ignored", lambda: call("rename_tag", {"old": _w, "new": "wsq"})["notes_changed"] == 1 and _wt() == ["keepw", "wsq"] or 1/0)
    call("remove_tags", {"note_ids": [_ws.id], "tags": [_w.replace("wsp", "wsq")]})
    check(f"remove_tags {_w!a}: the same", lambda: _wt() == ["keepw"] or 1/0)
call("update_notes", {"updates": [{"note_id": _ws.id, "tags": ["STRASSE\u00a0x::kid"]}]})
check("renaming a tag in other letters (ß for SS) keeps the child's name whole", lambda: call("rename_tag", {"old": "straße\u00a0x", "new": "road"}) and _wt() == ["road::kid"] or 1/0)
call("update_notes", {"updates": [{"note_id": _ws.id, "tags": ["par::a\u00a0b"]}]})
check("an ordinary parent of a no-break-space tag is still renamed and removed with it", lambda: call("rename_tag", {"old": "par", "new": "pbr"}) and _wt() == ["pbr::a\u00a0b"] and call("remove_tags", {"note_ids": [_ws.id], "tags": ["pbr"]}) and _wt() == [] or 1/0)

print(f"\n{ok} passed, {fail} failed")
col.close()
sys.exit(1 if fail else 0)
