"""Build step: download SapBERT from Hugging Face, export it to ONNX and quantize it to int8 (~110 MB).

Runs once, in the Docker build (or by hand for local testing). Needs torch + transformers + onnx + onnxruntime;
the running server needs only onnxruntime + tokenizers + numpy.

    python export_onnx.py OUT_DIR
"""
import os
import sys

# SAPBERT_SOURCE: a local folder with the downloaded model files instead of the Hugging Face name.
MODEL = os.environ.get("SAPBERT_SOURCE") or "cambridgeltl/SapBERT-from-PubMedBERT-fulltext"
REVISION = os.environ.get("SAPBERT_REVISION", "main")


def main(out: str) -> None:
    import torch
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from transformers import AutoModel, AutoTokenizer

    os.makedirs(out, exist_ok=True)
    tok = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    model = AutoModel.from_pretrained(MODEL, revision=REVISION).eval()
    tok.save_pretrained(out)  # tokenizer.json is what the server loads

    class Encoder(torch.nn.Module):  # keyword arguments: BertModel.forward's positional order changes between versions
        def __init__(self, bert):
            super().__init__()
            self.bert = bert

        def forward(self, input_ids, attention_mask, token_type_ids):
            return self.bert(input_ids=input_ids, attention_mask=attention_mask,
                             token_type_ids=token_type_ids).last_hidden_state

    sample = tok(["aspirin irreversibly inhibits COX"], return_tensors="pt")
    full = os.path.join(out, "sapbert_fp32.onnx")
    with torch.no_grad():
        torch.onnx.export(
            Encoder(model), (sample["input_ids"], sample["attention_mask"], sample["token_type_ids"]), full,
            input_names=["input_ids", "attention_mask", "token_type_ids"], output_names=["last_hidden_state"],
            dynamic_axes={k: {0: "batch", 1: "seq"} for k in ("input_ids", "attention_mask", "token_type_ids",
                                                               "last_hidden_state")},
            opset_version=17, dynamo=False)
    quantize_dynamic(full, os.path.join(out, "sapbert.onnx"), weight_type=QuantType.QInt8)
    os.remove(full)
    print("wrote", sorted(os.listdir(out)))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "model")
