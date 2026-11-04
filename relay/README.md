# AIConnector relay

A small Cloudflare Worker that gives each Anki install a stable public address, so regular ChatGPT and Claude
chats can reach it. It only passes messages along: sign-in, approvals and every Anki action happen in the add-on.

## Deploy (once, about 10 minutes)

1. Create a free Cloudflare account at https://dash.cloudflare.com/sign-up.
2. Install Node.js (https://nodejs.org), then in this folder run:

   ```
   npx wrangler@4 login
   npx wrangler@4 deploy
   ```

   The last line printed is your relay's address, for example
   `https://aiconnector-relay.<your-subdomain>.workers.dev`.
3. Put that address in the add-on's `config.json` as `"relay_url"` and publish a new version. Every install then
   uses your relay.

The free plan includes Workers and the Durable Objects this uses (100,000 requests a day at the time of writing;
check Cloudflare's pricing page). Request logs are off (`[observability] enabled = false` in `wrangler.toml`).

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
