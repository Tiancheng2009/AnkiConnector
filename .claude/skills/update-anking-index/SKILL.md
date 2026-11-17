---
name: update-anking-index
description: Rebuild the SapBERT AnKing index (sapbert_server/index/anking_index.npz) for a new AnKing version, check it, and get it ready to deploy. Use when the user says AnKing released a new version, asks to update/regenerate/rebuild the AnKing index or SapBERT vectors, or runs /update-anking-index.
---

# Update the SapBERT AnKing index for a new AnKing version

The SapBERT service (`sapbert_server/`) holds SapBERT vectors of every AnKing note, so each user card is compared with
all of AnKing. Those vectors are built once per AnKing version from the user's own copy of the AnKing deck. This file
says how to rebuild them. Read `sapbert_server/README.md` for the background.

## Rules (from the user; never break these)

- **Never change AnKing cards.** AnKing is gold-standard study material: don't edit, reword, move, tag, suspend or
  delete any AnKing note or card. Everything here only READS the collection. With the AnkiConnector tools, use only
  `list_decks`, `count`, `search_notes`, `get_notes` and read-only `sql_query` SELECTs; never a writing tool.
- **Don't treat the subdecks under the AnKing deck (e.g. `AnKing Step Deck::SFoM Exam 1`) as answers.** They were made
  by an older keyword matcher and are poorly made. The AnKing notes inside them are still real AnKing notes and DO
  belong in the index.
- Don't commit AnKing text or the index file to git (`sapbert_server/.gitignore` keeps `index/*.npz` and `model/` out).
  Keep exported AnKing text in the scratchpad, never in the repository.
- Push to the branch CLAUDE.md names (`SapBERT` for this feature, unless the user says otherwise).

## What you need

- The user's Anki collection with the NEW AnKing deck imported (top-level deck `AnKing Step Deck`, `AnKingMed` or
  `AnKing`; subdecks included automatically).
- Network access to `huggingface.co` and its file hosts (in Claude Code on the web: the environment named
  "AnkiConnector" already allows them; switch to it with `switch_environment` if this session can't reach them).
- About 3 GB of disk and 10 minutes.

## Steps

### 1. Ask which version, and confirm the AnKing deck is updated

Ask the user for the version name (e.g. "AnKing Step 1 v13"); it is stored in the index and shown by the service.
Then find the AnKing deck and count its notes (read-only):

```sql
select count(distinct nid) from cards where coalesce(nullif(odid,0), did) in
  (select id from decks where name = ? or name like ?)
-- args: ["AnKing Step Deck", "AnKing Step Deck\u001f%"]   (\u001f separates deck levels)
```

The v12 index held 28,657 notes with text (28,662 in the deck; 5 image-only). A very different count means the wrong
deck or an incomplete import: ask the user before going on.

### 2. Export the AnKing notes (first field = the Text field) to `anking_notes.json` in the scratchpad

Pick ONE way:

**A. From the running Anki, through the AnkiConnector tools** (Claude Code on the web, or any session with the
`mcp__AnkiConnector__*` tools). Page through with `sql_query` (`limit: 0`), 2,500 notes a page (one page is
~0.5 MB; the tool returns at most 800,000 characters, and big results are saved to a file you can process with
scripts without reading them into context):

```sql
select n.id, substr(n.flds, 1, instr(n.flds || char(31), char(31)) - 1) from notes n
where n.id in (select nid from cards where coalesce(nullif(odid,0), did) in
  (select id from decks where name = ? or name like ?))
  and n.id > ? order by n.id limit 2500
-- args: ["AnKing Step Deck", "AnKing Step Deck\u001f%", <last note id of the previous page, 0 for the first>]
```

Each result tells you its file path. After every page, merge all pages so far and read the last id:

```bash
python sapbert_server/merge_sql_pages.py <scratchpad>/anking_notes.json <page file 1> <page file 2> ...
```

Stop when a page returns fewer than 2,500 rows. If a call times out, retry it with a smaller limit. Check the
merged count equals the count from step 1.

**B. From a copy of the collection file** (when the collection file is on this machine). Close Anki first (or
copy the file while Anki is closed), then:

```bash
python sapbert_server/export_anking_notes.py <copy of collection.anki2> <scratchpad>/anking_notes.json
```

It opens the copy read-only. Collection locations: Windows `%APPDATA%\Anki2\<profile>\collection.anki2`,
macOS `~/Library/Application Support/Anki2/<profile>/collection.anki2`, Linux
`~/.local/share/Anki2/<profile>/collection.anki2`.

### 3. Get the SapBERT model (int8 ONNX)

Skip if `<scratchpad>/model/sapbert.onnx` already exists.

```bash
python3 -m venv <scratchpad>/venv
<scratchpad>/venv/bin/pip install torch transformers onnx onnxruntime tokenizers numpy safetensors
```

(PyTorch's own download site may be blocked; plain PyPI works but is bigger. That's fine for a one-time build.)
If `transformers` can't download from Hugging Face but `curl` can, download the files with curl into a folder and
point `SAPBERT_SOURCE` at it:

```bash
mkdir -p <scratchpad>/hf && cd <scratchpad>/hf && for f in config.json model.safetensors tokenizer_config.json special_tokens_map.json vocab.txt; do curl -sSL -o $f https://huggingface.co/cambridgeltl/SapBERT-from-PubMedBERT-fulltext/resolve/main/$f; done
```

```bash
cd <scratchpad> && SAPBERT_SOURCE=<scratchpad>/hf <scratchpad>/venv/bin/python <repo>/sapbert_server/export_onnx.py model
```

Expect `model/sapbert.onnx` (~110 MB) and `model/tokenizer.json`.

### 4. Build the index

```bash
cd <scratchpad> && venv/bin/python <repo>/sapbert_server/build_index.py model anking_notes.json <repo>/sapbert_server/index/anking_index.npz "AnKing Step 1 v13"
```

~2.5 minutes on 4 CPUs for ~28,000 notes; ~44 MB. It prints how many image-only notes it left out.

### 5. Check it

1. Tests (both must pass):
   ```bash
   SAPBERT_MODEL_DIR=<scratchpad>/model <scratchpad>/venv/bin/python tests/test_sapbert.py
   ```
   and, with Anki's Python packages (`pip install anki aqt numpy`; on Linux also `libegl1`), against a running
   service with the new index (step 6's container): `SAPBERT_URL=http://localhost:8080 SAPBERT_KEY=testkey python tests/test_sapbert_anki.py`.
2. Spot check with real cards: run one of the user's decks (e.g. `SFoM Exam 1`) through the service the same way as
   `sapbert_client.run` does, and look at ~10 of the strongest and ~10 of the 0.75-0.85 matches. Reference for v12:
   SFoM Exam 1 (2,400 notes) 692 strong (>= 0.80), SFoM Exam 2 (2,098) 498, IIH EXAM 1 (2,320) 341; scores >= 0.85
   were nearly always the same fact. Big drops mean something went wrong (wrong field, truncated text, wrong deck).
3. Note ids: AnKing keeps note ids for unchanged notes, so most ids should match the old index. Compare with
   `numpy.load(old)["ids"]` if the old file is still around, and tell the user how many notes were added/removed.

### 6. Run it locally (optional) and get it deployed

```bash
docker build -t sapbert sapbert_server && docker run --rm -p 8080:8080 -e SAPBERT_KEY=testkey sapbert
curl -s localhost:8080/health   # "anking_notes" must be the new count
```

The Docker image picks up `sapbert_server/index/anking_index.npz` from the build folder. To deploy, follow the
deploy instructions in `sapbert_server/README.md` (how the index reaches the deployed server is described there once
the Cloudflare deploy is set up). Until then, leave the file in `sapbert_server/index/` and tell the user it is ready.

### 7. Tell the user

Say: the version, how many AnKing notes are in the index (and how many image-only ones were left out), what changed
from the old index, the test results, the spot-check findings, and that no AnKing card was changed.

## Also worth knowing

- The keyword finder's index (`anking_bundle/anking_index.bin.gz`, "Find matching AnKing cards") is a separate,
  v12-only file from another project; this skill doesn't update it. SapBERT matching works without it except for the
  system labels (Cardio, Renal, ...), which new notes get as "Unassigned" until that bundle is updated too.
- The match cutoff (`MIN_SCORE = 0.80` in `sapbert_client.py`) was set by hand-judging matches on v12; re-check it if
  the spot check looks different.
