"""Merge saved AnkiConnector sql_query results (pages of [note id, first field] rows) into anking_notes.json for
build_index.py. Used when the AnKing notes are read from a running Anki through the AnkiConnector MCP tools, where
each page of the query lands in its own file.

    python merge_sql_pages.py anking_notes.json PAGE_FILE [PAGE_FILE ...]

Each PAGE_FILE holds a sql_query result: {"row_count": n, "rows": [[note id, text], ...]}. Duplicate ids are kept
once. Prints the count and the last note id (the next page starts after it).
"""
import json
import sys


def merge(out: str, pages: list[str]) -> None:
    notes: dict[int, str] = {}
    for path in pages:
        data = json.load(open(path, encoding="utf-8"))
        rows = data["rows"] if isinstance(data, dict) else data
        for nid, text in rows:
            notes[int(nid)] = text
    merged = sorted(notes.items())
    with open(out, "w", encoding="utf-8") as f:
        json.dump([[n, t] for n, t in merged], f, ensure_ascii=False)
    print(f"{len(merged)} notes in {out}; last note id {merged[-1][0] if merged else None}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    merge(sys.argv[1], sys.argv[2:])
