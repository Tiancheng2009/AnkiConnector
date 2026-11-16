"""Tool definitions. Every handler runs on Anki's main thread with the open collection."""

from __future__ import annotations

import ast
import base64
import contextlib
import copy
import datetime
import fnmatch
import io
import mimetypes
import os
import re
import time
import unicodedata
from typing import Any, Callable

import anki
import aqt
from aqt import gui_hooks, mw


class ToolError(Exception):
    """An error message meant for the AI assistant, shown without a traceback."""


class Content:
    """Raw MCP content items (for example images) instead of JSON text."""

    def __init__(self, items: list[dict]) -> None:
        self.items = items


class Tool:
    def __init__(self, name: str, description: str, schema: dict, fn: Callable, writes: bool, destructive: bool) -> None:
        self.name, self.description, self.schema = name, description, schema
        self.fn, self.writes, self.destructive = fn, writes, destructive

    @property
    def edits(self) -> bool:
        """Changes the collection (including tools that manage their own undo, like undo and sync)."""
        return self.writes or self.name in EDITS_WITHOUT_UNDO_STEP

    def spec(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.schema,
            "annotations": {"readOnlyHint": not self.edits, "destructiveHint": self.destructive},
        }


# These change the collection but must not be wrapped in an undo step of their own.
# anking_matches_prune changes only the add-on's AnKing match cache, not the collection.
EDITS_WITHOUT_UNDO_STEP = {"undo", "gui_answer", "sync", "anking_matches_prune"}


TOOLS: dict[str, Tool] = {}


def tool(name: str, description: str, properties: dict | None = None, required: tuple = (),
         writes: bool = False, destructive: bool = False) -> Callable:
    def deco(fn: Callable) -> Callable:
        schema = {"type": "object", "properties": properties or {}, "required": list(required)}
        TOOLS[name] = Tool(name, description, schema, fn, writes or destructive, destructive)
        return fn
    return deco


# Tools that run arbitrary code or unchecked SQL. Off unless the user sets enable_raw_access in the add-on config.
RAW_TOOLS = {"run_python", "sql_execute"}
# SapBERT matching in the cloud: hidden until the add-on's config names the service (sapbert_url).
SAPBERT_TOOLS = {"anking_sapbert_match", "anking_sapbert_status"}
ADDON_KEY = __name__.split(".")[0]


def raw_access_enabled() -> bool:
    try:
        return (mw.addonManager.getConfig(ADDON_KEY) or {}).get("enable_raw_access") is True
    except Exception:  # noqa: BLE001 - fail closed
        return False


def _config() -> dict | None:
    try:
        return mw.addonManager.getConfig(ADDON_KEY) or {}
    except Exception:  # noqa: BLE001
        return None


def edit_allowlist() -> set[str] | None:
    """None = no restriction. Otherwise only these editing tools may run (fails closed on a bad config)."""
    config = _config()
    if config is None:
        return set()
    if config.get("restrict_edits") is False or "restrict_edits" not in config:
        return None
    allowed = config.get("allowed_edit_tools")
    if config.get("restrict_edits") is not True or not isinstance(allowed, list):
        return set()
    return {str(n) for n in allowed}


def _blocked_reason(t: Tool) -> str | None:
    if t.name in RAW_TOOLS and not raw_access_enabled():
        return (f"{t.name} is disabled. The user can enable it in Tools > Add-ons > AI Assistant Connector > Config "
                "(enable_raw_access). Use the dedicated tools instead.")
    if t.name in SAPBERT_TOOLS and not str((_config() or {}).get("sapbert_url") or "").strip():
        return ("SapBERT matching isn't set up (no sapbert_url in the add-on's config). Use AIConnector > Find "
                "matching AnKing cards instead.")
    if t.name in GRAMMAR_TOOLS and not grammar_check_enabled():
        return ("Grammar check is off. The user can turn it on in Tools > Add-ons > AI Assistant Connector > Config "
                "(grammar_check).")
    allowed = edit_allowlist()
    if t.edits and allowed is not None and t.name not in allowed:
        return (f"{t.name} is not one of the editing tools the user allowed (restrict_edits is on). Don't try to "
                "make this change another way; tell the user, who can add it to allowed_edit_tools in Tools > "
                "Add-ons > AI Assistant Connector > Config.")
    return None


def specs() -> list[dict]:
    """Tools the assistant may use right now: hides disabled features and editing tools the user hasn't allowed."""
    return [t.spec() for t in TOOLS.values() if _blocked_reason(t) is None]


def all_specs() -> list[dict]:
    """Every tool, for packaging."""
    return [t.spec() for t in TOOLS.values()]


# ---------------------------------------------------------------- schema helpers

def S(desc: str, **kw: Any) -> dict:
    return {"type": "string", "description": desc, **kw}


def I(desc: str, **kw: Any) -> dict:
    return {"type": "integer", "description": desc, **kw}


def B(desc: str, **kw: Any) -> dict:
    return {"type": "boolean", "description": desc, **kw}


def O(desc: str, **kw: Any) -> dict:
    return {"type": "object", "description": desc, **kw}


def IDS(desc: str) -> dict:
    return {"type": "array", "items": {"type": "integer"}, "description": desc}


def STRS(desc: str) -> dict:
    return {"type": "array", "items": {"type": "string"}, "description": desc}


CARDS = {
    "card_ids": IDS("Card ids to act on."),
    "query": S("Anki search; acts on every matching card instead of card_ids (e.g. 'deck:French is:due')."),
}
NOTES = {
    "note_ids": IDS("Note ids to act on."),
    "query": S("Anki search; acts on every matching note instead of note_ids."),
}
FULL_SYNC = ("FORCES A ONE-WAY FULL SYNC: afterwards the next AnkiWeb sync must upload or download the whole "
             "collection, and changes made on other devices since their last sync can be lost. Tell the user this "
             "and get their OK before calling; then pass confirm_full_sync=true.")
CONFIRM = {"confirm_full_sync": B("Set true only after the user agreed to the one-way full sync this causes.")}


# ---------------------------------------------------------------- dispatch

_last_backup = 0.0


def _auto_backup(col: anki.collection.Collection) -> None:
    global _last_backup
    if time.time() - _last_backup < 600:
        return
    with contextlib.suppress(Exception):
        col.create_backup(backup_folder=mw.pm.backupFolder(), force=True, wait_for_completion=True)
        _last_backup = time.time()


def _refresh_gui() -> None:
    try:
        from anki.collection import OpChanges

        changes = OpChanges()
        for field in changes.DESCRIPTOR.fields:
            if field.type == field.TYPE_BOOL:
                setattr(changes, field.name, True)
        gui_hooks.operation_did_execute(changes, None)
    except Exception:  # noqa: BLE001
        with contextlib.suppress(Exception):
            mw.reset()
    with contextlib.suppress(Exception):
        mw.update_undo_actions()


# Card deletion and note type changes need the person at the computer to say yes in Anki, whatever app asks and
# whatever that app's own settings are. Set by the add-on (setup.ask_change); if it's missing, these are refused.
ASK_FIRST = {"delete_notes", "delete_decks", "delete_note_type", "change_note_type", "update_note_type",
             "note_type_fields", "run_python", "sql_execute"}
ask_change: Callable[[str, str, str, bool], bool] | None = None   # (app, title, details, can_undo) -> allowed?
ASK_TIMEOUT = 120   # seconds; no answer means no


def _plain_text(html: str, limit: int = 60) -> str:
    import html as _html
    import re as _re

    text = _re.sub(r"\s+", " ", _html.unescape(_re.sub(r"<[^>]+>|\[sound:[^\]]*\]", " ", html))).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _plural(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def _deck_names_for(col, cids: list[int], limit: int = 3) -> str:
    if not cids:
        return ""
    counts: dict[str, int] = {}
    for i in range(0, len(cids), 500):
        chunk = ",".join(str(int(c)) for c in cids[i:i + 500])
        for did, n in col.db.all(f"select did, count() from cards where id in ({chunk}) group by did"):
            name = col.decks.name(did)
            counts[name] = counts.get(name, 0) + n
    names = sorted(counts, key=counts.get, reverse=True)
    return ", ".join(names[:limit]) + (f" and {len(names) - limit} more" if len(names) > limit else "")


def describe_change(col, name: str, a: dict) -> tuple[str, str, bool] | None:
    """(title, details, can be undone) for the prompt, or None if there's nothing to ask about."""
    if name == "delete_notes":
        nids = _note_ids(col, a)
        if not nids:
            return None
        cids = [c for i in range(0, len(nids), 500) for c in col.db.list(
            f"select id from cards where nid in ({','.join(str(int(n)) for n in nids[i:i + 500])})")]
        examples = []
        for nid in nids[:3]:
            with contextlib.suppress(Exception):
                note = col.get_note(nid)
                examples.append("• " + (_plain_text(note.fields[0]) or "(empty)"))
        where = _deck_names_for(col, cids)
        return (f"delete {_plural(len(nids), 'note')} ({_plural(len(cids), 'card')})",
                (f"From: {where}\n" if where else "") + ("Including:\n" + "\n".join(examples) if examples else "")
                + ("\n…" if len(nids) > 3 else ""), True)
    if name == "delete_decks":
        names = [col.decks.name(_deck_id(col, d)) for d in a.get("decks") or []]
        cards = len(col.find_cards(" or ".join(f'"deck:{n}"' for n in names))) if names else 0
        return (f"delete {_plural(len(names), 'deck')} and the {_plural(cards, 'card')} in them",
                "Decks (with their subdecks): " + ", ".join(names), True)
    if name == "delete_note_type":
        nt = _notetype(col, a["name"])
        n = col.models.use_count(nt)
        return (f"delete the note type \"{nt['name']}\" and all {_plural(n, 'note')} that use it",
                "Your next AnkiWeb sync will need to upload your whole collection.", True)
    if name == "change_note_type":
        nids = _known_ids(col, "notes", a.get("note_ids") or [], "Note")
        if not nids:
            return None
        _require_one_note_type(col, nids)
        old = col.get_note(nids[0]).note_type()
        new = _notetype(col, a["new_note_type"])
        fmap = a.get("field_map") or {f["name"]: f["name"] for f in old["flds"] if f["name"] in {g["name"] for g in new["flds"]}}
        dropped = [f["name"] for f in old["flds"] if f["name"] not in fmap]
        return (f"change {_plural(len(nids), 'note')} from \"{old['name']}\" to \"{new['name']}\"",
                (f"These fields would be emptied: {', '.join(dropped)}\n" if dropped else "")
                + "Your next AnkiWeb sync will need to upload your whole collection.", True)
    if name == "update_note_type":
        nt = _notetype(col, a["name"])
        _require_templates_to_rename(nt, a.get("templates") or [])
        changes = []
        if a.get("new_name"):
            changes.append(f"rename it to \"{a['new_name']}\"")
        if a.get("css") is not None:
            changes.append("replace its styling")
        for t in a.get("templates") or []:
            tname = t.get("name", "")
            changes.append(("edit" if _template(nt, tname) else "add") + f" the card type \"{tname}\"")
        removed = a.get("remove_templates") or []
        if removed:
            cards = sum(len(col.find_cards(f'"note:{nt["name"]}" "card:{r}"')) for r in removed)
            changes.append(f"remove the card type(s) {', '.join(removed)}, deleting {_plural(cards, 'card')}")
        if a.get("sort_field"):
            changes.append(f"sort by \"{a['sort_field']}\"")
        if not changes:
            return None
        structural = removed or any(_template(nt, t.get("name", "")) is None for t in a.get("templates") or [])
        return (f"change the note type \"{nt['name']}\"", "It would: " + "; ".join(changes) + "."
                + ("\nYour next AnkiWeb sync will need to upload your whole collection." if structural else ""), True)
    if name == "note_type_fields":
        nt = _notetype(col, a["name"])
        n = col.models.use_count(nt)
        changes = [f"add field {f}" for f in a.get("add") or []]
        changes += [f"delete field {f} (and its text in {_plural(n, 'note')})" for f in a.get("remove") or []]
        changes += [f"rename field {k} to {v}" for k, v in (a.get("rename") or {}).items()]
        changes += [f"move field {k}" for k in (a.get("reposition") or {})]
        if not changes:
            return None
        return (f"change the fields of the note type \"{nt['name']}\"", "It would: " + "; ".join(changes) + "."
                + "\nYour next AnkiWeb sync will need to upload your whole collection.", True)
    if name == "run_python":
        code = str(a.get("code", ""))
        return ("run code inside Anki", "It can change or delete anything.\n\n" + code[:400]
                + ("…" if len(code) > 400 else ""), True)
    if name == "sql_execute":
        sql = str(a.get("sql", ""))
        return ("change your collection's database directly", "This can't be undone with Edit > Undo.\n\n"
                + sql[:400] + ("…" if len(sql) > 400 else ""), False)
    return None


def _confirm(col, name: str, args: dict, app: str) -> None:
    # The full-sync check comes first, so you're not asked about something that would be refused anyway.
    if name in ("delete_note_type", "change_note_type", "note_type_fields"):
        _require_full_sync_ok(args, name)
    summary = describe_change(col, name, args)
    if summary is None:
        return
    title, details, undoable = summary
    if ask_change is None:
        raise ToolError("This change needs the user's OK in Anki, and Anki couldn't ask. Nothing was changed.")
    if not ask_change(app, title, details, undoable):
        raise ToolError(f"The user said no in Anki (\"{title}\"). Nothing was changed. Don't try to make this "
                        "change another way; ask the user what they'd like instead.")


def call(name: str, args: dict, app: str = "An AI app") -> Any:
    t = TOOLS.get(name)
    if t is None:
        raise ToolError(f"Unknown tool: {name}")
    reason = _blocked_reason(t)
    if reason:
        raise ToolError(reason)
    # Only serve the running Anki desktop app, never a headless collection.
    if mw is None or not mw.isVisible():
        raise ToolError("Anki's main window is not open.")
    col = mw.col
    if col is None:
        raise ToolError("No Anki profile is open.")
    if name in ASK_FIRST:
        _confirm(col, name, args, app)
    if t.destructive:
        _auto_backup(col)
    if not t.writes:
        return t.fn(col, args)
    # Merge everything this call changes into one undo step.
    pos = col.add_custom_undo_entry(f"AI assistant: {name}")
    try:
        return t.fn(col, args)
    finally:
        with contextlib.suppress(Exception):
            col.merge_undo_entries(pos)
        _refresh_gui()


# ---------------------------------------------------------------- helpers

CARD_TYPE = {0: "new", 1: "learning", 2: "review", 3: "relearning"}
QUEUE = {-3: "buried (manual)", -2: "buried (sibling)", -1: "suspended", 0: "new", 1: "learning",
         2: "review", 3: "day learning", 4: "preview"}


def _known_ids(col, table: str, ids: list, what: str) -> list[int]:
    """Given ids, each once, all existing: Anki skips unknown ids (or reports a corrupt database), so the counts
    tools return would include ids that changed nothing."""
    ids = list(dict.fromkeys(int(x) for x in ids))
    found = set(col.db.list(f"select id from {table} where id in ({','.join(map(str, ids))})"))
    missing = [i for i in ids if i not in found]
    if missing:
        raise ToolError(f"{what} not found: {', '.join(map(str, missing[:10]))}. Nothing was changed.")
    return ids


def _card_ids(col, a: dict) -> list[int]:
    if a.get("card_ids"):
        return _known_ids(col, "cards", a["card_ids"], "Card")
    if a.get("query"):
        return list(col.find_cards(a["query"]))
    raise ToolError("Pass card_ids or a non-empty query.")


def _note_ids(col, a: dict) -> list[int]:
    if a.get("note_ids"):
        return _known_ids(col, "notes", a["note_ids"], "Note")
    if a.get("query"):
        return list(col.find_notes(a["query"]))
    raise ToolError("Pass note_ids or a non-empty query.")


def _deck_id(col, deck: Any, create: bool = False) -> int:
    if deck is None or deck == "":
        raise ToolError("A deck name or id is required.")
    # A name wins over an id: a deck named "1" is that deck, not the Default deck (whose id is 1).
    did = col.decks.id_for_name(deck) if isinstance(deck, str) else None
    if did:
        return did
    if isinstance(deck, int) or (isinstance(deck, str) and deck.isdigit()):
        if col.decks.get(int(deck), default=False):
            return int(deck)
    did = col.decks.id_for_name(str(deck))
    if did:
        return did
    if create:
        return col.decks.id(str(deck), create=True)
    raise ToolError(f"Deck not found: {deck}")


def _notetype(col, name: Any) -> dict:
    m = None
    if isinstance(name, int) or (isinstance(name, str) and name.isdigit()):
        m = col.models.get(int(name))
    if m is None:
        m = col.models.by_name(str(name))
    if m is None:
        raise ToolError(f"Note type not found: {name}")
    return m


def _note(col, nid: int):
    try:
        return col.get_note(int(nid))
    except Exception as e:  # noqa: BLE001
        raise ToolError(f"Note not found: {nid}") from e


def _card(col, cid: int):
    try:
        return col.get_card(int(cid))
    except Exception as e:  # noqa: BLE001
        raise ToolError(f"Card not found: {cid}") from e


def _note_dict(col, note, fields: list[str] | None = None) -> dict:
    items = dict(note.items())
    if fields:
        # Anki field names ignore case ("front" is the Front field), as in a "front:..." search.
        wanted = {str(f).casefold() for f in fields}
        items = {k: v for k, v in items.items() if k.casefold() in wanted}
    return {
        "note_id": note.id,
        "note_type": note.note_type()["name"],
        "fields": items,
        "tags": list(note.tags),
        "card_ids": list(note.card_ids()),
        "modified": note.mod,
    }


def _card_dict(col, card, render: bool = False) -> dict:
    d: dict[str, Any] = {
        "card_id": card.id,
        "note_id": card.nid,
        "deck": col.decks.name(card.did),
        "template": card.template()["name"],
        "type": CARD_TYPE.get(card.type, card.type),
        "queue": QUEUE.get(card.queue, card.queue),
        "due": card.due,
        "interval_days": card.ivl,
        "ease": card.factor / 1000 if card.factor else None,
        "reps": card.reps,
        "lapses": card.lapses,
        "flag": card.user_flag(),
        "modified": card.mod,
    }
    if card.odid:
        d["original_deck"] = col.decks.name(card.odid)
    if card.queue in (2, 3):
        days = card.due - col.sched.today
        d["due_in_days"] = days
        d["due_date"] = (datetime.date.today() + datetime.timedelta(days=days)).isoformat()
    elif card.queue == 1:
        d["due_date"] = datetime.datetime.fromtimestamp(card.due).isoformat(timespec="minutes")
    state = getattr(card, "memory_state", None)
    if state:
        d["stability"] = round(state.stability, 3)
        d["difficulty"] = round(state.difficulty, 3)
        with contextlib.suppress(Exception):
            d["retrievability"] = round(col.card_stats_data(card.id).fsrs_retrievability, 4)
    if render:
        d["question"] = card.question()
        d["answer"] = card.answer()
    return d


def _page(ids: list[int], a: dict, default: int = 50) -> list[int]:
    offset = max(int(a.get("offset") or 0), 0)
    limit = default if a.get("limit") is None else int(a["limit"])
    return ids[offset: offset + limit] if limit > 0 else ids[offset:]


def _require_full_sync_ok(a: dict, what: str) -> None:
    """Refuse schema changes (which force a one-way full sync) until the user has agreed."""
    if a.get("confirm_full_sync") is not True:
        raise ToolError(f"Not done: {what} forces a one-way full sync with AnkiWeb. Explain this to the user "
                        "and ask first; if they agree, call again with confirm_full_sync=true.")


def _require_one_note_type(col, nids: list[int]) -> None:
    """change_note_type maps fields from the first note's type; a note of another type would be mapped wrongly."""
    mids = set(col.db.list(f"select distinct mid from notes where id in ({','.join(str(int(n)) for n in nids)})"))
    if len(mids) > 1:
        names = sorted(col.models.get(m)["name"] for m in mids)
        raise ToolError(f"These notes use different note types ({', '.join(names)}). Convert one note type at a "
                        "time. Nothing was changed.")


def _require_templates_to_rename(m: dict, templates: list) -> None:
    """A template entry with new_name renames a template; it must not quietly add a blank one (as a repeated
    rename, whose old name is already gone, would)."""
    for t in templates:
        if t.get("new_name") and _template(m, t.get("name")) is None:
            names = sorted(x["name"] for x in m["tmpls"])
            raise ToolError(f"No template named {t.get('name')} to rename (has {', '.join(names)}). "
                            "Nothing was changed.")


def _template(m: dict, name: Any) -> dict | None:
    """The template with this name. Anki treats names differing only in case as the same name (it would add
    "card 1" next to "Card 1" as "card 1+"), so fall back to a case-insensitive match."""
    exact = next((t for t in m["tmpls"] if t["name"] == name), None)
    return exact or next((t for t in m["tmpls"] if t["name"].casefold() == str(name).casefold()), None)


def _tag_list(tags: Any) -> list[str]:
    """Tags as a list. A string is read the way Anki writes tags (space-separated), not split into letters.
    Anki stores tags in NFC; a decomposed "café" would otherwise never match the stored tag."""
    return [unicodedata.normalize("NFC", str(t)) for t in (tags.split() if isinstance(tags, str) else list(tags or []))]


def _merge(base: dict, changes: dict) -> None:
    for k, v in changes.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v


# ================================================================ power tools

_py_ns: dict[str, Any] = {}


@tool("run_python",
      "Execute Python inside Anki with full access. In scope: mw (main window), col (collection), aqt, anki, "
      "plus anything defined by earlier run_python calls (the namespace persists). Like a REPL, the value of a "
      "final expression is returned (or assign to `result`); print() output is returned too. Use this for "
      "anything no other tool covers (custom reports, scheduling maths, Qt GUI tweaks). Off unless the user enabled "
      "raw access. Do not use it to change FSRS settings or memory states; those are read-only.",
      {"code": S("Python source.")}, required=("code",), writes=True, destructive=True)
def run_python(col, a):
    _py_ns.update({"mw": mw, "col": col, "aqt": aqt, "anki": anki})
    _py_ns.pop("result", None)
    tree = ast.parse(a["code"], "<claude>")
    tail = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        exec(compile(tree, "<claude>", "exec"), _py_ns)
        value = eval(compile(ast.Expression(tail.value), "<claude>", "eval"), _py_ns) if tail else _py_ns.get("result")
    return {"result": value, "stdout": out.getvalue()}


@tool("sql_query", "Run a read-only SQL query on the collection database (tables: notes, cards, revlog, "
      "decks, notetypes, fields, templates, config, tags, graves, col).",
      {"sql": S("SELECT statement; use ? placeholders."), "args": {"type": "array", "description": "Placeholder values."},
       "limit": I("Max rows returned (default 1000, 0 = all).")}, required=("sql",))
def sql_query(col, a):
    sql = a["sql"].strip().rstrip(";").strip()
    if not re.match(r"(?is)^(select|with)\b", sql) or ";" in sql:
        raise ToolError("sql_query takes one SELECT statement.")
    if not re.match(r"(?is)^select\b", sql):
        # "WITH x AS (...) DELETE ..." is valid SQLite, so the prefix check alone is not enough. Inside a FROM
        # subquery SQLite only accepts a query, so a write is a syntax error; and the statement now starts with
        # SELECT, which keeps Anki from clearing the undo history (it does for any other statement, even a pragma).
        sql = f"select * from ({sql})"
    # A single SELECT statement can't write. Any other statement would wipe the user's Edit > Undo.
    rows = col.db.all(sql, *(a.get("args") or []))
    limit = int(a.get("limit") if a.get("limit") is not None else 1000)
    return {"row_count": len(rows), "rows": rows[:limit] if limit else rows}


@tool("sql_execute", "Run a writing SQL statement on the collection database. Bypasses Anki's validation and "
      "cannot be undone with Undo (a backup is taken first). Off unless the user enabled raw access. Never use it "
      "to change FSRS settings or memory states (read-only). Prefer the dedicated tools. Writing to notetypes, "
      "fields, templates or col.scm forces a one-way full sync; warn the user before doing that.",
      {"sql": S("SQL statement with ? placeholders."), "args": {"type": "array", "description": "Placeholder values."}},
      required=("sql",), destructive=True)
def sql_execute(col, a):
    col.db.execute(a["sql"], *(a.get("args") or []))
    changed = col.db.scalar("select changes()")
    with contextlib.suppress(Exception):
        col.save()
    return {"rows_changed": changed}


@tool("create_backup", "Write a full collection backup now (to Anki's backup folder).")
def create_backup(col, a):
    global _last_backup
    col.create_backup(backup_folder=mw.pm.backupFolder(), force=True, wait_for_completion=True)
    _last_backup = time.time()
    return {"backup_folder": mw.pm.backupFolder()}


@tool("undo", "Undo the last change in Anki (the same as Edit > Undo). Each earlier tool call is one step.")
def undo(col, a):
    status = col.undo_status()
    if not status.undo:
        raise ToolError("Nothing to undo.")
    col.undo()
    _refresh_gui()
    return {"undone": status.undo}


@tool("collection_info", "Overview: Anki version, profile, counts of notes/cards/decks/note types, today's "
      "scheduler day, FSRS on/off, and the undo/redo state.")
def collection_info(col, a):
    status = col.undo_status()
    return {
        "anki_version": aqt.appVersion,
        "profile": mw.pm.name,
        "collection_path": col.path,
        "media_folder": col.media.dir(),
        "notes": col.note_count(),
        "cards": col.card_count(),
        "decks": len(col.decks.all_names_and_ids()),
        "note_types": len(col.models.all_names_and_ids()),
        "fsrs_enabled": bool(col.get_config("fsrs", False)),
        "scheduler_today": col.sched.today,
        "can_undo": status.undo or None,
        "can_redo": status.redo or None,
    }


# ================================================================ search & read

@tool("search_notes", "Search notes with Anki search syntax and return their fields, tags and card ids.",
      {"query": S("Anki search, e.g. 'deck:Bio tag:exam front:*cell*'. Empty = whole collection."),
       "fields": STRS("Only return these fields (default: all)."),
       "limit": I("Max notes (default 50, 0 = all)."), "offset": I("Skip this many results.")})
def search_notes(col, a):
    ids = list(col.find_notes(a.get("query") or ""))
    page = _page(ids, a)
    return {"total": len(ids), "returned": len(page),
            "notes": [_note_dict(col, col.get_note(n), a.get("fields")) for n in page]}


@tool("search_cards", "Search cards with Anki search syntax and return scheduling details for each.",
      {"query": S("Anki search, e.g. 'deck:Bio is:due prop:ivl>30'."),
       "order": S("Sort column, e.g. 'c.due', 'c.ivl desc', 'n.sfld' (default: browser order)."),
       "render": B("Include rendered question/answer HTML."),
       "limit": I("Max cards (default 50, 0 = all)."), "offset": I("Skip this many results.")})
def search_cards(col, a):
    # Anki adds the "order by" itself; accept it from callers too rather than doubling it.
    order: Any = re.sub(r"(?is)^\s*order\s+by\s+", "", a["order"]) if a.get("order") else True
    ids = list(col.find_cards(a.get("query") or "", order=order))
    page = _page(ids, a)
    return {"total": len(ids), "returned": len(page),
            "cards": [_card_dict(col, col.get_card(c), bool(a.get("render"))) for c in page]}


@tool("count", "Count notes and cards matching an Anki search (fast; no details).",
      {"query": S("Anki search.")}, required=("query",))
def count(col, a):
    return {"notes": len(col.find_notes(a["query"])), "cards": len(col.find_cards(a["query"]))}


@tool("get_notes", "Get full details of notes by id.", {"note_ids": IDS("Note ids.")}, required=("note_ids",))
def get_notes(col, a):
    return [_note_dict(col, _note(col, n)) for n in a["note_ids"]]


@tool("get_cards", "Get full details of cards by id, optionally with rendered question/answer HTML.",
      {"card_ids": IDS("Card ids."), "render": B("Include rendered question/answer.")}, required=("card_ids",))
def get_cards(col, a):
    return [_card_dict(col, _card(col, c), bool(a.get("render"))) for c in a["card_ids"]]


@tool("review_history", "Review log entries (revlog) for cards: time, rating (0 = manual reschedule), interval "
      "in days (negative = seconds), ease/difficulty factor, seconds spent.",
      {**CARDS, "limit": I("Max entries (default 500).")})
def review_history(col, a):
    cids = _card_ids(col, a)
    kinds = {0: "learn", 1: "review", 2: "relearn", 3: "filtered", 4: "manual", 5: "rescheduled"}
    rows = col.db.all(
        f"select id, cid, ease, ivl, lastIvl, factor, time, type from revlog where cid in "
        f"({','.join(str(int(c)) for c in cids) or '0'}) order by id desc limit ?", int(a.get("limit") or 500))
    return [{"time": datetime.datetime.fromtimestamp(r[0] / 1000).isoformat(timespec="seconds"), "card_id": r[1],
             "rating": r[2], "interval": r[3], "last_interval": r[4], "ease": r[5] / 1000 if r[5] else None,
             "seconds": r[6] / 1000, "kind": kinds.get(r[7], r[7])} for r in rows]


@tool("find_duplicates", "Find notes whose given field has the same content.",
      {"field": S("Field name to compare."), "query": S("Limit to notes matching this search (e.g. 'note:Basic').")},
      required=("field",))
def find_duplicates(col, a):
    groups = col.find_dupes(a["field"], a.get("query") or "")
    return [{"value": v, "note_ids": list(nids)} for v, nids in groups]


# ================================================================ notes

@tool("add_notes", "Create notes. Each note: {deck, note_type, fields: {name: html}, tags: [..]}. Missing decks "
      "are created. Returns the new note id (or why it was skipped) for each.",
      {"notes": {"type": "array", "items": {"type": "object"}, "description": "Notes to add."},
       "allow_duplicates": B("Add even if the first field duplicates an existing note (default false).")},
      required=("notes",), writes=True)
def add_notes(col, a):
    results = []
    for spec in a["notes"]:
        try:
            m = _notetype(col, spec.get("note_type") or spec.get("model") or "Basic")
            note = col.new_note(m)
            for k, v in (spec.get("fields") or {}).items():
                if k not in note:
                    raise ToolError(f"Field '{k}' not in note type '{m['name']}' (has {list(note.keys())})")
                note[k] = v
            note.tags = _tag_list(spec.get("tags"))
            problem = note.fields_check()
            if problem == 1:
                raise ToolError("First field is empty")
            if problem == 2 and not a.get("allow_duplicates"):
                raise ToolError("Duplicate of an existing note")
            col.add_note(note, _deck_id(col, spec.get("deck") or "Default", create=True))
            results.append({"note_id": note.id})
        except Exception as e:  # noqa: BLE001
            results.append({"error": str(e)})
    return {"added": sum("note_id" in r for r in results), "results": results}


@tool("update_notes", "Edit notes. Each update: {note_id, fields: {name: html} (only listed fields change), "
      "tags: [..] (replaces all tags), add_tags: [..], remove_tags: [..]}.",
      {"updates": {"type": "array", "items": {"type": "object"}, "description": "Updates to apply."}},
      required=("updates",), writes=True)
def update_notes(col, a):
    notes: dict[int, Any] = {}
    for u in a["updates"]:
        # Two updates for one note edit the same copy; separate copies would undo each other's changes when saved.
        # Key by the real id, whatever its spelling (123, "123", " 123", 123.0).
        note = _note(col, u["note_id"])
        note = notes.get(note.id, note)
        for k, v in (u.get("fields") or {}).items():
            if k not in note:
                raise ToolError(f"Note {note.id} has no field '{k}' (has {list(note.keys())})")
            note[k] = v
        if "tags" in u:
            note.tags = _tag_list(u["tags"])
        for t in _tag_list(u.get("add_tags")):
            note.add_tag(t)
        for t in _tag_list(u.get("remove_tags")):
            note.remove_tag(t)
        notes[note.id] = note
    col.update_notes(list(notes.values()))
    return {"updated": len(notes)}


@tool("delete_notes", "Delete notes and all their cards.", NOTES, writes=True, destructive=True)
def delete_notes(col, a):
    nids = _note_ids(col, a)
    col.remove_notes(nids)
    return {"deleted_notes": len(nids)}


@tool("find_replace", "Find and replace text in note fields (plain text or regex), across ids or a search.",
      {**NOTES, "search": S("Text or regex to find."), "replacement": S("Replacement (regex groups as ${1})."),
       "field": S("Only this field (default: all fields)."), "regex": B("Treat search as a regex."),
       "match_case": B("Case sensitive.")}, required=("search", "replacement"), writes=True)
def find_replace(col, a):
    nids = _note_ids(col, a)
    out = col.find_and_replace(note_ids=nids, search=a["search"], replacement=a["replacement"],
                               regex=bool(a.get("regex")), field_name=a.get("field") or None,
                               match_case=bool(a.get("match_case")))
    return {"notes_changed": getattr(out, "count", out)}


@tool("change_note_type", "Convert notes to another note type, mapping fields by name (unmapped fields are "
      "dropped). Cards map by template position. " + FULL_SYNC,
      {"note_ids": IDS("Notes to convert (all must share one note type)."), "new_note_type": S("Target note type."),
       "field_map": O("{old field: new field}; default maps fields with the same name."), **CONFIRM},
      required=("note_ids", "new_note_type"), destructive=True)
def change_note_type(col, a):
    _require_full_sync_ok(a, "changing the note type of notes")
    nids = _note_ids(col, {"note_ids": a["note_ids"]})
    _require_one_note_type(col, nids)
    old = col.get_note(nids[0]).note_type()
    new = _notetype(col, a["new_note_type"])
    old_names = [f["name"] for f in old["flds"]]
    new_names = [f["name"] for f in new["flds"]]

    def real(name: Any, names: list[str], nt: str) -> str:
        # Anki treats field names that differ only in case as the same; an unknown name would empty that field.
        hit = next((x for x in names if x == name), None) or \
            next((x for x in names if x.casefold() == str(name).casefold()), None)
        if hit is None:
            raise ToolError(f"field_map: {nt} has no field named {name} (has {', '.join(names)}). "
                            "Nothing was changed.")
        return hit

    fmap: dict[str, str] = {}
    for o, n in (a.get("field_map") or {}).items():
        if n in (None, ""):
            continue
        o, n = real(o, old_names, old["name"]), real(n, new_names, new["name"])
        # "Front" and "front" are one field; and a field can take only one field's content. Either clash would
        # silently drop a mapping.
        if fmap.get(o, n) != n:
            raise ToolError(f"field_map maps {o} twice (to {fmap[o]} and {n}). Nothing was changed.")
        other = next((x for x, y in fmap.items() if y == n and x != o), None)
        if other:
            raise ToolError(f"field_map maps both {other} and {o} into {n}; a field can take only one. "
                            "Nothing was changed.")
        fmap[o] = n
    source = {n: o for o, n in fmap.items()} if fmap else {n: n for n in old_names}
    info = col.models.change_notetype_info(old_notetype_id=old["id"], new_notetype_id=new["id"])
    req = info.input
    req.note_ids.extend(nids)
    del req.new_fields[:]
    req.new_fields.extend(
        old_names.index(source[f["name"]]) if source.get(f["name"]) in old_names else -1 for f in new["flds"])
    col.models.change_notetype_of_notes(req)
    return {"converted": len(nids), "to": new["name"]}


# ================================================================ cards

@tool("cards_move", "Move cards to a deck (created if missing).", {**CARDS, "deck": S("Target deck name or id.")},
      required=("deck",), writes=True)
def cards_move(col, a):
    cids = _card_ids(col, a)
    did = _deck_id(col, a["deck"], create=True)
    col.set_deck(cids, did)
    return {"moved": len(cids), "deck": col.decks.name(did)}


@tool("cards_suspend", "Suspend or unsuspend cards.", {**CARDS, "suspend": B("true = suspend (default), false = unsuspend.")},
      writes=True)
def cards_suspend(col, a):
    cids = _card_ids(col, a)
    if a.get("suspend") is False:
        # Only touch suspended cards: Anki's unsuspend would also release buried cards.
        col.sched.unsuspend_cards([c for c in cids if col.get_card(c).queue == -1])
    else:
        col.sched.suspend_cards(cids)
    return {"cards": len(cids), "suspended": a.get("suspend") is not False}


@tool("cards_bury", "Bury or unbury cards.", {**CARDS, "bury": B("true = bury (default), false = unbury.")}, writes=True)
def cards_bury(col, a):
    cids = _card_ids(col, a)
    if a.get("bury") is False:
        # Only touch buried cards: Anki's unbury would also release suspended cards.
        col.sched.unbury_cards([c for c in cids if col.get_card(c).queue in (-2, -3)])
    else:
        col.sched.bury_cards(cids, manual=True)
    return {"cards": len(cids), "buried": a.get("bury") is not False}


@tool("cards_flag", "Set the flag on cards: 0 none, 1 red, 2 orange, 3 green, 4 blue, 5 pink, 6 turquoise, 7 purple.",
      {**CARDS, "flag": I("Flag number 0-7.")}, required=("flag",), writes=True)
def cards_flag(col, a):
    cids = _card_ids(col, a)
    col.set_user_flag_for_cards(int(a["flag"]), cids)
    return {"cards": len(cids), "flag": int(a["flag"])}


@tool("cards_set_due", "Reschedule cards as reviews due in N days. days: '0' today, '1' tomorrow, '3-7' random "
      "range; append '!' to also set the interval to that many days (e.g. '10!').",
      {**CARDS, "days": S("Day spec, e.g. '0', '5', '3-7', '10!'.")}, required=("days",), writes=True)
def cards_set_due(col, a):
    cids = _card_ids(col, a)
    col.sched.set_due_date(cids, a["days"])
    return {"cards": len(cids), "days": a["days"]}


@tool("cards_forget", "Reset cards to new (forget progress).",
      {**CARDS, "restore_position": B("Put back at original new position (default true)."),
       "reset_counts": B("Also reset review and lapse counts (default false).")}, destructive=True)
def cards_forget(col, a):
    cids = _card_ids(col, a)
    col.sched.schedule_cards_as_new(cids, restore_position=a.get("restore_position") is not False,
                                    reset_counts=bool(a.get("reset_counts")))
    return {"forgotten": len(cids)}


@tool("cards_reposition", "Change the order new cards are introduced in.",
      {**CARDS, "start": I("Starting position (default 0)."), "step": I("Step (default 1)."),
       "randomize": B("Shuffle the given cards."), "shift_existing": B("Shift other new cards out of the way.")},
      writes=True)
def cards_reposition(col, a):
    cids = _card_ids(col, a)
    col.sched.reposition_new_cards(card_ids=cids, starting_from=int(a.get("start") or 0), step_size=int(a.get("step") or 1),
                                   randomize=bool(a.get("randomize")), shift_existing=bool(a.get("shift_existing")))
    return {"repositioned": len(cids)}


@tool("cards_edit", "Low-level: set raw card attributes (due, ivl, factor, reps, lapses, left, queue, type, did, "
      "odid, odue, flags, custom_data, ...). FSRS memory state is read-only. Use with care; values are written as given.",
      {**CARDS, "set": O("{attribute: value}, e.g. {\"factor\": 2500, \"ivl\": 30}.")}, required=("set",), writes=True)
def cards_edit(col, a):
    cards = [col.get_card(c) for c in _card_ids(col, a)]
    for card in cards:
        for k, v in a["set"].items():
            if not hasattr(card, k):
                raise ToolError(f"Card has no attribute '{k}'")
            if FSRS_KEY.search(k):
                raise ToolError(f"FSRS data is read-only ('{k}').")
            setattr(card, k, v)
    if hasattr(col, "update_cards"):
        col.update_cards(cards)
    else:
        for card in cards:
            col.update_card(card)
    return {"edited": len(cards)}


# ================================================================ studying

RATING = {1: "AGAIN", 2: "HARD", 3: "GOOD", 4: "EASY"}


@tool("get_due_cards", "Next cards Anki would show for a deck, in study order, with counts of what's due.",
      {"deck": S("Deck name or id (default: current deck)."), "limit": I("Max cards (default 10)."),
       "render": B("Include rendered question/answer.")})
def get_due_cards(col, a):
    prev = col.decks.get_current_id()
    did = _deck_id(col, a["deck"]) if a.get("deck") else prev
    status = col.undo_status()
    if did != prev:
        col.decks.select(did)
    try:
        q = col.sched.get_queued_cards(fetch_limit=int(a.get("limit") or 10))
    finally:
        if did != prev:
            col.decks.select(prev)
            # Selecting a deck is an undo step of its own; fold both selections into the last step (or drop them
            # if there was none), so reading due cards doesn't take over Edit > Undo.
            if status.undo:
                col.merge_undo_entries(status.last_step)
            else:
                for _ in range(2):
                    if col.undo_status().undo:
                        col.undo()
    return {"new": q.new_count, "learning": q.learning_count, "review": q.review_count,
            "cards": [_card_dict(col, col.get_card(qc.card.id), bool(a.get("render"))) for qc in q.cards]}


@tool("answer_card", "Grade a card as if reviewed: 1 again, 2 hard, 3 good, 4 easy. Updates its schedule "
      "and review log.",
      {"card_id": I("Card id."), "rating": I("1-4."), "seconds": I("Time spent answering (default 10).")},
      required=("card_id", "rating"), writes=True)
def answer_card(col, a):
    from anki.scheduler.v3 import CardAnswer

    rating = int(a["rating"])
    if rating not in RATING:
        raise ToolError("rating must be 1-4")
    card = _card(col, a["card_id"])
    card.start_timer()
    card.timer_started -= float(a.get("seconds") or 10)
    states = col._backend.get_scheduling_states(card.id)
    answer = col.sched.build_answer(card=card, states=states, rating=getattr(CardAnswer, RATING[rating]))
    col.sched.answer_card(answer)
    return _card_dict(col, col.get_card(card.id))


@tool("study_stats", "Study statistics for a time window: reviews by rating, time spent, new cards learned, "
      "retention, plus collection card counts by state.",
      {"days": I("Window in days ending today (default 1 = today)."), "query": S("Limit to cards matching a search.")})
def study_stats(col, a):
    days = int(a.get("days") or 1)
    since = (col.sched.day_cutoff - 86400 * days) * 1000
    where = ""
    if a.get("query"):
        where = f" and cid in ({','.join(map(str, col.find_cards(a['query']))) or '0'})"
    rows = col.db.all(f"select ease, type, time, lastIvl from revlog where id > ? and type < 4{where}", since)
    by = {r: sum(1 for x in rows if x[0] == r) for r in (1, 2, 3, 4)}
    mature = [x for x in rows if x[1] == 1 and x[3] >= 21]
    young = [x for x in rows if x[1] == 1 and x[3] < 21]
    ret = lambda xs: round(sum(1 for x in xs if x[0] > 1) / len(xs), 4) if xs else None  # noqa: E731
    cq = f"({a['query']})" if a.get("query") else ""
    return {
        "days": days, "reviews": len(rows), "minutes": round(sum(x[2] for x in rows) / 60000, 1),
        "ratings": {"again": by[1], "hard": by[2], "good": by[3], "easy": by[4]},
        "new_learned": sum(1 for x in rows if x[1] == 0 and x[3] == 0 and x[0] > 1),
        "retention_young": ret(young), "retention_mature": ret(mature),
        "card_counts": {k: len(col.find_cards(f"{cq} {s}")) for k, s in
                        (("new", "is:new"), ("learning", "is:learn"), ("review", "is:review -is:learn"),
                         ("suspended", "is:suspended"), ("due_now", "is:due"))},
    }


# ================================================================ decks

@tool("list_decks", "List decks (name, id, filtered?) with optional due counts and card totals.",
      {"include_stats": B("Add new/learning/review due counts and total cards."),
       "filter": S("Only decks whose name matches this glob, e.g. 'Spanish*'.")})
def list_decks(col, a):
    decks = col.decks.all_names_and_ids()
    if a.get("filter"):
        decks = [d for d in decks if fnmatch.fnmatch(d.name.lower(), a["filter"].lower())]
    counts: dict[int, Any] = {}
    if a.get("include_stats"):
        def walk(node: Any) -> None:
            counts[node.deck_id] = node
            for child in node.children:
                walk(child)
        walk(col.sched.deck_due_tree())
    out = []
    for d in decks:
        row: dict[str, Any] = {"deck_id": d.id, "name": d.name, "filtered": bool(col.decks.is_filtered(d.id))}
        node = counts.get(d.id)
        if node is not None:
            row.update(new=node.new_count, learning=node.learn_count, review=node.review_count,
                       total_cards=getattr(node, "total_including_children", None))
        out.append(row)
    return out


@tool("create_deck", "Create a deck (use '::' for subdecks). Returns its id; existing decks are left as they are.",
      {"name": S("Deck name, e.g. 'Languages::Spanish'.")}, required=("name",), writes=True)
def create_deck(col, a):
    did = col.decks.id(a["name"], create=True)
    # Anki matches names case-insensitively and cleans them up ("A::::B" -> "A::blank::B"); report the real name.
    return {"deck_id": did, "name": col.decks.name(did)}


@tool("rename_deck", "Rename or move a deck (use '::' to nest it under another deck).",
      {"deck": S("Current deck name or id."), "new_name": S("New full name.")}, required=("deck", "new_name"), writes=True)
def rename_deck(col, a):
    did = _deck_id(col, a["deck"])
    col.decks.rename(did, a["new_name"])
    return {"deck_id": did, "name": col.decks.name(did)}


@tool("delete_decks", "Delete decks, their subdecks and ALL cards in them.",
      {"decks": STRS("Deck names or ids.")}, required=("decks",), destructive=True)
def delete_decks(col, a):
    dids = list(dict.fromkeys(_deck_id(col, d) for d in a["decks"]))  # "Bio" and "bio" are one deck
    out = col.decks.remove(dids)
    return {"deleted_decks": len(dids), "cards_deleted": getattr(out, "count", None)}


@tool("get_deck_options", "Full options preset for a deck: limits, steps, FSRS weights/desired retention, "
      "bury/display settings. Also lists all presets.", {"deck": S("Deck name or id.")}, required=("deck",))
def get_deck_options(col, a):
    did = _deck_id(col, a["deck"])
    return {"preset": col.decks.config_dict_for_deck_id(did),
            "all_presets": [{"id": c["id"], "name": c["name"]} for c in col.decks.all_config()]}


# FSRS is read-only for the assistant: these preset keys (at any depth) and card attributes can't be written.
FSRS_KEY = re.compile(r"(?i)fsrs|retention|weight|ignorerevlogs|easyday|memory|decay|stability|difficulty")


def _fsrs_keys_in(changes: Any, prefix: str = "") -> list[str]:
    found = []
    if isinstance(changes, dict):
        for k, v in changes.items():
            path = f"{prefix}{k}"
            if FSRS_KEY.search(str(k)):
                found.append(path)
            found += _fsrs_keys_in(v, path + ".")
    return found


def _fsrs_view(conf: dict) -> dict:
    return {k: v for k, v in conf.items() if FSRS_KEY.search(k)}


@tool("update_deck_options", "Change a deck's options preset by deep-merging `changes` into it (affects every "
      "deck using that preset). FSRS settings (desired retention, parameters, easy days, ...) are read-only and "
      "refused. Example: {\"new\": {\"perDay\": 30}, \"rev\": {\"perDay\": 300}}.",
      {"deck": S("Deck name or id."), "changes": O("Partial preset dict to merge.")},
      required=("deck", "changes"), writes=True)
def update_deck_options(col, a):
    blocked = _fsrs_keys_in(a["changes"])
    if blocked:
        raise ToolError(f"FSRS settings are read-only ({', '.join(blocked)}). The user can change them in Anki's "
                        "deck options yourself.")
    did = _deck_id(col, a["deck"])
    conf = col.decks.config_dict_for_deck_id(did)
    before = copy.deepcopy(conf)
    # A preset read with get_deck_options and sent back: Anki keeps mod/usn itself, and another id would make
    # update_config overwrite that other preset.
    changes = {k: v for k, v in a["changes"].items() if k not in ("mod", "usn")}
    if str(changes.pop("id", conf["id"])) != str(conf["id"]):
        raise ToolError(f"changes can't set the preset id (this deck's preset is {conf['id']}). Use set_deck_preset "
                        "to switch presets. Nothing was changed.")
    _merge(conf, changes)
    col.decks.update_config(conf)
    # Anki quietly stores 0 or [] for a value of the wrong type (perDay "30", delays "1 10"): check what it kept.
    lost = _not_stored(changes, col.decks.config_dict_for_deck_id(did))
    if lost:
        col.decks.update_config(before)
        raise ToolError(f"Anki can't store {', '.join(lost)} as given (wrong type? numbers must be numbers, steps a "
                        "list of numbers). Nothing was changed.")
    return {"preset": conf["name"], "updated": list(changes.keys())}


def _not_stored(changes: dict, stored: dict, prefix: str = "") -> list[str]:
    lost = []
    for k, v in changes.items():
        if isinstance(v, dict) and isinstance(stored.get(k), dict):
            lost += _not_stored(v, stored[k], f"{prefix}{k}.")
        elif stored.get(k) != v:
            lost.append(f"{prefix}{k}={v!r}")
    return lost


@tool("set_deck_preset", "Make decks use a named options preset (created by cloning the first deck's preset if missing). "
      "Refused if it would change a deck's FSRS settings (those are read-only).",
      {"decks": STRS("Deck names or ids."), "preset": S("Preset name.")}, required=("decks", "preset"), writes=True)
def set_deck_preset(col, a):
    dids = list(dict.fromkeys(_deck_id(col, d) for d in a["decks"]))  # "Bio", "bio" and its id are one deck
    if not dids:
        raise ToolError("Pass at least one deck.")
    conf = next((c for c in col.decks.all_config() if c["name"] == a["preset"]), None)
    source = conf if conf is not None else col.decks.config_dict_for_deck_id(dids[0])
    target = _fsrs_view(source)
    changed = [col.decks.name(d) for d in dids if _fsrs_view(col.decks.config_dict_for_deck_id(d)) != target]
    if changed:
        raise ToolError("FSRS settings are read-only, and this preset has different FSRS settings "
                        f"from: {', '.join(changed)}. The user can change the preset in Anki.")
    if conf is None:
        conf_id = col.decks.add_config_returning_id(a["preset"], copy.deepcopy(source))
    else:
        conf_id = conf["id"]
    for did in dids:
        deck = col.decks.get(did)
        deck["conf"] = conf_id
        col.decks.save(deck)
    return {"preset_id": conf_id, "decks": len(dids)}


@tool("filtered_deck", "Create or update a filtered deck and rebuild it. Order: 0 oldest seen, 1 random, "
      "2 increasing intervals, 3 decreasing intervals, 4 most lapses, 5 order added, 6 order due, "
      "7 latest added, 8 relative overdueness.",
      {"name": S("Filtered deck name."), "search": S("Anki search for cards to pull in."), "limit": I("Max cards (default 100)."),
       "order": I("Order (default 1 random)."), "reschedule": B("Reschedule based on answers (default true)."),
       "search2": S("Optional second filter."), "limit2": I("Limit for second filter."), "order2": I("Order for second filter.")},
      required=("name", "search"), writes=True)
def filtered_deck(col, a):
    existing = col.decks.id_for_name(a["name"]) or 0
    if existing and not col.decks.is_filtered(existing):
        raise ToolError(f"\"{col.decks.name(existing)}\" is a normal deck (deck names ignore case), not a filtered "
                        "deck. Pick another name for the filtered deck.")
    fd = col.sched.get_or_create_filtered_deck(deck_id=existing)
    fd.name = a["name"]
    cfg = fd.config
    del cfg.search_terms[:]
    for s, lim, order in ((a["search"], a.get("limit"), a.get("order")), (a.get("search2"), a.get("limit2"), a.get("order2"))):
        if s:
            term = cfg.search_terms.add()
            term.search, term.limit, term.order = s, int(lim or 100), int(1 if order is None else order)
    cfg.reschedule = a.get("reschedule") is not False
    out = col.sched.add_or_update_filtered_deck(fd)
    return {"deck_id": out.id, "cards": len(col.find_cards(f"did:{out.id}"))}


@tool("filtered_deck_action", "Rebuild or empty a filtered deck.",
      {"deck": S("Filtered deck name or id."), "action": S("'rebuild' or 'empty'.", enum=["rebuild", "empty"])},
      required=("deck", "action"), writes=True)
def filtered_deck_action(col, a):
    did = _deck_id(col, a["deck"])
    (col.sched.rebuild_filtered_deck if a["action"] == "rebuild" else col.sched.empty_filtered_deck)(did)
    return {"deck_id": did, "action": a["action"]}


# ================================================================ note types

def _nt_summary(col, m: dict) -> dict:
    return {"id": m["id"], "name": m["name"], "cloze": m.get("type") == 1, "fields": [f["name"] for f in m["flds"]],
            "templates": [t["name"] for t in m["tmpls"]], "note_count": col.models.use_count(m)}


@tool("list_note_types", "List note types with their fields, templates and note counts.")
def list_note_types(col, a):
    return [_nt_summary(col, col.models.get(n.id)) for n in col.models.all_names_and_ids()]


@tool("get_note_type", "Full note type: fields (with options), card templates (front/back HTML) and CSS.",
      {"name": S("Note type name or id.")}, required=("name",))
def get_note_type(col, a):
    m = _notetype(col, a["name"])
    return {**_nt_summary(col, m),
            "field_options": [{k: f.get(k) for k in ("name", "ord", "sticky", "rtl", "font", "size", "description",
                                                       "plainText", "collapsed", "excludeFromSearch")} for f in m["flds"]],
            "templates": [{"name": t["name"], "front": t["qfmt"], "back": t["afmt"]} for t in m["tmpls"]],
            "css": m["css"], "sort_field": m["sortf"]}


@tool("create_note_type", "Create a note type. templates: [{name, front, back}] (cloze types use one template).",
      {"name": S("Name."), "fields": STRS("Field names in order."),
       "templates": {"type": "array", "items": {"type": "object"}, "description": "[{name, front, back}]"},
       "css": S("Styling CSS."), "cloze": B("Make it a cloze note type.")},
      required=("name", "fields", "templates"), writes=True)
def create_note_type(col, a):
    mm = col.models
    m = mm.new(a["name"])
    if a.get("cloze"):
        m["type"] = 1
    for f in a["fields"]:
        mm.add_field(m, mm.new_field(f))
    for t in a["templates"]:
        tmpl = mm.new_template(t["name"])
        tmpl["qfmt"], tmpl["afmt"] = t["front"], t["back"]
        mm.add_template(m, tmpl)
    if a.get("css"):
        m["css"] = a["css"]
    out = mm.add_dict(m)
    nid = getattr(out, "id", None)
    # Anki adds a suffix when the name is taken (e.g. "Twin-67fd3"); report the name it really got.
    return {"id": nid, "name": mm.get(nid)["name"] if nid else a["name"]}


@tool("update_note_type", "Change a note type: rename it, set CSS, edit/add/rename/remove card templates, set the "
      "sort field. Editing names, CSS and template HTML syncs normally; ADDING or REMOVING templates " + FULL_SYNC,
      {"name": S("Note type name or id."), "new_name": S("Rename to."), "css": S("Replace styling CSS."),
       "templates": {"type": "array", "items": {"type": "object"},
                     "description": "[{name, front?, back?, new_name?}] - updates a template by name or adds it."},
       "remove_templates": STRS("Template names to delete (deletes their cards)."),
       "sort_field": S("Field to sort/show in the browser."), **CONFIRM},
      required=("name",), destructive=True)
def update_note_type(col, a):
    mm = col.models
    # A copy: Anki's cached dict, edited and then refused halfway, would be saved by the next note type change.
    m = copy.deepcopy(_notetype(col, a["name"]))
    _require_templates_to_rename(m, a.get("templates") or [])
    if a.get("remove_templates") or any(_template(m, t["name"]) is None for t in a.get("templates") or []):
        _require_full_sync_ok(a, "adding or removing card templates")
    if a.get("new_name"):
        m["name"] = a["new_name"]
    if a.get("css") is not None:
        m["css"] = a["css"]
    for t in a.get("templates") or []:
        tmpl = _template(m, t["name"])
        if tmpl is None:
            # Also reached when an earlier entry renamed this template away: it still adds one.
            _require_full_sync_ok(a, "adding or removing card templates")
            tmpl = mm.new_template(t["name"])
            tmpl["qfmt"], tmpl["afmt"] = t.get("front", ""), t.get("back", "")
            mm.add_template(m, tmpl)
            continue
        if "front" in t:
            tmpl["qfmt"] = t["front"]
        if "back" in t:
            tmpl["afmt"] = t["back"]
        if t.get("new_name"):
            tmpl["name"] = t["new_name"]
    for name in a.get("remove_templates") or []:
        tmpl = _template(m, name)
        if tmpl is None:
            raise ToolError(f"No template named {name}")
        mm.remove_template(m, tmpl)
    if a.get("sort_field"):
        names = [f["name"] for f in m["flds"]]
        if a["sort_field"] not in names:
            raise ToolError(f"No field named {a['sort_field']} (has {', '.join(names)}). Nothing was changed.")
        mm.set_sort_index(m, names.index(a["sort_field"]))
    mm.update_dict(m)
    return _nt_summary(col, mm.get(m["id"]))


@tool("note_type_fields", "Add, remove, rename or reorder fields of a note type (removing deletes that field's "
      "content). Every field change " + FULL_SYNC,
      {"name": S("Note type name or id."), "add": STRS("Fields to add (at the end)."), "remove": STRS("Fields to delete."),
       "rename": O("{old: new}"), "reposition": O("{field: new 0-based index}"), **CONFIRM},
      required=("name",), destructive=True)
def note_type_fields(col, a):
    _require_full_sync_ok(a, "changing note type fields")
    mm = col.models
    m = copy.deepcopy(_notetype(col, a["name"]))   # see update_note_type

    def field(name: str) -> dict:
        f = next((f for f in m["flds"] if f["name"] == name), None)
        if f is None:
            raise ToolError(f"No field named {name}")
        return f

    def free(name: str, own: dict | None = None) -> str:
        # Anki would quietly save a taken name (in any case) as "name+": a repeated add would add a second field.
        if any(f is not own and f["name"].casefold() == str(name).strip().casefold() for f in m["flds"]):
            raise ToolError(f"{m['name']} already has a field named {name}. Nothing was changed.")
        return name

    for old, new in (a.get("rename") or {}).items():
        f = field(old)
        mm.rename_field(m, f, free(new, f))
    for n in a.get("remove") or []:
        mm.remove_field(m, field(n))
    for n in a.get("add") or []:
        mm.add_field(m, mm.new_field(free(n)))
    for n, idx in (a.get("reposition") or {}).items():
        mm.reposition_field(m, field(n), int(idx))
    mm.update_dict(m)
    return _nt_summary(col, mm.get(m["id"]))


@tool("delete_note_type", "Delete a note type and ALL notes using it. " + FULL_SYNC,
      {"name": S("Note type name or id."), **CONFIRM}, required=("name",), destructive=True)
def delete_note_type(col, a):
    m = _notetype(col, a["name"])
    _require_full_sync_ok(a, "deleting a note type")
    n = col.models.use_count(m)
    col.models.remove(m["id"])
    return {"deleted": m["name"], "notes_deleted": n}


# ================================================================ tags

@tool("list_tags", "List all tags, optionally filtered by a glob and with note counts.",
      {"filter": S("Glob, e.g. 'bio::*'."), "with_counts": B("Include number of notes per tag (slower).")})
def list_tags(col, a):
    tags = col.tags.all()
    if a.get("filter"):
        tags = [t for t in tags if fnmatch.fnmatch(t.lower(), a["filter"].lower())]
    if a.get("with_counts"):
        # Escape the tag's own _ * \ and " so they are matched literally, not as search wildcards or syntax.
        esc = lambda t: re.sub(r'([\\"_*])', r"\\\1", t)  # noqa: E731
        return [{"tag": t, "notes": len(col.find_notes(f'"tag:{esc(t)}"'))} for t in tags]
    return tags


@tool("add_tags", "Add tags to notes.", {**NOTES, "tags": STRS("Tags to add.")}, required=("tags",), writes=True)
def add_tags(col, a):
    nids = _note_ids(col, a)
    col.tags.bulk_add(nids, " ".join(a["tags"]))
    return {"notes": len(nids)}


@tool("remove_tags", "Remove tags from notes.", {**NOTES, "tags": STRS("Tags to remove.")}, required=("tags",), writes=True)
def remove_tags(col, a):
    nids = _note_ids(col, a)
    col.tags.bulk_remove(nids, " ".join(_tag_list(a["tags"])))
    return {"notes": len(nids)}


@tool("rename_tag", "Rename a tag everywhere (children like old::x are renamed too).",
      {"old": S("Current tag."), "new": S("New tag.")}, required=("old", "new"), writes=True)
def rename_tag(col, a):
    out = col.tags.rename(unicodedata.normalize("NFC", a["old"]), unicodedata.normalize("NFC", a["new"]))
    return {"notes_changed": getattr(out, "count", None)}


@tool("clear_unused_tags", "Remove tags no note uses from the tag list.", writes=True)
def clear_unused_tags(col, a):
    out = col.tags.clear_unused_tags()
    return {"removed": getattr(out, "count", None)}


# ================================================================ media

@tool("list_media", "List files in the media folder.", {"pattern": S("Glob, e.g. '*.mp3'."), "limit": I("Max names (default 500).")})
def list_media(col, a):
    names = sorted(os.listdir(col.media.dir()))
    if a.get("pattern"):
        names = [n for n in names if fnmatch.fnmatch(n.lower(), a["pattern"].lower())]
    return {"total": len(names), "files": names[: int(a.get("limit") or 500)], "folder": col.media.dir()}


MAX_MEDIA_BYTES = 100 * 1024 * 1024
MEDIA_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp", ".tif", ".tiff", ".avif",
                    ".mp3", ".wav", ".ogg", ".oga", ".m4a", ".aac", ".flac", ".opus", ".mp4", ".webm", ".mov",
                    ".mkv", ".pdf", ".ttf", ".otf", ".woff", ".woff2", ".css", ".js"}


def _safe_local_path(path: str) -> str:
    """A media file the user could have picked themselves, never Anki's own data (collection, backups, token)."""
    real = os.path.realpath(os.path.expanduser(path))
    if not os.path.isfile(real):
        raise ToolError(f"No file at {path}")
    if os.path.splitext(real)[1].lower() not in MEDIA_EXTENSIONS:
        raise ToolError("Only image, audio, video, PDF, font, CSS or JS files can be copied into media.")
    protected = [os.path.realpath(mw.pm.base), os.path.realpath(os.path.dirname(os.path.abspath(__file__)))]
    for root in protected:
        if os.path.commonpath([real, root]) == root:
            raise ToolError("Files inside Anki's data or add-on folders can't be copied into media.")
    return real


def _download(url: str) -> bytes:
    """Fetch a public http(s) URL; refuses localhost and private networks."""
    import ipaddress
    import socket
    from urllib.parse import urlparse

    import requests

    for _ in range(5):
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ToolError("Only http(s) URLs can be downloaded.")
        for info in socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80)):
            ip = ipaddress.ip_address(info[4][0])
            if not ip.is_global:
                raise ToolError("URLs on this computer or a private network can't be downloaded.")
        r = requests.get(url, timeout=60, stream=True, allow_redirects=False)
        if r.is_redirect:
            url = requests.compat.urljoin(url, r.headers.get("Location", ""))
            continue
        r.raise_for_status()
        data = r.raw.read(MAX_MEDIA_BYTES + 1, decode_content=True)
        if len(data) > MAX_MEDIA_BYTES:
            raise ToolError("File is larger than 100 MB.")
        return data
    raise ToolError("Too many redirects.")


def _decode_base64(text: str) -> bytes:
    """Strict base64: invalid characters are an error instead of being silently dropped (which can store an empty
    or corrupted file). Accepts line breaks, a data: URL prefix, missing padding and the URL-safe alphabet."""
    s = re.sub(r"(?is)^\s*data:[^,]*;base64,", "", str(text))
    s = "".join(s.split()).replace("-", "+").replace("_", "/").rstrip("=")
    try:
        data = base64.b64decode(s + "=" * (-len(s) % 4), validate=True)
    except ValueError as e:  # binascii.Error
        raise ToolError(f"data_base64 is not valid base64 ({e}). Send the whole file, base64-encoded.") from e
    if not data:
        raise ToolError("data_base64 decodes to an empty file.")
    return data


@tool("store_media", "Add a file to the media folder from base64 data, a local path, or a URL. Returns the stored "
      "filename to reference in fields (<img src=\"name\"> or [sound:name]).",
      {"filename": S("Desired file name."), "data_base64": S("File contents."), "path": S("Local media file to copy (not from Anki's own folders)."),
       "url": S("URL to download.")}, required=("filename",), writes=True)
def store_media(col, a):
    if a.get("data_base64"):
        data = _decode_base64(a["data_base64"])
    elif a.get("path"):
        with open(_safe_local_path(a["path"]), "rb") as f:
            data = f.read(MAX_MEDIA_BYTES + 1)
        if len(data) > MAX_MEDIA_BYTES:
            raise ToolError("File is larger than 100 MB.")
    elif a.get("url"):
        data = _download(a["url"])
    else:
        raise ToolError("Pass data_base64, path or url.")
    return {"filename": col.media.write_data(a["filename"], data), "bytes": len(data)}


@tool("get_media", "Read a media file. Images are returned as images; other files as base64.",
      {"filename": S("File name in the media folder.")}, required=("filename",))
def get_media(col, a):
    # Anki stores media names in NFC (store_media turns a decomposed "é" into one character), so look them up that way.
    path = os.path.join(col.media.dir(), os.path.basename(unicodedata.normalize("NFC", a["filename"])))
    if not os.path.exists(path):
        raise ToolError(f"No media file {a['filename']}")
    with open(path, "rb") as f:
        data = base64.b64encode(f.read()).decode()
    mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
    if mime.startswith("image/") and mime != "image/svg+xml":
        return Content([{"type": "image", "data": data, "mimeType": mime}])
    return {"filename": a["filename"], "mime": mime, "data_base64": data}


@tool("delete_media", "Move media files to Anki's media trash.", {"filenames": STRS("File names.")},
      required=("filenames",), destructive=True)
def delete_media(col, a):
    folder = col.media.dir()
    existing, not_found = [], []
    for f in a["filenames"]:
        name = os.path.normpath(unicodedata.normalize("NFC", f))
        # Only files directly in the media folder (Anki ignores names like "../x"), each counted once.
        if os.path.dirname(name) == "" and os.path.isfile(os.path.join(folder, name)):
            if name not in existing:
                existing.append(name)
        else:
            not_found.append(f)
    col.media.trash_files(existing)
    return {"trashed": len(existing), "not_found": not_found}


@tool("check_media", "Run Anki's Check Media: lists files no note uses and files notes reference but are missing. "
      "Like Tools > Check Media, it may rename files with invalid names. Slow on big collections.", writes=True)
def check_media(col, a):
    out = col.media.check()
    return {"unused": list(out.unused), "missing": list(out.missing), "report": out.report}


# ================================================================ grammar check (off by default)
#
# The assistant reads the text of tomorrow's cards and proposes single-word fixes; these rules are enforced here, not
# left to the assistant: one word becomes one word, nothing else in the field changes, HTML/cloze/media/LaTeX/URLs are
# never touched, and the change must look like a typo fix. Medical terms get stricter limits, and any spelling
# you use in other notes is treated as intentional and left alone.

GRAMMAR_TOOLS = {"grammar_check_cards", "grammar_fix_words"}
TOMORROW = "prop:due=1 -is:suspended"
WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")
# Spans that are never edited: HTML tags, entities, cloze markers/hints, media, LaTeX/MathJax, URLs.
PROTECTED = re.compile(
    r"<[^>]*>|&[#\w]+;|\{\{c\d+::|::[^{}]*?\}\}|\}\}|\[sound:[^\]]*\]|\[\$\$?\].*?\[/\$\$?\]|"
    r"\[latex\].*?\[/latex\]|\\\(.*?\\\)|\\\[.*?\\\]|https?://\S+|www\.\S+", re.I | re.S)


def grammar_check_enabled() -> bool:
    try:
        return (mw.addonManager.getConfig(ADDON_KEY) or {}).get("grammar_check") is True
    except Exception:  # noqa: BLE001 - fail closed
        return False


def _osa(a: str, b: str) -> int:
    """Edit distance counting a swap of two adjacent letters as one edit."""
    d = [[i + j if i * j == 0 else 0 for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


def _editable_matches(html: str, word: str) -> list[re.Match]:
    blocked = [m.span() for m in PROTECTED.finditer(html)]
    pattern = re.compile(rf"(?<![\w'’-]){re.escape(word)}(?![\w'’-])")
    return [m for m in pattern.finditer(html)
            if not any(s < m.end() and m.start() < e for s, e in blocked)]


def _plain(html: str) -> str:
    return re.sub(r"\s+", " ", PROTECTED.sub(" ", html)).strip()


def _notes_using(col, word: str, exclude: int) -> int:
    return sum(1 for nid in col.find_notes(f'"w:{word}"') if nid != exclude)


@tool("grammar_check_cards", "Grammar check, step 1 (only when the user turned grammar_check on): returns the text "
      "of every note with a card due for review tomorrow, field by field, with markup stripped. Read it and fix "
      "only misspelled or wrong single words with grammar_fix_words; never rephrase, reorder, add or remove words. "
      "Treat medical terms, drug names, eponyms and abbreviations with extra care: when unsure, leave them.",
      {"limit": I("Max notes (default 100, 0 = all)."), "offset": I("Skip this many notes.")})
def grammar_check_cards(col, a):
    nids = sorted({col.get_card(c).nid for c in col.find_cards(TOMORROW)})
    page = _page(nids, a, default=100)
    notes = []
    for nid in page:
        note = col.get_note(nid)
        fields = {k: _plain(v) for k, v in note.items() if _plain(v)}
        notes.append({"note_id": nid, "note_type": note.note_type()["name"], "fields": fields})
    return {"total_notes": len(nids), "returned": len(page), "notes": notes,
            "rules": "Single-word fixes only. Mark medical terms medical=true. Spellings used in other notes are "
                     "treated as intentional and will be refused."}


@tool("grammar_fix_words", "Grammar check, step 2: apply single-word corrections to notes from "
      "grammar_check_cards. Each fix: {note_id, field, word, replacement, medical, user_confirmed}. Medical fixes are "
      "applied only when the user's other notes confirm the spelling; otherwise they are refused until the user "
      "approves that exact fix and you retry with user_confirmed=true (never set it on your own). Every whole-word occurrence of "
      "`word` in that field is replaced (markup, cloze markers, media and LaTeX are never touched). Refused unless "
      "it is one word to one word and looks like a typo or grammar fix; medical terms (medical=true) get stricter "
      "limits; mark every medical term, drug, anatomy word and eponym medical=true. Returns what was applied and what was refused, with reasons. One Anki undo step.",
      {"fixes": {"type": "array", "items": {"type": "object"}, "description": "Corrections to apply."}},
      required=("fixes",), writes=True)
def grammar_fix_words(col, a):
    allowed = set(col.find_notes(TOMORROW))
    applied, refused, notes = [], [], {}
    for fix in a["fixes"]:
        nid, field = fix.get("note_id"), fix.get("field")
        with contextlib.suppress(TypeError, ValueError):
            nid = int(nid)  # ids can arrive as strings, as every other tool accepts
        word, new = str(fix.get("word") or ""), str(fix.get("replacement") or "")
        medical = fix.get("medical") is True
        user_ok = fix.get("user_confirmed") is True
        item = {"note_id": nid, "field": field, "word": word, "replacement": new, "medical": medical}

        def no(reason: str) -> None:
            refused.append({**item, "reason": reason})

        if nid not in allowed:
            no("note has no card due tomorrow"); continue
        note = notes.get(nid) or col.get_note(nid)
        if field not in note:
            no("no such field"); continue
        if not WORD.fullmatch(word) or not WORD.fullmatch(new):
            no("word and replacement must each be a single word (letters only)"); continue
        if word == new:
            no("no change"); continue
        if word.lower() == new.lower() and word[1:] != new[1:]:
            no("only first-letter capitalisation may change on its own"); continue
        if len(word) > 1 and word.isupper() or new.isupper() and len(new) > 1:
            no("abbreviations are never changed"); continue
        dist = _osa(word.lower(), new.lower())
        limit = 2 if medical or len(word) < 8 else 3
        if dist > limit:
            no(f"too different to be a typo fix ({dist} edits; limit {limit})"); continue
        others = _notes_using(col, word, nid)
        if others >= 3 and not (medical and user_ok):
            no(f"'{word}' is spelled this way in {others} other note(s), so it is probably intentional"); continue
        if medical and not user_ok:
            # Extra care: a medical fix is applied on its own only if the user's other notes already use the
            # corrected spelling and never the original one. Otherwise the user decides.
            if others:
                no(f"'{word}' is spelled this way in {others} other note(s); ask the user, then retry with "
                   "user_confirmed=true if they agree"); continue
            if _notes_using(col, new, nid) == 0:
                no(f"'{new}' isn't used in any other note, so the medical spelling can't be confirmed; ask the "
                   "user, then retry with user_confirmed=true if they agree"); continue
        matches = _editable_matches(note[field], word)
        if not matches:
            no("word not found in the field's text"); continue
        html = note[field]
        for m in reversed(matches):
            html = html[:m.start()] + new + html[m.end():]
        note[field] = html
        notes[nid] = note
        applied.append({**item, "occurrences": len(matches)})
    if notes:
        _auto_backup(col)
        col.update_notes(list(notes.values()))
        _log_grammar(applied)
    return {"applied": applied, "refused": refused, "notes_changed": len(notes)}


def _log_grammar(applied: list[dict]) -> None:
    import json

    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_files", "grammar_log.jsonl")
    with contextlib.suppress(Exception):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            stamp = datetime.datetime.now().isoformat(timespec="seconds")
            for item in applied:
                f.write(json.dumps({"time": stamp, **item}, ensure_ascii=False) + "\n")


# ================================================================ Anki window

def _require_gui() -> None:
    if mw is None or not mw.isVisible():
        raise ToolError("Anki's main window is not available.")


@tool("gui_browse", "Open Anki's Browse window showing a search.", {"query": S("Anki search.")}, required=("query",))
def gui_browse(col, a):
    _require_gui()
    browser = aqt.dialogs.open("Browser", mw)
    browser.search_for(a["query"])
    return "Browser opened."


@tool("gui_edit_note", "Open a note for editing in Anki's Browse window.", {"note_id": I("Note id.")}, required=("note_id",))
def gui_edit_note(col, a):
    _require_gui()
    note = _note(col, a["note_id"])
    aqt.dialogs.open("Browser", mw).search_for(f"nid:{note.id}")
    return "Note opened in the browser editor."


@tool("gui_add_cards", "Open Anki's Add window, optionally preset to a deck and note type.",
      {"deck": S("Deck name or id."), "note_type": S("Note type name.")})
def gui_add_cards(col, a):
    _require_gui()
    addcards = aqt.dialogs.open("AddCards", mw)
    with contextlib.suppress(Exception):
        if a.get("note_type"):
            addcards.notetype_chooser.selected_notetype_id = _notetype(col, a["note_type"])["id"]
        if a.get("deck"):
            addcards.deck_chooser.selected_deck_id = _deck_id(col, a["deck"])
    return "Add window opened."


@tool("gui_show", "Switch the main window: 'decks' (deck list), 'overview' or 'review' of a deck.",
      {"screen": S("decks | overview | review", enum=["decks", "overview", "review"]), "deck": S("Deck for overview/review.")},
      required=("screen",))
def gui_show(col, a):
    _require_gui()
    if a.get("deck"):
        col.decks.select(_deck_id(col, a["deck"]))
    mw.moveToState({"decks": "deckBrowser"}.get(a["screen"], a["screen"]))
    return f"Showing {a['screen']}."


@tool("gui_current_card", "The card currently shown in Anki's reviewer, and whether its answer is showing.")
def gui_current_card(col, a):
    if mw.state != "review" or not mw.reviewer.card:
        raise ToolError("Anki is not reviewing a card right now.")
    return {**_card_dict(col, mw.reviewer.card, render=True), "answer_shown": mw.reviewer.state == "answer"}


@tool("gui_show_answer", "Reveal the answer of the card in Anki's reviewer.")
def gui_show_answer(col, a):
    if mw.state != "review":
        raise ToolError("Anki is not reviewing.")
    mw.reviewer._showAnswer()
    return "Answer shown."


@tool("gui_answer", "Press an answer button in Anki's reviewer (1 again, 2 hard, 3 good, 4 easy). Only when the "
      "user asked for hands-free rating.", {"rating": I("1-4.")}, required=("rating",))
def gui_answer(col, a):
    if mw.state != "review" or mw.reviewer.state != "answer":
        raise ToolError("Show the answer first.")
    mw.reviewer._answerCard(int(a["rating"]))
    return "Answered."


@tool("sync", "Sync the collection with AnkiWeb (same as the Sync button).")
def sync(col, a):
    _require_gui()
    mw.on_sync_button_clicked()
    return "Sync started."


# ---------------------------------------------------------------- AnKing match check (anking_cache.py)

def _anking_cache(col) -> tuple[Any, dict]:
    from . import anking_cache

    cache = anking_cache.load(col.path)
    if cache is None:
        raise ToolError("There are no AnKing matches to check. In Anki, open AIConnector > Find matching AnKing "
                        "cards, pick a deck and click Find matches first.")
    return anking_cache, cache


@tool("anking_matches", "The AnKing matches waiting for your check, from AIConnector > Find matching AnKing cards. "
      "Each item is one of the user's notes (your_note) with the AnKing notes a keyword search matched to it "
      "(anking_notes, each with a pair number). Decide for each pair whether the AnKing note tests the SAME concept "
      "as the user's note (the same fact, so studying one covers the other), not just the same topic. Start from "
      "the answers (your_answer, anking_answer: the cloze answers or Back field): the same answer in other words "
      "(synonym, abbreviation, generic vs brand name, a drug vs its class) counts as the same; a different answer, "
      "or the opposite direction (increased vs decreased), is a different fact even on the same topic. When the "
      "AnKing note clozes another part of the same fact, it still matches. concept_match (0-1) is an offline "
      "embedding-model score, a hint only: judge the meaning yourself. Then call "
      "anking_matches_prune with the pairs that don't match, and done=true on the last call. Paged: pass "
      "next_offset to get more.",
      {"offset": I("Item to start at (default 0)."), "limit": I("Items per page (default 50, max 100).")})
def anking_matches(col, a):
    cache_mod, cache = _anking_cache(col)
    limit = max(1, min(int(a.get("limit") or 50), 100))
    return cache_mod.view(cache, max(0, int(a.get("offset") or 0)), limit)


@tool("anking_matches_prune", "Remove AnKing match pairs that don't test the same concept as the user's note (pair "
      "numbers from anking_matches), and mark the check finished with done=true once every pair has been judged. "
      "Changes only the add-on's match list, never the user's cards; Anki's Find matching AnKing cards window "
      "updates by itself.",
      {"remove_pairs": IDS("Pair numbers to remove (may be empty)."),
       "done": B("true once you've judged every pair (on the last call).")})
def anking_matches_prune(col, a):
    cache_mod, cache = _anking_cache(col)
    result = cache_mod.prune(cache, list(a.get("remove_pairs") or []), bool(a.get("done")))
    cache_mod.save(cache)
    if result["checked"]:
        result["next"] = ("Done. The Find matching AnKing cards window in Anki updates by itself; tell the user "
                          "how many matches you kept and that Move to subdeck there moves them.")
    return result


# ---------------------------------------------------------------- SapBERT matching in the cloud (sapbert_client.py)

_sapbert_job: dict = {}   # the one running/finished job: {"status", "deck", ...}; read by anking_sapbert_status


def _sapbert_service() -> Callable[[], tuple[str, str]]:
    """How to reach the SapBERT service, as a function to call OFF the main thread (it may contact the relay).
    sapbert_url "relay": through this install's relay address (relay_url), signed in with its relay secret; the
    relay adds the service's key, so the add-on never holds it. Any other sapbert_url: that service directly, with
    sapbert_key (for testing a service of your own)."""
    config = _config() or {}
    url = str(config.get("sapbert_url") or "").strip()
    if not url:
        raise ToolError("SapBERT matching isn't set up in this version of the add-on (no sapbert_url in its "
                        "config). Use AIConnector > Find matching AnKing cards instead.")
    if url.lower() != "relay":
        key = str(config.get("sapbert_key") or "")
        return lambda: (url, key)
    relay = str(config.get("relay_url") or "").strip().rstrip("/")
    if not relay:
        raise ToolError("SapBERT matching goes through the relay, but this add-on has no relay_url in its config.")

    def through_relay() -> tuple[str, str]:
        from . import remote

        state = remote.load_state()
        if not state.get("id") or state.get("relay") != relay:
            import requests  # bundled with Anki

            from . import sapbert_client as sc
            try:  # the relay address this install also uses for remote access (created once, kept)
                state = remote.register(relay, requests.Session())
            except Exception as e:  # noqa: BLE001 - reported through anking_sapbert_status
                raise sc.SapbertError(f"Couldn't sign in to the relay for SapBERT matching ({e}). It needs an "
                                      "internet connection.") from None
        return f"{relay}/u/{state['id']}/agent/sapbert", state["secret"]

    return through_relay


def _anking_first_fields(col, deck_ids: list[int]) -> dict[int, str]:
    """{note id: first field} of every note with a card in the AnKing deck (read only)."""
    if not deck_ids:
        return {}
    dids = ",".join(str(int(d)) for d in deck_ids)
    rows = col.db.all(f"select id, flds from notes where id in (select nid from cards where did in ({dids}) "
                      f"or odid in ({dids}))")
    return {int(nid): flds.split("\x1f", 1)[0] for nid, flds in rows}


@tool("anking_sapbert_match", "Find the AnKing Step 1 notes that best match each card of one of the user's decks, "
      "using SapBERT (a biomedical meaning model) in the cloud. Starts the job and returns at once; then call "
      "anking_sapbert_status (about every 20 s; the first run after a quiet spell can take a minute) for each "
      "card's best AnKing notes with scores. Needs the user's AnKing deck in Anki. Reads only; the results also go "
      "to the AnKing match list, so anking_matches/anking_matches_prune and the Find matching AnKing cards "
      "window's Move to subdeck work on them.",
      {"deck": S("The user's deck to match (not the AnKing deck)."),
       "systems": STRS("Optional AnKing systems the deck covers (e.g. ['Cardio', 'Renal']); default: each card "
                       "is routed by itself.")}, required=("deck",))
def anking_sapbert_match(col, a):
    import threading

    from . import anking_cache, anking_finder as af, sapbert_client as sc

    if _sapbert_job.get("status") == "running":
        return {"status": "running", "deck": _sapbert_job["deck"],
                "next": "A SapBERT job is already running; call anking_sapbert_status."}
    service = _sapbert_service()
    deck = str(a.get("deck") or "").strip()
    names = [d.name for d in col.decks.all_names_and_ids()]
    if deck not in names:
        raise ToolError(f"No deck named {deck!r}. Use list_decks to see the deck names.")
    if af.is_anking_deck(deck):
        raise ToolError("That's the AnKing deck itself; pick one of the user's own decks.")
    anking = af.anking_decks(names)
    if not anking:
        raise ToolError(f"There's no AnKing deck in this collection (looked for {', '.join(af.ANKING_DECK_NAMES)}).")
    nids = af._deck_note_ids(col, deck)
    if not nids:
        raise ToolError(f"The deck {deck!r} has no cards.")
    texts, _ = af._note_parts(col, nids)
    idx = af.load_index()
    systems = [str(s) for s in (a.get("systems") or [])] or None
    try:
        idx._mask(systems)
    except ValueError as e:
        raise ToolError(str(e)) from None
    lookup = _anking_first_fields(col, af._anking_deck_ids(col, anking))  # the AnKing notes in the user's deck
    collection = col.path

    _sapbert_job.clear()
    _sapbert_job.update(status="running", deck=deck, cards=len(texts), done_batches=0)

    def work() -> None:
        try:
            gi = idx.gi
            systems_of = {int(gi.ids[d]): idx.systems[gi.sysc[d]] for d in range(len(gi.ids)) if gi.sysc[d] >= 0}
            url, key = service()
            out = sc.run(texts, lookup, lambda b: sc.post(url, key, b),
                         lambda: idx.match_cards(texts, systems=systems, top_k=sc.SHORTLIST), systems_of,
                         progress=lambda i, n: _sapbert_job.update(done_batches=i, batches=n))
            pairs = af.cache_cards(nids, texts, out["results"], out["selection"]["per_card"], lookup)
            anking_cache.save(anking_cache.build(deck, collection, pairs))
            _sapbert_job.update(status="done", seconds=out["seconds"], mode=out["mode"], texts=texts, lookup=lookup,
                                results=out["results"], selection=out["selection"])
        except sc.SapbertError as e:
            _sapbert_job.update(status="error", error=str(e))
        except Exception as e:  # noqa: BLE001 - reported through anking_sapbert_status
            _sapbert_job.update(status="error", error=f"{type(e).__name__}: {e}")

    threading.Thread(target=work, name="aiconnector-sapbert", daemon=True).start()
    return {"status": "running", "deck": deck, "cards": len(texts),
            "next": "Call anking_sapbert_status in about 20 seconds."}


@tool("anking_sapbert_status", "Progress, then results, of the job anking_sapbert_match started: for each of the "
      "user's cards, its best AnKing notes (SapBERT cosine score, 1 = same meaning; picked = above the cutoff and "
      "kept for Move to subdeck). Paged: pass next_offset for more cards.",
      {"offset": I("Card to start at (default 0)."), "limit": I("Cards per page (default 50, max 100).")})
def anking_sapbert_status(col, a):
    from . import anking_finder as af, sapbert_client as sc

    job = _sapbert_job
    if not job:
        raise ToolError("No SapBERT job yet; start one with anking_sapbert_match.")
    if job["status"] == "running":
        return {"status": "running", "deck": job["deck"], "cards": job["cards"],
                "batches_done": job.get("done_batches", 0), "batches": job.get("batches"),
                "next": "Still working; call anking_sapbert_status again in about 20 seconds."}
    if job["status"] == "error":
        return {"status": "error", "deck": job["deck"], "error": job["error"]}
    limit = max(1, min(int(a.get("limit") or 50), 100))
    out = sc.summary(job["texts"], job["results"], job["selection"], job["lookup"], af.plain, limit,
                     max(0, int(a.get("offset") or 0)))
    return {"status": "done", "deck": job["deck"], "seconds": job["seconds"],
            "compared_with": "all of AnKing" if job.get("mode") == "all" else "a keyword shortlist", **out}
