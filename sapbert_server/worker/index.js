// Front door of the SapBERT matching service: checks the key, then hands the request to one of two containers:
//   SapbertContainer  /match and /health: SapBERT, the AnKing index and MedCPT (app.py, SAPBERT_ROLE=match).
//   DoclingContainer  /parse and /parse/health: Docling for lecture PDFs (app.py + docling_parse.py, SAPBERT_ROLE=parse).
// They are split so matching runs on a small container (1 vCPU, 3 GiB: it uses ~650 MB) and never pays for Docling's
// ~2 GB; Docling's container only starts when someone sends a PDF. Each sleeps after sleepAfter without requests, so an
// idle service costs little; the first request after that waits for it to start (the matching model loads in ~2 s).
import { Container, getContainer } from "@cloudflare/containers";

const MAX_BODY = 8 * 1024 * 1024;
const MAX_PDF = 40 * 1024 * 1024;   // POST /parse: one lecture PDF for Docling (docling_parse.py)

export class SapbertContainer extends Container {
  defaultPort = 8080;
  sleepAfter = "10m";
  enableInternet = false;   // the service needs no internet: model and AnKing index are in the image

  constructor(ctx, env) {
    super(ctx, env);
    this.envVars = { SAPBERT_KEY: env.SAPBERT_KEY || "" };
  }
}

export class DoclingContainer extends Container {
  defaultPort = 8080;
  sleepAfter = "10m";
  enableInternet = false;   // Docling's models are in the image

  constructor(ctx, env) {
    super(ctx, env);
    this.envVars = { SAPBERT_KEY: env.SAPBERT_KEY || "" };
  }
}

function timingSafeEqual(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

async function instanceName(key, prefix = "main-") {   // a hash, so the key itself never becomes an instance name
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(key));
  return prefix + [...new Uint8Array(digest)].slice(0, 6).map((b) => b.toString(16).padStart(2, "0")).join("");
}

const json = (obj, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { "content-type": "application/json" } });

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/+$/, "");
    if (!env.SAPBERT_KEY) return json({ error: "SAPBERT_KEY is not set" }, 503);
    if (!timingSafeEqual(request.headers.get("authorization") || "", `Bearer ${env.SAPBERT_KEY}`)) {
      return json({ error: "unauthorized" }, 401);     // checked here so strangers never wake a container
    }
    const get = request.method === "GET";
    const post = request.method === "POST";
    const docling = (post && path === "/parse") || (get && path === "/parse/health");
    if (!docling && !(post && path === "/match") && !(get && path === "/health")) {
      return json({ error: "not found" }, 404);
    }
    const limit = path === "/parse" ? MAX_PDF : MAX_BODY;
    if (Number(request.headers.get("content-length") || 0) > limit) return json({ error: "request too large" }, 413);
    // One instance per key keeps the model warm for everyone. The name comes from the key because a container keeps the
    // key it started with: each deploy makes a new key, so the first request after it starts a fresh container on the
    // new image at once, and the old one (old key) sleeps after sleepAfter. With one fixed name, the deploy check's own
    // requests kept the old container awake and refusing the new key.
    if (docling) {
      if (path === "/parse/health") {          // the Docling container's own /health (its CPUs and peak memory)
        url.pathname = "/health";
        request = new Request(url, request);
      }
      return getContainer(env.DOCLING, await instanceName(env.SAPBERT_KEY, "docling-")).fetch(request);
    }
    return getContainer(env.SAPBERT, await instanceName(env.SAPBERT_KEY)).fetch(request);
  },
};
