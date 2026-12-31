# AIConnector relay

A small Cloudflare Worker that gives each Anki install a stable public address, so regular ChatGPT and Claude
chats can reach it. It only passes messages along: sign-in, approvals and every Anki action happen in the add-on.

## Deploy (once, about 10 minutes, all in the browser)

GitHub deploys the relay for you (`.github/workflows/deploy-relay.yml`), so you don't need to install anything.

1. **Cloudflare:** sign in at https://dash.cloudflare.com and open **Workers & Pages** once, so Cloudflare sets up
   your free `workers.dev` address.
2. **Make an API token:** click your profile icon > **My Profile** > **API Tokens** > **Create Token**, choose the
   **Edit Cloudflare Workers** template, pick your account, then **Continue to summary** > **Create Token**. Copy
   the token (Cloudflare shows it only once).
3. **Find your Account ID:** on the **Workers & Pages** page it's shown on the right ("Account ID"). Copy it.
4. **Give both to GitHub:** in this repository, **Settings > Secrets and variables > Actions > New repository
   secret**. Add `CLOUDFLARE_API_TOKEN` (the token) and `CLOUDFLARE_ACCOUNT_ID` (the ID). GitHub keeps them hidden.
5. **Deploy:** **Actions > Deploy relay > Run workflow**. The run's summary shows your relay's address, for example
   `https://aiconnector-relay.<your-subdomain>.workers.dev`.
6. Put that address in the add-on's `config.json` as `"relay_url"` and publish a new version.

After that, any change to `relay/` on `main` redeploys automatically.

**From your own computer instead:** install Node.js (https://nodejs.org), then in this folder run
`npx wrangler@4 login` and `npx wrangler@4 deploy`.

The free plan includes Workers and the Durable Objects this uses (100,000 requests a day at the time of writing;
check Cloudflare's pricing page). An idle connection costs almost nothing: the add-on's connection hibernates
(no charge for waiting) and its once-a-minute ping is answered by Cloudflare without waking the relay (billed at
1/20th of a request). Each tool call from ChatGPT or Claude costs about one request, so the free plan covers
roughly 90,000 tool calls a day. Beyond that, Cloudflare's $5/month Workers Paid plan includes millions. Request logs are off (`[observability] enabled = false` in `wrangler.toml`).

## Your responsibilities as the operator

- Every user's card text passes through your relay on its way to OpenAI or Anthropic. The relay doesn't store it,
  but it runs on your Cloudflare account, so keep that account secure (use two-factor sign-in).
- Don't add logging of request bodies.
- If you stop running the relay, remote access stops working for everyone; the Claude desktop extension keeps
  working.

## Test locally

```
npx wrangler@4 dev --port 8787
```

Then from the repo root: `RELAY_URL=http://127.0.0.1:8787 python tests/test_remote.py`.

## Test on Cloudflare without touching production

**Actions > Preview relay > Run workflow** (pick the branch to try). It runs the local test first, then puts the relay
up as a Cloudflare Preview: its own address and its own empty Durable Objects, so real users' addresses are never
used. It runs the end-to-end test there, including a 23 MB image (you can change the size), then deletes the Preview.
It uses the same two secrets as **Deploy relay**. A Preview's requests count toward your Cloudflare usage like
production's; one run is a few hundred requests. Its settings are the `[previews]` block in `wrangler.toml`.
