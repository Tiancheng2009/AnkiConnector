"""Deck list hover buttons: when you hover a deck row, three buttons appear just outside its right edge:
copy the deck's full name, unsuspend every card in the deck, suspend every card in the deck.
Subdecks are included (the same cards Anki's `deck:"name"` search finds). Buried cards are never touched."""

from __future__ import annotations

import json
import re
from typing import Any

PREFIX = "aiconnector:deck:"
COPY, SUSPEND, UNSUSPEND = "copy", "suspend", "unsuspend"
ACTIONS = (COPY, SUSPEND, UNSUSPEND)
_ARG = re.compile(r"^(copy|suspend|unsuspend):(\d+)$")

BUTTONS = [  # (action, symbol, tooltip)
    (COPY, "\U0001F4CB", "Copy the full deck name"),
    (UNSUSPEND, "▶️", "Unsuspend all cards in this deck"),
    (SUSPEND, "⏸️", "Suspend all cards in this deck"),
]

DECK_JS = """
<style>
body { padding-right: 84px; box-sizing: border-box; }  /* room for the buttons beside the table */
#aic-deck-tools { position: absolute; display: none; gap: 2px; z-index: 50; align-items: center; }
#aic-deck-tools button { all: unset; cursor: pointer; font-size: 15px; line-height: 1; padding: 3px 4px;
  border-radius: 5px; }
#aic-deck-tools button:hover { background: rgba(127,127,127,.3); }
</style>
<script>
(function () {
  var BUTTONS = %(buttons)s, PREFIX = %(prefix)s;
  var bar = document.createElement("div");
  bar.id = "aic-deck-tools";
  var current = null, hideTimer = null;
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
  function show(row) {
    clearTimeout(hideTimer);
    current = row;
    var table = row.closest("table"), r = row.getBoundingClientRect(), t = (table || row).getBoundingClientRect();
    bar.style.display = "flex";
    bar.style.left = (t.right + window.scrollX + 6) + "px";   // outside the deck table's border
    bar.style.top = (r.top + window.scrollY + (r.height - bar.offsetHeight) / 2) + "px";
  }
  function hideSoon() { hideTimer = setTimeout(function () { bar.style.display = "none"; current = null; }, 150); }
  document.querySelectorAll("tr.deck").forEach(function (row) {
    row.addEventListener("mouseenter", function () { show(row); });
    row.addEventListener("mouseleave", hideSoon);
  });
  bar.addEventListener("mouseenter", function () { clearTimeout(hideTimer); });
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

    verb = "Suspended" if action == SUSPEND else "Unsuspended"
    changed: list[int] = []

    def op(c: Any) -> Any:
        cids = _targets(c, did, action)
        changed.append(len(cids))
        return c.sched.suspend_cards(cids) if action == SUSPEND else c.sched.unsuspend_cards(cids)

    CollectionOp(mw, op).success(lambda _: tooltip(f"{verb} {changed[0]} card(s) in {name}")).run_in_background()
    return True, None


def init() -> None:
    from aqt import gui_hooks

    if _inject not in gui_hooks.webview_will_set_content._hooks:
        gui_hooks.webview_will_set_content.append(_inject)
    if _on_js_message not in gui_hooks.webview_did_receive_js_message._hooks:
        gui_hooks.webview_did_receive_js_message.append(_on_js_message)
