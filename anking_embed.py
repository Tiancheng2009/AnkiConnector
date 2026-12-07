"""Text embeddings for the concept check, offline and in plain Python (no numpy: Anki doesn't ship it).

Two "static" (Model2Vec) embedding models, both Apache-2.0: every WordPiece token has a fixed 256-number vector, and
a text's vector is the mean of its tokens' vectors, normalised to length 1. Cosine similarity of two vectors (their
dot product) measures how alike two texts are.
  pubmedbert  NeuML/pubmedbert-base-embeddings-8M: PubMedBERT sentence embeddings, distilled and trained by NeuML.
  sapbert     cambridgeltl/SapBERT-from-PubMedBERT-fulltext, distilled with Model2Vec. SapBERT was trained on UMLS
              synonyms to put names of the same medical concept together and different concepts apart.
Running the full transformers would need PyTorch or ONNX in Anki; static vectors keep it to a table lookup.

The vectors ship in anking_bundle/embed_<name>.bin.gz, made by scripts/build_concept_embeddings.py (int8 per row
plus a scale). This module rebuilds the BERT tokenizer (BertNormalizer + BertPreTokenizer + WordPiece) so the token
ids match the models' own tokenizers exactly.
"""

from __future__ import annotations

import array
import gzip
import json
import math
import operator
import os
import sys
import threading
import unicodedata

BUNDLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "anking_bundle")
MODELS = ("pubmedbert", "sapbert")
MAGIC = b"AKEM1"
MAX_TOKENS = 512           # like the reference encoder's default truncation

_models: dict[str, "Embedder"] = {}
_lock = threading.Lock()


def path(name: str) -> str:
    return os.path.join(BUNDLE, f"embed_{name}.bin.gz")


def load(name: str) -> "Embedder":
    """One of MODELS, loaded once (~0.1 s)."""
    with _lock:
        if name not in _models:
            _models[name] = Embedder.load(path(name))
        return _models[name]


def available() -> bool:
    return all(os.path.exists(path(n)) for n in MODELS)


def _is_punct(ch: str) -> bool:
    cp = ord(ch)
    if 33 <= cp <= 47 or 58 <= cp <= 64 or 91 <= cp <= 96 or 123 <= cp <= 126:
        return True
    return unicodedata.category(ch).startswith("P")


def _is_cjk(cp: int) -> bool:
    return (0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF or 0x20000 <= cp <= 0x2A6DF or 0x2A700 <= cp <= 0x2B73F
            or 0x2B740 <= cp <= 0x2B81F or 0x2B820 <= cp <= 0x2CEAF or 0xF900 <= cp <= 0xFAFF or 0x2F800 <= cp <= 0x2FA1F)


class Embedder:
    def __init__(self, header: dict, vectors: array.array, scales: array.array):
        self.dim = header["dim"]
        self.vocab = {w: i for i, w in enumerate(header["vocab"])}
        self.unk = self.vocab.get(header["unk"])
        self.prefix = header["prefix"]
        self.max_word_chars = header["max_word_chars"]
        self.lowercase = header["lowercase"]
        self.source = header.get("source", "")
        self.vectors, self.scales = vectors, scales
        self._words: dict[str, list[int]] = {}
        self._rows: dict[int, list[float]] = {}

    @classmethod
    def load(cls, path: str) -> "Embedder":
        with gzip.open(path, "rb") as f:
            if f.read(len(MAGIC)) != MAGIC:
                raise ValueError("not an answer-embeddings file")
            header = json.loads(f.read(int.from_bytes(f.read(4), "little")).decode("utf-8"))
            vectors = array.array("b")
            vectors.frombytes(f.read(header["rows"] * header["dim"]))
            scales = array.array("f")
            scales.frombytes(f.read(header["rows"] * 4))
        if sys.byteorder == "big":
            scales.byteswap()
        return cls(header, vectors, scales)

    # ---------------------------------------------------------------- tokenizer (BERT uncased WordPiece)

    def _normalize(self, text: str) -> str:
        out = []
        for ch in text:
            cp = ord(ch)
            if cp == 0 or cp == 0xFFFD or (unicodedata.category(ch).startswith("C") and ch not in "\t\n\r"):
                continue
            if ch in "\t\n\r" or unicodedata.category(ch) == "Zs":
                out.append(" ")
            elif _is_cjk(cp):
                out.append(f" {ch} ")
            else:
                out.append(ch)
        text = "".join(out)
        if self.lowercase:
            text = unicodedata.normalize("NFD", text.lower())
            text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
        return text

    def words(self, text: str) -> list[str]:
        """Pre-tokenized words: split on whitespace, each punctuation mark its own word."""
        out = []
        for chunk in self._normalize(text).split():
            word = ""
            for ch in chunk:
                if _is_punct(ch):
                    if word:
                        out.append(word)
                    out.append(ch)
                    word = ""
                else:
                    word += ch
            if word:
                out.append(word)
        return out

    def word_ids(self, word: str) -> list[int]:
        """WordPiece ids of one pre-tokenized word (greedy longest match); unknown -> [unk]."""
        if word in self._words:
            return self._words[word]
        ids: list[int] = []
        if len(word) > self.max_word_chars:
            ids = [self.unk]
        else:
            start = 0
            while start < len(word):
                end, found = len(word), None
                while start < end:
                    piece = word[start:end] if start == 0 else self.prefix + word[start:end]
                    if piece in self.vocab:
                        found = self.vocab[piece]
                        break
                    end -= 1
                if found is None:
                    ids = [self.unk]
                    break
                ids.append(found)
                start = end
        self._words[word] = ids
        return ids

    def token_ids(self, text: str) -> list[int]:
        """Token ids like the model's tokenizer (no [CLS]/[SEP]), unknown tokens dropped, at most MAX_TOKENS."""
        ids = [i for w in self.words(text) for i in self.word_ids(w)][:MAX_TOKENS]
        return [i for i in ids if i != self.unk]

    # ---------------------------------------------------------------- vectors

    def _row(self, i: int) -> list[float]:
        row = self._rows.get(i)
        if row is None:
            s, d = self.scales[i], self.dim
            row = self._rows[i] = [x * s for x in self.vectors[i * d:(i + 1) * d]]
        return row

    def mean(self, ids: list[int]) -> list[float] | None:
        """Unit-length mean of the tokens' vectors (None for no tokens)."""
        if not ids:
            return None
        acc = list(self._row(ids[0]))
        add = operator.add
        for i in ids[1:]:
            acc = list(map(add, acc, self._row(i)))
        norm = math.sqrt(sum(a * a for a in acc)) or 1.0
        return [a / norm for a in acc]

    def embed(self, text: str) -> list[float] | None:
        return self.mean(self.token_ids(text))


def cosine(a: list[float] | None, b: list[float] | None) -> float:
    """Cosine of two unit vectors (0 when either is missing)."""
    if a is None or b is None:
        return 0.0
    return sum(x * y for x, y in zip(a, b))
