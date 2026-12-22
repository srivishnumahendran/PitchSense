"""Contracts of KeypointPipeline.process_video, exercised without model weights.

Model inference is stubbed; everything else (two-pass loop, frame bookkeeping,
video writers/encoding, data persistence, cancellation) is the real code.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

import video_io
from constants import CANVAS_H, CANVAS_W
from demo_loader import _load_game_data
from game_analyzer import GameAnalyzer
from keypoint_pipeline import KeypointPipeline

needs_ffmpeg = pytest.mark.skipif(video_io.find_ffmpeg() is None, reason="ffmpeg not installed")
VIDEOS = ("final_draft.mp4", "annotated_video.mp4", "deep_analysis.mp4",
          "full_pitch_debug_map.mp4", "keypoint_annotations.mp4")


def make_source(path: Path, n: int, fps: float = 25.0, size=(320, 240)) -> Path:
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    for i in range(n):
        img = np.full((size[1], size[0], 3), 40, np.uint8)
        cv2.putText(img, str(i), (10, 120), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)
        w.write(img)
    w.release()
    return path


def stub_pipeline(ball_every: int = 2, calibrated: bool = True) -> KeypointPipeline:
    """A KeypointPipeline whose per-frame inference is replaced by a stub.

    Frames where ``i % ball_every != 0`` have no ball; with
    ``calibrated=False`` there is never a homography (no pitch coordinates).
    """
    p = object.__new__(KeypointPipeline)
    p.team_analyzer = None
    p.analyzed = []

    def analyze(frame, frame_idx):
        p.analyzed.append(frame_idx)
        has_ball = frame_idx % ball_every == 0
        H = np.eye(3) if calibrated else None
        return {
            "phase": "analysis", "frame_idx": frame_idx, "H": H,
            "H_info": {"mode": "keypoint-ransac-smoothed" if calibrated else "insufficient-keypoints (2 < 4)"},
            "player_xyxy": np.array([[10, 10, 30, 60]], np.float32),
            "player_conf": np.array([0.9], np.float32),
            "track_ids": np.array([7], np.int32),
            "player_pitch_pts": (np.array([[50.0, 30.0]], np.float32) if calibrated
                                 else np.empty((0, 2), np.float32)),
            "keypoints_used": [], "processed_segments": [], "team_features": None,
            "ball_xyxy": (np.array([[100, 100, 110, 110]], np.float32) if has_ball
                          else np.empty((0, 4), np.float32)),
            "ball_conf": np.array([0.8], np.float32) if has_ball else np.empty((0,), np.float32),
            "ball_pitch_pt": (np.array([52.0, 34.0], np.float32) if (has_ball and calibrated) else None),
        }

    def render(frame, record, team_info):
        out = dict(record)
        out.update({
            "phase": "render",
            "pitch_canvas": np.zeros((CANVAS_H, CANVAS_W, 3), np.uint8),
            "annotated_frame": frame.copy(),
            "deep_analysis_frame": frame.copy(),
            "team_info": team_info, "pass_event": None,
        })
        return out

    p._reset_video_state = lambda *a, **k: None
    p._analyze_frame_for_sequence = analyze
    p._render_frame_from_record = render
    p._draw_keypoints_on_frame = lambda frame, kpts, radius=6: frame
    return p


def run(p, src, out, **kw):
    phases = []
    for r in p.process_video(str(src), output_dir=str(out), **kw):
        phases.append(r.get("phase"))
    return phases


@needs_ffmpeg
def test_frame_counts_fps_and_alignment(tmp_path):
    src = make_source(tmp_path / "src.mp4", 30, fps=25.0)
    out = tmp_path / "out"
    phases = run(stub_pipeline(), src, out)
    assert phases.count("analysis") == 30 and phases.count("render") == 30
    assert phases.index("stabilizing") < phases.index("render") < phases.index("encoding")
    for name in VIDEOS:  # every output has exactly one frame per processed frame
        info = video_io.probe_video(out / name)
        assert info["codec"] == "h264" and info["frames"] == 30, name
        assert info["duration_s"] == pytest.approx(30 / 25.0, abs=0.1)
    meta = json.loads((out / "data" / "meta.json").read_text())
    assert meta["fps"] == pytest.approx(25.0) and meta["total_frames"] == 30
    gd = _load_game_data(out / "data" / "game_data.npz")
    assert [e["frame_idx"] for e in gd] == list(range(1, 31))
    # absent ball detections round-trip as "no ball", not as a fake position
    assert sum(e["ball_position"] is not None for e in gd) == 15
    assert {e["calibration"] for e in gd} == {KeypointPipeline.CALIB_FRESH}
    assert leftovers(out) == []


@needs_ffmpeg
def test_max_frames_caps_processing(tmp_path):
    src = make_source(tmp_path / "src.mp4", 30)
    p = stub_pipeline()
    run(p, src, tmp_path / "out", max_frames=12)
    assert len(p.analyzed) == 12
    assert video_io.probe_video(tmp_path / "out" / "final_draft.mp4")["frames"] == 12


@needs_ffmpeg
def test_uncalibrated_clip_still_completes_without_pitch_coordinates(tmp_path):
    src = make_source(tmp_path / "src.mp4", 10)
    out = tmp_path / "out"
    run(stub_pipeline(calibrated=False), src, out)
    gd = _load_game_data(out / "data" / "game_data.npz")
    assert all(e["ball_position"] is None for e in gd)
    assert all(len(e["player_positions"]) == 0 for e in gd)
    assert {e["calibration"] for e in gd} == {KeypointPipeline.CALIB_NONE}
    # analytics degrade to "no data" rather than inventing values
    xg = GameAnalyzer.compute_expected_goals(gd, fps=25.0)
    assert xg["team1_xg"] == 0 and xg["team2_xg"] == 0
    assert any("ball" in w.lower() for w in xg["warnings"])


@pytest.mark.parametrize("stop_after", ["analysis", "render", "encoding"])
def test_cancellation_discards_partial_outputs(tmp_path, stop_after):
    src = make_source(tmp_path / "src.mp4", 20)
    out = tmp_path / "out"
    gen = stub_pipeline().process_video(str(src), output_dir=str(out))
    for r in gen:
        if r.get("phase") == stop_after:
            break
    gen.close()  # what Streamlit's interrupt / our finally-block does
    assert not any((out / n).exists() for n in VIDEOS)
    assert not (out / "data").exists()
    assert leftovers(out) == []


def test_unreadable_source_raises(tmp_path):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video")
    with pytest.raises(RuntimeError):
        run(stub_pipeline(), bad, tmp_path / "out")


def test_game_data_entry_defaults_when_detections_missing():
    e = KeypointPipeline._build_game_data_entry({}, processed_count=3)
    assert e["frame_idx"] == 3
    assert e["ball_position"] is None
    assert e["ball_xyxy"].shape == (0, 4) and e["player_positions"].shape == (0, 2)
    assert e["team_ids"] is None


def leftovers(d: Path):
    return [p.name for p in d.iterdir() if p.name.startswith(".")] if d.exists() else []


def test_first_pass_records_do_not_retain_frames():
    """Regression: every first-pass record lives until the render pass, so a
    retained full-resolution frame (team_features['normalized_frame']) grew
    memory by ~6 MB per 1080p frame (≈3.8 GB peak on an 8 s clip)."""
    from types import SimpleNamespace

    p = object.__new__(KeypointPipeline)
    p.last_H = None
    p.flip_projection_x = p.flip_projection_y = False
    p.ball_detector = None
    p.segmentor = SimpleNamespace(model=SimpleNamespace(
        predict=lambda *a, **k: [SimpleNamespace(masks=None)]))
    p.keypoint_computer = SimpleNamespace(
        compute_homography=lambda frame, last_H=None: (None, {"mode": "insufficient-keypoints"}))
    p.player_detector = SimpleNamespace(track_players=lambda frame, conf=None: (
        np.array([[10, 10, 30, 60]], np.float32), np.array([0.9], np.float32), None,
        np.array([1], np.int32)))
    p.team_analyzer = SimpleNamespace(extract_detection_features=lambda frame, xyxy, conf: {
        "features": np.zeros((1, 6), np.float32), "jersey_bgr": np.zeros((1, 3), np.float32),
        "weights": np.ones(1, np.float32), "normalized_frame": frame.copy()})

    frame = np.zeros((1080, 1920, 3), np.uint8)
    record = p._analyze_frame_for_sequence(frame, 0)

    def arrays(obj):
        if isinstance(obj, np.ndarray):
            yield obj
        elif isinstance(obj, dict):
            for v in obj.values():
                yield from arrays(v)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                yield from arrays(v)

    assert "features" in record["team_features"]
    biggest = max((a.nbytes for a in arrays(record)), default=0)
    assert biggest < 64 * 1024, f"record retains a {biggest}-byte array"
