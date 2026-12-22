"""Verified H.264 output: complete, playable, or a clear error — never silent."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import numpy as np
import pytest

import video_io
from video_io import SafeVideoWriter, VideoEncodingError, probe_video

HAS_FFMPEG = video_io.find_ffmpeg() is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not installed")


def frames(n, size=(321, 241)):  # odd size exercises the even-dimension padding
    for i in range(n):
        img = np.zeros((size[1], size[0], 3), np.uint8)
        img[:, : (i * 5) % size[0]] = (0, 255, 0)
        yield img


def leftovers(d: Path):
    return [p.name for p in d.iterdir() if p.name.startswith(".")]


@pytest.mark.ffmpeg
@needs_ffmpeg
def test_writes_verified_browser_playable_h264(tmp_path):
    out = tmp_path / "clip.mp4"
    w = SafeVideoWriter(out, 25.0, (321, 241))
    for f in frames(50):
        w.write(f)
    info = w.release()
    assert out.exists() and leftovers(tmp_path) == []
    assert info["codec"] == "h264" and info["frames"] == 50
    assert info["pix_fmt"] == "yuv420p"
    assert info["duration_s"] == pytest.approx(2.0, abs=0.1)
    assert probe_video(out)["frames"] == 50
    # faststart: moov atom precedes mdat so browsers can start playback early
    data = out.read_bytes()
    assert 0 <= data.find(b"moov") < data.find(b"mdat")


@needs_ffmpeg
def test_abort_leaves_nothing(tmp_path):
    out = tmp_path / "cancelled.mp4"
    w = SafeVideoWriter(out, 25.0, (64, 48))
    for f in frames(5, (64, 48)):
        w.write(f)
    w.abort()
    assert not out.exists() and leftovers(tmp_path) == []


@needs_ffmpeg
def test_abort_does_not_clobber_previous_output(tmp_path):
    out = tmp_path / "v.mp4"
    w = SafeVideoWriter(out, 10.0, (64, 48))
    for f in frames(10, (64, 48)):
        w.write(f)
    w.release()
    before = out.read_bytes()
    w2 = SafeVideoWriter(out, 10.0, (64, 48))
    w2.write(next(frames(1, (64, 48))))
    w2.abort()
    assert out.read_bytes() == before


@needs_ffmpeg
def test_zero_frames_is_an_error(tmp_path):
    w = SafeVideoWriter(tmp_path / "empty.mp4", 25.0, (64, 48))
    with pytest.raises(VideoEncodingError, match="no frames"):
        w.release()
    assert not (tmp_path / "empty.mp4").exists() and leftovers(tmp_path) == []


@needs_ffmpeg
def test_wrong_frame_size_is_an_error(tmp_path):
    w = SafeVideoWriter(tmp_path / "x.mp4", 25.0, (64, 48))
    with pytest.raises(VideoEncodingError, match="frame size"):
        w.write(np.zeros((10, 10, 3), np.uint8))
    w.abort()


def test_failing_encoder_never_publishes(tmp_path, monkeypatch):
    false_bin = shutil.which("false")
    if false_bin is None:
        pytest.skip("no `false` binary")
    monkeypatch.setenv("PITCHSENSE_FFMPEG", false_bin)
    out = tmp_path / "bad.mp4"
    w = SafeVideoWriter(out, 25.0, (64, 48))
    for f in frames(5, (64, 48)):
        w.write(f)
    with pytest.raises(VideoEncodingError, match="FFmpeg failed"):
        w.release()
    assert not out.exists() and leftovers(tmp_path) == []


@needs_ffmpeg
def test_frame_count_mismatch_is_detected(tmp_path):
    out = tmp_path / "ok.mp4"
    w = SafeVideoWriter(out, 25.0, (64, 48))
    for f in frames(10, (64, 48)):
        w.write(f)
    w.release()
    with pytest.raises(VideoEncodingError, match="decoded 10 frames, expected 11"):
        video_io.verify_video(out, 11, 25.0)
