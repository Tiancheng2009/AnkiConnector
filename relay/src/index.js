// AIConnector relay: gives each Anki install a stable public https address that ChatGPT and Claude chats can use.
//
// The relay only passes messages along. Sign-in (OAuth) and every decision about access happen inside the Anki
// add-on, which approves each new app in Anki itself. The relay never sees access tokens' meaning, keeps no
// message content, and drops anything it can't hand to a connected Anki within the time limits below.
//
//   Public (ChatGPT / Claude):  https://<relay>/u/<id>/...  and  /.well-known/<kind>/u/<id>/...
//   Anki add-on:                POST /api/register  ->  {id, secret}
//                               GET  /u/<id>/agent/next          (long poll for the next request)
//                               POST /u/<id>/agent/reply/<rid>   (answer it)

const ID_RE = "[A-Za-z0-9_-]{22,64}";
const POLL_WAIT_MS = 25_000;          // how long the add-on's long poll waits for work
const ONLINE_MS = 60_000;             // Anki counts as open if it polled this recently
const ANSWER_TIMEOUT_MS = 330_000;    // matches the add-on's own limit for slow Anki operations
const MAX_BODY = 1_000_000;           // bytes, each way
const PUBLIC_PER_MINUTE = 120;        // requests per install per minute from the internet
const REGISTRATIONS_PER_HOUR = 10;    // new addresses per IP per hour
const FORWARD_REQUEST_HEADERS = ["content-type", "accept", "authorization", "mcp-protocol-version",
  "mcp-session-id", "last-event-id", "user-agent"];
const FORWARD_RESPONSE_HEADERS = ["content-type", "www-authenticate", "location", "mcp-session-id",
  "cache-control"];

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

// One per install: holds requests from ChatGPT/Claude until the Anki add-on collects and answers them.
export class Mailbox {
  constructor(state) {
    this.state = state;
    this.queue = [];        // requests waiting for the add-on
    this.waiters = [];      // add-on long polls waiting for a request
    this.pending = new Map(); // rid -> resolve(response from the add-on)
    this.lastSeen = 0;
    this.recent = [];       // public request times, for rate limiting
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
      this.lastSeen = Date.now();
      if (inner === "/agent/next" && request.method === "GET") {
        const wait = Number(new URL(request.url).searchParams.get("wait") ?? POLL_WAIT_MS);
        return this.nextForAgent(Math.max(0, Math.min(Number.isFinite(wait) ? wait : POLL_WAIT_MS, POLL_WAIT_MS)));
      }
      const r = inner.match(/^\/agent\/reply\/([A-Za-z0-9_-]+)$/);
      if (r && request.method === "POST") return this.replyFromAgent(r[1], request);
      return json({ error: "not found" }, 404);
    }
    return this.fromPublic(inner, request);
  }

  nextForAgent(waitMs) {
    if (this.queue.length) return json(this.queue.shift());
    if (waitMs === 0) return new Response(null, { status: 204 });
    return new Promise((resolve) => {
      const waiter = { resolve };
      waiter.timer = setTimeout(() => {
        this.waiters = this.waiters.filter((w) => w !== waiter);
        resolve(new Response(null, { status: 204 }));
      }, waitMs);
      this.waiters.push(waiter);
    });
  }

  async replyFromAgent(rid, request) {
    const resolve = this.pending.get(rid);
    if (!resolve) return json({ error: "no such request (it may have timed out)" }, 410);
    const text = await request.text();
    if (text.length > MAX_BODY * 1.4) return json({ error: "reply too large" }, 413);
    this.pending.delete(rid);
    resolve(JSON.parse(text));
    return json({ ok: true });
  }

  async fromPublic(inner, request) {
    const now = Date.now();
    this.recent = this.recent.filter((t) => now - t < 60_000);
    if (this.recent.length >= PUBLIC_PER_MINUTE) return json({ error: "too many requests" }, 429, { "retry-after": "30" });
    this.recent.push(now);
    if (now - this.lastSeen > ONLINE_MS) {
      return json({ error: "anki_offline", message: "Anki isn't open on the owner's computer right now. Open Anki and try again." }, 503);
    }
    const body = await request.arrayBuffer();
    if (body.byteLength > MAX_BODY) return json({ error: "request too large" }, 413);
    const url = new URL(request.url);
    const headers = {};
    for (const h of FORWARD_REQUEST_HEADERS) {
      const v = request.headers.get(h);
      if (v !== null) headers[h] = v;
    }
    const rid = randomId(12);
    const item = { rid, method: request.method, path: inner, query: url.search.slice(1), headers, body: toB64(body) };
    const answer = new Promise((resolve) => this.pending.set(rid, resolve));
    const waiter = this.waiters.shift();
    if (waiter) { clearTimeout(waiter.timer); waiter.resolve(json(item)); } else this.queue.push(item);

    let timer;
    const timeout = new Promise((resolve) => { timer = setTimeout(() => resolve(null), ANSWER_TIMEOUT_MS); });
    const reply = await Promise.race([answer, timeout]);
    clearTimeout(timer);
    if (!reply) {
      this.pending.delete(rid);
      this.queue = this.queue.filter((q) => q.rid !== rid);
      return json({ error: "timeout", message: "Anki didn't answer in time." }, 504);
    }
    const out = new Headers();
    for (const [k, v] of Object.entries(reply.headers || {})) {
      if (FORWARD_RESPONSE_HEADERS.includes(k.toLowerCase())) out.set(k, v);
    }
    const status = Number.isInteger(reply.status) && reply.status >= 200 && reply.status <= 599 ? reply.status : 502;
    const isRedirect = status >= 300 && status < 400;
    return new Response(isRedirect || status === 204 ? null : fromB64(reply.body), { status, headers: out });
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
