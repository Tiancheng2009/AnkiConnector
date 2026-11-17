"""SapBERT (cambridgeltl/SapBERT-from-PubMedBERT-fulltext) text embeddings, used by Find AnKing cards for a PDF.

Anki's Python has no torch, so the model runs on a server: the text is sent over HTTPS to an inference endpoint
(Hugging Face's feature-extraction API by default) and the [CLS] vector of each text comes back. No internet means
no embeddings, so the PDF finder doesn't work offline (it checks with require_online() before it starts).

Settings in config.json (all optional):
  sapbert_url    the endpoint (default: Hugging Face's feature-extraction API for the model above)
  sapbert_token  an access token sent as "Authorization: Bearer ..." (Hugging Face asks for one)

What is sent: the PDF's passages and the text of candidate AnKing notes. Nothing else, and never anything from
your own decks. The pure helpers (no Anki) are first so tests can use them.
"""

from __future__ import annotations

import hashlib
import json
import math
import socket
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

MODEL = "cambridgeltl/SapBERT-from-PubMedBERT-fulltext"
DEFAULT_URL = f"https://api-inference.huggingface.co/pipeline/feature-extraction/{MODEL}"
BATCH = 32            # texts per request
TIMEOUT = 60          # seconds per request (the model may need a moment to wake up)
CHECK_TIMEOUT = 5     # seconds for the "is there internet" check
MAX_CHARS = 1000      # longer text is cut before it is sent

_cache: dict[str, list[float]] = {}
_cache_lock = threading.Lock()


class OfflineError(RuntimeError):
    """The embedding service can't be reached (no internet, or the service is down)."""


def _config() -> dict:
    try:
        from aqt import mw

        return mw.addonManager.getConfig(__name__.split(".")[0]) or {}
    except Exception:  # noqa: BLE001 - tests and non-Anki use fall back to the defaults
        return {}


def endpoint() -> str:
    return str(_config().get("sapbert_url") or DEFAULT_URL)


def _host_port(url: str) -> tuple[str, int]:
    parts = urllib.parse.urlsplit(url)
    return parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80)


def require_online() -> None:
    """Raise OfflineError unless the embedding service's host can be reached. Tests replace this."""
    host, port = _host_port(endpoint())
    try:
        with socket.create_connection((host, port), timeout=CHECK_TIMEOUT):
            return
    except OSError as e:
        raise OfflineError(f"can't reach {host} ({e})") from e


def cls_vector(item: object) -> list[float]:
    """One text's vector from the service's answer: a flat list (already pooled), or a list of per-token vectors
    (possibly wrapped in one more list), in which case SapBERT's [CLS] token, the first one, is used."""
    while isinstance(item, list) and item and isinstance(item[0], list):
        item = item[0]
    if not isinstance(item, list) or not item or not all(isinstance(x, (int, float)) for x in item):
        raise ValueError("unexpected answer from the embedding service")
    return [float(x) for x in item]


def parse_response(payload: object, n: int) -> list[list[float]]:
    if isinstance(payload, dict):
        raise ValueError(str(payload.get("error") or "unexpected answer from the embedding service"))
    if not isinstance(payload, list) or len(payload) != n:
        raise ValueError("the embedding service answered with the wrong number of vectors")
    return [cls_vector(item) for item in payload]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _key(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _request(texts: list[str]) -> list[list[float]]:
    """One call to the service. Network trouble raises OfflineError; anything else a ValueError."""
    body = json.dumps({"inputs": texts, "options": {"wait_for_model": True}}).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "aiconnector-anki"}
    token = str(_config().get("sapbert_token") or "")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(endpoint(), data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return parse_response(json.loads(resp.read().decode("utf-8")), len(texts))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise ValueError("the embedding service refused the request; set sapbert_token in the add-on's config "
                             "(a Hugging Face access token)") from e
        if e.code >= 500 or e.code == 429:
            raise OfflineError(f"the embedding service is unavailable (HTTP {e.code})") from e
        raise ValueError(f"the embedding service answered HTTP {e.code}") from e
    except (urllib.error.URLError, socket.timeout, ConnectionError, TimeoutError) as e:
        raise OfflineError(f"can't reach the embedding service ({getattr(e, 'reason', e)})") from e


def embed(texts: list[str], progress: Callable[[int, int], None] | None = None) -> list[list[float]]:
    """SapBERT vectors for the texts, in order (repeated texts are only sent once, and remembered while Anki runs)."""
    clipped = [t[:MAX_CHARS] for t in texts]
    with _cache_lock:
        missing = list(dict.fromkeys(t for t in clipped if _key(t) not in _cache))
    done = 0
    for start in range(0, len(missing), BATCH):
        chunk = missing[start:start + BATCH]
        vectors = _request(chunk)
        with _cache_lock:
            for t, v in zip(chunk, vectors):
                _cache[_key(t)] = v
        done += len(chunk)
        if progress:
            progress(done, len(missing))
    with _cache_lock:
        return [_cache[_key(t)] for t in clipped]
