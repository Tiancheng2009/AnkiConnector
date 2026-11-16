"""Read the AnKing notes out of a COPY of an Anki collection, for build_index.py. Read-only: opens the file with
SQLite's read-only mode and never writes to it. Needs only Python (no Anki, no add-on).

    python export_anking_notes.py COLLECTION_COPY.anki2 anking_notes.json ["AnKing Step Deck"]

Writes [[note id, first field (the Text field, HTML as stored)], ...] for every note with a card in the AnKing deck or
any of its subdecks. The deck name defaults to the names AnKing downloads as (AnKing Step Deck, AnKingMed, AnKing).
"""
import json
import sqlite3
import sys

DEFAULT_NAMES = ("AnKing Step Deck", "AnKingMed", "AnKing")


def _unicase(a: str, b: str) -> int:  # Anki's own collation for deck names; plain SQLite doesn't have it
    a, b = a.casefold(), b.casefold()
    return (a > b) - (a < b)


def export(collection: str, out: str, names: tuple = DEFAULT_NAMES) -> int:
    db = sqlite3.connect(f"file:{collection}?mode=ro", uri=True)
    db.create_collation("unicase", _unicase)
    decks = db.execute("select id, name from decks").fetchall()
    wanted = {n.casefold() for n in names}
    # Deck names are stored with \x1f between levels ("AnKing Step Deck\x1fCardio").
    ids = [did for did, name in decks if name.split("\x1f", 1)[0].strip().casefold() in wanted]
    if not ids:
        sys.exit(f"No AnKing deck found (looked for {', '.join(names)}). Top-level decks: "
                 + ", ".join(sorted({n.split(chr(31))[0] for _, n in decks})))
    marks = ",".join("?" * len(ids))
    rows = db.execute(f"select id, flds from notes where id in (select nid from cards where did in ({marks}) "
                      f"or odid in ({marks})) order by id", ids + ids).fetchall()
    notes = [[int(nid), flds.split("\x1f", 1)[0]] for nid, flds in rows]
    with open(out, "w", encoding="utf-8") as f:
        json.dump(notes, f, ensure_ascii=False)
    db.close()
    print(f"wrote {len(notes)} AnKing notes from {len(ids)} deck(s) to {out}")
    return len(notes)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    export(sys.argv[1], sys.argv[2], tuple(sys.argv[3:]) or DEFAULT_NAMES)
