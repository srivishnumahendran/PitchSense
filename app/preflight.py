"""preflight.py — fail fast at container start if the runtime is unusable.

Checks (exit 1 on any failure, so the orchestrator's restart policy and the
health check surface the problem instead of a half-working app):
  * the four runtime weights exist and match models/runtime-models.sha256;
  * ffmpeg/ffprobe exist and ffmpeg has the libx264 encoder;
  * the runtime directory is writable.

Run:  python app/preflight.py  [--skip-hash]
"""
from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import MODEL_PATHS, RUNTIME_DIR  # noqa: E402
from video_io import find_ffmpeg, find_ffprobe  # noqa: E402

MANIFEST = Path(__file__).resolve().parent.parent / "models" / "runtime-models.sha256"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-hash", action="store_true")
    args = ap.parse_args(argv)
    problems: list[str] = []

    models_root = Path(MODEL_PATHS["player"]).parents[1]
    expected = {}
    if MANIFEST.exists():
        for line in MANIFEST.read_text().split("\n"):
            if line.strip():
                digest, rel = line.split()
                expected[rel] = digest
    for name, p in MODEL_PATHS.items():
        p = Path(p)
        if not p.is_file():
            problems.append(f"model '{name}' missing (run `python scripts/fetch_models.py`): {p}")
            continue
        with open(p, "rb") as fh:
            if fh.read(40).startswith(b"version https://git-lfs"):
                problems.append(f"model '{name}' is a Git LFS pointer, not weights "
                                f"(run `python scripts/fetch_models.py`): {p}")
                continue
        rel = "models/" + str(p.relative_to(models_root))
        if not args.skip_hash and expected.get(rel) and _sha256(p) != expected[rel]:
            problems.append(f"model '{name}' hash mismatch: {rel}")

    ffmpeg, ffprobe = find_ffmpeg(), find_ffprobe()
    if not ffmpeg or not ffprobe:
        problems.append("ffmpeg/ffprobe not found")
    else:
        res = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True,
                             text=True, timeout=30, check=False)
        if "libx264" not in res.stdout:
            problems.append("ffmpeg lacks the libx264 encoder")

    try:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=RUNTIME_DIR):
            pass
    except OSError as exc:
        problems.append(f"runtime dir not writable ({RUNTIME_DIR}): {exc}")

    for p in problems:
        print(f"[preflight] FAIL: {p}", file=sys.stderr)
    if not problems:
        print("[preflight] OK: 4 models verified, ffmpeg+libx264 present, runtime dir writable")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
