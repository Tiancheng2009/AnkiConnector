# SapBERT: going live, step by step

Before you start: switch the Cloudflare account that runs the relay to **Workers Paid** (dash.cloudflare.com >
Workers & Pages > Plans). Containers don't run on the free plan. Check the current Containers pricing there too.

Order matters: GitHub only shows the **Run workflow** button for workflows that are already on `main`, so the
SapBERT branch is merged first (users see no change at that point), then the service is deployed and switched on in
the relay by one workflow, and only then does the add-on switch it on.

## Step 1. Merge the SapBERT branch into `main`

Ask Claude: "merge the SapBERT branch into main" (it needs your OK to push to `main`), or merge a pull request from
`SapBERT` into `main` on GitHub. **Deploy relay** then runs by itself and redeploys the relay with SapBERT still
**off**; check it's green. Do NOT merge the `sapbert-index` branch: it's data only.

## Step 2. Deploy SapBERT (also switches it on in the relay)

1. GitHub > **Actions** > **Deploy SapBERT** > **Run workflow**, from `main`, index branch `sapbert-index`.
   (Claude can start it too, with the GitHub tools.)
2. It takes roughly 15 to 30 minutes the first time. It:
   - makes a new random key, stored only on Cloudflare (nothing to add in GitHub settings);
   - builds the image (PyTorch + SapBERT + the AnKing index), deploys it and checks the live service: refuses
     without the key, reports the index, and matches a known card above 0.85;
   - stores the service address and key as the relay's secrets (`SAPBERT_URL`, `SAPBERT_KEY`; relay deploys keep
     them), then registers a test install and matches a card through the relay.
3. Green = SapBERT is live for any add-on with `"sapbert_url": "relay"`. Running it again later rotates the key.

If it fails, open the red step:
- A permission or authentication error from wrangler: the relay's Cloudflare token isn't allowed to manage
  Containers. In Cloudflare: profile icon > **My Profile** > **API Tokens** > that token > **Edit** > add the
  **Containers** permission (Edit) for your account > **Continue to summary** > **Update token**. Then re-run.
- An error about the plan or Containers not being enabled: the account isn't on Workers Paid yet.
- "The service didn't come up within a few minutes" or "The relay didn't pass SapBERT requests through": a first
  rollout can be slow. Click **Re-run jobs**.
- "Get the AnKing index" fails: the `sapbert-index` branch or its file is missing. Ask Claude to "update the
  AnKing index".

## Step 3. Switch it on in the add-on

**Try it yourself first (no release needed):**
1. In Anki: **Tools** > **Add-ons** > select **AIConnector** > **Config**.
2. Change `"sapbert_url": ""` to `"sapbert_url": "relay"` and click **OK**. `relay_url` must still be your relay's
   address (it already is).
3. Open **AIConnector > Find matching AnKing cards...**, pick a deck and click **Find matches**. The banner says
   **Online: SapBERT in the cloud**. The first search after a quiet spell takes a little longer (the container
   wakes up); then a ~2,400-card deck takes about a minute on this service size.
4. Expect about 690 strong matches (0.80 or higher) for SFoM Exam 1, as in the local test. Finding matches only
   reads: no AnKing card is changed unless you click Move to subdeck.

If the amber banner says "SapBERT matching isn't switched on for this relay yet", step 2 didn't finish. "Couldn't reach the SapBERT service" means no internet or the service is down: check
the last Deploy SapBERT run, or run it again.

**Then for everyone:** ask Claude to "set sapbert_url to relay in config.json and release a new version". That
means setting it in `config.json`, adding a CHANGELOG entry, `python scripts/package.py --set-version <next
version>`, and pushing to `main`; the **Release** workflow tests and publishes it. Users who update get SapBERT
matching with nothing to set up.

## Turning it off or controlling cost

- Pause SapBERT for everyone: Cloudflare > Workers & Pages > `aiconnector-relay` > Settings > Variables and Secrets
  > delete `SAPBERT_URL`. The add-on then says it isn't switched on; nothing else changes. Run Deploy SapBERT to
  switch it back on.
- Stop all container cost: Cloudflare > Workers & Pages > `aiconnector-sapbert` > Settings > **Delete**.
- The container sleeps after 10 idle minutes (`worker/index.js`, `sleepAfter`). The size is `standard-2`
  (`wrangler.toml`, `instance_type`): `standard-3` is about twice as fast and costs more.
- **Sharing it with classmates:** each AnkiWeb account can match **400 different notes a day** (UTC), and each install
  the same, so made-up accounts don't get around it. A note counts once a day however often it's matched. Change it
  with `SAPBERT_NOTES_PER_DAY` in `relay/wrangler.toml`; `SAPBERT_DAILY_POOL` (default `"0"`, off) caps the notes of
  everyone together per day, which bounds the cost. Then redeploy the relay. The Find window shows what's left. A
  backstop of 400 requests per install per day (`SAPBERT_PER_DAY` in `relay/src/index.js`) still applies (a PDF
  counts as 5).

## Switching on the reranker (match chance with MedCPT)

The add-on's match chance is best with the service's MedCPT reranker (see `README.md`). A service deployed before it
answers rerank requests with 409; the add-on then uses a SapBERT-only match chance and the results line says "Not
checked with MedCPT". To switch it on, run **Actions** > **Deploy SapBERT** > **Run workflow** again, from the branch
that has the reranker (`main` once it's merged). The image build exports MedCPT too (a few minutes longer), and the
check step now also confirms the reranker answers. Nothing changes in the add-on or the relay. Matching takes longer
with it (~0.2 s per card on `standard-2`; `standard-3` halves that).
