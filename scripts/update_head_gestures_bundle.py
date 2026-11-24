"""Refresh head_gestures_bundle/ (MediaPipe for head gestures) from npm and Google, checked against pinned hashes.

    python scripts/update_head_gestures_bundle.py

The add-on ships these files so head gestures work offline from the first use. To move to a new MediaPipe version,
change VERSION and the two archive/model hashes below, run this, then put the printed file hashes into
head_gestures.BUNDLE and run tests/test_head_gestures.py.
"""
import hashlib
import io
import os
import sys
import tarfile
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUNDLE = os.path.join(ROOT, "head_gestures_bundle")
VERSION = "0.10.35"
PACKAGE_URL = f"https://registry.npmjs.org/@mediapipe/tasks-vision/-/tasks-vision-{VERSION}.tgz"
PACKAGE_SHA256 = "84597a25e13d123b5f4cbe768bb72e97a2c28c7a465f0ace287d8cbe5246bff0"
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/"
             "face_landmarker.task")
MODEL_SHA256 = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
FROM_PACKAGE = {"package/vision_bundle.mjs": "vision_bundle.mjs",
                "package/wasm/vision_wasm_internal.js": "vision_wasm_internal.js",
                "package/wasm/vision_wasm_internal.wasm": "vision_wasm_internal.wasm"}


def fetch(url: str, sha256: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "build script"}), timeout=120) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != sha256:
        sys.exit(f"{url}: checksum doesn't match; nothing changed.")
    return data


def main() -> None:
    package = fetch(PACKAGE_URL, PACKAGE_SHA256)
    model = fetch(MODEL_URL, MODEL_SHA256)
    files = {"face_landmarker.task": model}
    with tarfile.open(fileobj=io.BytesIO(package), mode="r:gz") as tar:
        for member, name in FROM_PACKAGE.items():
            files[name] = tar.extractfile(member).read()   # by name only: nothing else in the archive is written
    os.makedirs(BUNDLE, exist_ok=True)
    for name, data in files.items():
        with open(os.path.join(BUNDLE, name), "wb") as f:
            f.write(data)
        print(f'    "{name}": "{hashlib.sha256(data).hexdigest()}",')


if __name__ == "__main__":
    main()
