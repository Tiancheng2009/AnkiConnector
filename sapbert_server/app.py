"""SapBERT matching service: the heavy part of "match my deck to AnKing", run in the cloud, not on the user's computer.

The add-on sends its shortlist (from the offline AnKing finder): the user's card texts, the AnKing candidate texts,
and which candidates to compare with each card. This service embeds every text with SapBERT ([CLS] vector,
L2-normalised), scores each card against its candidates by cosine similarity and returns them best first.
It keeps nothing: no card text or result is stored or logged.

    POST /match   {"queries": [str], "candidates": [str], "shortlist": [[candidate index, ...] per query] (optional:
                   omitted = every candidate), "top_k": int (default 5)}
               -> {"model": str, "results": [[[candidate index, score], ...best first] per query]}
    POST /match   {"queries": [str], "search": "anking", "top_k": int}: compare with EVERY AnKing note, using the
                   AnKing vectors built once by build_index.py (no AnKing text is kept, only note ids and vectors)
               -> {"model": str, "index": str, "results": [[[AnKing note id, score], ...best first] per query]}
                   409 if this server has no AnKing index (the add-on then sends a shortlist instead)
    POST /match   {"rerank": "medcpt", "queries": [str], "candidates": [str], "shortlist": [[candidate index, ...]]}:
                   score each (query, shortlisted candidate) pair with the MedCPT cross-encoder, which reads both texts
                   together (SapBERT compares two separately made vectors). The add-on sends the AnKing text of each
                   card's top SapBERT matches from the user's own AnKing deck, so the service still keeps no AnKing text.
               -> {"model": str, "results": [[[candidate index, score], ...in shortlist order] per query]}
                   409 if this server has no reranker (the add-on then ranks with SapBERT alone)
    POST /parse   (body: a PDF, Content-Type: application/pdf): read it with Docling for "Filter AnKing subdeck by
                   lectures" (docling_parse.py) -> {"model", "pages", "items": [{"page", "label", "level", "text"}]}
                   409 if this server has no Docling
    GET  /health  -> {"ok": true, "model": str ("" = no matching here), "anking_notes": int (0 = no index),
                      "reranker": str ("" = none), "parser": bool (Docling installed), "role": str,
                      "cpus": {"seen", "usable", "threads"}, "memory_mb": {"peak", "limit"}}
                   "cpus" says how many CPUs Python sees, how many it may really use (affinity and the cgroup CPU quota)
                   and how many threads the models run on, so a deploy can confirm no CPU is wasted on extra threads.
                   "memory_mb" is this process's peak memory so far and the container's limit (0 = unknown).

On Cloudflare it runs as two containers (wrangler.toml), chosen by SAPBERT_ROLE: "match" (SapBERT, the AnKing index and
MedCPT; no Docling) and "parse" (Docling only; /match answers 409). Unset or "all" runs everything in one process, for
local testing.

Auth: if SAPBERT_KEY is set, requests need "Authorization: Bearer <SAPBERT_KEY>" (the relay adds it); unset = open,
for local testing only. Runs with: python app.py (PORT, default 8080; MODEL_DIR, default ./model; MEDCPT_DIR, default
./medcpt: the reranker, left out when that folder has no model).
"""

from __future__ import annotations

import hmac
import json
import math
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

import numpy as np

MODEL_NAME = "SapBERT-from-PubMedBERT-fulltext (int8 ONNX)"
MAX_BODY = 8 * 1024 * 1024
MAX_QUERIES = 2000
MAX_CANDIDATES = 40000
MAX_TEXT_CHARS = 1000
MAX_TOKENS = 128          # cards are sentences, not just entity names (SapBERT itself was trained at 25)
BATCH = 32
MAX_TOP_K = 50
RERANK_MODEL = "MedCPT-Cross-Encoder (int8 ONNX)"
MAX_PAIR_TOKENS = 256     # card + AnKing card together
MAX_PDF_BYTES = 40 * 1024 * 1024   # /parse (docling_parse.py)
MAX_PAIRS = 4000          # (query, candidate) pairs per rerank request: ~70 s on one vCPU
INDEX_FILE = os.environ.get("ANKING_INDEX", os.path.join(os.path.dirname(os.path.abspath(__file__)), "index",
                                                         "anking_index.npz"))


class NoIndex(Exception):
    pass


class NoParser(Exception):
    pass


class NoReranker(Exception):
    pass


class AnkingIndex:
    """Unit-length SapBERT vectors of every AnKing note (float16 on disk, float32 in memory), with their note ids."""

    def __init__(self, ids: np.ndarray, vecs: np.ndarray, name: str = "") -> None:
        self.ids, self.vecs, self.name = ids.astype(np.int64), vecs.astype(np.float32), name

    @classmethod
    def load(cls, path: str) -> "AnkingIndex | None":
        if not os.path.exists(path):
            return None
        with np.load(path) as z:
            return cls(z["ids"], z["vecs"], str(z["name"]) if "name" in z else "")

    def search(self, qv: np.ndarray, top_k: int) -> list[list[list]]:
        out = []
        for start in range(0, len(qv), 256):
            sims = qv[start:start + 256] @ self.vecs.T
            k = min(top_k, sims.shape[1])
            part = np.argpartition(-sims, k - 1, axis=1)[:, :k]
            for row, cand in zip(sims, part):
                order = cand[np.argsort(-row[cand], kind="stable")]
                out.append([[int(self.ids[j]), round(float(row[j]), 4)] for j in order])
        return out


class BadRequest(ValueError):
    pass


class NoMatcher(Exception):
    pass


def usable_cpus() -> int:
    """The CPUs this process may really use: its CPU affinity, capped by the cgroup CPU quota. onnxruntime's default
    (intra_op_num_threads = 0) counts every core of the machine and ignores both, so on a 1-vCPU container on a bigger
    host it would start one thread per host core; those threads fight over the one vCPU (~20% more CPU billed)."""
    try:
        n = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        n = os.cpu_count() or 1
    try:
        with open("/sys/fs/cgroup/cpu.max") as f:      # cgroup v2: "<quota> <period>" or "max <period>"
            quota, period = f.read().split()[:2]
        if quota != "max":
            n = min(n, max(1, math.ceil(int(quota) / int(period))))
    except (OSError, ValueError):
        pass
    return max(1, n)


def model_threads() -> int:
    """Threads for each model: THREADS if set (the Dockerfile sets it to the container's vCPUs), else usable_cpus()."""
    try:
        t = int(os.environ.get("THREADS", "0"))
    except ValueError:
        t = 0
    return t if t > 0 else usable_cpus()


def memory_mb() -> dict:
    """This process's peak memory so far and the container's memory limit (0 = unknown), in MB."""
    peak = 0
    try:
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024    # KB on Linux
    except (ImportError, OSError):
        pass
    limit = 0
    try:
        with open("/sys/fs/cgroup/memory.max") as f:
            v = f.read().strip()
        limit = 0 if v == "max" else int(v) // (1024 * 1024)
    except (OSError, ValueError):
        pass
    return {"peak": int(peak), "limit": limit}


def clean(text: str) -> str:
    """Plain text: no HTML tags, cloze markup reduced to its answer, collapsed whitespace, capped length."""
    text = re.sub(r"<[^>]+>", " ", str(text or ""))
    text = re.sub(r"\{\{c\d+::(.*?)(::[^}]*)?\}\}", r"\1", text, flags=re.S)
    text = re.sub(r"\b[0-9a-f]{32}(-[a-z]{2}-\d+)?\b", " ", text)  # image occlusion note ids, not content
    text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return re.sub(r"\s+", " ", text).strip()[:MAX_TEXT_CHARS]


def parse(body: Any) -> tuple[list[str], list[str], list[list[int]], int]:
    """Validate a /match request. Returns (queries, candidates, shortlist, top_k)."""
    if not isinstance(body, dict):
        raise BadRequest("body must be a JSON object")
    q, c = body.get("queries"), body.get("candidates")
    if not isinstance(q, list) or not isinstance(c, list) or not all(isinstance(t, str) for t in q + c):
        raise BadRequest("queries and candidates must be lists of strings")
    if len(q) > MAX_QUERIES or len(c) > MAX_CANDIDATES:
        raise BadRequest(f"at most {MAX_QUERIES} queries and {MAX_CANDIDATES} candidates per request")
    sl = body.get("shortlist")
    if sl is None:
        sl = [list(range(len(c)))] * len(q)
    if (not isinstance(sl, list) or len(sl) != len(q)
            or not all(isinstance(row, list) and all(isinstance(i, int) and not isinstance(i, bool)
                                                     and 0 <= i < len(c) for i in row) for row in sl)):
        raise BadRequest("shortlist must have one list of candidate indices per query")
    top_k = body.get("top_k", 5)
    if not isinstance(top_k, int) or isinstance(top_k, bool) or not 1 <= top_k <= MAX_TOP_K:
        raise BadRequest(f"top_k must be 1..{MAX_TOP_K}")
    return [clean(t) for t in q], [clean(t) for t in c], sl, top_k


def rank(qv: np.ndarray, cv: np.ndarray, shortlist: list[list[int]], top_k: int,
         q_empty: list[bool] | None = None, empty: list[bool] | None = None) -> list[list[list]]:
    """Cosine scores (vectors are already unit length) of each query against its shortlisted candidates. Texts that
    are empty after cleaning (image-only cards) never match anything."""
    out = []
    for i, row in enumerate(shortlist):
        row = [j for j in row if empty is None or not empty[j]]
        if not row or (q_empty is not None and q_empty[i]):
            out.append([])
            continue
        idx = np.asarray(sorted(set(row)), dtype=np.int64)
        scores = cv[idx] @ qv[i]
        order = np.argsort(-scores, kind="stable")[:top_k]
        out.append([[int(idx[j]), round(float(scores[j]), 4)] for j in order])
    return out


def rerank(body: Any, cross: Callable[[list[tuple[str, str]]], np.ndarray] | None) -> dict:
    """/match with "rerank": a cross-encoder score for every shortlisted (query, candidate) pair, in shortlist order.
    Pairs where either text is empty after cleaning (image-only cards) get no score."""
    if cross is None:
        raise NoReranker()
    if body.get("shortlist") is None:
        raise BadRequest("rerank needs a shortlist")
    queries, candidates, shortlist, _ = parse({**body, "top_k": 1})
    pairs = [(i, j) for i, row in enumerate(shortlist) for j in row if queries[i] and candidates[j]]
    if len(pairs) > MAX_PAIRS:
        raise BadRequest(f"at most {MAX_PAIRS} pairs per rerank request")
    scores = cross([(queries[i], candidates[j]) for i, j in pairs]) if pairs else np.zeros(0, dtype=np.float32)
    out: list[list[list]] = [[] for _ in queries]
    for (i, j), v in zip(pairs, scores):
        out[i].append([int(j), round(float(v), 3)])
    return {"model": RERANK_MODEL, "results": out}


def match(body: Any, embed: Callable[[list[str]], np.ndarray] | None, index: "AnkingIndex | None" = None,
          cross: Callable[[list[tuple[str, str]]], np.ndarray] | None = None) -> dict:
    """The whole /match: only the candidates some query needs are embedded (or none, with the stored AnKing index)."""
    if embed is None:
        raise NoMatcher()
    if isinstance(body, dict) and body.get("rerank") is not None:
        if body.get("rerank") != "medcpt":
            raise BadRequest('rerank must be "medcpt"')
        return rerank(body, cross)
    if isinstance(body, dict) and body.get("search") == "anking":
        if index is None:
            raise NoIndex()
        queries, _, _, top_k = parse({**body, "candidates": [], "shortlist": [[] for _ in body.get("queries") or []]
                                      if isinstance(body.get("queries"), list) else None})
        qv = embed(queries) if queries else np.zeros((0, index.vecs.shape[1]), dtype=np.float32)
        found = index.search(qv, top_k)
        # a card with no text (image only) has nothing to compare
        return {"model": MODEL_NAME, "index": index.name,
                "results": [row if q else [] for q, row in zip(queries, found)]}
    queries, candidates, shortlist, top_k = parse(body)
    needed = sorted({i for row in shortlist for i in row})
    cv = np.zeros((len(candidates), 1), dtype=np.float32)
    qv = embed(queries) if queries else np.zeros((0, 1), dtype=np.float32)
    if needed:
        vecs = embed([candidates[i] for i in needed])
        cv = np.zeros((len(candidates), vecs.shape[1]), dtype=np.float32)
        cv[needed] = vecs
    return {"model": MODEL_NAME, "results": rank(qv, cv, shortlist, top_k, [not q for q in queries],
                                                 [not c for c in candidates])}


class Embedder:
    """SapBERT on onnxruntime: [CLS] of the last layer, L2-normalised."""

    def __init__(self, model_dir: str) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tok = Tokenizer.from_file(os.path.join(model_dir, "tokenizer.json"))
        self.tok.enable_truncation(MAX_TOKENS)
        self.tok.enable_padding(pad_id=0, pad_token="[PAD]")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = model_threads()
        self.sess = ort.InferenceSession(os.path.join(model_dir, "sapbert.onnx"), opts,
                                         providers=["CPUExecutionProvider"])
        self.lock = threading.Lock()

    def __call__(self, texts: list[str]) -> np.ndarray:
        out = []
        # shortest first so each batch pads little; put back in order afterwards
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        for start in range(0, len(order), BATCH):
            chunk = [texts[i] or "-" for i in order[start:start + BATCH]]
            enc = self.tok.encode_batch(chunk)
            feed = {"input_ids": np.array([e.ids for e in enc], dtype=np.int64),
                    "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64),
                    "token_type_ids": np.array([e.type_ids for e in enc], dtype=np.int64)}
            with self.lock:
                hidden = self.sess.run(["last_hidden_state"], feed)[0]
            out.append(hidden[:, 0, :])
        vecs = np.concatenate(out) if out else np.zeros((0, 768), dtype=np.float32)
        vecs = vecs / np.maximum(np.linalg.norm(vecs, axis=1, keepdims=True), 1e-12)
        result = np.empty_like(vecs)
        result[order] = vecs
        return result.astype(np.float32)


class CrossEncoder:
    """MedCPT cross-encoder on onnxruntime: one relevance score (a logit, roughly -10 to 15) per (card, AnKing card)
    pair. Trained by NCBI on 18M PubMed search pairs; reads both texts at once, so it notices when two cards share a
    topic but test different facts."""

    def __init__(self, model_dir: str) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tok = Tokenizer.from_file(os.path.join(model_dir, "tokenizer.json"))
        self.tok.enable_truncation(MAX_PAIR_TOKENS)
        self.tok.enable_padding(pad_id=0, pad_token="[PAD]")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = model_threads()
        self.sess = ort.InferenceSession(os.path.join(model_dir, "medcpt.onnx"), opts,
                                         providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.sess.get_inputs()}
        self.lock = threading.Lock()

    @staticmethod
    def available(model_dir: str) -> bool:
        return all(os.path.exists(os.path.join(model_dir, f)) for f in ("medcpt.onnx", "tokenizer.json"))

    def __call__(self, pairs: list[tuple[str, str]]) -> np.ndarray:
        out = np.zeros(len(pairs), dtype=np.float32)
        order = sorted(range(len(pairs)), key=lambda i: len(pairs[i][0]) + len(pairs[i][1]))  # little padding
        for start in range(0, len(order), BATCH):
            idx = order[start:start + BATCH]
            enc = self.tok.encode_batch([pairs[i] for i in idx])
            feed = {"input_ids": np.array([e.ids for e in enc], dtype=np.int64),
                    "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64)}
            if "token_type_ids" in self.inputs:
                feed["token_type_ids"] = np.array([e.type_ids for e in enc], dtype=np.int64)
            with self.lock:
                logits = self.sess.run(None, feed)[0]
            out[idx] = logits[:, 0]
        return out


def make_handler(embed: Callable[[list[str]], np.ndarray] | None, key: str, index: "AnkingIndex | None" = None,
                 cross: Callable[[list[tuple[str, str]]], np.ndarray] | None = None,
                 parse_pdf: Callable[[bytes, str], dict] | None = None, role: str = "all") -> type:
    class Handler(BaseHTTPRequestHandler):
        server_version = "SapBERTMatch"

        def log_message(self, *args: Any) -> None:  # no request logging: bodies hold card text
            pass

        def _reply(self, status: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _authorized(self) -> bool:
            if not key:
                return True
            given = self.headers.get("Authorization", "")
            return hmac.compare_digest(given.encode(), f"Bearer {key}".encode())

        def do_GET(self) -> None:
            if self.path.rstrip("/") in ("", "/health"):
                return self._reply(200, {"ok": True, "model": MODEL_NAME if embed is not None else "",
                                         "anking_notes": 0 if index is None else len(index.ids),
                                         "reranker": RERANK_MODEL if cross is not None else "",
                                         "parser": parse_pdf is not None, "role": role,
                                         "cpus": {"seen": os.cpu_count() or 0, "usable": usable_cpus(),
                                                  "threads": model_threads()},
                                         "memory_mb": memory_mb()})
            self._reply(404, {"error": "not found"})

        def _parse(self) -> None:
            if parse_pdf is None:
                return self._reply(409, {"error": "this server can't read PDFs"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 < length <= MAX_PDF_BYTES:
                return self._reply(413, {"error": f"the PDF must be 1..{MAX_PDF_BYTES} bytes"})
            data = self.rfile.read(length)
            name = re.sub(r"[^\w .()-]", "_", self.headers.get("X-Filename") or "lecture.pdf")[:120]
            try:
                self._reply(200, parse_pdf(data, name))
            except NoParser:
                self._reply(409, {"error": "this server can't read PDFs"})
            except ValueError as e:
                self._reply(400, {"error": str(e)[:200]})
            except Exception:  # noqa: BLE001 - never echo internals (or PDF text) back
                self._reply(422, {"error": "Docling couldn't read this PDF"})

        def do_POST(self) -> None:
            if self.path.rstrip("/") == "/parse":
                if not self._authorized():
                    return self._reply(401, {"error": "unauthorized"})
                return self._parse()
            if self.path.rstrip("/") != "/match":
                return self._reply(404, {"error": "not found"})
            if not self._authorized():
                return self._reply(401, {"error": "unauthorized"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 < length <= MAX_BODY:
                return self._reply(413, {"error": f"body must be 1..{MAX_BODY} bytes"})
            try:
                body = json.loads(self.rfile.read(length))
                self._reply(200, match(body, embed, index, cross))
            except NoMatcher:
                self._reply(409, {"error": "this server only reads PDFs; matching is on the SapBERT container"})
            except NoIndex:
                self._reply(409, {"error": "this server has no AnKing index; send a shortlist"})
            except NoReranker:
                self._reply(409, {"error": "this server has no reranker; rank with SapBERT alone"})
            except (BadRequest, ValueError) as e:
                self._reply(400, {"error": str(e)})
            except Exception:  # noqa: BLE001 - never echo internals (or card text) back
                self._reply(500, {"error": "internal error"})

    return Handler


def main() -> None:
    role = (os.environ.get("SAPBERT_ROLE") or "all").strip().lower()
    if role not in ("all", "match", "parse"):
        raise SystemExit(f"SAPBERT_ROLE must be all, match or parse (got {role!r})")
    here = os.path.dirname(os.path.abspath(__file__))
    port = int(os.environ.get("PORT", "8080"))
    embed, index, cross, parse_pdf = None, None, None, None
    if role != "parse":
        embed = Embedder(os.environ.get("MODEL_DIR", os.path.join(here, "model")))
        index = AnkingIndex.load(INDEX_FILE)
        medcpt_dir = os.environ.get("MEDCPT_DIR", os.path.join(here, "medcpt"))
        cross = CrossEncoder(medcpt_dir) if CrossEncoder.available(medcpt_dir) else None
    if role != "match":
        try:
            import importlib.util

            if importlib.util.find_spec("docling") is not None:
                import sys

                sys.path.insert(0, here)
                import docling_parse

                def parse_pdf(data: bytes, name: str) -> dict:
                    try:
                        return docling_parse.parse(data, name)
                    except docling_parse.NoDocling:
                        raise NoParser() from None
        except Exception:  # noqa: BLE001 - matching works without it
            parse_pdf = None
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(embed, os.environ.get("SAPBERT_KEY", ""), index,
                                                                 cross, parse_pdf, role))
    print(f"SapBERT service ({role}) listening on :{port}; matcher: {'SapBERT' if embed else 'none'}; AnKing index: "
          f"{'none' if index is None else f'{len(index.ids)} notes ({index.name})'}; "
          f"reranker: {RERANK_MODEL if cross else 'none'}; PDF reader: {'Docling' if parse_pdf else 'none'}; "
          f"threads: {model_threads()} of {usable_cpus()} usable CPUs", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
