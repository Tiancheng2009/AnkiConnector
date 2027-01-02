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
EDITS_WITHOUT_UNDO_STEP = {"undo", "gui_answer", "sync"}
# Writes that never make an undo step of their own (files, raw access): their empty entry stays.
NO_UNDO_WRITES = {"run_python", "sql_execute", "store_media", "delete_media", "check_media"}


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
        return (f"{t.name} is disabled. The user can enable it in Tools > Add-ons > AIConnector > Config "
                "(enable_raw_access). Use the dedicated tools instead.")
    if t.name in GRAMMAR_TOOLS and not grammar_check_enabled():
        return ("Grammar check is off. The user can turn it on in Tools > Add-ons > AIConnector > Config "
                "(grammar_check).")
    allowed = edit_allowlist()
    if t.edits and allowed is not None and t.name not in allowed:
        return (f"{t.name} is not one of the editing tools the user allowed (restrict_edits is on). Don't try to "
                "make this change another way; tell the user, who can add it to allowed_edit_tools in Tools > "
                "Add-ons > AIConnector > Config.")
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
_last_backup_of = ""   # the collection it was of: after File > Switch Profile, the other profile has no backup yet


def _backed_up(col: anki.collection.Collection) -> None:
    global _last_backup, _last_backup_of
    _last_backup, _last_backup_of = time.time(), col.path


def _auto_backup(col: anki.collection.Collection) -> None:
    if time.time() - _last_backup < 600 and _last_backup_of == col.path:
        return
    with contextlib.suppress(Exception):
        col.create_backup(backup_folder=mw.pm.backupFolder(), force=True, wait_for_completion=True)
        _backed_up(col)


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
        if not a.get("decks"):   # the tool refuses an empty list: don't ask the person to "delete 0 decks" first
            return None
        dids = list(dict.fromkeys(_deck_id(col, d) for d in a["decks"]))   # "Bio" and "bio" are one deck, as in the tool
        names = [col.decks.name(d) for d in dids]
        # By deck id, not a "deck:" search (whose _ and * are wildcards). Anki deletes the cards whose home is in these
        # decks; the ones a filtered deck only borrowed go back to their home deck, so they aren't counted as deleted.
        gone = {i for d in dids for i in col.decks.deck_and_child_ids(d)}
        normal = {i for i in gone if not col.decks.is_filtered(i)}
        ids = lambda s: ",".join(str(int(i)) for i in s) or "0"  # noqa: E731
        home = "(case when odid then odid else did end)"
        cards = col.db.scalar(f"select count() from cards where {home} in ({ids(normal)})")
        back = col.db.scalar(f"select count() from cards where did in ({ids(gone - normal)}) and {home} not in ({ids(normal)})")
        return (f"delete {_plural(len(names), 'deck')} and the {_plural(cards, 'card')} in them",
                "Decks (with their subdecks): " + ", ".join(names)
                + (f"\n{_plural(back, 'card')} in a filtered deck will go back to the home deck, not be deleted."
                   if back else ""), True)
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
        # Mapped as the tool maps them: {"front": "Front"} keeps Front, {"Back": None} or "" empties Back.
        source = _field_sources(old, new, a.get("field_map"))
        gone = _cards_dropped(col, nids, old, new)
        kept = {source.get(f["name"]) for f in new["flds"]}
        dropped = [f["name"] for f in old["flds"] if f["name"] not in kept]
        return (f"change {_plural(len(nids), 'note')} from \"{old['name']}\" to \"{new['name']}\"",
                (f"These fields would be emptied: {', '.join(dropped)}\n" if dropped else "")
                + (f"{_plural(gone, 'card')} would be deleted (\"{new['name']}\" has no card type for them)\n" if gone else "")
                + "Your next AnkiWeb sync will need to upload your whole collection.", True)
    if name == "update_note_type":
        nt = _notetype(col, a["name"])
        _require_templates_to_rename(nt, a.get("templates") or [])
        changes = []
        if a.get("new_name"):
            changes.append(f"rename it to \"{a['new_name']}\"")
        if a.get("css") is not None:
            changes.append("replace its styling")
        after, adding, renamed = _templates_after(nt, a.get("templates") or [])
        for i, t in enumerate(a.get("templates") or []):
            tname = t.get("name", "")
            changes.append(("add" if i in adding else "edit") + f" the card type \"{tname}\"")
        removed = a.get("remove_templates") or []
        if removed:
            # Counted by note type id and template position: a "note:T_1 card:C_1" search also matched TX1's CX1.
            # Removing comes after the renames, as in the tool: with "Card 1" renamed to "A", removing "A" deletes its cards.
            ords = {t["ord"] for t in (_entry_template(after, r, renamed) for r in removed) if t and "ord" in t}
            cards = col.db.scalar(f"select count() from cards c join notes n on c.nid = n.id where n.mid = ? and c.ord in "
                                  f"({','.join(str(int(o)) for o in ords) or '-1'})", nt["id"])
            changes.append(f"remove the card type(s) {', '.join(removed)}, deleting {_plural(cards, 'card')}")
        names = [f["name"] for f in nt["flds"]]
        sf = _sort_field_name(names, a.get("sort_field"))
        if sf in names:   # any other name is refused by the tool; index 0 (the first field) is a change to ask about too
            changes.append(f"sort by \"{sf}\"")
        if not changes:
            return None
        structural = removed or adding
        new_sort = sf in names and names.index(sf) != nt["sortf"]
        # As for the other full-sync tools (_confirm): don't ask the person about a change the tool then refuses.
        if structural or new_sort:
            _require_full_sync_ok(a, "adding or removing card templates" if structural else "changing the sort field")
        return (f"change the note type \"{nt['name']}\"", "It would: " + "; ".join(changes) + "."
                + ("\nYour next AnkiWeb sync will need to upload your whole collection."
                   if structural or new_sort else ""), True)
    if name == "note_type_fields":
        nt = _notetype(col, a["name"])
        _require_deletable_fields(nt, a.get("rename"), a.get("remove"))   # don't ask about what the tool then refuses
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


def _at_stake(col, name: str, a: dict) -> Any:
    """What the change acts on, beyond what the question's words say: "the 3 cards in them" can be three other cards by the
    time the person answers, and "the card type B" another one."""
    if name == "delete_decks":
        gone = ",".join(str(int(i)) for d in a["decks"] for i in col.decks.deck_and_child_ids(_deck_id(col, d)))
        return col.db.list(f"select id from cards where did in ({gone}) or odid in ({gone}) order by id")
    if name == "delete_note_type":
        return col.db.list("select id from notes where mid = ? order by id", _notetype(col, a["name"])["id"])
    if name in ("update_note_type", "note_type_fields"):
        return copy.deepcopy(_notetype(col, a["name"]))
    if name == "change_note_type":
        return copy.deepcopy((col.get_note(_note_ids(col, a)[0]).note_type(), _notetype(col, a["new_note_type"])))
    return None


def _confirm(col, name: str, args: dict, app: str) -> dict:
    """Ask the person about a change that needs it. Returns the arguments to run the tool with."""
    # The full-sync check comes first, so you're not asked about something that would be refused anyway.
    if name in ("delete_note_type", "change_note_type", "note_type_fields"):
        _require_full_sync_ok(args, name)
    summary = describe_change(col, name, args)
    if summary is None:
        return args
    if name == "delete_notes" and not args.get("note_ids"):
        # Delete the notes the person is asked about, not whatever the search finds once they've answered.
        args = {**args, "note_ids": _note_ids(col, args)}
    title, details, undoable = summary
    stake = _at_stake(col, name, args)
    if ask_change is None:
        raise ToolError("This change needs the user's OK in Anki, and Anki couldn't ask. Nothing was changed.")
    if not ask_change(app, title, details, undoable):
        raise ToolError(f"The user said no in Anki (\"{title}\"). Nothing was changed. Don't try to make this "
                        "change another way; ask the user what they'd like instead.")
    # Anki keeps running other calls (from this app or another) while the question is on screen: a deck that got more
    # cards meanwhile was deleted with them, though the person had said yes to fewer.
    now = None
    with contextlib.suppress(Exception):   # e.g. the deck is gone by now, or the profile was closed
        now = (describe_change(col, name, args), _at_stake(col, name, args)) if mw.col is col else None
    if now != (summary, stake):
        raise ToolError(f"The collection changed while Anki was asking the user (\"{title}\"), so their yes no longer "
                        "fits. Nothing was changed. Call again to ask about it as it is now.")
    return args


SURROGATE = re.compile("[\ud800-\udfff]")


def _broken_text(value: Any, path: str) -> str | None:
    """Where an unpaired UTF-16 surrogate (half an emoji, e.g. from text cut short) sits in the arguments. Anki can't
    encode such text (a raw UnicodeEncodeError), and a reply that echoes it can't be sent at all."""
    if isinstance(value, str):
        return path if SURROGATE.search(value) else None
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    for k, v in items:
        if isinstance(k, str) and _broken_text(k, path) is not None:
            return f"{path} (a key)"
        found = _broken_text(v, f"{path}[{k}]" if isinstance(k, int) else f"{path}.{k}")
        if found:
            return found
    return None


_undo_step = 0         # the undo entry of the tool call under way
_undo_folded = False   # whether _fold_undo put changes into it


def _fold_undo(col) -> None:
    """Call after each item a tool saves in a loop. Anki remembers only the last 30 undo steps, and each save is one until
    it's merged: with 30 notes added in one call the call's own entry was gone before the merge at the end, so undo took
    back one note, and every earlier step was lost."""
    global _undo_folded
    with contextlib.suppress(Exception):
        if col.undo_status().last_step != _undo_step:
            col.merge_undo_entries(_undo_step)
            _undo_folded = True


def call(name: str, args: dict, app: str = "An AI app") -> Any:
    global _undo_step, _undo_folded
    t = TOOLS.get(name)
    if t is None:
        raise ToolError(f"Unknown tool: {name}")
    if isinstance(args, dict):
        for key, value in args.items():
            where = _broken_text(value, str(key)) if _broken_text(str(key), "") is None else "an argument name"
            if where:
                raise ToolError(f"{where} contains a broken character (half of an emoji or other character outside "
                                "the basic plane, often from text cut short). Send the text whole. Nothing was changed.")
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
        args = _confirm(col, name, args, app)
    if t.destructive:
        _auto_backup(col)
    if not t.writes:
        return t.fn(col, args)
    # Merge everything this call changes into one undo step.
    pos = col.add_custom_undo_entry(f"AI assistant: {name}")
    _undo_step, _undo_folded = pos, False
    refused = True
    try:
        out = t.fn(col, args)
        refused = False
        return out
    finally:
        with contextlib.suppress(Exception):
            # A call that changed nothing (refused before touching anything) left only its empty entry on top; drop it,
            # or the next undo would "undo" that nothing and leave the real change standing. A media write keeps its
            # entry when it ran (its file change can't be undone), but not when it was refused.
            if (name not in NO_UNDO_WRITES or (refused and name not in RAW_TOOLS)) \
                    and not _undo_folded and col.undo_status().last_step == pos:
                col.undo()
            else:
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


def _in_queues(col, cids: list[int], *queues: int) -> list[int]:
    """The cards (of cids) in one of these queues, in the order given. One query, not a card load each."""
    ids, wanted = ",".join(map(str, cids)), ",".join(map(str, queues))
    found = set(col.db.list(f"select id from cards where id in ({ids}) and queue in ({wanted})"))
    return [c for c in cids if c in found]


def _search_given(query) -> bool:
    # " " is an empty search, and so is NUL ("\x00", which Anki drops): Anki would match every card or note.
    return bool(query) and bool(str(query).replace("\x00", "").strip())


def _card_ids(col, a: dict) -> list[int]:
    if a.get("card_ids"):
        return _known_ids(col, "cards", a["card_ids"], "Card")
    if _search_given(a.get("query")):
        return list(col.find_cards(a["query"]))
    raise ToolError("Pass card_ids or a non-empty query.")


def _note_ids(col, a: dict) -> list[int]:
    if a.get("note_ids"):
        return _known_ids(col, "notes", a["note_ids"], "Note")
    if _search_given(a.get("query")):
        return list(col.find_notes(a["query"]))
    raise ToolError("Pass note_ids or a non-empty query.")


def _fits_id(n: int) -> bool:
    """Anki's ids are signed 64-bit: a longer number (a deck named "10000000000000000000000") fails inside Anki
    with a bare "Value out of range", so it can't be an id."""
    return -2**63 <= n < 2**63


def _deck_id(col, deck: Any, create: bool = False) -> int:
    if deck is None or deck == "":
        raise ToolError("A deck name or id is required.")
    if isinstance(deck, float) and deck.is_integer():
        deck = int(deck)
    if isinstance(deck, bool) or not isinstance(deck, (str, int)):  # True would be deck id 1, ["Bio"] a deck "['Bio']"
        raise ToolError(f"A deck must be a name or an id (got {type(deck).__name__}).")
    # A name wins over an id: a deck named "1" is that deck, not the Default deck (whose id is 1).
    did = col.decks.id_for_name(deck) if isinstance(deck, str) else None
    if did:
        return did
    # An id as text, maybe with stray spaces (" 1700000000000" would otherwise create a deck named after it). Only
    # ASCII digits: int("１") is 1, the Default deck.
    if isinstance(deck, int) or (isinstance(deck, str) and deck.strip().isascii() and deck.strip().isdigit()):
        if _fits_id(int(deck)) and col.decks.get(int(deck), default=False):
            return int(deck)
    did = col.decks.id_for_name(str(deck))
    if did:
        return did
    if create and isinstance(deck, str):
        _require_no_filtered_parent(col, deck)
        return col.decks.id(deck, create=True)
    # A number is an id: an old or mistyped id must not create a deck named after it.
    raise ToolError(f"Deck not found: {deck}" + (" (to create a deck, give its name)" if create else ""))


def _require_no_filtered_parent(col, name: Any) -> None:
    """Anki refuses a deck inside a filtered deck, and a refused Anki operation discards the whole undo history
    (undo would then say "Nothing to undo"): refuse first."""
    parts = str(name).split("::")
    for i in range(1, len(parts)):
        did = col.decks.id_for_name("::".join(parts[:i]))
        if did and col.decks.is_filtered(did):
            raise ToolError(f"\"{col.decks.name(did)}\" is a filtered deck; filtered decks can't have child decks. "
                            "Nothing was changed.")


def _notetype(col, name: Any) -> dict:
    m = None
    if isinstance(name, float) and name.is_integer():
        name = int(name)
    # An id as a number or text, maybe with stray spaces, as the deck tools take it (only ASCII digits).
    if isinstance(name, int) or (isinstance(name, str) and name.strip().isascii() and name.strip().isdigit()):
        m = col.models.get(int(name)) if _fits_id(int(name)) else None
    if m is None:
        m = col.models.by_name(unicodedata.normalize("NFC", str(name)))   # Anki stores names in NFC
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
        if int(cid) == 0:   # Anki makes a blank card of id 0 instead of looking it up; saving that one wiped the undo history
            raise ValueError("no card has id 0")
        return col.get_card(int(cid))
    except Exception as e:  # noqa: BLE001
        raise ToolError(f"Card not found: {cid}") from e


def _note_dict(col, note, fields: list[str] | None = None) -> dict:
    items = dict(note.items())
    if fields:
        # Anki field names ignore case ("front" is the Front field), as in a "front:..." search.
        wanted = {unicodedata.normalize("NFC", str(f)).casefold() for f in fields}   # and "Größe" typed in NFD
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
    # A card due past the year 9999 (Anki accepts cards_set_due "100000000") has no date: leave it out rather than
    # fail every read that includes the card.
    # A card borrowed by a filtered deck holds its place in that deck in `due` (about -100000) and its home due
    # (day or, for learning cards, time) in `odue`; Anki's Browser and card info show the home one, so do the same
    # instead of a date in 1753 (or 1969).
    due = card.odue if card.odid and card.odue else card.due
    if card.queue in (2, 3):
        days = due - col.sched.today
        d["due_in_days"] = days
        with contextlib.suppress(OverflowError, ValueError, OSError):
            d["due_date"] = (datetime.date.today() + datetime.timedelta(days=days)).isoformat()
    elif card.queue == 1:
        with contextlib.suppress(OverflowError, ValueError, OSError):
            d["due_date"] = datetime.datetime.fromtimestamp(due).isoformat(timespec="minutes")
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
        _known_keys(t, ("name", "front", "back", "new_name"), "a template")
        if t.get("new_name") and _template(m, t.get("name")) is None:
            names = sorted(x["name"] for x in m["tmpls"])
            raise ToolError(f"No template named {t.get('name')} to rename (has {', '.join(names)}). "
                            "Nothing was changed.")


def _require_deletable_fields(m: dict, rename: Any, remove: Any) -> None:
    """Some fields can't be deleted in Anki's own Fields window ("Text" of Cloze, the picture and shapes of Image Occlusion):
    the note type doesn't work without them. The rest of Anki doesn't check."""
    nfc = lambda s: unicodedata.normalize("NFC", str(s))  # noqa: E731
    was = {nfc(new): nfc(old) for old, new in (rename or {}).items()}   # renames are applied before deletions
    fixed = {f["name"] for f in m["flds"] if f.get("preventDeletion")}
    kept = [str(n) for n in remove or [] if was.get(nfc(n), nfc(n)) in fixed]
    if kept:
        raise ToolError(f"{m['name']} needs the field{'s' * (len(kept) > 1)} {', '.join(kept)}: Anki doesn't let anyone delete "
                        "such a field, because the note type stops working. Nothing was changed.")


def _adding_entries(m: dict, templates: list) -> set[int]:
    return _templates_after(m, templates)[1]


def _entry_template(m: dict, name: Any, renamed: list[dict]) -> dict | None:
    """The template an entry (or remove_templates) of update_note_type means: one that has the name and wasn't renamed in
    this call, before one that just got the name. With "Card 1" renamed to "Card 2" and "Card 2" to "Card 1", the
    second entry took the first card type again and undid its rename."""
    return _template({"tmpls": [t for t in m["tmpls"] if not any(t is r for r in renamed)]}, name) or _template(m, name)


def _templates_after(m: dict, templates: list) -> tuple[dict, set[int], list[dict]]:
    """The note type with the entries' names applied (existing templates keep their "ord", added ones have none), the
    positions of the template entries that add a template, and the renamed templates, read in order as update_note_type applies them: an
    entry naming a template an earlier entry renamed ("Card 1" -> "A", then "A") edits it and adds nothing, while
    one naming the old name ("Card 1" again) adds a new template."""
    sim = copy.deepcopy(m)
    adding, renamed = set(), []
    for i, t in enumerate(templates):
        tmpl = _entry_template(sim, t.get("name", ""), renamed)
        if tmpl is None:
            adding.add(i)
            sim["tmpls"].append({"name": t.get("name", "")})
        elif t.get("new_name"):
            tmpl["name"] = t["new_name"]
            renamed.append(tmpl)
    return sim, adding, renamed


def _sort_field_name(names: list[str], sort_field: Any) -> Any:
    """update_note_type's sort_field as a field name. get_note_type reports it as the field's index; accept that back (0
    is the first field, not "unset")."""
    if isinstance(sort_field, int) and not isinstance(sort_field, bool) and 0 <= sort_field < len(names):
        return names[sort_field]
    # Anki stores field names in NFC; a decomposed "Größe" was "No field named Größe (has Größe)".
    return unicodedata.normalize("NFC", sort_field) if isinstance(sort_field, str) else sort_field


def _check_notetype(m: dict, before: dict | None = None) -> None:
    """Anki refuses some note types (a front with no field on it, two identical fronts, no fields at all), and a
    refused Anki operation discards the whole undo history. Try the change in a throwaway collection first: add
    the note type as it was (`before`, if it exists), then save `m` over it, so renamed fields are followed."""
    import tempfile

    from anki.collection import Collection

    with tempfile.TemporaryDirectory() as folder:
        scratch = Collection(os.path.join(folder, "check.anki2"))
        try:
            c = copy.deepcopy(m)
            c["id"] = 0
            if before is not None:
                b = copy.deepcopy(before)
                b["id"] = 0
                c["id"] = scratch.models.add_dict(b).id
            try:
                scratch.models.update_dict(c) if before is not None else scratch.models.add_dict(c)
            except Exception as e:  # noqa: BLE001  CardTypeError, InvalidInput, ...
                raise ToolError(f"Anki refuses this note type: {str(e).replace('<br>', ' ')} "
                                "Nothing was changed.") from e
        finally:
            scratch.close(downgrade=False)


def _css_text(css: Any) -> str:
    """Anki saves CSS that isn't text (5, ["a"]) as an empty string: the note type's styling would be erased."""
    if not isinstance(css, str):
        raise ToolError(f"css must be text (got {type(css).__name__}). Nothing was changed.")
    return css


def _name_key(name: Any) -> str:
    """Names Anki takes for the same one: whatever the case, Unicode form and spaces around it. Also without the quotes
    Anki drops from template names: `"Card 1"` would be saved as "Card 1+"."""
    return unicodedata.normalize("NFC", str(name)).replace('"', "").strip().casefold()


def _field_key(name: Any) -> str:
    """The same for field names, where Anki also drops : { } and leading # / ^: with a field Back, adding "Back:" made a
    second one, "Back+", and renaming Front to "Back:" renamed the real Back to "Back+"."""
    return re.sub(r"[:{}]", "", _name_key(name)).strip().lstrip("#/^").strip()


def _twins(names: list, same: Callable[[Any], str] = _name_key) -> list:
    """The names Anki would take for an earlier one in the list (_name_key, or _field_key for fields)."""
    seen: set[str] = set()
    twins = []
    for name in names:
        key = same(name)
        if key in seen:
            twins.append(name)
        seen.add(key)
    return twins


def _template(m: dict, name: Any) -> dict | None:
    """The template with this name. Anki treats names differing only in case as the same name (it would add
    "card 1" next to "Card 1" as "card 1+"), so fall back to a case-insensitive match."""
    exact = next((t for t in m["tmpls"] if t["name"] == name), None)
    # Also a decomposed (NFD) "Kärtchen" or one with stray spaces: Anki would add it as "Kärtchen+".
    # Last, one that differs only in the kind of space: in German Anki's own card types are "Karte\u00a01", which everyone
    # types (and sees) as "Karte 1"; an edit of it was read as adding a second card type.
    plain = lambda n: re.sub(r"\s", " ", _name_key(n))  # noqa: E731
    return exact or next((t for t in m["tmpls"] if _name_key(t["name"]) == _name_key(name)), None) \
        or next((t for t in m["tmpls"] if plain(t["name"]) == plain(name)), None)


# Anki drops these from a field when it saves the note: every ASCII control character but tab and line feed.
DROPPED_CHARS = dict.fromkeys(i for i in (*range(32), 127) if i not in (9, 10))


def _field_text(name: str, value: Any) -> str:
    """Anki wants text in a field: numbers are written out, anything else is refused clearly (not as a TypeError)."""
    if isinstance(value, str):
        # Dropped here already: Anki looks for duplicates and an empty first field before it drops them, so text with
        # Windows line ends (\r\n) was never a duplicate of itself, however often it was added.
        return value.translate(DROPPED_CHARS)
    if isinstance(value, (int, float)) and not isinstance(value, bool):   # true would be written as "True"
        return str(value)
    raise ToolError(f"Field '{name}' must be text (got {type(value).__name__}).")


# What get_notes returns besides the editable parts: a note read and sent back is fine, these are just ignored.
NOTE_ECHO = ("note_id", "card_ids", "modified")


def _known_keys(spec: Any, known: tuple, what: str, echo: tuple = ()) -> None:
    """Refuse a key these free-form objects don't have ("deckName", "Tags", "qfmt"): ignoring it put the note in the
    wrong deck, or reported an edit that changed nothing."""
    extra = [str(k) for k in spec if k not in known and k not in echo] if isinstance(spec, dict) else []
    if extra:
        raise ToolError(f"Unknown key{'s' * (len(extra) > 1)} in {what}: {', '.join(extra)} (it takes "
                        f"{', '.join(known)}). Nothing was changed.")


def _tag_list(tags: Any) -> list[str]:
    """Tags as a list. A string is read the way Anki writes tags (space-separated), not split into letters.
    Anki stores tags in NFC; a decomposed "café" would otherwise never match the stored tag."""
    if not (tags is None or isinstance(tags, (str, list, tuple))):   # false was read as [], which erased the note's tags
        raise ToolError(f"tags must be a list of tags (got {type(tags).__name__}). Nothing was changed.")
    items = tags.split() if isinstance(tags, str) else list(tags or [])
    for t in items:
        if isinstance(t, bool) or not isinstance(t, (str, int, float)):  # None would become a tag named "None"
            raise ToolError(f"A tag must be text (got {type(t).__name__}).")
    # Anki splits tags on spaces when it saves them, so add_tags ["heart failure"] adds two; taken whole, remove_tags
    # ["heart failure"] (or " exam ") in update_notes matched none of them and still said "updated".
    return [t for item in items for t in re.split("[ \u3000]+", unicodedata.normalize("NFC", str(item))) if t]


def _glob(names: list, pattern: Any, name: Callable = lambda n: n) -> list:
    """The names matching a glob the way Anki compares names: ignoring case with full folding ("Straße"/"STRASSE" and
    "ΟΔΟΣ"/"οδοσ" are one name) and in NFC, so a decomposed "Café" (as macOS writes file names) finds "Café"."""
    key = lambda s: unicodedata.normalize("NFC", s).casefold()  # noqa: E731
    return [n for n in names if fnmatch.fnmatch(key(name(n)), key(pattern))]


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
        sql = f"select * from ({sql}\n)"   # on its own line: a trailing "-- comment" would swallow the bracket
    # A single SELECT statement can't write. Any other statement would wipe the user's Edit > Undo.
    rows = col.db.all(sql, *(a.get("args") or []))
    limit = int(a.get("limit") if a.get("limit") is not None else 1000)
    # 0 (or a negative limit, as search_notes reads it) is all rows; rows[:-1] would quietly drop the last row.
    return {"row_count": len(rows), "rows": rows[:limit] if limit > 0 else rows}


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
    col.create_backup(backup_folder=mw.pm.backupFolder(), force=True, wait_for_completion=True)
    _backed_up(col)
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
      "in days (negative = seconds), ease factor (SM-2) or difficulty 0-1 (FSRS, as Anki's card info shows "
      "D:%), seconds spent.",
      {**CARDS, "limit": I("Max entries (default 500).")})
def review_history(col, a):
    cids = _card_ids(col, a)
    kinds = {0: "learn", 1: "review", 2: "relearn", 3: "filtered", 4: "manual", 5: "rescheduled"}
    rows = col.db.all(
        f"select id, cid, ease, ivl, lastIvl, factor, time, type from revlog where cid in "
        f"({','.join(str(int(c)) for c in cids) or '0'}) order by id desc limit ?", max(-1, min(int(a.get("limit") or 0) or 500, 10**9)))   # "0" is the default too, not no entries
    # With FSRS, Anki keeps the card's difficulty in the factor column as 100-1100 (SM-2 eases are 1300 or more); its
    # card info shows that as "D:42%". Reporting 516 as "ease 0.516" read as an ease of 52%.
    return [{"time": datetime.datetime.fromtimestamp(r[0] / 1000).isoformat(timespec="seconds"), "card_id": r[1],
             "rating": r[2], "interval": r[3], "last_interval": r[4],
             **({"difficulty": round((r[5] - 100) / 1000, 3)} if 0 < r[5] <= 1100
                else {"ease": r[5] / 1000 if r[5] else None}),
             "seconds": r[6] / 1000, "kind": kinds.get(r[7], r[7])} for r in rows]


@tool("find_duplicates", "Find notes whose given field has the same content.",
      {"field": S("Field name to compare."), "query": S("Limit to notes matching this search (e.g. 'note:Basic').")},
      required=("field",))
def find_duplicates(col, a):
    # Anki stores field names in NFC; a decomposed "Größe" made Anki fail with a bare KeyError. Anki's search also
    # matches "GRÖSSE" to a field "Größe" (full case folding), but col.find_dupes then looks the field up with
    # lower() and fails with a bare KeyError: group here, finding the field the way the search does. The field isn't
    # searched for ("Tag:_*"): Anki reads a field called Tag, Added, Is, Flag, ... as its search keyword of that name.
    from anki.utils import ids2str, split_fields, strip_html_media

    name = unicodedata.normalize("NFC", str(a["field"]))
    ords: dict[int, int] = {}
    for m in col.models.all():
        for i, f in enumerate(m["flds"]):
            if f["name"].casefold() == name.casefold():
                ords.setdefault(m["id"], i)
    nids = col.find_notes(a.get("query") or "")
    vals: dict[str, list[int]] = {}
    dupes = []
    for nid, mid, flds in col.db.all(f"select id, mid, flds from notes where id in {ids2str(nids)} "
                                     f"and mid in {ids2str(ords)}"):
        val = strip_html_media(split_fields(flds)[ords[mid]])
        if not val:   # empty does not count as a duplicate (as in Anki)
            continue
        vals.setdefault(val, []).append(nid)
        if len(vals[val]) == 2:
            dupes.append((val, vals[val]))
    return [{"value": v, "note_ids": list(nids)} for v, nids in dupes]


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
            _known_keys(spec, ("deck", "note_type", "model", "fields", "tags"), "a note", NOTE_ECHO)
            m = _notetype(col, spec.get("note_type") or spec.get("model") or "Basic")
            note = col.new_note(m)
            if spec.get("fields") and not isinstance(spec["fields"], dict):
                raise ToolError("fields must be an object {field name: text} (got "
                                + type(spec["fields"]).__name__ + ").")
            for k, v in (spec.get("fields") or {}).items():
                k = unicodedata.normalize("NFC", k) if isinstance(k, str) else k   # Anki stores names in NFC
                if k not in note:
                    raise ToolError(f"Field '{k}' not in note type '{m['name']}' (has {list(note.keys())})")
                note[k] = _field_text(k, v)
            note.tags = _tag_list(spec.get("tags"))
            problem = note.fields_check()
            if problem == 1:
                raise ToolError("First field is empty")
            if problem == 2 and not a.get("allow_duplicates"):
                raise ToolError("Duplicate of an existing note")
            # No deck: Anki's default deck (id 1), whatever it's called ("Standard" in German, or renamed); the name
            # "Default" would create a new deck beside it.
            did = _deck_id(col, spec.get("deck") or 1, create=True)
            if col.decks.is_filtered(did):  # Anki would quietly put the note in the Default deck
                raise ToolError(f"\"{col.decks.name(did)}\" is a filtered deck; notes can't be added to it. "
                                "Pick a normal deck.")
            col.add_note(note, did)
            results.append({"note_id": note.id})
        except Exception as e:  # noqa: BLE001
            results.append({"error": str(e)})
        _fold_undo(col)
    return {"added": sum("note_id" in r for r in results), "results": results}


@tool("update_notes", "Edit notes. Each update: {note_id, fields: {name: html} (only listed fields change), "
      "tags: [..] (replaces all tags), add_tags: [..], remove_tags: [..]}.",
      {"updates": {"type": "array", "items": {"type": "object"}, "description": "Updates to apply."}},
      required=("updates",), writes=True)
def update_notes(col, a):
    if not a["updates"]:  # like the other note tools: an empty list is a mistake, and would leave an empty undo step
        raise ToolError("Pass at least one update.")
    notes: dict[int, Any] = {}
    for u in a["updates"]:
        _known_keys(u, ("note_id", "fields", "tags", "add_tags", "remove_tags"), "an update", ("note_type", *NOTE_ECHO))
        # Two updates for one note edit the same copy; separate copies would undo each other's changes when saved.
        # Key by the real id, whatever its spelling (123, "123", " 123", 123.0).
        note = _note(col, u["note_id"])
        note = notes.get(note.id, note)
        # The echo of get_notes names the note's own type; another one asks for a conversion this tool doesn't do.
        nt = u.get("note_type")
        if nt is not None and nt != note.note_type()["name"] and _notetype(col, nt)["id"] != note.mid:
            raise ToolError(f"Note {note.id} uses the note type {note.note_type()['name']}; update_notes can't change it to "
                            f"{nt} (change_note_type does). Nothing was changed.")
        if u.get("fields") and not isinstance(u["fields"], dict):
            raise ToolError("fields must be an object {field name: text} (got " + type(u["fields"]).__name__ + ").")
        for k, v in (u.get("fields") or {}).items():
            k = unicodedata.normalize("NFC", k) if isinstance(k, str) else k   # a decomposed "Größe" too
            if k not in note:
                raise ToolError(f"Note {note.id} has no field '{k}' (has {list(note.keys())})")
            note[k] = _field_text(k, v)
        if u.get("tags") is not None:   # null is "not given", as for fields and add_tags; [] is what clears the tags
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
    if not isinstance(a.get("search"), str) or a["search"] == "":
        # Anki reads an empty search as "match between every character": the replacement would be put
        # between all the letters of every field of every target note.
        raise ToolError("search must be some text to find (not empty). Nothing was changed.")
    if not isinstance(a.get("replacement"), str):   # Anki reads null as "" and deletes every match
        raise ToolError('replacement must be text (use "" to delete what search finds). Nothing was changed.')
    if not nids:   # a query that matched nothing: Anki's find_and_replace reads no note ids as "every note"
        return {"notes_changed": 0}
    if a.get("regex"):
        # Anki discards the whole undo history when its own regex parser refuses the pattern mid-operation:
        # try the pattern on an empty string first (the same engine, but outside the operation).
        try:
            col.db.scalar("select '' regexp ?", "(?i)" + str(a["search"]))
        except Exception as e:
            raise ToolError("Invalid regular expression: " + re.sub(r"<[^>]+>|\s+", " ", str(e)).strip()
                            + " Nothing was changed.")
    # Anki stores field names in NFC: a decomposed "Größe" matched no field, so nothing changed and nothing said why.
    field = unicodedata.normalize("NFC", a["field"]) if isinstance(a.get("field"), str) else a.get("field")
    out = col.find_and_replace(note_ids=nids, search=a["search"], replacement=a["replacement"],
                               regex=bool(a.get("regex")), field_name=field or None,
                               match_case=bool(a.get("match_case")))
    return {"notes_changed": getattr(out, "count", out)}


@tool("change_note_type", "Convert notes to another note type, mapping fields by name (unmapped fields are "
      "dropped). Cards go to the template with the same name, the others to the remaining templates in order; cards "
      "left without a template are deleted (cards_deleted). " + FULL_SYNC,
      {"note_ids": IDS("Notes to convert (all must share one note type)."), "new_note_type": S("Target note type."),
       "field_map": O("{old field: new field}; default maps fields with the same name."), **CONFIRM},
      required=("note_ids", "new_note_type"), destructive=True)
def change_note_type(col, a):
    _require_full_sync_ok(a, "changing the note type of notes")
    if not a["note_ids"]:   # _note_ids would say "Pass note_ids or a non-empty query", but this tool has no query
        raise ToolError("Pass at least one note id in note_ids. Nothing was changed.")
    nids = _note_ids(col, {"note_ids": a["note_ids"]})
    _require_one_note_type(col, nids)
    old = col.get_note(nids[0]).note_type()
    new = _notetype(col, a["new_note_type"])
    old_names = [f["name"] for f in old["flds"]]
    source = _field_sources(old, new, a.get("field_map"))
    info = col.models.change_notetype_info(old_notetype_id=old["id"], new_notetype_id=new["id"])
    gone = _cards_dropped(col, nids, old, new)
    req = info.input
    req.note_ids.extend(nids)
    del req.new_fields[:]
    req.new_fields.extend(
        old_names.index(source[f["name"]]) if source.get(f["name"]) in old_names else -1 for f in new["flds"])
    col.models.change_notetype_of_notes(req)
    return {"converted": len(nids), "to": new["name"], "cards_deleted": gone}


def _cards_dropped(col, nids: list[int], old: dict, new: dict) -> int:
    """How many cards of these notes Anki deletes when it converts them, because the new note type has fewer card
    types: the person must be told before saying yes."""
    if new.get("type") == 1:   # to cloze: Anki keeps every card
        return 0
    if old.get("type") == 1:   # from cloze: the cards of c1, c2, ... take the new templates in order
        kept = range(len(new["tmpls"]))
    else:
        info = col.models.change_notetype_info(old_notetype_id=old["id"], new_notetype_id=new["id"])
        kept = info.input.new_templates   # for each new template, the position of the old one it takes (-1: none)
    return col.db.scalar(f"select count() from cards where nid in ({','.join(str(int(n)) for n in nids)}) "
                         f"and ord not in ({','.join(str(int(o)) for o in kept)})")


def _field_sources(old: dict, new: dict, field_map: Any) -> dict[str, str]:
    """{new field: old field whose content it takes}, as change_note_type maps them (its confirmation prompt uses
    this too, so the fields it says would be emptied are the ones that are)."""
    old_names = [f["name"] for f in old["flds"]]
    new_names = [f["name"] for f in new["flds"]]

    def real(name: Any, names: list[str], nt: str) -> str:
        # Anki treats field names that differ only in case as the same; an unknown name would empty that field.
        name = unicodedata.normalize("NFC", name) if isinstance(name, str) else name   # a decomposed "Größe" too
        hit = next((x for x in names if x == name), None) or \
            next((x for x in names if x.casefold() == str(name).casefold()), None)
        if hit is None:
            raise ToolError(f"field_map: {nt} has no field named {name} (has {', '.join(names)}). "
                            "Nothing was changed.")
        return hit

    fmap: dict[str, str] = {}
    for o, n in (field_map or {}).items():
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
    return {n: o for o, n in fmap.items()} if fmap else {n: n for n in old_names}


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
        col.sched.unsuspend_cards(_in_queues(col, cids, -1))
    else:
        col.sched.suspend_cards(cids)
    return {"cards": len(cids), "suspended": a.get("suspend") is not False}


@tool("cards_bury", "Bury or unbury cards.", {**CARDS, "bury": B("true = bury (default), false = unbury.")}, writes=True)
def cards_bury(col, a):
    cids = _card_ids(col, a)
    if a.get("bury") is False:
        # Only touch buried cards: Anki's unbury would also release suspended cards.
        col.sched.unbury_cards(_in_queues(col, cids, -2, -3))
    else:
        col.sched.bury_cards(cids, manual=True)
        # Anki leaves suspended cards suspended (burying would release them tomorrow): don't report them as buried.
        left = len(_in_queues(col, cids, -1))
        if left:
            return {"cards": len(cids) - left, "buried": True, "left_suspended": left}
    return {"cards": len(cids), "buried": a.get("bury") is not False}


def _whole(value) -> int | None:
    """A whole number (3, 3.0 or "3"), or None: int() alone cuts 2.9 down to 2, a choice nobody made."""
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return None if isinstance(value, float) and number != value else number


@tool("cards_flag", "Set the flag on cards: 0 none, 1 red, 2 orange, 3 green, 4 blue, 5 pink, 6 turquoise, 7 purple.",
      {**CARDS, "flag": I("Flag number 0-7.")}, required=("flag",), writes=True)
def cards_flag(col, a):
    flag = _whole(a["flag"])
    if flag is None or not 0 <= flag <= 7:   # Anki: a bare "Value out of range: -1" (or 2**32), or "invalid flag"
        raise ToolError(f"flag must be 0-7 (got {a['flag']}). Nothing was changed.")
    cids = _card_ids(col, a)
    col.set_user_flag_for_cards(flag, cids)
    return {"cards": len(cids), "flag": flag}


@tool("cards_set_due", "Reschedule cards as reviews due in N days. days: '0' today, '1' tomorrow, '3-7' random "
      "range; append '!' to also set the interval to that many days (e.g. '10!').",
      {**CARDS, "days": S("Day spec, e.g. '0', '5', '3-7', '10!'.")}, required=("days",), writes=True)
def cards_set_due(col, a):
    cids = _card_ids(col, a)
    # Anki keeps the due day in 32 bits and doesn't check: 3000000000 days from now wrapped round to millions of years
    # ago, so the card was due at once.
    most = 2**31 - 1 - col.sched.today
    if any(int(n) > most for n in re.findall(r"[0-9]+", str(a["days"]))):
        raise ToolError(f"days must be at most {most} (got {a['days']}). Nothing was changed.")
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
    start, step = int(a.get("start") or 0), int(a.get("step") or 1)
    for what, v in (("start", start), ("step", step)):   # Anki stores 32-bit unsigned numbers: else a bare "out of range"
        if not 0 <= v < 2**32:
            raise ToolError(f"{what} must be between 0 and {2**32 - 1} (got {v}). Nothing was changed.")
    # Anki keeps a position in 32 bits and doesn't check: past 2147483647 it wrapped round to a negative one, so the
    # cards meant to come last came first. Each note takes one position; shift_existing moves the
    # others up by one step per card.
    ids = ",".join(map(str, cids)) or "0"
    # Only the new cards go to Anki: with shift_existing it moves the others up by one step for every card it's given, so
    # review cards (which it can't place) left gaps, and with no new card at all it still shifted and re-saved the others.
    new = set(col.db.list(f"select id from cards where type = 0 and id in ({ids})"))
    cids = [c for c in cids if c in new]
    if not cids:
        return {"repositioned": 0}
    ids = ",".join(map(str, cids))
    n_notes, n_cards = col.db.first(f"select count(distinct nid), count() from cards where id in ({ids})")
    last = start + step * max(n_notes - 1, 0)
    if a.get("shift_existing"):
        last = max(last, step * n_cards + (col.db.scalar("select max(due) from cards where type = 0 and due >= ?", start) or 0))
    if last >= 2**31:
        raise ToolError(f"This would put a card at position {last}; the highest is {2**31 - 1}. Use a lower start or "
                        "step. Nothing was changed.")
    out = col.sched.reposition_new_cards(card_ids=cids, starting_from=start,
                                         step_size=step, randomize=bool(a.get("randomize")),
                                         shift_existing=bool(a.get("shift_existing")))
    return {"repositioned": getattr(out, "count", len(cids))}   # Anki only moves new cards; count those


@tool("cards_edit", "Low-level: set raw card attributes (due, ivl, factor, reps, lapses, left, queue, type, did, "
      "odid, odue, flags, custom_data, ...). FSRS memory state is read-only. Use with care; values are written as given.",
      {**CARDS, "set": O("{attribute: value}, e.g. {\"factor\": 2500, \"ivl\": 30}.")}, required=("set",), writes=True)
def cards_edit(col, a):
    if not a["set"]:   # {} would rewrite every card (each then syncs) and report them "edited", changing nothing
        raise ToolError("Pass at least one attribute in set. Nothing was changed.")
    cards = [col.get_card(c) for c in _card_ids(col, a)]
    for card in cards:
        for k, v in a["set"].items():
            # vars(): hasattr is also true for old aliases (userFlag, a, isEmpty), and setting those changes nothing.
            if k not in vars(card) and not hasattr(type(card), k):
                raise ToolError(f"Card has no attribute '{k}'")
            if FSRS_KEY.search(k):
                raise ToolError(f"FSRS data is read-only ('{k}').")
            # Anki's Card also has methods (user_flag, question) and helpers: setting those changed nothing yet was
            # reported as edited, and a new id wrote this card's data over another card.
            if k in ("id", "col", "timer_started") or k.startswith("_") or callable(getattr(type(card), k, None)):
                raise ToolError(f"'{k}' is not a card attribute that can be set"
                                + (" (use flags, or the cards_flag tool)" if "flag" in k else "") + ". Nothing was changed.")
            setattr(card, k, v)
    if hasattr(col, "update_cards"):
        col.update_cards(cards)
    else:
        for card in cards:
            col.update_card(card)
    return {"edited": len(cards)}


# ================================================================ studying

RATING = {1: "AGAIN", 2: "HARD", 3: "GOOD", 4: "EASY"}


def _rating(value) -> int:
    rating = _whole(value)
    if rating not in RATING:   # also: Anki's reviewer reads any other number (0, 5) as Easy
        raise ToolError("rating must be 1-4")
    return rating


@tool("get_due_cards", "Next cards Anki would show for a deck, in study order, with counts of what's due.",
      {"deck": S("Deck name or id (default: current deck)."), "limit": I("Max cards (default 10)."),
       "render": B("Include rendered question/answer.")})
def get_due_cards(col, a):
    limit = int(a.get("limit") or 10)
    if not 0 < limit < 2**32:   # Anki would fail with a bare "Value out of range: -1"
        raise ToolError(f"limit must be between 1 and {2**32 - 1} (got {limit}).")
    prev = col.decks.get_current_id()
    did = _deck_id(col, a["deck"]) if a.get("deck") else prev
    status = col.undo_status()
    if did != prev:
        col.decks.select(did)
    first = col.undo_status().last_step
    try:
        q = col.sched.get_queued_cards(fetch_limit=limit)
    finally:
        if did != prev:
            col.decks.select(prev)
            # Selecting a deck is an undo step of its own; drop the ones we added (Anki's last_step is a counter
            # that grows on undo too, so it can't be used as a merge target after an earlier undo). Count from the first
            # one: with an empty undo history (after a sync, Check Media, Check Database) last_step says 0 while the
            # counter goes on, so this undid too often and failed with "UndoEmpty".
            for _ in range(col.undo_status().last_step - first + (first != status.last_step)):
                col.undo()
    return {"new": q.new_count, "learning": q.learning_count, "review": q.review_count,
            "cards": [_card_dict(col, col.get_card(qc.card.id), bool(a.get("render"))) for qc in q.cards]}


@tool("answer_card", "Grade a card as if reviewed: 1 again, 2 hard, 3 good, 4 easy. Updates its schedule "
      "and review log.",
      {"card_id": I("Card id."), "rating": I("1-4."), "seconds": I("Time spent answering (default 10).")},
      required=("card_id", "rating"), writes=True)
def answer_card(col, a):
    from anki.scheduler.v3 import CardAnswer

    rating = _rating(a["rating"])
    card = _card(col, a["card_id"])
    # 0 seconds is 0 (as "0" already was), not the default 10.
    seconds = 10.0 if a.get("seconds") in (None, "") else float(a["seconds"])
    if not 0 <= seconds <= 3600:  # Anki would fail with "Value out of range: -999"
        raise ToolError("seconds must be between 0 and 3600.")
    # Once Anki has built its study queue (get_due_cards, or someone studying), it only takes an answer for the card at
    # the front of it: any other card failed with "not at top of queue", and that refusal wiped the undo history. Saving
    # the card as it is makes Anki drop the queue, which it builds again when it's next needed.
    col.update_card(col.get_card(card.id))
    states = col._backend.get_scheduling_states(card.id)
    # Only now: started before the lines above, the time they took was logged as time spent answering.
    card.start_timer()
    card.timer_started -= seconds
    answer = col.sched.build_answer(card=card, states=states, rating=getattr(CardAnswer, RATING[rating]))
    col.sched.answer_card(answer)
    return _card_dict(col, col.get_card(card.id))


@tool("study_stats", "Study statistics for a time window: reviews by rating, time spent, new cards learned, "
      "retention, plus collection card counts by state.",
      {"days": I("Window in days ending today (default 1 = today)."), "query": S("Limit to cards matching a search.")})
def study_stats(col, a):
    days = int(a.get("days") or 0) or 1   # "0" and 0 both mean the default
    if days < 0:
        raise ToolError("days must be 1 or more.")
    since = max(0, col.sched.day_cutoff - 86400 * min(days, 10**6)) * 1000   # a huge window overflowed SQLite's integers
    # A blank query (" ") is the whole collection, as in count/search_*; wrapped as "( )" it was a raw SearchError.
    query = a["query"] if a.get("query") and str(a["query"]).strip() else ""
    where = ""
    if query:
        where = f" and cid in ({','.join(map(str, col.find_cards(query))) or '0'})"
    # Added up by SQLite: a window of years is hundreds of thousands of reviews.
    # Retention as Anki's own statistics: every graded answer to a card already learned (last interval a day or more), so
    # also one given early in a filtered deck (type 3), but not cramming that doesn't reschedule (type 3 without an ease).
    known = "ease > 0 and not (type = 3 and factor = 0) and (type = 1 or lastIvl >= 1 or lastIvl <= -86400)"
    young, mature = f"{known} and lastIvl < 21", f"{known} and lastIvl >= 21"
    sums = ("time", "ease = 1", "ease = 2", "ease = 3", "ease = 4", "type = 0 and lastIvl = 0 and ease > 1",
            young, f"{young} and ease > 1", mature, f"{mature} and ease > 1")
    reviews, ms, again, hard, good, easy, learned, n_young, kept_young, n_mature, kept_mature = col.db.first(
        f"select count(), {', '.join(f'coalesce(sum({x}), 0)' for x in sums)} from revlog "
        f"where id > ? and type < 4{where}", since)
    retention = lambda kept, n: round(kept / n, 4) if n else None  # noqa: E731
    cq = f"({query})" if query else ""
    return {
        "days": days, "reviews": reviews, "minutes": round(ms / 60000, 1),
        "ratings": {"again": again, "hard": hard, "good": good, "easy": easy},
        "new_learned": learned,
        "retention_young": retention(kept_young, n_young), "retention_mature": retention(kept_mature, n_mature),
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
        decks = _glob(decks, a["filter"], lambda d: d.name)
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
    _require_no_filtered_parent(col, a["name"])
    did = col.decks.id(a["name"], create=True)
    # Anki matches names case-insensitively and cleans them up ("A::::B" -> "A::blank::B"); report the real name.
    return {"deck_id": did, "name": col.decks.name(did)}


@tool("rename_deck", "Rename or move a deck (use '::' to nest it under another deck).",
      {"deck": S("Current deck name or id."), "new_name": S("New full name.")}, required=("deck", "new_name"), writes=True)
def rename_deck(col, a):
    did = _deck_id(col, a["deck"])
    _require_no_filtered_parent(col, a["new_name"])
    col.decks.rename(did, a["new_name"])
    return {"deck_id": did, "name": col.decks.name(did)}


@tool("delete_decks", "Delete decks, their subdecks and ALL cards in them.",
      {"decks": STRS("Deck names or ids.")}, required=("decks",), destructive=True)
def delete_decks(col, a):
    if not a["decks"]:
        raise ToolError("Pass at least one deck.")
    dids = list(dict.fromkeys(_deck_id(col, d) for d in a["decks"]))  # "Bio" and "bio" are one deck
    out = col.decks.remove(dids)
    return {"deleted_decks": len(dids), "cards_deleted": getattr(out, "count", None)}


@tool("get_deck_options", "Full options preset for a deck: limits, steps, FSRS weights/desired retention, "
      "bury/display settings. Also lists all presets.", {"deck": S("Deck name or id.")}, required=("deck",))
def get_deck_options(col, a):
    did = _preset_deck_id(col, a["deck"])
    own = _own_limits(col, did)
    return {"preset": col.decks.config_dict_for_deck_id(did),
            **({"own_daily_limits": own} if own else {}),   # these win over the preset's perDay
            "all_presets": [{"id": c["id"], "name": c["name"]} for c in col.decks.all_config()]}


def _own_limits(col, did: int) -> dict[str, int]:
    """Daily limits set for this deck alone ("This deck" and "Today only" in Anki's Deck Options): Anki uses them instead of
    the preset's perDay."""
    deck = col.decks.get(did)
    out = {}
    for name, key in (("new", "newLimit"), ("review", "reviewLimit")):
        if deck.get(key) is not None:
            out[name] = deck[key]
        today = deck.get(key + "Today")   # kept after its day is over, when it no longer counts
        if today and today.get("today") == col.sched.today:
            out[name + "_today"] = today["limit"]
    return out


def _preset_deck_id(col, deck: Any) -> int:
    """A deck that has an options preset. A filtered deck has none: Anki returns the filtered deck itself as its
    "preset" and fails with a JSON error when it is saved as one."""
    did = _deck_id(col, deck)
    if col.decks.is_filtered(did):
        raise ToolError(f"\"{col.decks.name(did)}\" is a filtered deck; it has no options preset (its cards use "
                        "their home deck's options). Nothing was changed.")
    return did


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
    did = _preset_deck_id(col, a["deck"])
    conf = col.decks.config_dict_for_deck_id(did)
    # A preset read with get_deck_options and sent back: Anki keeps mod/usn itself, and another id would make
    # update_config overwrite that other preset.
    changes = {k: v for k, v in a["changes"].items() if k not in ("mod", "usn")}
    if str(changes.pop("id", conf["id"])) != str(conf["id"]):
        raise ToolError(f"changes can't set the preset id (this deck's preset is {conf['id']}). Use set_deck_preset "
                        "to switch presets. Nothing was changed.")
    empty = lambda d: isinstance(d, dict) and all(empty(v) for v in d.values())  # noqa: E731  {} or {"new": {}}
    if empty(changes):   # {} (or only id/mod/usn) would save the preset anyway: it syncs, and leaves an empty undo step
        raise ToolError("changes has no option to change. Nothing was changed.")
    # Anki stores steps of 0 or less as given; its own options dialog refuses them ("steps must be numbers").
    bad = [f"{s}.delays" for s in ("new", "lapse") if isinstance(changes.get(s), dict)
           and isinstance(changes[s].get("delays"), list)
           and any(isinstance(x, (int, float)) and x <= 0 for x in changes[s]["delays"])]
    if bad:
        raise ToolError(f"Steps must be greater than 0 minutes ({', '.join(bad)}). Nothing was changed.")
    twins = _key_twins(conf, changes)
    if twins:
        # Anki would keep "perday" or "New" as an extra, unused key and leave the real option as it was.
        raise ToolError(f"Option names are case-sensitive: {', '.join(twins)}. Nothing was changed.")
    # Anki's Deck Options screen never gives two presets one name; here it left two that set_deck_preset can't tell apart.
    nfc = lambda s: unicodedata.normalize("NFC", str(s))  # noqa: E731
    if "name" in changes and nfc(changes["name"]) != nfc(conf["name"]) and any(
            nfc(c["name"]) == nfc(changes["name"]) for c in col.decks.all_config() if c["id"] != conf["id"]):
        raise ToolError(f"Another options preset is already named {changes['name']}. Pick another name, or use "
                        "set_deck_preset to switch the deck to that preset. Nothing was changed.")
    _merge(conf, changes)
    message, stored = _preset_message(conf)
    # Anki quietly stores 0 or [] for a value of the wrong type (perDay "30", delays "1 10"): check what it kept.
    lost = _not_stored(changes, stored)
    if lost:
        raise ToolError(f"Anki can't store {', '.join(lost)} as given (wrong type? numbers must be numbers, steps a "
                        "list of numbers, on/off options true or false, counts whole numbers without a decimal point). "
                        "Nothing was changed.")
    message.id = conf["id"]
    _save_preset(col, message, did)
    out = {"preset": conf["name"], "updated": list(changes.keys())}
    # The preset is saved, but this deck goes on with a limit of its own: say so, or "30 new cards a day" seems done.
    asked = {n for n, s in (("new", "new"), ("review", "rev")) if isinstance(changes.get(s), dict) and "perDay" in changes[s]}
    own = {k: v for k, v in _own_limits(col, did).items() if k.split("_")[0] in asked}
    if own:
        out["own_daily_limits"] = own
        out["note"] = (f"\"{col.decks.name(did)}\" has its own daily limit, which Anki uses instead of the preset's, so the "
                       "preset's doesn't count for that deck while it is set (a _today limit: only today). The user can change or clear it in the deck's Options > Daily Limits "
                       "(This deck / Today only).")
    return out


def _preset_message(conf: dict) -> tuple[Any, dict]:
    """Anki's DeckConfig message for a preset dict, and the dict as Anki would store it. Anki converts it in a
    throwaway collection: saving with decks.update_config would clear the real collection's whole undo history."""
    import tempfile

    from anki.collection import Collection

    with tempfile.TemporaryDirectory() as folder:
        scratch = Collection(os.path.join(folder, "convert.anki2"))
        try:
            c = copy.deepcopy(conf)
            c["id"] = 0
            try:
                scratch.decks.update_config(c)
            except Exception as e:  # noqa: BLE001  e.g. a name that isn't text: Anki's raw JsonError
                raise ToolError(f"Anki can't store these options ({e}). Nothing was changed.") from e
            return scratch._backend.get_deck_config(c["id"]), scratch.decks.get_config(c["id"])
        finally:
            scratch.close(downgrade=False)


def _save_preset(col, message: Any, did: int) -> None:
    """Save a preset and make deck `did` use it, as one undoable step (the way Anki's Deck Options screen saves)."""
    from anki.decks import UpdateDeckConfigs

    now = col.decks.get_deck_configs_for_update(did)
    req = UpdateDeckConfigs(target_deck_id=did, configs=[message], card_state_customizer=now.card_state_customizer)
    req.limits.CopyFrom(now.current_deck.limits)
    fields = {f.name for f in req.DESCRIPTOR.fields}
    for k in ("new_cards_ignore_review_limit", "fsrs", "apply_all_parent_limits", "fsrs_health_check"):
        if k in fields and hasattr(now, k):   # keep these collection-wide settings as they are
            setattr(req, k, getattr(now, k))
    col.decks.update_deck_configs(req)


def _key_twins(conf: dict, changes: dict, prefix: str = "") -> list[str]:
    """Keys in `changes` that aren't in the preset but differ from one of its keys only in case or spaces."""
    twins = []
    for k, v in changes.items():
        if k in conf:
            if isinstance(v, dict) and isinstance(conf[k], dict):
                twins += _key_twins(conf[k], v, f"{prefix}{k}.")
            continue
        real = next((x for x in conf if str(x).strip().casefold() == str(k).strip().casefold()), None)
        if real is not None:
            twins.append(f"{prefix}{k} (did you mean {prefix}{real}?)")
    return twins


def _not_stored(changes: dict, stored: dict, prefix: str = "") -> list[str]:
    lost = []
    for k, v in changes.items():
        if isinstance(v, dict) and isinstance(stored.get(k), dict):
            lost += _not_stored(v, stored[k], f"{prefix}{k}.")
        elif not _same_value(v, stored.get(k)):
            lost.append(f"{prefix}{k}={v!r}")
    return lost


def _same_value(given: Any, stored: Any) -> bool:
    """Equal, and of the type Anki keeps. Python's 0 == False and 2500.0 == 2500 hid values Anki couldn't read: for one
    of those it puts the whole section ("new", "rev", "lapse") back to its defaults (bury 0 also reset the steps and the
    daily limit), or stores 0 (perDay false)."""
    if isinstance(given, list) and isinstance(stored, list):
        return len(given) == len(stored) and all(map(_same_value, given, stored))
    if isinstance(given, bool) != isinstance(stored, bool) or (isinstance(given, float) and isinstance(stored, int)):
        return False
    return given == stored


@tool("set_deck_preset", "Make decks use a named options preset (created by cloning the first deck's preset if missing). "
      "Refused if it would change a deck's FSRS settings (those are read-only).",
      {"decks": STRS("Deck names or ids."), "preset": S("Preset name (or id).")}, required=("decks", "preset"), writes=True)
def set_deck_preset(col, a):
    dids = list(dict.fromkeys(_preset_deck_id(col, d) for d in a["decks"]))  # "Bio", "bio" and its id are one deck
    if not dids:
        raise ToolError("Pass at least one deck.")
    # A name typed in decomposed Unicode (NFD "Prä") would otherwise make a second preset that looks the same.
    name = unicodedata.normalize("NFC", str(a["preset"]))
    conf = next((c for c in col.decks.all_config() if unicodedata.normalize("NFC", c["name"]) == name), None)
    # A preset id, as get_deck_options lists it (all_presets), names that preset; it must not make a new preset
    # called "1". A preset really named "1" wins, as a deck named "1" does.
    if conf is None and not isinstance(a["preset"], bool) and name.strip().isascii() and name.strip().isdigit():
        conf = next((c for c in col.decks.all_config() if c["id"] == int(name)), None)
    source = conf if conf is not None else col.decks.config_dict_for_deck_id(dids[0])
    target = _fsrs_view(source)
    changed = [col.decks.name(d) for d in dids if _fsrs_view(col.decks.config_dict_for_deck_id(d)) != target]
    if changed:
        raise ToolError("FSRS settings are read-only, and this preset has different FSRS settings "
                        f"from: {', '.join(changed)}. The user can change the preset in Anki.")
    if conf is None:
        new = copy.deepcopy(source)
        new["name"] = name
        message, _ = _preset_message(new)
        message.id = 0   # added as a new preset, and dids[0] switched to it
        _save_preset(col, message, dids[0])
        conf_id = col.decks.get(dids[0])["conf"]
    else:
        conf_id = conf["id"]
    for did in dids:
        deck = col.decks.get(did)
        deck["conf"] = conf_id
        col.decks.save(deck)
        _fold_undo(col)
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
    _require_no_filtered_parent(col, a["name"])
    if existing and not col.decks.is_filtered(existing):
        raise ToolError(f"\"{col.decks.name(existing)}\" is a normal deck (deck names ignore case), not a filtered "
                        "deck. Pick another name for the filtered deck.")
    terms = []
    for i, (s, lim, order) in enumerate(((a["search"], a.get("limit"), a.get("order")),
                                         (a.get("search2"), a.get("limit2"), a.get("order2")))):
        if s or (i == 0 and s == ""):   # search "" is the whole collection (as " " and Anki's window), not "no match"
            lim, order = int(lim or 100), int(1 if order is None else order)
            # Anki would store an unknown order (99, -1) as is, or fail with a raw SQL error (9).
            if not 0 <= order <= 8:
                raise ToolError(f"order must be 0-8 (got {order}). Nothing was changed.")
            if not 1 <= lim <= 99999:   # Anki's Filtered Deck window allows 1-99999; 2**32 is a bare "out of range"
                raise ToolError(f"limit must be 1 or more and at most 99999 (got {lim}). Nothing was changed.")
            terms.append((s, lim, order))
    # Anki refuses a filtered deck no card can go into, and a refused Anki operation discards the whole undo history
    # (so undo would say "Nothing to undo"). Check first: suspended and buried cards and cards in other filtered decks stay out.
    pool = "-is:buried " + (f"(-deck:filtered OR did:{existing})" if existing else "-deck:filtered")
    for s, _, _ in terms:
        if s.strip():   # on its own first: "a) or (b" is a bad search that the brackets below would make a good one
            col.build_search_string(s)
    # Every search, not just until one matches: a bad search2 behind a good search would reach Anki, whose refusal
    # also discards the undo history.
    matches = [col.find_cards(f"({s}) -is:suspended {pool}" if s.strip() else f"-is:suspended {pool}")
               for s, _, _ in terms]
    # Anki's relative-overdueness sort names the cards' `data` column unqualified, so a search that also reads the notes
    # table (text, tag:, field:, note:) fails with "ambiguous column name: data", and that refusal wipes Undo. Sorting
    # the same search by a bare `data` here hits the same SQL error without touching anything.
    for s, _, order in terms:
        if order == 8 and s.strip():
            try:
                col.find_cards(f"({s})", order="data")
            except Exception as e:  # noqa: BLE001 - Anki's DBError
                if "ambiguous column" not in str(e):
                    raise
                raise ToolError(f"order 8 (relative overdueness) can't be used with the search {s!r}: Anki can only "
                                "sort by overdueness on searches that don't read note text, tags, fields or note "
                                "types (e.g. deck:, is:, prop:). Use another order, or narrow it to such a search. "
                                "Nothing was changed.") from None
    if not any(matches):
        raise ToolError("No cards matched the search (suspended or buried cards and cards in another filtered deck are left "
                        "out). Nothing was changed.")
    fd = col.sched.get_or_create_filtered_deck(deck_id=existing)
    fd.name = a["name"]
    cfg = fd.config
    del cfg.search_terms[:]
    for s, lim, order in terms:
        term = cfg.search_terms.add()
        # Anki's own 8 and 9 are FSRS retrievability orders (a raw SQL error without FSRS, which also wipes Undo);
        # relative overdueness, the 8 this tool describes, is Anki's RELATIVE_OVERDUENESS (10).
        term.search, term.limit, term.order = s, lim, (term.RELATIVE_OVERDUENESS if order == 8 else order)
    cfg.reschedule = a.get("reschedule") is not False
    out = col.sched.add_or_update_filtered_deck(fd)
    return {"deck_id": out.id, "cards": len(col.find_cards(f"did:{out.id}"))}


@tool("filtered_deck_action", "Rebuild or empty a filtered deck.",
      {"deck": S("Filtered deck name or id."), "action": S("'rebuild' or 'empty'.", enum=["rebuild", "empty"])},
      required=("deck", "action"), writes=True)
def filtered_deck_action(col, a):
    action = a["action"].strip().lower() if isinstance(a["action"], str) else a["action"]
    if action not in ("rebuild", "empty"):  # anything else used to empty the deck
        raise ToolError(f"action must be 'rebuild' or 'empty', not {a['action']!r}. Nothing was changed.")
    did = _deck_id(col, a["deck"])
    if not col.decks.is_filtered(did):  # Anki refuses too, but its refusal discards the whole undo history
        raise ToolError(f"\"{col.decks.name(did)}\" is a normal deck, not a filtered deck. Nothing was changed.")
    (col.sched.rebuild_filtered_deck if action == "rebuild" else col.sched.empty_filtered_deck)(did)
    return {"deck_id": did, "action": action}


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
    for t in a["templates"]:
        _known_keys(t, ("name", "front", "back"), "a template")
    # Anki would quietly save a second "A" (or "a", NFD "Größe", " A ") as "A+", and a second template as "C+".
    for what, names, key in (("field", a["fields"], _field_key),
                             ("template", [t.get("name") for t in a["templates"]], _name_key)):
        twins = _twins(names, key)
        if twins:
            raise ToolError(f"Two {what}s are named {twins[0]} (names ignore case and spaces). Nothing was changed.")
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
        m["css"] = _css_text(a["css"])
    elif a.get("cloze"):
        # A new note type starts with Basic's styling, which has no .cloze rule: the answer looked like the text around it.
        from anki.stdmodels import StockNotetypeKind
        from anki.utils import from_json_bytes

        m["css"] = from_json_bytes(col._backend.get_stock_notetype_legacy(StockNotetypeKind.KIND_CLOZE))["css"]
    _check_notetype(m)
    out = mm.add_dict(m)
    nid = getattr(out, "id", None)
    # Anki adds a suffix when the name is taken (e.g. "Twin-67fd3"); report the name it really got.
    return {"id": nid, "name": mm.get(nid)["name"] if nid else a["name"]}


@tool("update_note_type", "Change a note type: rename it, set CSS, edit/add/rename/remove card templates, set the "
      "sort field. Editing names, CSS and template HTML syncs normally; ADDING or REMOVING templates or changing "
      "the sort field " + FULL_SYNC,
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
    if a.get("remove_templates") or _adding_entries(m, a.get("templates") or []):
        _require_full_sync_ok(a, "adding or removing card templates")
    if a.get("new_name"):
        m["name"] = a["new_name"]
    if a.get("css") is not None:
        m["css"] = _css_text(a["css"])
    renamed: list[dict] = []
    for t in a.get("templates") or []:
        tmpl = _entry_template(m, t["name"], renamed)
        if tmpl is None:
            # Also reached when an earlier entry renamed this template away: it still adds one.
            _require_full_sync_ok(a, "adding or removing card templates")
            tmpl = mm.new_template(t["name"])
            tmpl["qfmt"], tmpl["afmt"] = t.get("front") or "", t.get("back") or ""
            mm.add_template(m, tmpl)
            continue
        if t.get("front") is not None:   # null is "not given", as for the other optional arguments
            tmpl["qfmt"] = t["front"]
        if t.get("back") is not None:
            tmpl["afmt"] = t["back"]
        if t.get("new_name"):
            tmpl["name"] = t["new_name"]
            renamed.append(tmpl)
    for name in a.get("remove_templates") or []:
        tmpl = _entry_template(m, name, renamed)
        if tmpl is None:
            raise ToolError(f"No template named {name}")
        if len(m["tmpls"]) == 1:   # Anki's own check is a bare Exception("must have 1 template")
            raise ToolError(f"A note type needs at least one card template; {name} is its last. Nothing was changed.")
        mm.remove_template(m, tmpl)
    # A rename onto another template's name (in any case, NFD or with spaces): Anki would quietly rename that
    # other template to "Card 2+".
    twins = _twins([t["name"] for t in m["tmpls"]])
    if twins:
        raise ToolError(f"Two templates would be named {twins[0]} (names ignore case and spaces). "
                        "Nothing was changed.")
    sort_field = a.get("sort_field")
    if sort_field is not None and sort_field != "":
        names = [f["name"] for f in m["flds"]]
        sort_field = _sort_field_name(names, sort_field)
        if sort_field not in names:
            raise ToolError(f"No field named {sort_field} (has {', '.join(names)}). Nothing was changed.")
        if names.index(sort_field) != m["sortf"]:   # Anki marks a new sort field as a schema change
            _require_full_sync_ok(a, "changing the sort field")
        mm.set_sort_index(m, names.index(sort_field))
    _check_notetype(m, mm.get(m["id"]))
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
    _require_deletable_fields(m, a.get("rename"), a.get("remove"))

    def field(name: str) -> dict:
        f = next((f for f in m["flds"] if f["name"] in (name, unicodedata.normalize("NFC", str(name)))), None)
        if f is None:
            raise ToolError(f"No field named {name}")
        return f

    def free(name: str, own: dict | None = None) -> str:
        # Anki would quietly save a taken name (in any case) as "name+": a repeated add would add a second field.
        if any(f is not own and _field_key(f["name"]) == _field_key(name) for f in m["flds"]):
            raise ToolError(f"{m['name']} already has a field named {name}. Nothing was changed.")
        return name

    for old, new in (a.get("rename") or {}).items():
        f = field(old)
        mm.rename_field(m, f, free(new, f))
    for n in a.get("remove") or []:
        mm.remove_field(m, field(n))
    for n in a.get("add") or []:
        mm.add_field(m, mm.new_field(free(n)))
    places: dict[int, dict] = {}   # new position -> the field asked to go there
    for n, idx in (a.get("reposition") or {}).items():
        f = field(n)
        # int() would read 0.9 as 0 and True as 1, moving the field somewhere it wasn't asked to go, silently.
        if isinstance(idx, float) and idx.is_integer():
            idx = int(idx)
        elif isinstance(idx, str) and idx.strip().isascii() and idx.strip().isdigit():
            idx = int(idx)
        if isinstance(idx, bool) or not isinstance(idx, int):
            raise ToolError(f"reposition: {n} needs a whole-number position (got {idx!r}). Nothing was changed.")
        # Python's list.insert would read -1 as "before the last field" and 9 as "at the end", silently.
        if not 0 <= idx < len(m["flds"]):
            raise ToolError(f"reposition: {n} can go to 0-{len(m['flds']) - 1} (got {idx}). Nothing was changed.")
        if idx in places or any(f is x for x in places.values()):
            raise ToolError(f"reposition: give each field its own position ({n} clashes with another entry). "
                            "Nothing was changed.")
        places[idx] = f
    if places:
        # Work out the whole new order first: moving the fields one after another, a later move pushed an earlier one
        # off the position it was given ({"A": 1, "B": 2} could leave A at 0).
        rest = iter([f for f in m["flds"] if not any(f is x for x in places.values())])
        for i, f in enumerate([places[i] if i in places else next(rest) for i in range(len(m["flds"]))]):
            if m["flds"][i] is not f:
                mm.reposition_field(m, f, i)
    _check_notetype(m, mm.get(m["id"]))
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

def _spaced(tag: str) -> bool:
    """A tag holding a space Anki doesn't split tags on, such as the no-break space of text copied from a web page. Anki keeps
    "heart\u00a0failure" as one tag, but its search, rename and removal never find it again."""
    return any(ch.isspace() for ch in tag)


def _notes_with_tag(col, tag: str, nids: list[int] | None = None) -> list:
    """The notes (of nids, or all) with this tag or a child of it, whatever the case; compared here, not by Anki's search."""
    key = tag.casefold()
    within = None if nids is None else set(nids)
    has = lambda tags: any(t == key or t.startswith(key + "::") for t in re.split("[ \u3000]+", tags.casefold()))  # noqa: E731
    return [col.get_note(nid) for nid, tags in col.db.all("select id, tags from notes where tags != ''")
            if (within is None or nid in within) and has(tags)]


def _retag(col, notes: list, old: str, new: str | None) -> int:
    """Rename a tag and its children on these notes, or remove them (new is None)."""
    key = old.casefold()
    for note in notes:
        out = [(t, t.casefold()) for t in note.tags]
        note.tags = ["::".join([new, *t.split("::")[old.count("::") + 1:]]) if k == key or k.startswith(key + "::") else t for t, k in out
                     if new is not None or not (k == key or k.startswith(key + "::"))]
    if notes:
        col.update_notes(notes)
    return len(notes)


@tool("list_tags", "List all tags, optionally filtered by a glob and with note counts.",
      {"filter": S("Glob, e.g. 'bio::*'."), "with_counts": B("Include number of notes per tag (slower).")})
def list_tags(col, a):
    tags = col.tags.all()
    if a.get("filter"):
        tags = _glob(tags, a["filter"])
    if a.get("with_counts"):
        # Escape the tag's own _ * \ and " so they are matched literally, not as search wildcards or syntax.
        esc = lambda t: re.sub(r'([\\"_*])', r"\\\1", t)  # noqa: E731

        def search(t: str) -> str:
            # "tag:none" is Anki's word for untagged notes, and "tag:re:"/"tag:nc:" start a regex or accent-blind search:
            # a tag really called "none" or "re:[" needs a regex that spells it out (with its children, as tag: does).
            if t.lower() == "none" or t.lower().startswith(("re:", "nc:")):
                exact = re.escape(t).replace('"', '\\"')
                return f'"tag:re:^{exact}(::|$)"'
            return f'"tag:{esc(t)}"'
        return [{"tag": t, "notes": len(_notes_with_tag(col, t)) if _spaced(t) else len(col.find_notes(search(t)))} for t in tags]
    return tags


@tool("add_tags", "Add tags to notes.", {**NOTES, "tags": STRS("Tags to add.")}, required=("tags",), writes=True)
def add_tags(col, a):
    nids = _note_ids(col, a)
    col.tags.bulk_add(nids, " ".join(a["tags"]))
    return {"notes": len(nids)}


@tool("remove_tags", "Remove tags from notes.", {**NOTES, "tags": STRS("Tags to remove.")}, required=("tags",), writes=True)
def remove_tags(col, a):
    nids = _note_ids(col, a)
    tags = [t for t in (t.strip() for t in _tag_list(a["tags"])) if t]   # Anki keeps no white space around a tag
    if not tags:   # Anki would rewrite every note (so they all sync) and remove nothing
        raise ToolError("Pass at least one tag to remove. Nothing was changed.")
    plain = [t for t in tags if not _spaced(t)]
    if plain:
        col.tags.bulk_remove(nids, " ".join(plain))
    for t in (t for t in tags if _spaced(t)):
        _retag(col, _notes_with_tag(col, t, nids), t, None)
    return {"notes": len(nids)}


@tool("rename_tag", "Rename a tag everywhere (children like old::x are renamed too).",
      {"old": S("Current tag."), "new": S("New tag.")}, required=("old", "new"), writes=True)
def rename_tag(col, a):
    if not str(a["old"]).strip():
        # Anki would rewrite every note (each then syncs) and count them all as changed, renaming nothing.
        raise ToolError("Give the tag to rename (old is blank). Nothing was changed.")
    if len(_tag_list([str(a["old"])])) > 1:
        # Anki splits it, and would rename the tag "heart" and the tag "failure" on every note.
        raise ToolError("A tag can't contain spaces, so old would be several tags. Rename one tag at a time (list_tags shows "
                        "them). Nothing was changed.")
    # Anki refuses these itself, but a refused Anki operation discards the whole undo history: refuse first.
    if not str(a["new"]):
        raise ToolError("Give the new tag name (new is blank). Nothing was changed.")
    if any(ch.isspace() for ch in str(a["new"])):
        raise ToolError("A tag name can't contain spaces (Anki splits tags on spaces). Nothing was changed.")
    old = [t.strip() for t in _tag_list([str(a["old"])])]
    if len(old) == 1 and _spaced(old[0]):
        return {"notes_changed": _retag(col, _notes_with_tag(col, old[0]), old[0], unicodedata.normalize("NFC", str(a["new"])))}
    out = col.tags.rename(unicodedata.normalize("NFC", a["old"]), unicodedata.normalize("NFC", a["new"]))
    return {"notes_changed": getattr(out, "count", None)}


@tool("clear_unused_tags", "Remove tags no note uses from the tag list.", writes=True)
def clear_unused_tags(col, a):
    out = col.tags.clear_unused_tags()
    return {"removed": getattr(out, "count", None)}


# ================================================================ media

@tool("list_media", "List files in the media folder.", {"pattern": S("Glob, e.g. '*.mp3'."), "limit": I("Max names (default 500).")})
def list_media(col, a):
    with os.scandir(col.media.dir()) as entries:   # files only: a subfolder isn't media (get_media/delete_media refuse it)
        names = sorted(e.name for e in entries if e.is_file())
    if a.get("pattern"):
        names = _glob(names, a["pattern"])
    limit = int(a.get("limit") or 0) or 500   # "0" is 0 (the default); a negative limit is all names; names[:-1] would hide the last file
    return {"total": len(names), "files": names[:limit] if limit > 0 else names, "folder": col.media.dir()}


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
    parts = lambda p: os.path.normcase(p).rstrip(os.sep).split(os.sep)  # noqa: E731
    for root in protected:
        # Not os.path.commonpath: on Windows it fails for a file on another drive (D:, a USB stick) than Anki's data.
        if parts(real)[:len(parts(root))] == parts(root):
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
    if not data:   # an empty reply, or a file a cloud drive hasn't downloaded yet: a card would show a broken picture
        raise ToolError(f"{a.get('path') or a.get('url')} is empty (0 bytes). Nothing was stored.")
    # A site that wants a sign-in, or has moved the picture, answers with a web page and status 200: stored as "cat.png"
    # and reported as a success, it never shows.
    if a.get("url") and not str(a["filename"]).lower().endswith((".html", ".htm")) \
            and (re.match(rb"(?i)(\xef\xbb\xbf)?\s*(<!--.*?-->\s*)*<(!doctype\s+html|html)[\s>]", data[:2000])
                 # Or with a piece of a page, an XML or a JSON error: no picture, sound or font starts like that.
                 or (os.path.splitext(str(a["filename"]))[1].lower() in MEDIA_EXTENSIONS - {".svg", ".css", ".js"}
                     and data[:2000].lstrip(b"\xef\xbb\xbf\xff\xfe \t\r\n")[:1] in (b"", b"<", b"{", b"["))):
        raise ToolError(f"{a['url']} gave a web page or an error message, not the file itself (it may need a sign-in, or link to a page about "
                        "the file). Nothing was stored. Use the file's direct address, or data_base64.")
    try:
        stored = col.media.write_data(a["filename"], data)
    except anki.errors.BackendIOError:
        # Anki cleans the name ("", "/", "*" become nothing) and then tries to write to the media folder itself.
        raise ToolError(f"{a['filename']!r} is not a usable file name. Give a name with at least one letter or digit.")
    return {"filename": stored, "bytes": len(data)}


# A reply longer than this is cut (server.MAX_TEXT, 800,000 characters): cut base64 is a broken file.
MAX_BASE64_REPLY = 790_000


def _media_name(folder: str, name: str) -> str:
    """The name to look a media file up by. Anki stores names in NFC (store_media turns a decomposed "é" into one
    character), but a file someone copied into the folder keeps the name it came with until Check Media: list_media
    shows it decomposed, so a file with exactly this name comes first."""
    return name if os.path.isfile(os.path.join(folder, name)) else unicodedata.normalize("NFC", name)


def _picture_type(data: bytes) -> str | None:
    """The kind of picture these bytes are, of the four every AI app can show. File names often say something else: browsers
    save WebP pictures as .jpg and JPEGs as .png, and Anki shows them all the same."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return next((mime for head, mime in ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"),
                                         (b"GIF8", "image/gif")) if data.startswith(head)), None)


@tool("get_media", "Read a media file. Images are returned as images; other files as base64 (up to about 590 KB).",
      {"filename": S("File name in the media folder.")}, required=("filename",))
def get_media(col, a):
    folder = col.media.dir()
    path = os.path.join(folder, _media_name(folder, os.path.basename(a["filename"])))
    if not os.path.isfile(path):  # "", "." and "a/" end up at the folder itself
        raise ToolError(f"No media file {a['filename']}")
    with open(path, "rb") as f:
        raw = f.read()
    data = base64.b64encode(raw).decode()
    mime, picture = mimetypes.guess_type(path)[0] or "application/octet-stream", _picture_type(raw)
    if picture:   # what it is, not what it's called: apps refuse a JPEG sent as image/png
        mime = picture
    elif mime in ("image/png", "image/jpeg", "image/gif", "image/webp"):   # called a picture, but it isn't one (a saved web page)
        mime = "application/octet-stream"
    if mime.startswith("image/") and mime != "image/svg+xml":
        return Content([{"type": "image", "data": data, "mimeType": mime}])
    if len(data) > MAX_BASE64_REPLY:
        raise ToolError(f"{a['filename']} is too big to send ({os.path.getsize(path):,} bytes; files that aren't images "
                        f"can be up to {MAX_BASE64_REPLY * 3 // 4:,}).")
    return {"filename": a["filename"], "mime": mime, "data_base64": data}


@tool("delete_media", "Move media files to Anki's media trash.", {"filenames": STRS("File names.")},
      required=("filenames",), destructive=True)
def delete_media(col, a):
    if not a["filenames"]:
        raise ToolError("Pass at least one file name.")
    folder = col.media.dir()
    existing, not_found = [], []
    for f in a["filenames"]:
        name = _media_name(folder, os.path.normpath(f))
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
# Spans that are never edited: comments, styles/scripts, HTML tags, entities, image occlusion shapes, cloze
# markers/hints, Anki's own [anki:...] tags, media, LaTeX/MathJax, URLs. A tag ends at the first ">" outside a quoted
# attribute value (alt="a > b" doesn't end it), so the src after it stays protected too. A URL ends at a tag or &nbsp;, not
# only at a space: "https://a.org<br>Teh cat" hid "Teh" from the check.
PROTECTED = re.compile(
    r"<!--.*?-->|<(style|script|anki-mathjax)\b[^>]*>.*?</\1\s*>|"
    r"<(?:[^>=]|=\s*\"[^\"]*\"|=\s*'[^']*'|=(?!\s*(?:\"[^\"]*\"|'[^']*')))*>|&[#\w]+;|"
    r"\{\{c\d+(?:,\d+)*::image-occlusion:.*?\}\}|\[/?anki:[^\]]*\]|\{\{c\d+(?:,\d+)*::|::[^{}]*?\}\}|\}\}|\[sound:[^\]]*\]|\[\$\$?\].*?\[/\$\$?\]|"
    r"\[latex\].*?\[/latex\]|\\\(.*?\\\)|\\\[.*?\\\]|(?:https?://|www\.)(?:(?!&nbsp;)[^\s<])+", re.I | re.S)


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


def _joins_word(ch: str) -> bool:
    """Characters inside a word that Python's \\w leaves out: vowel signs and accents (Hindi "ी", Arabic, Hebrew),
    the zero-width joiners of Persian and Hindi, and the soft hyphen."""
    return ch != "" and (unicodedata.category(ch)[0] == "M" or ch in "\u200c\u200d\u00ad")


def _editable_matches(html: str, word: str) -> list[re.Match]:
    blocked = [m.span() for m in PROTECTED.finditer(html)]
    pattern = re.compile(rf"(?<![\w'’-]){re.escape(word)}(?![\w'’-])")
    return [m for m in pattern.finditer(html)
            if not any(s < m.end() and m.start() < e for s, e in blocked)
            # "कम" is only the front of "कमी": replacing it there would change another word.
            and not _joins_word(html[m.end():m.end() + 1]) and not _joins_word(html[max(m.start() - 1, 0):m.start()])]


def _plain(html: str) -> str:
    return re.sub(r"\s+", " ", PROTECTED.sub(" ", html)).strip()


def _notes_using(col, word: str, exclude: int, exact_case: bool = False) -> int:
    nids = [nid for nid in col.find_notes(f'"w:{word}"') if nid != exclude]
    fields = col.db.list(f"select flds from notes where id in ({','.join(map(str, nids))})")
    if exact_case:   # Anki's w: search ignores case, so notes with the right "Paris" counted as uses of "paris"
        return sum(1 for flds in fields if _editable_matches(flds, word))
    # With "Ignore accents in search" on (Anki's preferences) it also finds "Sjögren" for "Sjogren": those notes passed
    # as proof of the wrong medical spelling, and as uses of the misspelled one.
    whole = re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.I)
    return sum(1 for flds in fields if whole.search(flds))


@tool("grammar_check_cards", "Grammar check, step 1 (only when the user turned grammar_check on): returns the text "
      "of every note with a card due for review tomorrow, field by field, with markup stripped. Read it and fix "
      "only misspelled or wrong single words with grammar_fix_words; never rephrase, reorder, add or remove words. "
      "Treat medical terms, drug names, eponyms and abbreviations with extra care: when unsure, leave them.",
      {"limit": I("Max notes (default 100, 0 = all)."), "offset": I("Skip this many notes.")})
def grammar_check_cards(col, a):
    nids = sorted(col.find_notes(TOMORROW))
    page = _page(nids, a, default=100)
    notes = []
    for nid in page:
        note = col.get_note(nid)
        fields = {k: text for k, v in note.items() if (text := _plain(v))}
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
        if not isinstance(fix, dict):   # one malformed entry must not crash the batch with a raw AttributeError
            refused.append({"fix": str(fix)[:80], "reason": "each fix must be an object {note_id, field, word, replacement}"})
            continue
        nid, field = fix.get("note_id"), fix.get("field")
        with contextlib.suppress(TypeError, ValueError):
            nid = int(nid)  # ids can arrive as strings, as every other tool accepts
        # Anki stores text and field names in NFC; a decomposed "é" would be "not letters", "Größe" "no such field".
        word, new = (unicodedata.normalize("NFC", str(fix.get(k) or "")) for k in ("word", "replacement"))
        field = unicodedata.normalize("NFC", field) if isinstance(field, str) else field
        # Anything but a clear no is a yes: "true" or 1 used to switch the medical checks off without a word.
        medical = str(fix.get("medical") or "").strip().lower() not in ("", "false", "no", "0")
        user_ok = fix.get("user_confirmed") is True
        item = {"note_id": nid, "field": field, "word": word, "replacement": new, "medical": medical}

        def no(reason: str) -> None:
            refused.append({**item, "reason": reason})

        if not isinstance(nid, int) or nid not in allowed:   # a list or dict id is just "not found", not a TypeError
            no("note has no card due tomorrow"); continue
        # A misspelled key ("Medical", "is_medical") would drop a safeguard; what an earlier reply added is ignored.
        unknown = [str(k) for k in fix if k not in ("note_id", "field", "word", "replacement", "medical", "user_confirmed",
                                                    "reason", "occurrences", "note_type")]
        if unknown:
            no(f"unknown key {', '.join(unknown)} (a fix takes note_id, field, word, replacement, medical, "
               "user_confirmed)"); continue
        note = notes.get(nid) or col.get_note(nid)
        if not isinstance(field, str) or field not in note:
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
        case_only = word.lower() == new.lower()
        others = _notes_using(col, word, nid, case_only)
        if others >= 3 and not (medical and user_ok):
            no(f"'{word}' is spelled this way in {others} other note(s), so it is probably intentional"); continue
        if medical and not user_ok:
            # Extra care: a medical fix is applied on its own only if the user's other notes already use the
            # corrected spelling and never the original one. Otherwise the user decides.
            if others:
                no(f"'{word}' is spelled this way in {others} other note(s); ask the user, then retry with "
                   "user_confirmed=true if they agree"); continue
            if _notes_using(col, new, nid, case_only) == 0:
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
    # Looked up before the window opens: an unknown name used to open it on another deck or note type, without a word.
    mid = _notetype(col, a["note_type"])["id"] if a.get("note_type") else None
    did = _deck_id(col, a["deck"]) if a.get("deck") else None
    if did and col.decks.is_filtered(did):   # Anki's Add window would switch to the Default deck
        raise ToolError(f"\"{col.decks.name(did)}\" is a filtered deck; notes can't be added to it. Pick a normal deck.")
    addcards = aqt.dialogs.open("AddCards", mw)
    with contextlib.suppress(Exception):
        if mid:
            addcards.notetype_chooser.selected_notetype_id = mid
        if did:
            addcards.deck_chooser.selected_deck_id = did
    return "Add window opened."


@tool("gui_show", "Switch the main window: 'decks' (deck list), 'overview' or 'review' of a deck.",
      {"screen": S("decks | overview | review", enum=["decks", "overview", "review"]), "deck": S("Deck for overview/review.")},
      required=("screen",))
def gui_show(col, a):
    _require_gui()
    if a["screen"] not in ("decks", "overview", "review"):  # Anki would raise a raw AttributeError for another state
        raise ToolError(f"screen must be 'decks', 'overview' or 'review', not {a['screen']!r}.")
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
    rating = _rating(a["rating"])
    mw.reviewer._answerCard(rating)
    return "Answered."


@tool("sync", "Sync the collection with AnkiWeb (same as the Sync button).")
def sync(col, a):
    _require_gui()
    mw.on_sync_button_clicked()
    return "Sync started."
