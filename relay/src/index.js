// AIConnector relay: gives each Anki install a stable public https address that ChatGPT and Claude chats can use.
//
// The relay only passes messages along. Sign-in (OAuth) and every decision about access happen inside the Anki
// add-on, which approves each new app in Anki itself. The relay never sees access tokens' meaning, keeps no
// message content, and drops anything it can't hand to a connected Anki within the time limits below.
//
//   Public (ChatGPT / Claude):  https://<relay>/u/<id>/...  and  /.well-known/<kind>/u/<id>/...
//   Anki add-on:                POST /api/register  ->  {id, secret}
//                               GET  /u/<id>/agent/connect  (WebSocket; requests go down it, answers come back)
//                               POST /u/<id>/agent/anking-feedback  (the weekly batch of how the AnKing finder did, with the
//                                    cards' text, kept privately until the Sunday job collects and deletes it; see
//                                    anking_feedback.py. This is the one thing the relay stores besides addresses.)
//                               POST /u/<id>/agent/sapbert/a/<account>/match  (SapBERT matching: passed to the SapBERT
//                                    service with the relay's own SAPBERT_KEY, which the add-on never sees; see sapbert_server/)
//                               POST /u/<id>/agent/sapbert/a/<account>/parse  (a lecture PDF for Docling on the same
//                                    service, for "Filter AnKing subdeck by lectures"; passed on, never stored)
//                               POST /u/<id>/agent/sapbert/a/<account>/quota  (today's notes left; with {"notes": [note
//                                    hashes]} also how many of those notes would be new today)
//
// SapBERT is a shared, paid service, so it is rationed by notes: each AnkiWeb account may match SAPBERT_NOTES_PER_DAY
// different notes (default 400) per day (UTC), and each install the same, so making up account names doesn't help
// without also making new installs. <account> is the add-on's hash of the AnkiWeb account name (never the name). A
// note is counted once a day however often it is sent (the search, the tag search and the cross-encoder all send the
// same cards, and matching a deck again the same day is free): the relay keeps, for today only, the first 16 hex
// characters of the SHA-256 of each card's text, never the text. SAPBERT_DAILY_POOL (optional) caps the notes of
// everyone together per day.
//
// Cost: the add-on's connection uses Durable Object WebSocket hibernation, so an idle connection isn't billed for
// waiting. The add-on's once-a-minute "ping" is answered by Cloudflare itself (auto-response) without waking the
// object, and tells the relay the connection is alive. Each request from ChatGPT/Claude costs about one request.

const ID_RE = "[A-Za-z0-9_-]{22,64}";
const ALIVE_MS = 150_000;             // Anki counts as open if its connection pinged this recently (it pings every 60 s)
const ANSWER_TIMEOUT_MS = 330_000;    // matches the add-on's own limit for slow Anki operations (tool calls)
const APPROVAL_TIMEOUT_MS = 150_000;  // /authorize waits for the person to click Allow in Anki (up to 120 s)
const QUICK_TIMEOUT_MS = 30_000;      // sign-in discovery, registration, tokens: Anki answers these at once
const CHECK_EVERY_MS = 5_000;         // while waiting, how often to check Anki's connection is still the live one
const MAX_BODY = 1_000_000;           // bytes, each way
const PUBLIC_PER_MINUTE = 120;        // requests per install per minute from the internet
const REGISTRATIONS_PER_HOUR = 10;    // new addresses per IP per hour
const SAPBERT_PER_DAY = 400;          // SapBERT requests per install per day: a backstop (mostly for PDFs) behind the notes limit
const SAPBERT_NOTES_PER_DAY = 400;    // different notes per AnkiWeb account (and per install) per UTC day; the
                                      // SAPBERT_NOTES_PER_DAY variable overrides it
const ACCOUNT_RE = "[0-9a-f]{64}";    // the add-on's hash of the AnkiWeb account name
const FEEDBACK_MAX_BODY = 100_000;    // bytes per upload (a Durable Object value holds up to 128 KiB)
const FEEDBACK_PER_DAY = 40;          // uploads per install per day
const FEEDBACK_MAX_BATCHES = 5_000;   // stored at once, across installs; further uploads are refused until collected
const SAPBERT_MAX_BODY = 2_000_000;   // bytes; a whole-AnKing request of 100 cards is ~30 KB
const SAPBERT_TIMEOUT_MS = 300_000;   // a sleeping container has to start first
const PARSE_MAX_BODY = 40 * 1024 * 1024;   // bytes; one lecture PDF (sapbert_server/docling_parse.py's limit)
const PARSE_COST = 5;                 // a PDF counts as this many SapBERT requests toward the daily limit
const FORWARD_REQUEST_HEADERS = ["content-type", "accept", "authorization", "mcp-protocol-version",
  "mcp-session-id", "last-event-id", "user-agent"];
const FORWARD_RESPONSE_HEADERS = ["content-type", "www-authenticate", "location", "mcp-session-id",
  "cache-control"];

const offline = (status, extra = {}) => json({ error: "anki_offline",
  message: "Anki isn't open on the owner's computer right now. Open Anki and try again." }, status, extra);

const json = (obj, status = 200, extra = {}) =>
  new Response(JSON.stringify(obj), { status, headers: { "content-type": "application/json", ...extra } });

function randomId(bytes) {
  const a = crypto.getRandomValues(new Uint8Array(bytes));
  return btoa(String.fromCharCode(...a)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

async function sha256(text) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function toB64(buf) {
  let s = "";
  const a = new Uint8Array(buf);
  for (let i = 0; i < a.length; i += 0x8000) s += String.fromCharCode(...a.subarray(i, i + 0x8000));
  return btoa(s);
}

function fromB64(b64) {
  const s = atob(b64 || "");
  const a = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) a[i] = s.charCodeAt(i);
  return a;
}

function timingSafeEqual(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

function forward(env, id, innerPath, request) {
  const stub = env.MAILBOX.get(env.MAILBOX.idFromName(id));
  const headers = new Headers(request.headers);
  headers.set("x-inner-path", innerPath);
  // redirect: "manual" — the add-on's redirects (e.g. back to ChatGPT after Allow/Deny) must reach the browser,
  // not be followed here (a Durable Object stub would deliver the followed request back to itself).
  return stub.fetch(new Request(request.url, { method: request.method, headers, body: request.body, redirect: "manual" }));
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;

    if (path === "/" || path === "") {
      return new Response("AIConnector relay. This address is used by the AIConnector Anki add-on.\n",
        { headers: { "content-type": "text/plain; charset=utf-8" } });
    }

    if (path === "/api/register") {
      if (request.method !== "POST") return json({ error: "method not allowed" }, 405);
      const ip = request.headers.get("cf-connecting-ip") || "unknown";
      const limiter = env.LIMITS.get(env.LIMITS.idFromName("register:" + (await sha256(ip))));
      const allowed = await limiter.fetch("https://limits/hit?limit=" + REGISTRATIONS_PER_HOUR + "&window=3600000");
      if (allowed.status !== 200) return json({ error: "too many new addresses from this network; try later" }, 429);
      const id = randomId(16);
      const secret = randomId(32);
      const init = await forward(env, id, "/__init", new Request(request.url, {
        method: "POST", headers: { "content-type": "text/plain" }, body: await sha256(secret) }));
      if (init.status !== 201) return json({ error: "could not create an address" }, 500);
      return json({ id, secret, base: `${url.origin}/u/${id}` }, 201);
    }

    if (path === "/api/feedback" || path === "/api/feedback/ack") {   // the Sunday job (needs FEEDBACK_ADMIN_KEY)
      const want = env.FEEDBACK_ADMIN_KEY || "";
      const auth = request.headers.get("authorization") || "";
      const given = auth.startsWith("Bearer ") ? await sha256(auth.slice(7)) : "";
      if (!want || !timingSafeEqual(given, await sha256(want))) return json({ error: "not found" }, 404);
      const stub = env.FEEDBACK.get(env.FEEDBACK.idFromName("all"));
      return stub.fetch(new Request("https://feedback" + path, { method: request.method, body: request.body }));
    }

    // OAuth discovery documents at the root, with the install's path appended (RFC 8414 / RFC 9728 style).
    let m = path.match(new RegExp(`^/\\.well-known/(oauth-protected-resource|oauth-authorization-server|openid-configuration)/u/(${ID_RE})(/.*)?$`));
    if (m) return forward(env, m[2], `/.well-known/${m[1]}${m[3] || ""}`, request);

    m = path.match(new RegExp(`^/u/(${ID_RE})(/.*)?$`));
    if (m) {
      if ((m[2] || "").startsWith("/__")) return json({ error: "not found" }, 404); // internal steps aren't public
      return forward(env, m[1], m[2] || "/", request);
    }

    return json({ error: "not found" }, 404);
  },
};

// One per install: passes requests from ChatGPT/Claude down the add-on's WebSocket and waits for the answers.
export class Mailbox {
  constructor(state, env) {
    this.state = state;
    this.env = env;
    this.pending = new Map(); // rid -> resolve(answer from the add-on); only while a request is in flight
    this.recent = [];         // public request times, for rate limiting
    // Answered by Cloudflare without waking this object (not billed as duration).
    state.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong"));
  }

  // The add-on's connection: the newest one that's open and has pinged recently. Older or silent ones are closed.
  agent() {
    const now = Date.now();
    const open = this.state.getWebSockets("agent").filter((ws) => ws.readyState === WebSocket.READY_STATE_OPEN)
      .map((ws) => ({ ws, since: ws.deserializeAttachment()?.connectedAt || 0 }))
      .sort((a, b) => b.since - a.since);
    for (const { ws, since } of open) {
      const last = Math.max(this.state.getWebSocketAutoResponseTimestamp(ws)?.getTime() || 0, since);
      if (now - last <= ALIVE_MS) return ws;
      try { ws.close(4001, "no ping"); } catch {}
    }
    return null;
  }

  async fetch(request) {
    const inner = request.headers.get("x-inner-path") || "/";
    const secretHash = await this.state.storage.get("secretHash");

    if (inner === "/__init") {
      if (secretHash) return new Response("exists", { status: 409 });
      await this.state.storage.put("secretHash", await request.text());
      return new Response("created", { status: 201 });
    }
    if (!secretHash) return json({ error: "unknown address" }, 404);

    if (inner.startsWith("/agent/")) {
      const auth = request.headers.get("authorization") || "";
      const given = auth.startsWith("Bearer ") ? await sha256(auth.slice(7)) : "";
      if (!timingSafeEqual(given, secretHash)) return json({ error: "unauthorized" }, 401);
      if (inner === "/agent/anking-feedback") return this.feedback(request);
      const sb = inner.match(new RegExp(`^/agent/sapbert/a/(${ACCOUNT_RE})/(match|parse|quota)$`));
      if (sb && sb[2] === "quota") return this.quota(request, sb[1]);
      if (sb) return this.sapbert(request, "/" + sb[2], sb[1]);
      if (inner === "/agent/sapbert/match" || inner === "/agent/sapbert/parse") {   // add-ons from before the notes limit
        return json({ error: "sapbert_update", message: "Update the AIConnector add-on to keep using cloud matching " +
          "(Tools > Add-ons > Check for Updates)." }, 403);
      }
      if (inner !== "/agent/connect") return json({ error: "not found" }, 404);
      if ((request.headers.get("upgrade") || "").toLowerCase() !== "websocket") {
        return json({ error: "expected a WebSocket" }, 426);
      }
      for (const old of this.state.getWebSockets("agent")) {   // one Anki per address: the newest wins
        try { old.close(4000, "replaced by a newer connection"); } catch {}
      }
      const [client, server] = Object.values(new WebSocketPair());
      this.state.acceptWebSocket(server, ["agent"]);            // hibernation API
      server.serializeAttachment({ connectedAt: Date.now() });
      return new Response(null, { status: 101, webSocket: client });
    }
    return this.fromPublic(inner, request);
  }

  // The weekly feedback batch from the add-on: a daily limit, then into the shared Feedback store.
  async feedback(request) {
    if (request.method !== "POST") return json({ error: "method not allowed" }, 405);
    const now = Date.now();
    const hits = ((await this.state.storage.get("feedbackHits")) || []).filter((t) => now - t < 86_400_000);
    if (hits.length >= FEEDBACK_PER_DAY) return json({ error: "feedback_limit" }, 429, { "retry-after": "3600" });
    const body = await request.arrayBuffer();
    if (body.byteLength > FEEDBACK_MAX_BODY) return json({ error: "request too large" }, 413);
    if (!body.byteLength) return json({ error: "empty" }, 400);
    hits.push(now);
    await this.state.storage.put("feedbackHits", hits);
    const stub = this.env.FEEDBACK.get(this.env.FEEDBACK.idFromName("all"));
    const r = await stub.fetch(new Request("https://feedback/put", { method: "POST", body }));
    return json({ ok: r.status === 201 }, r.status === 201 ? 201 : 503);
  }

  // Today's limits: {limit, day, resets, pool?: {limit}} and the counters for the account, this install and the pool.
  limits(account) {
    const n = (v, d) => Math.max(0, Math.floor(Number(v ?? d)));
    const limit = n(this.env.SAPBERT_NOTES_PER_DAY, SAPBERT_NOTES_PER_DAY);
    const poolLimit = n(this.env.SAPBERT_DAILY_POOL, 0);     // 0: no shared cap
    const now = new Date();
    const day = now.toISOString().slice(0, 10);
    const resets = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + 1)).toISOString();
    const counter = (name) => this.env.QUOTA.get(this.env.QUOTA.idFromName(name));
    return { limit, poolLimit, day, resets, account: account ? counter("account:" + account) : null,
      pool: poolLimit ? counter("pool") : null };
  }

  // POST /quota {"notes": [hashes]}: today's numbers for the account, and "new": how many of those notes it hasn't
  // matched today (so the add-on can say up front that a deck is too big).
  async quota(request, account) {
    if (request.method !== "POST") return json({ error: "method not allowed" }, 405);
    let notes = [];
    try { notes = ((await request.json()) || {}).notes || []; } catch {}
    notes = Array.isArray(notes) ? notes.filter((h) => typeof h === "string" && /^[0-9a-f]{16}$/.test(h)).slice(0, 50_000) : [];
    const L = this.limits(await sha256(account));
    const a = await quotaCall(L.account, "peek", L.day, L.limit, notes);
    const out = { used: a.used, limit: L.limit, left: Math.max(0, L.limit - a.used), new: a.new, resets: L.resets };
    if (L.pool) {
      const p = await quotaCall(L.pool, "add", L.day, L.poolLimit, [], 0);   // adding 0: just read it
      out.pool = { used: p.used, limit: L.poolLimit, left: Math.max(0, L.poolLimit - p.used) };
    }
    return json(out);
  }

  // Counts a /match request's notes against today's limits (account, this install, pool; all or none). Returns null
  // when allowed, else the 429 to answer.
  async chargeNotes(account, queries) {
    const hashes = [...new Set((await Promise.all(queries.filter((q) => typeof q === "string" && q)
      .map((q) => sha256(q)))).map((h) => h.slice(0, 16)))];
    if (!hashes.length) return null;
    const L = this.limits(await sha256(account));
    const back = `They come back at ${L.resets.slice(11, 16)} UTC.`;
    const refuse = (error, message, used) => json({ error, message, used, limit: L.limit,
      left: Math.max(0, L.limit - used), resets: L.resets }, 429, { "retry-after": "3600" });
    // This install: the same limit, kept here.
    const mine = (await this.state.storage.get("sapbertNotes")) || {};
    const seen = new Set(mine.day === L.day ? mine.hashes : []);
    const fresh = hashes.filter((h) => !seen.has(h));
    if (seen.size + fresh.length > L.limit) {
      return refuse("sapbert_limit", `This Anki has matched ${seen.size} of its ${L.limit} notes today, and this ` +
        `needs ${fresh.length} more. ${back}`, seen.size);
    }
    const a = await quotaCall(L.account, "peek", L.day, L.limit, hashes);
    if (a.used + a.new > L.limit) {
      return refuse("sapbert_limit", `Your AnkiWeb account has matched ${a.used} of its ${L.limit} notes today, and ` +
        `this needs ${a.new} more. ${back}`, a.used);
    }
    if (L.pool && a.new) {
      const p = await quotaCall(L.pool, "add", L.day, L.poolLimit, [], a.new);
      if (!p.ok) {
        return refuse("sapbert_pool", `The shared cloud matching budget for today is used up (everyone together). ${back}`,
          a.used);
      }
    }
    const took = await quotaCall(L.account, "take", L.day, L.limit, hashes);
    if (!took.ok) {   // another request took the last ones in between
      if (L.pool && a.new) await quotaCall(L.pool, "add", L.day, L.poolLimit, [], -a.new);
      return refuse("sapbert_limit", `Your AnkiWeb account has matched ${took.used} of its ${L.limit} notes today. ${back}`,
        took.used);
    }
    for (const h of fresh) seen.add(h);
    await this.state.storage.put("sapbertNotes", { day: L.day, hashes: [...seen] });
    return null;
  }

  // SapBERT matching for this install's add-on: the notes limit and a daily request limit, then on to the SapBERT
  // service with the relay's key. The relay keeps no card text or result; only today's note hashes (see the top).
  async sapbert(request, path = "/match", account = "") {
    if (request.method !== "POST") return json({ error: "method not allowed" }, 405);
    const parse = path === "/parse";
    const declared = Number(request.headers.get("content-length") || 0);
    if (parse && !(declared > 0 && declared <= PARSE_MAX_BODY)) {
      return json({ error: "request too large", message: "That PDF is over 40 MB." }, 413);
    }
    const target = (this.env.SAPBERT_URL || "").replace(/\/+$/, "");
    if (!target || !this.env.SAPBERT_KEY) {
      return json({ error: "sapbert_off", message: "SapBERT matching isn't switched on for this relay yet." }, 503);
    }
    const now = Date.now();
    const hits = ((await this.state.storage.get("sapbertHits")) || []).filter((t) => now - t < 86_400_000);
    if (hits.length + (parse ? PARSE_COST - 1 : 0) >= SAPBERT_PER_DAY) {
      return json({ error: "sapbert_limit", message: "Daily SapBERT limit reached for this Anki; try again tomorrow." },
        429, { "retry-after": "3600" });
    }
    for (let i = 0; i < (parse ? PARSE_COST : 1); i++) hits.push(now);
    await this.state.storage.put("sapbertHits", hits);
    let body, headers;
    if (parse) {        // held only while it's passed on (the service needs its length); never stored
      body = await request.arrayBuffer();
      if (body.byteLength > PARSE_MAX_BODY) return json({ error: "request too large" }, 413);
      headers = { "content-type": "application/pdf",
        "x-filename": (request.headers.get("x-filename") || "lecture.pdf").slice(0, 120) };
    } else {
      body = await request.arrayBuffer();
      if (body.byteLength > SAPBERT_MAX_BODY) return json({ error: "request too large" }, 413);
      headers = { "content-type": "application/json" };
      let queries = [];
      try { queries = JSON.parse(new TextDecoder().decode(body)).queries; } catch {}
      if (!Array.isArray(queries)) return json({ error: "queries must be a list" }, 400);
      const refused = await this.chargeNotes(account, queries);
      if (refused) return refused;
    }
    try {
      const r = await fetch(target + path, {
        method: "POST", body,
        headers: { ...headers, authorization: `Bearer ${this.env.SAPBERT_KEY}` },
        signal: AbortSignal.timeout(SAPBERT_TIMEOUT_MS),
      });
      // The service's own key problems are the operator's, not the add-on's: don't pass a 401 on as if it were.
      const status = r.status === 401 || r.status === 403 ? 502 : r.status;
      return new Response(r.body, { status, headers: { "content-type": "application/json" } });
    } catch {
      return json({ error: "sapbert_unreachable", message: "The SapBERT service didn't answer." }, 504);
    }
  }

  // An answer from the add-on.
  async webSocketMessage(ws, message) {
    let reply;
    try {
      reply = JSON.parse(typeof message === "string" ? message : new TextDecoder().decode(message));
    } catch { return; }
    const resolve = reply && this.pending.get(reply.rid);
    if (!resolve) return;
    this.pending.delete(reply.rid);
    resolve(reply);
  }

  async webSocketClose(ws, code, reason) {
    try { ws.close(code === 1005 ? 1000 : code, reason); } catch {}
  }

  async webSocketError() {}

  // Sends one request down Anki's connection; returns its rid and the promise of the answer, or null.
  send(ws, message) {
    const rid = randomId(12);
    const answer = new Promise((resolve) => this.pending.set(rid, resolve));
    try {
      ws.send(JSON.stringify({ rid, ...message }));
    } catch {
      this.pending.delete(rid);
      return null;
    }
    return { rid, answer };
  }

  // The answer, null on timeout, or "lost" as soon as that connection is closed, replaced or stops pinging.
  async waitFor({ rid, answer }, ws, deadline) {
    try {
      while (Date.now() < deadline) {
        let timer;
        const tick = new Promise((resolve) => {
          timer = setTimeout(() => resolve(undefined), Math.min(CHECK_EVERY_MS, deadline - Date.now()));
        });
        const reply = await Promise.race([answer, tick]);
        clearTimeout(timer);
        if (reply !== undefined) return reply;
        if (ws.readyState !== WebSocket.READY_STATE_OPEN || this.agent() !== ws) return "lost";
      }
      return null;
    } finally {
      this.pending.delete(rid);
    }
  }

  async fromPublic(inner, request) {
    const now = Date.now();
    this.recent = this.recent.filter((t) => now - t < 60_000);
    if (this.recent.length >= PUBLIC_PER_MINUTE) return json({ error: "too many requests" }, 429, { "retry-after": "30" });
    this.recent.push(now);
    const ws = this.agent();
    if (!ws) return offline(503);
    const body = await request.arrayBuffer();
    if (body.byteLength > MAX_BODY) return json({ error: "request too large" }, 413);
    const url = new URL(request.url);
    const headers = {};
    for (const h of FORWARD_REQUEST_HEADERS) {
      const v = request.headers.get(h);
      if (v !== null) headers[h] = v;
    }
    const deadline = now + (inner === "/mcp" ? ANSWER_TIMEOUT_MS : inner === "/authorize" ? APPROVAL_TIMEOUT_MS : QUICK_TIMEOUT_MS);
    const message = { method: request.method, path: inner, query: url.search.slice(1), headers, body: toB64(body) };
    // A request can only be sent again safely if it can't have changed anything (GET/HEAD).
    const resendable = request.method === "GET" || request.method === "HEAD";
    let reply = null, target = ws;
    for (;;) {
      const sent = this.send(target, message);
      if (!sent) return offline(503);
      reply = await this.waitFor(sent, target, deadline);
      if (reply !== "lost") break;
      // Anki's connection went away (it slept, the network changed, or it reconnected) before it answered.
      // Don't leave the app waiting minutes for an answer that can't come: resend to the new connection if Anki
      // is already back and that's safe, otherwise say so now so the app can retry.
      target = this.agent();
      if (!target || !resendable || Date.now() >= deadline) return offline(503, { "retry-after": "2" });
    }
    if (!reply) return json({ error: "timeout", message: "Anki didn't answer in time." }, 504);
    if ((reply.body || "").length > MAX_BODY * 1.4) return json({ error: "answer too large" }, 502);
    const out = new Headers();
    for (const [k, v] of Object.entries(reply.headers || {})) {
      if (FORWARD_RESPONSE_HEADERS.includes(k.toLowerCase())) out.set(k, v);
    }
    const status = Number.isInteger(reply.status) && reply.status >= 200 && reply.status <= 599 ? reply.status : 502;
    const isRedirect = status >= 300 && status < 400;
    return new Response(isRedirect || status === 204 ? null : fromB64(reply.body), { status, headers: out });
  }
}

async function quotaCall(stub, op, day, limit, hashes, n = 0) {
  const r = await stub.fetch(`https://quota/${op}?day=${day}&limit=${limit}&n=${n}`,
    { method: "POST", body: JSON.stringify(hashes) });
  return { ok: r.status === 200, ...(await r.json()) };
}

// Today's notes, one counter per AnkiWeb account (named by a hash of the add-on's hash) and "pool" for everyone.
// POST /peek|take [hashes] -> {used, new}; take adds the new ones, or answers 429 (taking none) past the limit.
// POST /add?n=N (the pool: a plain count) -> {used}; 429 (adding nothing) past the limit.
// Only today's hashes (16 hex characters of a card text's SHA-256) are kept: no text, names or install ids.
export class Quota {
  constructor(state) { this.state = state; }
  async fetch(request) {
    const url = new URL(request.url);
    const day = url.searchParams.get("day") || "", limit = Number(url.searchParams.get("limit"));
    const op = url.pathname.slice(1);
    const saved = (await this.state.storage.get("d")) || {};
    const today = saved.day === day;
    if (op === "add") {
      const n = Number(url.searchParams.get("n")) || 0, used = today ? saved.used || 0 : 0;
      if (n > 0 && used + n > limit) return json({ used }, 429);
      await this.state.storage.put("d", { day, used: Math.max(0, used + n) });
      return json({ used: Math.max(0, used + n) });
    }
    let hashes = [];
    try { hashes = await request.json(); } catch {}
    const seen = new Set(today ? saved.hashes || [] : []);
    const fresh = [...new Set(Array.isArray(hashes) ? hashes : [])].filter((h) => !seen.has(h));
    if (op === "peek") return json({ used: seen.size, new: fresh.length });
    if (op !== "take") return json({ error: "not found" }, 404);
    if (seen.size + fresh.length > limit) return json({ used: seen.size, new: fresh.length }, 429);
    for (const h of fresh) seen.add(h);
    await this.state.storage.put("d", { day, hashes: [...seen] });
    return json({ used: seen.size, new: 0 });
  }
}

// Fixed-window counters (registration limits).
export class Limits {
  constructor(state) { this.state = state; }
  async fetch(request) {
    const url = new URL(request.url);
    const limit = Number(url.searchParams.get("limit")), windowMs = Number(url.searchParams.get("window"));
    const now = Date.now();
    let hits = ((await this.state.storage.get("hits")) || []).filter((t) => now - t < windowMs);
    if (hits.length >= limit) return new Response("limited", { status: 429 });
    hits.push(now);
    await this.state.storage.put("hits", hits);
    return new Response("ok", { status: 200 });
  }
}

// Where the weekly feedback batches wait for the Sunday job. Nothing here is tied to an install or an address.
// GET /api/feedback -> up to 40 batches {key, body}; POST /api/feedback/ack {keys: [...]} deletes them.
export class Feedback {
  constructor(state) { this.state = state; }
  async fetch(request) {
    const path = new URL(request.url).pathname;
    if (path === "/put") {
      const have = await this.state.storage.list({ prefix: "b:", limit: FEEDBACK_MAX_BATCHES });
      if (have.size >= FEEDBACK_MAX_BATCHES) return new Response("full", { status: 507 });
      await this.state.storage.put(`b:${String(Date.now()).padStart(15, "0")}:${randomId(6)}`, await request.text());
      return new Response("stored", { status: 201 });
    }
    if (path === "/api/feedback" && request.method === "GET") {
      const rows = await this.state.storage.list({ prefix: "b:", limit: 40 });
      return json({ batches: [...rows].map(([key, body]) => ({ key, body })) });
    }
    if (path === "/api/feedback/ack" && request.method === "POST") {
      let keys = [];
      try { keys = (await request.json()).keys || []; } catch {}
      keys = keys.filter((k) => typeof k === "string" && k.startsWith("b:")).slice(0, 128);
      if (keys.length) await this.state.storage.delete(keys);
      return json({ deleted: keys.length });
    }
    return json({ error: "not found" }, 404);
  }
}
