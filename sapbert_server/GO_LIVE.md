# SapBERT: going live, step by step

Before you start: switch the Cloudflare account that runs the relay to **Workers Paid** (dash.cloudflare.com >
Workers & Pages > Plans). Containers don't run on the free plan. Check the current Containers pricing there too.

Order matters: GitHub only shows the **Run workflow** button for workflows that are already on `main`, so the
SapBERT branch is merged first (users see no change at that point), then the service is deployed, then the relay is
pointed at it, and only then does the add-on switch it on.

## Step 1. The key (`SAPBERT_KEY`)

The key is a password shared only by the relay and the SapBERT service. Users and the add-on never see it.

1. Make a random string of at least 32 characters (48+ is better), letters and digits. Either:
   - with Python: `python -c "import secrets; print(secrets.token_urlsafe(48))"`, or
   - with a password manager's generator (64 characters, letters and digits).
2. On GitHub, open the repository > **Settings** > **Secrets and variables** > **Actions** > tab **Secrets** >
   **New repository secret**.
3. **Name:** `SAPBERT_KEY`. **Secret:** paste the string. Click **Add secret**.
4. You don't need to keep a copy anywhere. If it's ever lost or leaked, make a new one here and run step 3 and
   step 4 again (both deploys pick up the new key).

**Cloudflare token.** Both deploys use the same `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` secrets as the
relay. The relay's token was made from the "Edit Cloudflare Workers" template; deploying a container also pushes an
image to Cloudflare's registry, which that template may not cover. Only if step 3 fails with a permission or
authentication error: in Cloudflare, profile icon > **My Profile** > **API Tokens** > that token > **Edit**, add the
**Containers** permission with **Edit** access for your account (Cloudflare's wording may differ slightly; look for
"Containers"), **Continue to summary** > **Update token**. The token's value stays the same, so GitHub needs no
change.

## Step 2. Merge the SapBERT branch into `main`

Ask Claude: "merge the SapBERT branch into main" (it needs your OK to push to `main`), or open a pull request from
`SapBERT` into `main` on GitHub and merge it.

What happens: the daily tests run on `main`; **Deploy relay** runs by itself (the relay code changed) and redeploys
the relay with SapBERT **off**, so everything works as before. Check that run is green (Actions > Deploy relay).
Its log says `SapBERT matching: off (...)`. Users see nothing new: the add-on's `sapbert_url` is still empty.

Do NOT merge the `sapbert-index` branch. It's data only and stays separate.

## Step 3. Deploy the SapBERT service

1. GitHub > **Actions** > **Deploy SapBERT** (left list) > **Run workflow** (right).
2. **Use workflow from:** `main`. **Branch holding anking_index.npz:** leave `sapbert-index`. Click **Run workflow**.
3. Wait. The first run takes roughly 15 to 30 minutes: it builds the image (downloads PyTorch and SapBERT, exports
   the model), uploads it to Cloudflare and waits for the container to start.
4. When it's green, open the run. The **summary** shows the service address, like
   `https://aiconnector-sapbert.<your-subdomain>.workers.dev`. Copy it.

The run checks the live service itself: without the key it must refuse, with the key it must report the AnKing
index, and "How is cystic fibrosis inherited?" must match its AnKing card above 0.85.

If it fails, open the red step:
- "Add these repository secrets first": add the named secret (step 1).
- A permission or authentication error from wrangler: the token needs Containers access (step 1, Cloudflare token).
- An error about the plan or about Containers not being enabled: the account isn't on Workers Paid yet.
- "The service didn't come up within 10 minutes": a first rollout can be slow. Click **Re-run jobs**.
- "Get the AnKing index" fails: the `sapbert-index` branch or its `anking_index.npz` is missing. Ask Claude to
  "update the AnKing index".

## Step 4. Point the relay at the service

1. GitHub > **Settings** > **Secrets and variables** > **Actions** > tab **Variables** > **New repository variable**.
2. **Name:** `SAPBERT_URL`. **Value:** the address from step 3, with no `/` at the end. Click **Add variable**.
3. **Actions** > **Deploy relay** > **Run workflow** > from `main` > **Run workflow**.
4. In the run's **Deploy to Cloudflare** step the log must say `SapBERT matching: on (https://aiconnector-sapbert...)`.
   The run then tests the live relay end to end (the same test as always), which must stay green.

From now on, every relay deploy keeps SapBERT on, because the variable and secret stay set.

## Step 5. Switch it on in the add-on

**Try it yourself first (no release needed):**
1. In Anki: **Tools** > **Add-ons** > select **AI Assistant Connector** > **Config**.
2. Change `"sapbert_url": ""` to `"sapbert_url": "relay"` and click **OK**. `relay_url` must still be your relay's
   address (it already is).
3. In Claude or ChatGPT, start a new chat (so it reloads Anki's tools) and ask: "Use SapBERT to find the AnKing
   cards that match my SFoM Exam 1 deck." The first run after a quiet spell takes up to a minute (the container
   wakes up); then a ~2,400-card deck takes about a minute on this service size.
4. It should report each card's best AnKing notes with scores, about 690 strong matches (0.80 or higher) for SFoM
   Exam 1, as in the local test. It only reads: no AnKing card is changed.

If the chat says "SapBERT matching isn't switched on for this relay yet", step 4 isn't done (or the relay deploy
didn't pick up the variable). "Couldn't reach the SapBERT service" means no internet or the service is down: check
the last Deploy SapBERT run, or run it again.

**Then for everyone:** ask Claude to "set sapbert_url to relay in config.json and release a new version". That
means setting it in `config.json`, adding a CHANGELOG entry, `python scripts/package.py --set-version <next
version>`, and pushing to `main`; the **Release** workflow tests and publishes it. Users who update get SapBERT
matching with nothing to set up.

## Turning it off or controlling cost

- Pause SapBERT for everyone: delete the `SAPBERT_URL` variable and run **Deploy relay**. The add-on then says it
  isn't switched on; nothing else changes.
- Stop all container cost: Cloudflare > Workers & Pages > `aiconnector-sapbert` > Settings > **Delete**.
- The container sleeps after 10 idle minutes (`worker/index.js`, `sleepAfter`). The size is `standard-2`
  (`wrangler.toml`, `instance_type`): `standard-3` is about twice as fast and costs more.
- Each install can make 400 requests a day (about 40,000 cards): `SAPBERT_PER_DAY` in `relay/src/index.js`.
