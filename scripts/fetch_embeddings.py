"""Explicitly fetch public MiniLM artifacts into this checkout; no incident data is sent."""

from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen
import json

REPO = "https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
HASHES = {
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    "model.onnx": "4278337fd0ff3c68bfb6291042cad8ab363e1d9fbc43dcb499fe91c871902474",
}
FILES = {"tokenizer.json": "tokenizer.json", "model.onnx": "onnx/model_qint8_arm64.onnx"}
DESTINATION = Path(".incidentiq/ai/models")


def main():
    DESTINATION.mkdir(parents=True, exist_ok=True)
    revision = REVISION
    hashes = {}
    for name, remote in FILES.items():
        digest = sha256()
        pending = DESTINATION / (name + ".download")
        with urlopen(f"{REPO}/resolve/{revision}/{remote}", timeout=90) as source, pending.open("wb") as target:
            for data in iter(lambda: source.read(1024 * 1024), b""):
                target.write(data)
                digest.update(data)
        if digest.hexdigest() != HASHES[name]:
            raise ValueError(f"Unexpected checksum for {name}")
        pending.replace(DESTINATION / name)
        hashes[name] = digest.hexdigest()
    (DESTINATION / "model.json").write_text(json.dumps({
        "model": "sentence-transformers/all-MiniLM-L6-v2", "revision": revision, "hashes": hashes,
    }, indent=2) + "\n")
    print(revision, hashes)


if __name__ == "__main__":
    main()
