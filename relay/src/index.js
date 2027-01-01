// AIConnector relay: gives each Anki install a stable public https address that ChatGPT and Claude chats can use.
//
// The relay only passes messages along. Sign-in (OAuth) and every decision about access happen inside the Anki
// add-on, which approves each new app in Anki itself. The relay never sees access tokens' meaning, keeps no
// message content, and drops anything it can't hand to a connected Anki within the time limits below.
//
//   Public (ChatGPT / Claude):  https://<relay>/u/<id>/...  and  /.well-known/<kind>/u/<id>/...
//   Anki add-on:                POST /api/register  ->  {id, secret}
//                               GET  /u/<id>/agent/connect  (WebSocket; requests go down it, answers come back)
//                                    With ?chunks=1 the add-on takes big requests in pieces; the relay says it does
//                                    too with the header x-aiconnector-chunks: 1, and the add-on then sends big
//                                    answers in pieces: {rid, ..., parts: n} without a body, then n x {rid, part: i,
//                                    data: <base64 piece>}. Small messages stay whole either way.
//                               POST /u/<id>/agent/anking-feedback  (the weekly batch of how the AnKing finder did, with the
//                                    cards' text, kept privately until the Sunday job collects and deletes it; see
//                                    anking_feedback.py. This is the one thing the relay stores besides addresses.)
//                               POST /u/<id>/agent/sapbert/match  (SapBERT matching: passed to the SapBERT service
//                                    with the relay's own SAPBERT_KEY, which the add-on never sees; see sapbert_server/)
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
const MAX_BODY = 32_000_000;          // bytes, each way (a large image, as base64 inside the app's JSON)
const LEGACY_MAX_BODY = 1_000_000;    // bytes, to an add-on too old to take a request in pieces
const PIECE = 524_288;                // bytes of body per WebSocket message (kept small: well under Cloudflare's
                                      // 32 MiB per message, and no huge string is ever built in memory)
const PUBLIC_PER_MINUTE = 120;        // requests per install per minute from the internet
const REGISTRATIONS_PER_HOUR = 10;    // new addresses per IP per hour
const SAPBERT_PER_DAY = 400;          // SapBERT requests per install per day (100 cards each: ~40,000 cards)
const FEEDBACK_MAX_BODY = 100_000;    // bytes per upload (a Durable Object value holds up to 128 KiB)
const FEEDBACK_PER_DAY = 40;          // uploads per install per day
const FEEDBACK_MAX_BATCHES = 5_000;   // stored at once, across installs; further uploads are refused until collected
const FEEDBACK_PAGE = 40;             // batches read at once (4 MB at most)
const FEEDBACK_COUNT_KEY = "count";   // where the number of stored batches is kept (batches are "b:...")
const SAPBERT_MAX_BODY = 2_000_000;   // bytes; a whole-AnKing request of 100 cards is ~30 KB
const SAPBERT_TIMEOUT_MS = 300_000;   // a sleeping container has to start first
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

// The body as base64 pieces of at most PIECE bytes each (each piece decodes on its own).
function b64Pieces(buf) {
  const a = new Uint8Array(buf), out = [];
  for (let i = 0; i < a.length; i += PIECE) out.push(toB64(a.subarray(i, i + PIECE)));
  return out;
}

function concatBytes(parts, size) {
  const out = new Uint8Array(size);
  let at = 0;
  for (const p of parts) { out.set(p, at); at += p.length; }
  return out;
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
    this.pieces = new Map();  // rid -> {head, parts: [Uint8Array], size}: an answer arriving in pieces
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
      if (inner === "/agent/sapbert/match") return this.sapbert(request);
      if (inner === "/agent/anking-feedback") return this.feedback(request);
      if (inner !== "/agent/connect") return json({ error: "not found" }, 404);
      if ((request.headers.get("upgrade") || "").toLowerCase() !== "websocket") {
        return json({ error: "expected a WebSocket" }, 426);
      }
      for (const old of this.state.getWebSockets("agent")) {   // one Anki per address: the newest wins
        try { old.close(4000, "replaced by a newer connection"); } catch {}
      }
      const [client, server] = Object.values(new WebSocketPair());
      this.state.acceptWebSocket(server, ["agent"]);            // hibernation API
      const chunks = new URL(request.url).searchParams.get("chunks") === "1";
      server.serializeAttachment({ connectedAt: Date.now(), chunks });
      return new Response(null, { status: 101, webSocket: client, headers: { "x-aiconnector-chunks": "1" } });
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

  // SapBERT matching for this install's add-on: a daily limit, then on to the SapBERT service with the relay's key.
  // The relay keeps nothing: no card text or result is stored or logged.
  // Only text: lecture PDFs are read on the user's computer (anking_pdf.py) and arrive as passages to match.
  async sapbert(request) {
    if (request.method !== "POST") return json({ error: "method not allowed" }, 405);
    const target = (this.env.SAPBERT_URL || "").replace(/\/+$/, "");
    if (!target || !this.env.SAPBERT_KEY) {
      return json({ error: "sapbert_off", message: "SapBERT matching isn't switched on for this relay yet." }, 503);
    }
    const now = Date.now();
    const hits = ((await this.state.storage.get("sapbertHits")) || []).filter((t) => now - t < 86_400_000);
    if (hits.length >= SAPBERT_PER_DAY) {
      return json({ error: "sapbert_limit", message: "Daily SapBERT limit reached for this Anki; try again tomorrow." },
        429, { "retry-after": "3600" });
    }
    hits.push(now);
    await this.state.storage.put("sapbertHits", hits);
    const body = await request.arrayBuffer();
    if (body.byteLength > SAPBERT_MAX_BODY) return json({ error: "request too large" }, 413);
    try {
      const r = await fetch(target + "/match", {
        method: "POST", body,
        headers: { "content-type": "application/json", authorization: `Bearer ${this.env.SAPBERT_KEY}` },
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
    if (Number.isInteger(reply.part)) {                 // a piece of an answer that's on its way
      const got = this.pieces.get(reply.rid);
      if (!got || reply.part !== got.parts.length) return;
      let bytes;
      try { bytes = fromB64(reply.data); } catch { bytes = null; }
      if (!bytes) { this.pieces.delete(reply.rid); return this.finish(reply.rid, resolve, { broken: true }); }
      got.size += bytes.length;
      if (got.size > MAX_BODY) { this.pieces.delete(reply.rid); return this.finish(reply.rid, resolve, { tooLarge: true }); }
      got.parts.push(bytes);
      if (got.parts.length < got.head.parts) return;
      this.pieces.delete(reply.rid);
      return this.finish(reply.rid, resolve, { ...got.head, bytes: concatBytes(got.parts, got.size) });
    }
    if (Number.isInteger(reply.parts) && reply.parts > 0) {   // the start of an answer in pieces
      if (reply.parts > Math.ceil(MAX_BODY / PIECE) + 1) return this.finish(reply.rid, resolve, { tooLarge: true });
      this.pieces.set(reply.rid, { head: reply, parts: [], size: 0 });
      return;
    }
    this.finish(reply.rid, resolve, reply);
  }

  finish(rid, resolve, reply) {
    this.pending.delete(rid);
    resolve(reply);
  }

  async webSocketClose(ws, code, reason) {
    try { ws.close(code === 1005 ? 1000 : code, reason); } catch {}
  }

  async webSocketError() {}

  // Sends one request down Anki's connection; returns its rid and the promise of the answer, or null.
  // A body bigger than one piece goes in pieces when that connection takes them.
  send(ws, message, body) {
    const rid = randomId(12);
    const answer = new Promise((resolve) => this.pending.set(rid, resolve));
    try {
      if (body.byteLength > PIECE && ws.deserializeAttachment()?.chunks) {
        const pieces = b64Pieces(body);
        ws.send(JSON.stringify({ rid, ...message, parts: pieces.length }));
        pieces.forEach((data, part) => ws.send(JSON.stringify({ rid, part, data })));
      } else {
        ws.send(JSON.stringify({ rid, ...message, body: toB64(body) }));
      }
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
      this.pieces.delete(rid);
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
    const limit = ws.deserializeAttachment()?.chunks ? MAX_BODY : LEGACY_MAX_BODY;
    if (body.byteLength > limit) {
      return json({ error: "request too large", message: limit < MAX_BODY ? "Update the AIConnector add-on in Anki "
        + "to send files this large." : `Requests are limited to ${MAX_BODY / 1_000_000} MB.` }, 413);
    }
    const url = new URL(request.url);
    const headers = {};
    for (const h of FORWARD_REQUEST_HEADERS) {
      const v = request.headers.get(h);
      if (v !== null) headers[h] = v;
    }
    const deadline = now + (inner === "/mcp" ? ANSWER_TIMEOUT_MS : inner === "/authorize" ? APPROVAL_TIMEOUT_MS : QUICK_TIMEOUT_MS);
    const message = { method: request.method, path: inner, query: url.search.slice(1), headers };
    // A request can only be sent again safely if it can't have changed anything (GET/HEAD).
    const resendable = request.method === "GET" || request.method === "HEAD";
    let reply = null, target = ws;
    for (;;) {
      if (body.byteLength > LEGACY_MAX_BODY && !target.deserializeAttachment()?.chunks) return offline(503, { "retry-after": "2" });
      const sent = this.send(target, message, body);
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
    if (reply.tooLarge || (reply.body || "").length > MAX_BODY * 1.4) {
      return json({ error: "answer too large", message: `Answers are limited to ${MAX_BODY / 1_000_000} MB.` }, 502);
    }
    if (reply.broken) return json({ error: "bad answer from Anki" }, 502);
    const out = new Headers();
    for (const [k, v] of Object.entries(reply.headers || {})) {
      if (FORWARD_RESPONSE_HEADERS.includes(k.toLowerCase())) out.set(k, v);
    }
    const status = Number.isInteger(reply.status) && reply.status >= 200 && reply.status <= 599 ? reply.status : 502;
    const isRedirect = status >= 300 && status < 400;
    return new Response(isRedirect || status === 204 ? null : reply.bytes || fromB64(reply.body), { status, headers: out });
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
// How many are stored is kept in its own value: list() also loads what it lists, and a full store (up to 500 MB) is
// more than a Durable Object's 128 MB of memory.
export class Feedback {
  constructor(state) { this.state = state; }

  // The number of stored batches. A store from before it was kept is counted once, a page at a time.
  async count(storage) {
    const known = await storage.get(FEEDBACK_COUNT_KEY);
    if (known !== undefined) return known;
    let n = 0, startAfter;
    for (;;) {
      const page = await storage.list({ prefix: "b:", limit: FEEDBACK_PAGE, noCache: true, ...(startAfter && { startAfter }) });
      n += page.size;
      if (page.size < FEEDBACK_PAGE) return n;
      startAfter = [...page.keys()].pop();
    }
  }

  async fetch(request) {
    const path = new URL(request.url).pathname;
    if (path === "/put") {
      const body = await request.text();
      const key = `b:${String(Date.now()).padStart(15, "0")}:${randomId(6)}`;
      // In a transaction, so the batch and the count always change together.
      const stored = await this.state.storage.transaction(async (txn) => {
        const n = await this.count(txn);
        const room = n < FEEDBACK_MAX_BATCHES;
        await txn.put(room ? { [key]: body, [FEEDBACK_COUNT_KEY]: n + 1 } : { [FEEDBACK_COUNT_KEY]: n });
        return room;
      });
      return stored ? new Response("stored", { status: 201 }) : new Response("full", { status: 507 });
    }
    if (path === "/api/feedback" && request.method === "GET") {
      const rows = await this.state.storage.list({ prefix: "b:", limit: FEEDBACK_PAGE });
      return json({ batches: [...rows].map(([key, body]) => ({ key, body })) });
    }
    if (path === "/api/feedback/ack" && request.method === "POST") {
      let keys = [];
      try { keys = (await request.json()).keys || []; } catch {}
      keys = keys.filter((k) => typeof k === "string" && k.startsWith("b:")).slice(0, 128);
      if (keys.length) {
        await this.state.storage.transaction(async (txn) => {
          const n = await this.count(txn);
          const gone = await txn.delete(keys);   // only the ones that were still there
          await txn.put(FEEDBACK_COUNT_KEY, Math.max(0, n - gone));
        });
      }
      return json({ deleted: keys.length });
    }
    return json({ error: "not found" }, 404);
  }
}
