# SapBERT matching service

The cloud half of AnkiConnector's SapBERT matching (tools `anking_sapbert_match` / `anking_sapbert_status`, add-on
side in `sapbert_client.py`). The add-on sends each of the user's cards with a shortlist of AnKing notes from the
offline finder; this service embeds them with SapBERT (int8 ONNX, ~110 MB) and returns each card's shortlist ranked
by cosine similarity. It stores and logs nothing.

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

Measured (2 CPUs, 2 GB): starts in ~1.5 s, ~650 MB RAM, ~75 texts/s (200 cards x 20 candidates in ~30 s).

Scores: `MIN_SCORE = 0.60` in `sapbert_client.py` is a provisional cutoff, to tune on real decks.
