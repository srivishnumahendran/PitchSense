"""Runtime model identity and class mappings (skipped when weights are absent)."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from config import MODEL_PATHS

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "models" / "runtime-models.sha256"
MODELS_ROOT = Path(MODEL_PATHS["player"]).parents[1]  # .../models


def _is_real_weight(p: Path) -> bool:
    """False for missing files and for un-pulled Git LFS pointer stubs."""
    if not p.is_file() or p.stat().st_size < 1024:
        return False
    with open(p, "rb") as fh:
        return not fh.read(40).startswith(b"version https://git-lfs")


HAVE_WEIGHTS = all(_is_real_weight(Path(p)) for p in MODEL_PATHS.values())
pytestmark = [pytest.mark.models,
              pytest.mark.skipif(not HAVE_WEIGHTS, reason="runtime weights not present (or only Git LFS pointers)")]

EXPECTED = {
    "keypoint": "keypoint_model/26n_pipeline/no_aug/weights/best.pt",
    "player": "player_model/best.pt",
    "seg": "segmentation/best.pt",
    "ball": "ball_model/yolo26_best.pt",
}


def manifest() -> dict[str, str]:
    rows = [line.split() for line in MANIFEST.read_text().splitlines() if line.strip()]
    return {rel: digest for digest, rel in rows}


def test_manifest_lists_exactly_the_runtime_models():
    listed = manifest()
    assert set(listed) == {f"models/{rel}" for rel in EXPECTED.values()}
    for key, rel in EXPECTED.items():
        assert MODEL_PATHS[key].endswith(rel)


def test_weights_match_manifest_hashes():
    for rel, digest in manifest().items():
        p = MODELS_ROOT / rel[len("models/"):]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == digest, rel


def test_models_load_with_expected_tasks_and_classes():
    from ultralytics import YOLO

    kp = YOLO(MODEL_PATHS["keypoint"])
    assert kp.task == "pose"
    assert dict(kp.names) == {0: "pitch"}
    assert list(kp.model.yaml.get("kpt_shape")) == [29, 3]

    player = YOLO(MODEL_PATHS["player"])
    assert player.task == "detect"
    assert dict(player.names) == {0: "player", 1: "goalkeeper", 2: "referee",
                                  3: "ball", 4: "staff", 5: "other"}

    seg = YOLO(MODEL_PATHS["seg"])
    assert seg.task == "segment"
    assert set(seg.names.values()) == {
        "18Yard", "18Yard Circle", "5Yard", "First Half Central Circle",
        "First Half Field", "Second Half Central Circle", "Second Half Field"}
    from segmentation import Segmentor
    # The app normalises First/Second halves to the labels its charts use.
    assert Segmentor.process_class_name(None, "First Half Field") == "Half Field"

    # The configured ball model is Ultralytics' pretrained YOLO26x COCO
    # checkpoint; BallDetector selects its "sports ball" class (32).
    from ball_service import BallDetector
    ball = YOLO(MODEL_PATHS["ball"])
    assert ball.task == "detect" and len(ball.names) == 80
    det = object.__new__(BallDetector)
    det.model = ball
    assert det._find_ball_class() == 32 and ball.names[32] == "sports ball"
