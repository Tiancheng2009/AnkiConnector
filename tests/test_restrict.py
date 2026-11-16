exec(open(__file__.replace("test_restrict.py","test_safety.py")).read().split('print("== raw access")')[0])
note2 = col.new_note(col.models.by_name("Basic")); note2["Front"] = "Teh cat"; col.add_note(note2, 1)
col.sched.set_due_date([c.id for c in note2.cards()], "1")
edit_names = {t.name for t in tools.TOOLS.values() if t.edits}
read_names = {t.name for t in tools.TOOLS.values() if not t.edits}

print("== off by default (unchanged behaviour)")
check("restriction off when key missing", lambda: (tools.edit_allowlist() is None) or 1/0)
cfg["restrict_edits"] = False
check("all non-feature edit tools listed", lambda: (edit_names - tools.RAW_TOOLS - tools.GRAMMAR_TOOLS <= names()) or 1/0)
check("add_tags works", lambda: call("add_tags", {"note_ids": [n.id], "tags": ["x"]}))
check("undo/sync/gui_answer now labelled as edits", lambda: all(not s["annotations"]["readOnlyHint"] for s in tools.all_specs() if s["name"] in ("undo","sync","gui_answer")) or 1/0)

print("== restrict_edits on, default allowlist")
cfg.update(restrict_edits=True, allowed_edit_tools=["grammar_fix_words"])
check("no edit tools listed (grammar check still off)", lambda: (not (edit_names & names())) or 1/0)
check("every read tool still listed", lambda: (read_names - tools.GRAMMAR_TOOLS - tools.SAPBERT_TOOLS <= names()) or 1/0)
for tname, args in [("update_notes", {"updates": [{"note_id": n.id, "fields": {"Front": "hacked"}}]}),
                    ("find_replace", {"note_ids": [n.id], "find": "q", "replace": "z"}),
                    ("add_notes", {"notes": []}), ("delete_notes", {"note_ids": [n.id]}),
                    ("cards_suspend", {"card_ids": [cid]}), ("undo", {}), ("sync", {}),
                    ("gui_answer", {"rating": 3}), ("answer_card", {"card_id": cid, "rating": 3}),
                    ("store_media", {"filename": "a.png", "data_base64": "AAAA"}),
                    ("update_deck_options", {"deck": "Default", "changes": {"new": {"perDay": 1}}})]:
    check(f"{tname} refused", lambda: call(tname, args), "not one of the editing tools")
check("note text unchanged", lambda: (col.get_note(n.id)["Front"] == "q") or 1/0)
check("reads still work", lambda: call("search_notes", {"query": ""})["total"] >= 1 or 1/0)
check("sql_query still works", lambda: call("sql_query", {"sql": "select count() from notes"}))
check("instructions state the restriction", lambda: ("Edits are restricted" in server.instructions()) or 1/0)
cfg["grammar_check"] = True
check("grammar_fix_words available once grammar check is on", lambda: ("grammar_fix_words" in names()) or 1/0)
r = check("grammar fix still works", lambda: call("grammar_fix_words", {"fixes": [{"note_id": note2.id, "field": "Front", "word": "Teh", "replacement": "The"}]}))
check("grammar fix applied", lambda: (r["applied"] and col.get_note(note2.id)["Front"] == "The cat") or 1/0)
check("other edits still refused", lambda: call("add_tags", {"note_ids": [n.id], "tags": ["y"]}), "not one of the editing tools")

print("== listing a tool allows it; features still need their own switch")
cfg["allowed_edit_tools"] = ["grammar_fix_words", "add_tags", "run_python"]
check("listed tool works", lambda: call("add_tags", {"note_ids": [n.id], "tags": ["y"]}))
check("run_python still needs enable_raw_access", lambda: call("run_python", {"code": "1"}), "disabled")
check("unlisted still refused", lambda: call("remove_tags", {"note_ids": [n.id], "tags": ["y"]}), "not one of the editing tools")

print("== fails closed")
cfg["allowed_edit_tools"] = "add_tags"
check("allowlist not a list -> nothing allowed", lambda: call("add_tags", {"note_ids": [n.id], "tags": ["z"]}), "not one of the editing tools")
cfg.update(restrict_edits="yes", allowed_edit_tools=["add_tags"])
check("restrict_edits not a boolean -> nothing allowed", lambda: call("add_tags", {"note_ids": [n.id], "tags": ["z"]}), "not one of the editing tools")
mw.addonManager = types.SimpleNamespace(getConfig=lambda k: 1/0)
check("unreadable config -> nothing allowed", lambda: call("add_tags", {"note_ids": [n.id], "tags": ["z"]}), "not one of the editing tools")
check("reads fine with unreadable config", lambda: call("count", {"query": ""}))
print(f"\n{ok} passed, {fail} failed")
col.close()
sys.exit(1 if fail else 0)
