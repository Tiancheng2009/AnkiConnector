"""Find matching AnKing cards: an AnKing note already in the subdeck it would move to is hidden (or, with the Advanced
option, greyed out and disabled). This checks which notes count as "already there", against a real collection (needs
`pip install anki`). Run from the repo root."""
import importlib.util, os, sys, tempfile, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.anking_finder", os.path.join(ROOT, "anking_finder.py"))
af = importlib.util.module_from_spec(spec); sys.modules[spec.name] = af
try:
    spec.loader.exec_module(af)
except ImportError as e:
    print(f"SKIP: {e}"); sys.exit(0)
from anki.collection import Collection

col = Collection(os.path.join(tempfile.mkdtemp(), "c.anki2"))
basic = col.models.by_name("Basic")
top = col.decks.id("AnKing Step Deck"); col.decks.id("AnKing Step Deck::Mine"); other = col.decks.id("AnKing Step Deck::Other")
def add(deck, front):
    n = col.new_note(basic); n["Front"] = front; n["Back"] = "b"; col.add_note(n, deck); return n.id
master, elsewhere = add(top, "m"), add(other, "o")
there = add(col.decks.id("AnKing Step Deck::Mine"), "t")
got = af.notes_in_target(col, "Mine", ["AnKing Step Deck"], [master, elsewhere, there])
ok = got == {there}
print(("PASS" if ok else "FAIL") + " only the note already in AnKing Step Deck::Mine counts as in the target")
ok2 = af.notes_in_target(col, "mine", ["AnKing Step Deck"], [there]) == {there}
print(("PASS" if ok2 else "FAIL") + " deck name letter case is ignored")
ok3 = af.notes_in_target(col, "Mine", ["AnKing Step Deck"], []) == set()
print(("PASS" if ok3 else "FAIL") + " no notes, none in the target")
sys.exit(0 if ok and ok2 and ok3 else 1)
