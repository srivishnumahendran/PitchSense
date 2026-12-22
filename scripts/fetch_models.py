"""Download the four runtime models from their published sources and verify them.

Sources (see ATTRIBUTION.md):
  * ball  - Ultralytics YOLO26x COCO release weights (AGPL-3.0), byte-identical to
            https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26x.pt
  * keypoint / player / segmentation - models trained by Aditya Anil, published in the
            upstream repository github.com/SkaarFacee/pitch_sense_wip (Git LFS, pinned commit).
            That repository has no licence: use them only with the author's permission.

Every file is checked against models/runtime-models.sha256; nothing is kept on mismatch.

    python scripts/fetch_models.py            # into ./models
    python scripts/fetch_models.py --dest DIR # elsewhere (same relative layout)
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "models" / "runtime-models.sha256"
UPSTREAM_COMMIT = "58a64ab41bd6926ebe8596dc24938de76d050ac4"
UPSTREAM = f"https://media.githubusercontent.com/media/SkaarFacee/pitch_sense_wip/{UPSTREAM_COMMIT}/"
SOURCES = {
    "models/ball_model/yolo26_best.pt":
        "https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26x.pt",
    "models/keypoint_model/26n_pipeline/no_aug/weights/best.pt":
        UPSTREAM + "models/keypoint_model/26n_pipeline/no_aug/weights/best.pt",
    "models/player_model/best.pt": UPSTREAM + "models/player_model/best.pt",
    "models/segmentation/best.pt": UPSTREAM + "models/segmentation/best.pt",
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dest", type=Path, default=ROOT, help="root that receives models/... (default: repo)")
    args = ap.parse_args()
    expected = {}
    for line in MANIFEST.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            digest, rel = line.split(maxsplit=1)
            expected[rel.strip()] = digest
    assert set(expected) == set(SOURCES), "manifest and SOURCES disagree"
    failures = 0
    for rel, url in SOURCES.items():
        target = args.dest / rel
        if target.is_file() and _sha256(target) == expected[rel]:
            print(f"ok (present)  {rel}")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=target.parent, suffix=".part")
        os.close(fd)
        tmp_path = Path(tmp)
        try:
            print(f"downloading   {rel}")
            with urllib.request.urlopen(url, timeout=120) as resp, tmp_path.open("wb") as out:
                while chunk := resp.read(1 << 20):
                    out.write(chunk)
            got = _sha256(tmp_path)
            if got != expected[rel]:
                print(f"HASH MISMATCH {rel}: {got}", file=sys.stderr)
                failures += 1
                continue
            os.replace(tmp_path, target)
            print(f"ok            {rel}")
        finally:
            tmp_path.unlink(missing_ok=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
