# SapBERT matching service

The cloud half of AnkiConnector's SapBERT matching, used only by the **Find matching AnKing cards** window
(`anking_finder.py`, client in `sapbert_client.py`). It is deliberately not an MCP tool: ChatGPT and Claude can't
use it. The add-on sends each of the user's cards with a shortlist of AnKing notes from the
offline finder; this service embeds them with SapBERT (int8 ONNX, ~110 MB) and returns each card's shortlist ranked
by cosine similarity. It stores and logs nothing.

**Whole-AnKing mode (recommended):** with `index/anking_index.npz` in the image, the service holds SapBERT vectors of
every AnKing note (note ids + float16 vectors, ~44 MB, no text) and the add-on sends only the user's cards. Each card
is compared with all of AnKing: ~6x less work per request and more matches than the shortlist (see below). Build it
once, and again for a new AnKing version:

```bash
python sapbert_server/build_index.py <model dir> anking_notes.json sapbert_server/index/anking_index.npz "AnKing Step 1 v12"
```

`anking_notes.json` is `[[note id, first field], ...]` read from an AnKing deck (`export_anking_notes.py` reads it
from a copy of a collection; `merge_sql_pages.py` merges pages read through the AnkiConnector tools). The index is
not in git. **For a new AnKing version, ask Claude to "update the AnKing index"** (or `/update-anking-index`): the
steps are in `.claude/skills/update-anking-index/SKILL.md`.

**Reranker (MedCPT cross-encoder):** the image also holds NCBI's MedCPT cross-encoder (int8 ONNX, ~110 MB, exported
by `export_onnx.py --medcpt`). After the search, the add-on sends each card with the AnKing text of its top 10 matches
(from the user's own AnKing deck; still nothing is stored) as `{"rerank": "medcpt", ...}`, and the service scores
each pair by reading both cards together. The add-on turns SapBERT's and MedCPT's scores into a match chance
(`sapbert_client.match_chance`); see `sapbert_client.py` for the evidence. A service without the reranker answers 409
and the add-on uses a SapBERT-only match chance. Speed: ~55 pairs/s per vCPU, so ~0.2 s per card on the 1-vCPU
matching container (a 100-card session deck: ~20 s; a 2,400-card deck: several minutes; 2 vCPUs halve that).

**Lecture PDFs never come here.** For **Filter AnKing subdeck by lectures** the add-on reads each PDF on the user's
computer (`anking_pdf.py`: PDF.js for the text, Tesseract OCR for the text in pictures) and sends only passages of
text. (An earlier version read PDFs here with Docling, in a second container that needed ~2.4 GB and 13 minutes for a
150-page lecture; the deploy retires that container.)

The add-on's scope check also uses the existing `/match` endpoints: SapBERT ranks a BM25 shortlist of PDF passages
per card, and MedCPT (`rerank`) reads each card with its top 10 passages.

Not part of the add-on: `build.py` / `scripts/package.py` only pack top-level files and `anking_bundle/`.

## Test it locally (no Cloudflare): the default

Try every change here first, never on Cloudflare: a deployed container is billed for every second it is awake, and
there is no cheaper "test" deployment (a preview or staging Worker is billed the same). One command builds the image
`wrangler deploy` would build and checks it at the container's size from `wrangler.toml`:

```bash
python scripts/sapbert_local_check.py
```

It checks the key, `/health` (build, MedCPT, threads vs usable CPUs, memory under 80%), that real SapBERT ranks a
reworded fact first, that MedCPT scores the true pair highest, the whole-AnKing search (when
`index/anking_index.npz` is there) and the busy check. `--no-build` reuses the last image; `--keep` leaves it running.
On GitHub the **SapBERT image check** workflow runs it on every push that changes `sapbert_server/`, and **Deploy
SapBERT** runs it before deploying, so an image that fails it never reaches Cloudflare.

To use the image from Anki by hand:

```bash
docker build -t sapbert sapbert_server
docker run --rm -p 8080:8080 -e SAPBERT_KEY=testkey sapbert
```

Then in Anki set the add-on's config `"sapbert_url": "http://localhost:8080"` and `"sapbert_key": "testkey"`, and ask
Claude or ChatGPT: "find the AnKing cards that match my Pharm deck".

Tests: `python tests/test_sapbert.py` (service + client, stand-in model) and `python tests/test_sapbert_anki.py`
(the MCP tools in real Anki). Point either at the real model with `SAPBERT_MODEL_DIR=<exported model>` or the second
at a running container with `SAPBERT_URL=http://localhost:8080 SAPBERT_KEY=testkey`.

Measured on three real decks (6,818 cards; 4 CPUs, 3 GB): starts in ~1.5 s, ~650 MB RAM. Per ~2,300-card deck:
whole-AnKing mode 20-26 s, shortlist mode 112-146 s. Strong matches (>= 0.80): 692 / 498 / 341 whole-AnKing vs
571 / 411 / 254 with the shortlist. Building the index: 2.6 min once.

Scores: matches are kept by match chance (`MIN_SCORE = 0.15` in `sapbert_client.py`), fitted on 368 hand-judged
cards from IIH Exam 2 and SFoM Exams 1-2 (`scripts/fit_match_chance.py`).

## How it's wired

```
add-on --(its relay secret)--> relay /u/<id>/agent/sapbert/match --(SAPBERT_KEY)--> Worker (worker/index.js)
       --> container (Dockerfile: app.py + SapBERT + MedCPT + AnKing index), sleeps after 3 min idle
```

## Cost and size (`wrangler.toml`)

Cloudflare bills memory and disk for every second a container is awake and CPU only while it works; a custom size
needs at least 3 GiB of memory per vCPU.

- **Size.** Matching uses ~650 MB, so it runs on 1 vCPU / 3 GiB: half the memory cost of `standard-2`'s 6 GiB, same
  speed. No PDF reader runs here (PDFs are read on the user's computer).
- **Threads.** The models run on `THREADS` threads (both Dockerfiles: 1, the containers' vCPU). onnxruntime's own
  default counts the host's cores, and extra threads on one vCPU cost ~20% more billed CPU and run slower. `/health`
  reports `cpus` (seen / usable / threads) and the deploy fails if threads exceed usable CPUs. Changing `vcpu` in
  `wrangler.toml` means changing `THREADS` in that container's Dockerfile too.
- **Busy check (80% capacity).** Both windows that use the cloud (Find matching AnKing cards and Filter AnKing
  subdeck by lectures) mark every request of one run with a random `job` id and first ask `{"status": true}`. The
  service counts runs in progress (`CAPACITY_JOBS`, 5 in the Dockerfile; a run idle for 5 minutes stops counting) and
  its memory (`MEMORY_LIMIT_MB`). At 80% (4 runs, or 80% of memory) it refuses *new* runs with
  `503 {"error": "busy", ...}` and the add-on shows a "The cloud is busy right now" banner; runs already going carry
  on. Everyone shares one container (the Worker names it after the key), so if people see the banner
  often, raise `CAPACITY_JOBS` together with the container's size (`vcpu`, `memory_mib`, `THREADS`).
- **Faster instead of cheaper:** matching on 2 vCPUs (`memory_mib = 6144`, `THREADS=2`) is ~2x faster at about the old
  `standard-2` price.

- The add-on uses the relay when its config says `"sapbert_url": "relay"`; it signs in with the same relay address
  and secret it uses for remote access (made on first use if needed). It never holds `SAPBERT_KEY`.
- The relay checks the add-on's secret, allows 400 requests (~40,000 cards) per install per day, and adds
  `SAPBERT_KEY`. Its `SAPBERT_URL` / `SAPBERT_KEY` are Cloudflare secrets set by the Deploy SapBERT workflow (a new
  random key each run, never in GitHub); without them it answers "isn't switched on yet".
- The Worker refuses anything without `SAPBERT_KEY` before waking the container. Nothing logs request bodies.
- Tested locally end to end (`wrangler dev` for the relay and for this Worker + container): `tests/test_sapbert_relay.py`.

## Go live (once)

Step by step: **[GO_LIVE.md](GO_LIVE.md)**. In short: Workers Paid plan, merge this branch into `main` (GitHub only
offers "Run workflow" for workflows on `main`), run **Deploy SapBERT** (deploys and switches it on in the relay),
then `"sapbert_url": "relay"` in the add-on's config.
