"""Deck list hover buttons (deck_actions.py): send the deck to the AI to sort (only when connected), suspend all,
unsuspend all, toggle new cards, on a real collection, plus the
message parsing, the injected hover script (real Qt WebEngine, no screen) and the hook wiring.
Needs `pip install anki aqt==<Anki version>`. Run from the repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
import importlib.util, json, sys, tempfile, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
from anki.collection import Collection

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.deck_actions", os.path.join(ROOT, "deck_actions.py"))
da = importlib.util.module_from_spec(spec); sys.modules[spec.name] = da; spec.loader.exec_module(da)

col = Collection(os.path.join(tempfile.mkdtemp(), "c.anki2"))
basic = col.models.by_name("Basic")
parent = col.decks.id("Med::Pharm")
child = col.decks.id("Med::Pharm::Cardio")
other = col.decks.id("Med::Other")
sibling = col.decks.id("Med::Pharm2")  # name starts like Pharm; must not be touched

def add(deck, text):
    n = col.new_note(basic); n["Front"] = text; n["Back"] = "b"; col.add_note(n, deck); return n.cards()[0].id
a, b, c, o, s = add(parent, "a"), add(child, "b"), add(child, "c"), add(other, "o"), add(sibling, "s")
queue = lambda cid: col.get_card(cid).queue

# parsing
check("parse suspend", da.parse("aiconnector:deck:suspend:123") == ("suspend", 123))
check("parse send", da.parse("aiconnector:deck:send:5") == ("send", 5))
check("parse unsuspend", da.parse("aiconnector:deck:unsuspend:9") == ("unsuspend", 9))
check("parse new", da.parse("aiconnector:deck:new:42") == ("new", 42))
for bad in ("aiconnector:deck:copy:1", "aiconnector:deck:delete:1", "aiconnector:deck:new:", "aiconnector:deck:newer:1", "aiconnector:deck:suspend:x", "opts:1", "aiconnector:deck:suspend:1;x", None):
    check(f"parse rejects {bad!r}", da.parse(bad) is None)

# full name
check("full name of a subdeck", da.full_name(col, child) == "Med::Pharm::Cardio")
check("full name of missing deck", da.full_name(col, 999999) is None)

# suspend includes subdecks, not siblings or other decks
check("suspend returns count", da.suspend(col, parent) == 3)
check("deck and subdeck cards suspended", queue(a) == -1 and queue(b) == -1 and queue(c) == -1)
check("sibling-named and other decks untouched", queue(o) == 0 and queue(s) == 0)
check("suspending again changes nothing", da.suspend(col, parent) == 0)

# unsuspend: only suspended; buried stays buried
col.sched.unsuspend_cards([c]); col.sched.bury_cards([c])
check("setup: c buried", queue(c) == -3)
check("suspend leaves buried alone", da.suspend(col, child) == 0 and queue(c) == -3)
check("unsuspend returns count", da.unsuspend(col, parent) == 2)
check("unsuspended", queue(a) == 0 and queue(b) == 0)
check("unsuspend never releases buried", queue(c) == -3)

# deck names with quotes / wildcards
weird = col.decks.id('Odd "x"_*')
w = add(weird, "w")
check("weird name suspends only itself", da.suspend(col, weird) == 1 and queue(w) == -1 and queue(o) == 0)

# new-cards toggle: only new cards (type new) are suspended / unsuspended; learning/review and buried cards untouched
tcol = Collection(os.path.join(tempfile.mkdtemp(), "n.anki2"))
tb = tcol.models.by_name("Basic")
tp, tc, ts = tcol.decks.id("Med::Pharm"), tcol.decks.id("Med::Pharm::Cardio"), tcol.decks.id("Med::Pharm2")
def tadd(deck, text):
    n = tcol.new_note(tb); n["Front"] = text; n["Back"] = "b"; tcol.add_note(n, deck); return n.cards()[0].id
n1, n2, n3, nb = tadd(tp, "n1"), tadd(tc, "n2"), tadd(tc, "n3"), tadd(tc, "nb")
rv, rs = tadd(tp, "rv"), tadd(tc, "rs")
sib = tadd(ts, "sib")
tcol.sched.set_due_date([rv, rs], "5")           # make them review cards
tcol.sched.suspend_cards([rs])                   # a review card that is already suspended
tcol.sched.bury_cards([nb])                      # a new card that is buried
tq = lambda cid: tcol.get_card(cid).queue
check("setup: rv/rs are review cards, rs suspended", tcol.get_card(rv).type == 2 and tq(rv) == 2 and tq(rs) == -1
      and tcol.get_card(rs).type == 2)
check("setup: nb is a buried new card", tcol.get_card(nb).type == 0 and tq(nb) == -3)
act, ids = da.new_card_toggle(tcol, tp)
check("toggle plan: suspend the active new cards only", act == "suspend" and sorted(ids) == sorted([n1, n2, n3]))
check("toggle_new suspends 3 new cards (deck + subdeck)", da.toggle_new(tcol, tp) == ("suspend", 3))
check("new cards suspended", tq(n1) == tq(n2) == tq(n3) == -1)
check("review card untouched on suspend", tq(rv) == 2)
check("suspended review card untouched on suspend", tq(rs) == -1)
check("buried new card stays buried on suspend", tq(nb) == -3)
check("sibling-named deck untouched on suspend", tq(sib) == 0)
act, ids = da.new_card_toggle(tcol, tp)
check("toggle plan after suspend: unsuspend the suspended new cards only", act == "unsuspend" and sorted(ids) == sorted([n1, n2, n3]))
check("second click unsuspends 3 new cards", da.toggle_new(tcol, tp) == ("unsuspend", 3))
check("new cards active again", tq(n1) == tq(n2) == tq(n3) == 0)
check("already-suspended review card stays suspended on unsuspend", tq(rs) == -1)
check("review card untouched on unsuspend", tq(rv) == 2)
check("buried new card stays buried on unsuspend", tq(nb) == -3)
check("sibling-named deck untouched on unsuspend", tq(sib) == 0)
tcol.sched.suspend_cards([n1, n2])  # mixed: some new suspended, one not
check("mixed state suspends the remaining one", da.toggle_new(tcol, tp) == ("suspend", 1) and tq(n1) == tq(n2) == tq(n3) == -1)
check("mixed state: review cards still untouched", tq(rv) == 2 and tq(rs) == -1)
check("subdeck only: unsuspends just its new cards", da.toggle_new(tcol, tc) == ("unsuspend", 2) and tq(n1) == -1
      and tq(n2) == tq(n3) == 0)
empty = tcol.decks.id("Empty")
check("empty deck: nothing to do", da.toggle_new(tcol, empty) == ("unsuspend", 0))
only_rev = tcol.decks.id("OnlyReview"); r2 = tadd(only_rev, "r2"); tcol.sched.set_due_date([r2], "3")
tcol.sched.suspend_cards([r2])
check("deck with only a suspended review card: never unsuspended", da.toggle_new(tcol, only_rev) == ("unsuspend", 0) and tq(r2) == -1)
tcol.close()

# the injected script: buttons sit outside the deck table and appear on hover
from aqt.qt import QApplication, QWebEngineView, QUrl  # noqa: E402
app = QApplication.instance() or QApplication(["test"])
import time
def wait(cond, t=15):
    end = time.time() + t
    while time.time() < end:
        app.processEvents()
        if cond(): return True
        time.sleep(0.02)
    return False

html = ("<html><body style='margin:0'><div style='width:400px'><table id=t style='width:400px'>"
        "<tr class='deck' id='11'><td>Row</td></tr></table></div>" + da.deck_js() + "</body></html>")
view = QWebEngineView(); view.resize(800, 300); view.setHtml(html, QUrl("http://localhost/")); view.show()
done = []; view.loadFinished.connect(lambda *_: done.append(1)); wait(lambda: done)
def js(code):
    box = []; view.page().runJavaScript(code, box.append); wait(lambda: box); return box[0]
check("buttons hidden before hover", js("getComputedStyle(document.getElementById('aic-deck-tools')).display") == "none")
js("document.querySelector('tr.deck').dispatchEvent(new MouseEvent('mouseenter'))")
check("buttons shown on hover", js("getComputedStyle(document.getElementById('aic-deck-tools')).display") == "flex")
check("buttons outside table border", js("document.getElementById('aic-deck-tools').getBoundingClientRect().left >= "
                                         "document.getElementById('t').getBoundingClientRect().right"))
VISIBLE = ("[...document.querySelectorAll('#aic-deck-tools button')].filter(b => getComputedStyle(b).display !== 'none')"
           ".map(b => b.dataset.action + '|' + b.textContent + '|' + b.title).join('\\n')")
check("before Anki answers, no sort button: only unsuspend, suspend and the new-cards toggle",
      js(VISIBLE).split("\n") == ["unsuspend|▶️|Unsuspend every card in this deck and its subdecks", "suspend|⏸️|Suspend every card in this deck and its subdecks",
                                   "new|\U0001F195|New cards only: suspend them all, or unsuspend them if they're all suspended already"],
      ) or print(js(VISIBLE))
check("the note after a click counts the cards, says how to undo, and says so when there was nothing to do",
      da.done_text(da.SUSPEND, 3, "Pharm") == "Suspended 3 cards in Pharm. Edit > Undo puts them back."
      and da.done_text(da.UNSUSPEND, 1, "Pharm", True) == "Unsuspended 1 new card in Pharm. Edit > Undo puts it back."
      and da.done_text(da.SUSPEND, 0, "Pharm", True) == "No new cards to suspend in Pharm."
      and da.done_text(da.UNSUSPEND, 1234, "P") == "Unsuspended 1,234 cards in P. Edit > Undo puts them back.")
check("not connected: the note names the menu that connects (AIConnector > Connect to AI...)",
      "AIConnector > Connect to AI..." in da.NOT_CONNECTED and "Tools >" not in da.NOT_CONNECTED)
# Anki answers the bar's question on every hover (pycmd with a callback), so it follows the connection live.
js("window.answer = ''; window.asked = 0; window.pycmd = function (m, cb) { if (m === %s) { window.asked++; cb(window.answer); } };"
   % json.dumps(da.AI_QUERY))
def rehover():
    js("document.querySelector('tr.deck').dispatchEvent(new MouseEvent('mouseleave'));"
       " document.querySelector('tr.deck').dispatchEvent(new MouseEvent('mouseenter'))")
rehover()
check("each hover asks Anki whether an AI is connected", js("window.asked") == 1)
check("not connected: still no sort button", "send|" not in js(VISIBLE))
js("window.answer = 'Claude'"); rehover()
check("connected: the sort button (card dividers) comes first, its tooltip naming the AI, without redrawing the list",
      js(VISIBLE).split("\n") == ["send|\U0001F5C2\ufe0f|Send this deck to Claude to sort into subdecks",
                                   "unsuspend|▶️|Unsuspend every card in this deck and its subdecks", "suspend|⏸️|Suspend every card in this deck and its subdecks",
                                   "new|\U0001F195|New cards only: suspend them all, or unsuspend them if they're all suspended already"],
      ) or print(js(VISIBLE))
check("connected: all four buttons fit inside the window",
      js("document.getElementById('aic-deck-tools').getBoundingClientRect().right <= innerWidth"))
js("window.answer = ''"); rehover()
check("connection gone: the next hover hides it again", "send|" not in js(VISIBLE))
js("window.answer = 'ChatGPT'"); rehover()
check("names whichever AI is connected", "Send this deck to ChatGPT to sort into subdecks" in js(VISIBLE))
js("window.calls = []; var _p = window.pycmd; window.pycmd = function (m, cb) { if (cb) return _p(m, cb); calls.push(m); };"
   " document.querySelector('#aic-deck-tools button[data-action=send]').click()")
check("clicking it sends only the deck's id (its name is looked up fresh then)",
      js("window.calls") == ["aiconnector:deck:send:11"])
check("bar inside the window", js("document.getElementById('aic-deck-tools').getBoundingClientRect().right <= innerWidth"))
js("document.querySelector('tr.deck').dispatchEvent(new MouseEvent('mouseleave'))")
check("buttons hide after leaving", wait(lambda: js("getComputedStyle(document.getElementById('aic-deck-tools')).display") == "none"))
js("window.pycmd = function(m){ window.__m = m; }; document.querySelector('tr.deck').dispatchEvent(new MouseEvent('mouseenter')); "
   "document.querySelector('#aic-deck-tools button[data-action=suspend]').click();")
check("click sends deck id with action", js("window.__m") == "aiconnector:deck:suspend:11")
js("document.querySelector('tr.deck').dispatchEvent(new MouseEvent('mouseenter')); "
   "document.querySelector('#aic-deck-tools button[data-action=new]').click();")
check("new button sends deck id", js("window.__m") == "aiconnector:deck:new:11")

import anki.lang; anki.lang.set_lang("en")
# hook wiring: only the deck browser gets the script, only our messages are handled
from aqt.deckbrowser import DeckBrowser
class WC: body = ""
w1 = WC(); da._inject(w1, object.__new__(DeckBrowser)); check("script added to deck browser", "aic-deck-tools" in w1.body)
w2 = WC(); da._inject(w2, object()); check("script not added elsewhere", w2.body == "")
check("foreign message passes through", da._on_js_message((False, None), "opts:1", object.__new__(DeckBrowser)) == (False, None))
check("the bar's question is answered on the deck list: no AI connected here", da._on_js_message(
      (False, None), da.AI_QUERY, object.__new__(DeckBrowser)) == (True, ""))
check("... and not from other pages", da._on_js_message((False, None), da.AI_QUERY, object()) == (False, None))
check("our message from other page ignored", da._on_js_message((False, None), "aiconnector:deck:suspend:1", object()) == (False, None))


# a click on the deck list, end to end: the change runs as an undoable CollectionOp and the note says what happened
import aqt, aqt.operations, aqt.utils
notes = []
class FakeOp:
    def __init__(self, parent, op): self.op = op
    def success(self, f): self.f = f; return self
    def run_in_background(self): self.f(self.op(col))
saved = (getattr(aqt, "mw", None), aqt.utils.tooltip, aqt.operations.CollectionOp)
aqt.mw = types.SimpleNamespace(col=col)
aqt.utils.tooltip = lambda text, *a, **k: notes.append((text, k.get("period")))
aqt.operations.CollectionOp = FakeOp
html_deck = col.decks.id("Med::A<b>B")
h = add(html_deck, "h")
DB = object.__new__(DeckBrowser)
click = lambda action, did: (notes.clear(), da._on_js_message((False, None), f"aiconnector:deck:{action}:{did}", DB))[1]
check("suspend click: handled, card suspended, note counts it and says how to undo (deck name escaped)",
      click("suspend", html_deck) == (True, None) and queue(h) == -1
      and notes == [("Suspended 1 card in Med::A&lt;b&gt;B. Edit > Undo puts it back.", 4000)])
check("suspend click again: the note says there was nothing to suspend",
      click("suspend", html_deck) == (True, None) and notes == [("No cards to suspend in Med::A&lt;b&gt;B.", 4000)])
check("new-cards toggle on an all-suspended deck unsuspends and says 'new card'",
      click("new", html_deck) == (True, None) and queue(h) == 0
      and notes == [("Unsuspended 1 new card in Med::A&lt;b&gt;B. Edit > Undo puts it back.", 4000)])
check("send click while not connected: nothing sent, the note names AIConnector > Connect to AI...",
      click("send", html_deck) == (True, None) and notes == [(da.NOT_CONNECTED, 6000)])
check("click on a deck that's gone: says so", click("suspend", 987654321) == (True, None)
      and notes == [("That deck no longer exists.", None)])
aqt.mw, aqt.utils.tooltip, aqt.operations.CollectionOp = saved

# the README documents the buttons (they're easy to miss: they only appear on hover), with the symbols they show
readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
section = readme.split("## Deck list buttons", 1)[1].split("\n## ", 1)[0] if "## Deck list buttons" in readme else ""
check("README has a Deck list buttons section, linked from the overview",
      bool(section) and "(#deck-list-buttons)" in readme.split("## Install", 1)[0])
check("README shows each button's symbol", all(f"**{sym}**" in section for _a, sym, _t in da.buttons()))
check("README says the sort button is only there while connected", "only while Anki is connected" in section)
check("README says buried cards are left alone and Undo works", "Buried cards are left alone" in section
      and "Edit > Undo" in section)

col.close()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
