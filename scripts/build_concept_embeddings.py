"""Convert a Model2Vec static embedding model into one of the add-on's compact files in anking_bundle/.

Run once by a developer, not by the add-on (the add-on only reads the result, offline):
    python scripts/build_concept_embeddings.py <model folder> <out file> <source name>
<model folder> holds the model's model.safetensors, tokenizer.json and config.json. The two files the add-on ships:
  anking_bundle/embed_pubmedbert.bin.gz   from https://huggingface.co/NeuML/pubmedbert-base-embeddings-8M (Apache-2.0),
                                          downloaded as is
  anking_bundle/embed_sapbert.bin.gz      from https://huggingface.co/cambridgeltl/SapBERT-from-PubMedBERT-fulltext
                                          (Apache-2.0), made static with Model2Vec first (needs torch, run once):
        from model2vec.distill import distill
        distill(model_name="<SapBERT folder>", pca_dims=256).save_pretrained("<model folder>")

The file: gzip of MAGIC, a 4-byte header length, a JSON header (vocab, dim, source, license), then the vectors as
int8 (one row per token, scaled by that row's largest value) and one float32 scale per row. int8 keeps the add-on
download small (about 7 MB instead of 31 MB) and changes cosine similarities by well under 0.01.
Standard library only (no numpy), like the add-on.
"""
import array
import gzip
import json
import os
import struct
import sys

MAGIC = b"AKEM1"
LICENSE = "Apache-2.0"


def read_safetensors(path):
    """The one tensor of a Model2Vec model.safetensors -> (rows, dim, array of float32)."""
    with open(path, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        header = json.loads(f.read(n))
        name = next(k for k in header if k != "__metadata__")
        info = header[name]
        start, end = info["data_offsets"]
        f.seek(8 + n + start)
        raw = f.read(end - start)
    if info["dtype"] == "F32":
        data = array.array("f")
        data.frombytes(raw)
        if sys.byteorder == "big":
            data.byteswap()
    elif info["dtype"] == "F16":
        data = array.array("f", struct.unpack(f"<{len(raw) // 2}e", raw))
    else:
        raise ValueError(f"expected F32 or F16 embeddings, got {info['dtype']}")
    rows, dim = info["shape"]
    return rows, dim, data


def main(folder, out, source):
    tok = json.load(open(os.path.join(folder, "tokenizer.json"), encoding="utf-8"))
    config = json.load(open(os.path.join(folder, "config.json"), encoding="utf-8"))
    model = tok["model"]
    if model["type"] != "WordPiece" or tok["normalizer"]["type"] != "BertNormalizer":
        raise ValueError("only BERT WordPiece tokenizers are supported")
    vocab = [None] * len(model["vocab"])
    for word, i in model["vocab"].items():
        vocab[i] = word
    rows, dim, data = read_safetensors(os.path.join(folder, "model.safetensors"))
    if rows != len(vocab):
        raise ValueError(f"{rows} vectors for {len(vocab)} tokens")
    q = array.array("b")
    scales = array.array("f")
    for r in range(rows):
        row = data[r * dim:(r + 1) * dim]
        top = max(abs(x) for x in row) or 1.0
        scale = top / 127.0
        scales.append(scale)
        q.extend(max(-127, min(127, round(x / scale))) for x in row)
    header = {"version": 1, "dim": dim, "rows": rows, "vocab": vocab, "unk": model["unk_token"],
              "prefix": model["continuing_subword_prefix"], "max_word_chars": model["max_input_chars_per_word"],
              "lowercase": tok["normalizer"].get("lowercase", True), "normalize": config.get("normalize", True),
              "source": source, "license": LICENSE}
    hb = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if sys.byteorder == "big":
        scales.byteswap()
    with gzip.open(out, "wb", compresslevel=9) as f:
        f.write(MAGIC + len(hb).to_bytes(4, "little") + hb)
        f.write(q.tobytes())
        f.write(scales.tobytes())
    print(f"wrote {out}: {rows} tokens x {dim} dims, {os.path.getsize(out) / 1e6:.1f} MB")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
