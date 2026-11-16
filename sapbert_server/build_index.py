"""Build step: SapBERT vectors of every AnKing note, so the service compares each card with all of AnKing and only has
to embed the user's cards on each request.

    python build_index.py MODEL_DIR anking_notes.json index/anking_index.npz [NAME]

anking_notes.json: [[note id, first field (HTML ok)], ...], read from an AnKing deck. Only note ids and float16
vectors go into the output (~45 MB for AnKing Step 1 v12); no card text.
"""
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app  # noqa: E402


def build(model_dir: str, notes_path: str, out: str, name: str) -> None:
    notes = [(int(n), app.clean(t)) for n, t in json.load(open(notes_path, encoding="utf-8"))]
    skipped = sum(1 for _, t in notes if not t)
    notes = [(n, t) for n, t in notes if t]  # image-only notes have no text to match
    print(f"{len(notes)} notes with text; {skipped} without (image only) left out", flush=True)
    ids = np.array([n for n, _ in notes], dtype=np.int64)
    texts = [t for _, t in notes]
    embed = app.Embedder(model_dir)
    start, vecs = time.time(), []
    for i in range(0, len(texts), 2000):
        vecs.append(embed(texts[i:i + 2000]))
        print(f"{min(i + 2000, len(texts))}/{len(texts)} notes, {time.time() - start:.0f} s", flush=True)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    np.savez(out, ids=ids, vecs=np.concatenate(vecs).astype(np.float16), name=np.array(name))
    print("wrote", out, f"{os.path.getsize(out) / 1e6:.0f} MB")


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else "AnKing Step 1")
