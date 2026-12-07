"""Refresh pdf_bundle/ (the on-computer PDF reader's libraries, see anking_pdf.py) from npm at the versions pinned in
anking_pdf.py, and print the SHA-256 of each file for anking_pdf.BUNDLE. Needs Node's npm. Run from the repo root:

    python scripts/update_pdf_bundle.py
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import anking_pdf  # noqa: E402

SOURCES = {   # bundle file -> path inside node_modules
    "pdf.min.mjs": "pdfjs-dist/legacy/build/pdf.min.mjs",
    "pdf.worker.min.mjs": "pdfjs-dist/legacy/build/pdf.worker.min.mjs",
    "tesseract.min.js": "tesseract.js/dist/tesseract.min.js",
    "worker.min.js": "tesseract.js/dist/worker.min.js",
    "tesseract-core-simd-lstm.wasm.js": "tesseract.js-core/tesseract-core-simd-lstm.wasm.js",
    "tesseract-core-lstm.wasm.js": "tesseract.js-core/tesseract-core-lstm.wasm.js",
    "eng.traineddata.gz": "@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz",
}


def main() -> None:
    packages = [f"pdfjs-dist@{anking_pdf.PDFJS_VERSION}", f"tesseract.js@{anking_pdf.TESSERACT_JS_VERSION}",
                f"tesseract.js-core@{anking_pdf.TESSERACT_JS_VERSION}", "@tesseract.js-data/eng@1.0.0"]
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["npm", "init", "-y"], cwd=tmp, check=True, capture_output=True)
        subprocess.run(["npm", "install", "--ignore-scripts", "--no-audit", "--no-fund", *packages], cwd=tmp, check=True)
        out = os.path.join(ROOT, anking_pdf.BUNDLE_DIR)
        os.makedirs(out, exist_ok=True)
        for name, rel in SOURCES.items():
            shutil.copyfile(os.path.join(tmp, "node_modules", rel), os.path.join(out, name))
            with open(os.path.join(out, name), "rb") as f:
                print(f'    "{name}": "{hashlib.sha256(f.read()).hexdigest()}",')


if __name__ == "__main__":
    main()
