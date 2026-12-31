"""Deck list hover buttons: when you hover a deck row, four buttons appear just outside its right edge:
copy the deck's full name, unsuspend every card in the deck, suspend every card in the deck, and suspend or unsuspend
the deck's new cards (cards not yet learned) only: if any new card is still active they are all suspended, otherwise
every suspended new card is unsuspended. Learning and review cards are never touched by that button.
Subdecks are included (the same cards Anki's `deck:"name"` search finds). Buried cards are never touched.

The buttons are easy to reach: the bar touches the table edge (no gap to cross), stays a moment after the pointer
leaves, and does not jump to a row the pointer only cuts across on its way to the buttons."""

from __future__ import annotations

import json
import re
from typing import Any

PREFIX = "aiconnector:deck:"
COPY, SUSPEND, UNSUSPEND, NEW = "copy", "suspend", "unsuspend", "new"
ACTIONS = (COPY, SUSPEND, UNSUSPEND, NEW)
_ARG = re.compile(r"^(copy|suspend|unsuspend|new):(\d+)$")
CARD_TYPE_NEW = 0

BUTTONS = [  # (action, symbol, tooltip)
    (COPY, "\U0001F4CB", "Copy the full deck name"),
    (UNSUSPEND, "▶️", "Unsuspend all cards in this deck"),
    (SUSPEND, "⏸️", "Suspend all cards in this deck"),
    (NEW, "\U0001F195", "Suspend or unsuspend all new cards in this deck"),
]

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
  var BUTTONS = %(buttons)s, PREFIX = %(prefix)s;
  var HIDE_DELAY = 400;    // ms the bar stays after the pointer leaves the row and the bar
  var SWITCH_DELAY = 350;  // ms before the bar follows a row the pointer only passes through on its way to the bar
  var bar = document.createElement("div");
  bar.id = "aic-deck-tools";
  var current = null, hideTimer = null, switchTimer = null, pending = null, last = null, prev = null;
  BUTTONS.forEach(function (b) {
    var el = document.createElement("button");
    el.textContent = b[1]; el.title = b[2]; el.setAttribute("data-action", b[0]);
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
    if (row === current) { cancelSwitch(); return; }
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


def deck_js() -> str:
    return DECK_JS % {"buttons": json.dumps(BUTTONS), "prefix": json.dumps(PREFIX)}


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
    if parsed is None:
        return handled
    from aqt.deckbrowser import DeckBrowser

    if not isinstance(context, DeckBrowser):
        return handled
    from aqt import mw
    from aqt.qt import QApplication
    from aqt.utils import tooltip

    action, did = parsed
    col = mw.col
    name = full_name(col, did)
    if name is None:
        tooltip("That deck no longer exists.")
        return True, None
    if action == COPY:
        QApplication.clipboard().setText(name)
        tooltip(f"Copied: {name}")
        return True, None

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
        verb = "Suspended" if what == SUSPEND else "Unsuspended"
        tooltip(f"{verb} {n} {'new ' if action == NEW else ''}card(s) in {name}")

    CollectionOp(mw, op).success(done).run_in_background()
    return True, None


def init() -> None:
    from aqt import gui_hooks

    if _inject not in gui_hooks.webview_will_set_content._hooks:
        gui_hooks.webview_will_set_content.append(_inject)
    if _on_js_message not in gui_hooks.webview_did_receive_js_message._hooks:
        gui_hooks.webview_did_receive_js_message.append(_on_js_message)
