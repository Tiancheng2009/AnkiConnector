// Front door of the SapBERT matching service: checks the key, then hands the request to the container
// (sapbert_server/app.py). The container sleeps after SLEEP_AFTER without requests, so an idle service costs little;
// the first request after that waits for it to start (the model loads in about 2 s).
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

function timingSafeEqual(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

const json = (obj, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { "content-type": "application/json" } });

export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname.replace(/\/+$/, "");
    if (!env.SAPBERT_KEY) return json({ error: "SAPBERT_KEY is not set" }, 503);
    if (!timingSafeEqual(request.headers.get("authorization") || "", `Bearer ${env.SAPBERT_KEY}`)) {
      return json({ error: "unauthorized" }, 401);     // checked here so strangers never wake the container
    }
    const post = request.method === "POST" && (path === "/match" || path === "/parse");
    if (!post && !(path === "/health" && request.method === "GET")) {
      return json({ error: "not found" }, 404);
    }
    const limit = path === "/parse" ? MAX_PDF : MAX_BODY;
    if (Number(request.headers.get("content-length") || 0) > limit) return json({ error: "request too large" }, 413);
    // One instance by name keeps the model warm for everyone; max_instances leaves room for a rollout.
    return getContainer(env.SAPBERT, "main").fetch(request);
  },
};
