# SapBERT matching service

The cloud half of AnkiConnector's SapBERT matching (tools `anking_sapbert_match` / `anking_sapbert_status`, add-on
side in `sapbert_client.py`). The add-on sends each of the user's cards with a shortlist of AnKing notes from the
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

Not part of the add-on: `build.py` / `scripts/package.py` only pack top-level files and `anking_bundle/`.

## Test it locally (no Cloudflare)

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

Scores: `MIN_SCORE = 0.60` in `sapbert_client.py` is a provisional cutoff, to tune on real decks.

## How it's wired

```
add-on --(its relay secret)--> relay /u/<id>/agent/sapbert/match --(SAPBERT_KEY)--> Worker (worker/index.js)
       --> container (app.py + model + AnKing index), sleeps after 10 min idle
```

- The add-on uses the relay when its config says `"sapbert_url": "relay"`; it signs in with the same relay address
  and secret it uses for remote access (made on first use if needed). It never holds `SAPBERT_KEY`.
- The relay checks the add-on's secret, allows 400 requests (~40,000 cards) per install per day, and adds
  `SAPBERT_KEY`. With `SAPBERT_URL` unset it answers "isn't switched on yet", so the relay keeps working on the free
  plan before SapBERT is live.
- The Worker refuses anything without `SAPBERT_KEY` before waking the container. Nothing logs request bodies.
- Tested locally end to end (`wrangler dev` for the relay and for this Worker + container): `tests/test_sapbert_relay.py`.

## Go live (once)

1. **Cloudflare plan:** switch the account that runs the relay to **Workers Paid** (Containers need it). Check the
   current Containers pricing on Cloudflare's site; the service runs one `standard-2` instance (1 vCPU, 6 GiB) that
   sleeps after 10 idle minutes (`wrangler.toml`, `worker/index.js`).
2. **API token:** the relay's `CLOUDFLARE_API_TOKEN` must also be allowed to manage Containers. If the deploy says a
   permission is missing, edit the token in Cloudflare and add the Containers permission.
3. **Key:** add a repository secret `SAPBERT_KEY`: a long random string, for example the output of
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
4. **AnKing index:** `anking_index.npz` must be on the private branch `sapbert-index` (the workflow's input). The
   `update-anking-index` skill builds it.
5. **Deploy the service:** Actions > **Deploy SapBERT** > Run workflow. It builds the image, deploys, and checks the
   live service (key required, index loaded, a known card matches). The run summary shows the service address.
6. **Point the relay at it:** Settings > Secrets and variables > Actions > **Variables**: `SAPBERT_URL` = that
   address. Then run **Deploy relay** (from `main`, after this branch is merged, since it changes the live relay
   for everyone).
7. **Switch it on in the add-on:** set `"sapbert_url": "relay"` in `config.json` for the next release. Users then
   just ask ChatGPT or Claude to "find the AnKing cards that match my deck"; nothing to set up.

To switch SapBERT off again: delete the `SAPBERT_URL` variable and run Deploy relay (the add-on then says it isn't
switched on), or delete the `aiconnector-sapbert` Worker in Cloudflare to stop all container costs.
