# sapbert-index (data only; never merge into main)

`anking_index.npz`: SapBERT vectors of every AnKing note, read by `.github/workflows/deploy-sapbert.yml` on the
SapBERT branch. Contents: note ids, float16 vectors (768 per note) and a version name. No card text.

- Current: AnKing Step 1 v12, 28,657 notes (5 image-only notes left out), built 2026-11-16.
- To update for a new AnKing version, ask Claude to "update the AnKing index" (`.claude/skills/update-anking-index`
  on the SapBERT branch), then replace this file in one new commit here.
