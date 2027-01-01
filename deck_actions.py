"""Deck list hover buttons: when you hover a deck row, buttons appear just outside its right edge: send the deck to
the AI to sort into subdecks, unsuspend every card in the deck, suspend every card in the deck, and suspend or
unsuspend the deck's new cards (cards not yet learned) only: if any new card is still active they are all suspended,
otherwise every suspended new card is unsuspended. Learning and review cards are never touched by that button.
The send button is there only while Anki is connected to the AI sidebar's AI (remote access online and that AI
approved to use it): each time a row is hovered the bar asks Anki (AI_QUERY), so it follows the connection without
the list being redrawn. A click sends the deck's id; its full name is looked up fresh then and sent, with
sidebar.DECK_PROMPT, to that AI without opening the sidebar. On Claude it first picks Haiku in the chat's model menu
(Sonnet if the menu has no Haiku; sidebar_sites.DECK_MODEL: both free, where Opus isn't) and sends nothing if the page
doesn't then show the model it picked. The AI reads the deck itself through the connector.
Subdecks are included (the same cards Anki's `deck:"name"` search finds). Buried cards are never touched.

The buttons are easy to reach: the bar touches the table edge (no gap to cross), stays a moment after the pointer
leaves, and does not jump to a row the pointer only cuts across on its way to the buttons."""

from __future__ import annotations

import json
import re
from typing import Any

PREFIX = "aiconnector:deck:"
SEND, SUSPEND, UNSUSPEND, NEW = "send", "suspend", "unsuspend", "new"
ACTIONS = (SEND, SUSPEND, UNSUSPEND, NEW)
_ARG = re.compile(r"^(send|suspend|unsuspend|new):(\d+)$")
CARD_TYPE_NEW = 0
AI_QUERY = PREFIX + "ai"  # the bar asks which AI the send button sends to ("" = none: the button is hidden)
SEND_LABEL = "Send this deck to {ai} to sort into subdecks"
SEND_SYMBOL = "\U0001F5C2\ufe0f"  # 🗂️ card index dividers: the deck sorted into subdecks

BUTTONS = [  # (action, symbol, tooltip); the send button goes before them (buttons())
    (UNSUSPEND, "▶️", "Unsuspend every card in this deck and its subdecks"),
    (SUSPEND, "⏸️", "Suspend every card in this deck and its subdecks"),
    (NEW, "\U0001F195", "New cards only: suspend them all, or unsuspend them if they're all suspended already"),
]
NOT_CONNECTED = ("Not sent: Anki isn't connected to the AI sidebar's AI right now (AIConnector > Connect to AI...).")


def done_text(what: str, n: int, name: str, new_only: bool = False) -> str:
    """The note after a suspend / unsuspend click: how many cards changed and how to undo it, or that none needed to."""
    kind = "new card" if new_only else "card"
    if n == 0:
        return f"No {kind}s to {'suspend' if what == SUSPEND else 'unsuspend'} in {name}."
    verb = "Suspended" if what == SUSPEND else "Unsuspended"
    return f"{verb} {n:,} {kind}{'s' if n != 1 else ''} in {name}. Edit > Undo puts {'it' if n == 1 else 'them'} back."

DECK_JS = """
<style>
body { padding-right: 112px; box-sizing: border-box; }  /* room for the buttons beside the table */
/* The bar starts right at the table's edge; its transparent left padding is the visual gap, so the pointer never
   leaves the row or the bar on its way to a button. */
#aic-deck-tools { position: absolute; display: none; gap: 2px; z-index: 50; align-items: center;
  padding: 0 4px 0 6px; box-sizing: border-box; }
#aic-deck-tools button { all: unset; cursor: pointer; font-size: 15px; line-height: 1; padding: 3px 4px;
  border-radius: 5px; }
#aic-deck-tools button:hover { background: rgba(127,127,127,.3); }
</style>
<script>
(function () {
  var SEND_TITLE = %(send_title)s;
  var BUTTONS = %(buttons)s, PREFIX = %(prefix)s, AI_QUERY = %(ai_query)s, SEND = %(send)s;
  var HIDE_DELAY = 400;    // ms the bar stays after the pointer leaves the row and the bar
  var SWITCH_DELAY = 350;  // ms before the bar follows a row the pointer only passes through on its way to the bar
  var bar = document.createElement("div");
  bar.id = "aic-deck-tools";
  var current = null, hideTimer = null, switchTimer = null, pending = null, last = null, prev = null, send = null;
  BUTTONS.forEach(function (b) {
    var el = document.createElement("button");
    el.textContent = b[1]; el.title = b[2]; el.setAttribute("data-action", b[0]);
    if (b[0] === SEND) { send = el; el.style.display = "none"; }  // until Anki says an AI is connected
    el.onclick = function (e) {
      e.stopPropagation();
      if (current) pycmd(PREFIX + b[0] + ":" + current.id);
      return false;
    };
    bar.appendChild(el);
  });
  document.body.appendChild(bar);
  function visible() { return bar.style.display === "flex"; }
  function cancelSwitch() { clearTimeout(switchTimer); switchTimer = null; pending = null; }
  function show(row) {
    clearTimeout(hideTimer); cancelSwitch();
    current = row;
    var table = row.closest("table"), r = row.getBoundingClientRect(), t = (table || row).getBoundingClientRect();
    bar.style.display = "flex";
    bar.style.left = (t.right + window.scrollX) + "px";   // outside the deck table's border
    bar.style.height = r.height + "px";                    // the bar covers the row's full height
    bar.style.top = (r.top + window.scrollY) + "px";
    // Whether the AI is connected right now: the send button follows it, whenever the list was drawn.
    if (typeof pycmd === "function") pycmd(AI_QUERY, function (ai) {
      if (!send) return;
      send.style.display = ai ? "" : "none";
      if (ai) send.title = SEND_TITLE.replace("{ai}", ai);
    });
  }
  function hide() { cancelSwitch(); bar.style.display = "none"; current = null; }
  function hideSoon() { clearTimeout(hideTimer); hideTimer = setTimeout(hide, HIDE_DELAY); }
  // Heading for the bar: moving right, and more right than up or down (the way a hand moves to the buttons).
  function headingForBar() {
    if (!last || !prev) return false;
    var dx = last.x - prev.x, dy = last.y - prev.y;
    return dx > 0 && dx >= Math.abs(dy) * 0.5;
  }
  var rows = Array.prototype.slice.call(document.querySelectorAll("tr.deck"));
  document.addEventListener("mousemove", function (e) {
    if (!last || last.x !== e.clientX || last.y !== e.clientY) { prev = last; last = {x: e.clientX, y: e.clientY}; }
    // In the strip beside the table (where the bar goes) but not on the bar: show the bar of the row the pointer is
    // level with, so a path that drifted over a neighbouring row still ends at the buttons beside the row aimed at.
    if (!rows.length || bar.contains(e.target)) return;
    var t = (rows[0].closest("table") || rows[0]).getBoundingClientRect(), w = bar.offsetWidth || 112;
    if (e.clientX < t.right || e.clientX > t.right + w + 8) return;
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i].getBoundingClientRect();
      if (e.clientY >= r.top && e.clientY < r.bottom) { if (rows[i] !== current || !visible()) show(rows[i]); hideSoon(); return; }
    }
  }, true);
  function enterRow(row) {
    clearTimeout(hideTimer);
    if (row === current) { show(row); return; }  // back on the same row: still re-ask Anki about the AI (show)
    if (visible() && current && headingForBar()) {
      // Probably cutting across this row toward the buttons of the one before: wait, and give up if the pointer
      // reaches the bar first. If it settles on this row instead, the bar moves here.
      pending = row; clearTimeout(switchTimer);
      switchTimer = setTimeout(function () { var r = pending; cancelSwitch(); if (r && r.matches("tr:hover")) show(r); },
                               SWITCH_DELAY);
      return;
    }
    show(row);
  }
  rows.forEach(function (row) {
    row.addEventListener("mouseenter", function () { enterRow(row); });
    row.addEventListener("mousemove", function () { if (pending === row && !headingForBar()) show(row); });
    row.addEventListener("mouseleave", function () { if (pending === row) cancelSwitch(); hideSoon(); });
  });
  bar.addEventListener("mouseenter", function () { clearTimeout(hideTimer); cancelSwitch(); });
  bar.addEventListener("mouseleave", hideSoon);
})();
</script>
"""


def send_label(ai: str) -> str:
    return SEND_LABEL.format(ai=ai)


def buttons() -> list[tuple[str, str, str]]:
    """All the buttons; the page shows the send button only while the AI is connected (it asks on every hover)."""
    return [(SEND, SEND_SYMBOL, SEND_LABEL)] + list(BUTTONS)


def deck_js() -> str:
    return DECK_JS % {"buttons": json.dumps(buttons()), "prefix": json.dumps(PREFIX), "ai_query": json.dumps(AI_QUERY),
                      "send": json.dumps(SEND), "send_title": json.dumps(SEND_LABEL)}


def sending_ai() -> str | None:
    """The AI the send button sends to right now, or None (no send button)."""
    try:
        from . import sidebar

        return sidebar.connected_ai()
    except Exception:  # noqa: BLE001 - can't tell, so no button
        return None


def parse(message: str) -> tuple[str, int] | None:
    """'aiconnector:deck:suspend:123' -> ('suspend', 123); anything else -> None."""
    if not isinstance(message, str) or not message.startswith(PREFIX):
        return None
    m = _ARG.match(message[len(PREFIX):])
    return (m.group(1), int(m.group(2))) if m else None


def deck_card_ids(col: Any, deck_id: int) -> list[int]:
    name = col.decks.name_if_exists(deck_id)
    if name is None:
        return []
    escaped = name.replace("\\", "\\\\").replace('"', '\\"').replace("*", "\\*").replace("_", "\\_")
    return list(col.find_cards(f'"deck:{escaped}"'))


def full_name(col: Any, deck_id: int) -> str | None:
    return col.decks.name_if_exists(deck_id)


def _targets(col: Any, deck_id: int, action: str) -> list[int]:
    """Suspend: cards not suspended or buried. Unsuspend: only suspended cards (Anki's unsuspend would also release
    buried ones)."""
    cids = deck_card_ids(col, deck_id)
    if action == SUSPEND:
        return [c for c in cids if col.get_card(c).queue not in (-1, -2, -3)]
    return [c for c in cids if col.get_card(c).queue == -1]


def new_card_toggle(col: Any, deck_id: int) -> tuple[str, list[int]]:
    """What the new-cards button does: (SUSPEND, ids) when any new card is neither suspended nor buried, else
    (UNSUSPEND, ids of the suspended new cards). Only new cards (type new) are ever chosen."""
    cards = [col.get_card(c) for c in deck_card_ids(col, deck_id)]
    new = [c for c in cards if c.type == CARD_TYPE_NEW]
    active = [c.id for c in new if c.queue not in (-1, -2, -3)]
    if active:
        return SUSPEND, active
    return UNSUSPEND, [c.id for c in new if c.queue == -1]


def toggle_new(col: Any, deck_id: int) -> tuple[str, int]:
    action, cids = new_card_toggle(col, deck_id)
    if cids:
        (col.sched.suspend_cards if action == SUSPEND else col.sched.unsuspend_cards)(cids)
    return action, len(cids)


def suspend(col: Any, deck_id: int) -> int:
    cids = _targets(col, deck_id, SUSPEND)
    if cids:
        col.sched.suspend_cards(cids)
    return len(cids)


def unsuspend(col: Any, deck_id: int) -> int:
    cids = _targets(col, deck_id, UNSUSPEND)
    if cids:
        col.sched.unsuspend_cards(cids)
    return len(cids)


def _inject(web_content: Any, context: Any) -> None:
    from aqt.deckbrowser import DeckBrowser

    if isinstance(context, DeckBrowser):
        web_content.body += deck_js()


def _on_js_message(handled: tuple[bool, Any], message: str, context: Any) -> tuple[bool, Any]:
    parsed = parse(message)
    if parsed is None and message != AI_QUERY:
        return handled
    from aqt.deckbrowser import DeckBrowser

    if not isinstance(context, DeckBrowser):
        return handled
    if parsed is None:  # the bar asking whether to show the send button
        return True, sending_ai() or ""
    from aqt import mw
    from aqt.utils import tooltip

    action, did = parsed
    col = mw.col
    name = full_name(col, did)
    if name is None:
        tooltip("That deck no longer exists.")
        return True, None
    if action == SEND:
        ai = sending_ai()
        if ai:
            send_deck(name, ai)
        else:  # the connection went while the bar was showing
            tooltip(NOT_CONNECTED, period=6000)
        return True, None

    from html import escape

    from aqt.operations import CollectionOp

    changed: list[tuple[str, int]] = []

    def op(c: Any) -> Any:
        if action == NEW:
            what, cids = new_card_toggle(c, did)
        else:
            what, cids = action, _targets(c, did, action)
        changed.append((what, len(cids)))
        return c.sched.suspend_cards(cids) if what == SUSPEND else c.sched.unsuspend_cards(cids)

    def done(_: Any) -> None:
        what, n = changed[0]
        tooltip(done_text(what, n, escape(name), action == NEW), period=4000)

    CollectionOp(mw, op).success(done).run_in_background()
    return True, None


def send_deck(name: str, ai: str) -> None:
    """Send the deck's name and the sort-into-subdecks request to the AI, panel closed; the tooltip says how it went."""
    from aqt.utils import tooltip

    from html import escape

    from . import sidebar

    shown = escape(name)
    tooltip(f"Sending {shown} to {ai}...")

    def done(sent: bool, why: str) -> None:
        if sent:  # `why` is then the model it was sent to, when the button picked one
            on = f" ({escape(why)})" if why else ""
            tooltip(f"Sent {shown} to {ai}{on}. Open the AI sidebar to read the answer.", period=4000)
            return
        more = (" What the page showed is in the add-on's folder: user_files/model_menu_report.txt."
                if "would have used a model other than" in why else "")
        tooltip(f"{shown} wasn't sent to {ai}: {escape(why)}{more}", period=10000)

    sidebar.send_quietly(sidebar.deck_message(name), done)


def init() -> None:
    from aqt import gui_hooks

    if _inject not in gui_hooks.webview_will_set_content._hooks:
        gui_hooks.webview_will_set_content.append(_inject)
    if _on_js_message not in gui_hooks.webview_did_receive_js_message._hooks:
        gui_hooks.webview_did_receive_js_message.append(_on_js_message)
