"""Upload validation, concurrency and retention for live processing."""
from __future__ import annotations

import os
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from job_limits import (ClipRejected, JobSlots, Limits, inspect_clip, new_job_dir,
                        prune_jobs, sniff_container)


def make_clip(path: Path, frames: int, fps: float = 25.0, size=(320, 240)) -> Path:
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    assert w.isOpened()
    for i in range(frames):
        img = np.full((size[1], size[0], 3), (i * 7) % 255, np.uint8)
        w.write(img)
    w.release()
    return path


@pytest.mark.parametrize("head,expected", [
    (b"\x00\x00\x00\x20ftypisom" + b"\0" * 8, "mp4"),
    (b"\x00\x00\x00\x14ftypqt  " + b"\0" * 8, "mov"),
    (b"\x1a\x45\xdf\xa3\x01\x00\x00\x00\x00\x00\x00\x1fB\x82\x84webm", "webm"),
    (b"\x1a\x45\xdf\xa3\x01\x00\x00\x00\x00\x00\x00\x1fB\x82\x88matroska", "mkv"),
    (b"RIFF\x00\x00\x00\x00AVI LIST", "avi"),
    (b"<html><body>not a video", None),
    (b"MZ\x90\x00", None),
])
def test_sniff_container(head, expected):
    assert sniff_container(head) == expected


def test_valid_clip_is_accepted(tmp_path):
    clip = inspect_clip(make_clip(tmp_path / "a.mp4", 50), Limits())
    assert clip.container == "mp4"
    assert (clip.width, clip.height) == (320, 240)
    assert clip.fps == pytest.approx(25.0)
    assert clip.max_frames == int(Limits().max_duration_s * 25)


def test_renamed_non_video_is_rejected(tmp_path):
    fake = tmp_path / "evil.mp4"
    fake.write_bytes(b"#!/bin/sh\necho pwned\n" * 10)
    with pytest.raises(ClipRejected, match="Not a recognised video"):
        inspect_clip(fake, Limits())


def test_empty_and_oversized_files_are_rejected(tmp_path):
    empty = tmp_path / "e.mp4"
    empty.write_bytes(b"")
    with pytest.raises(ClipRejected, match="empty"):
        inspect_clip(empty, Limits())
    clip = make_clip(tmp_path / "b.mp4", 10)
    with pytest.raises(ClipRejected, match="limit"):
        inspect_clip(clip, Limits(max_upload_mb=0.00001))


def test_too_long_and_too_large_resolution(tmp_path):
    clip = make_clip(tmp_path / "long.mp4", 100, fps=10.0)  # 10 s
    with pytest.raises(ClipRejected, match="long"):
        inspect_clip(clip, Limits(max_duration_s=5))
    trimmed = inspect_clip(clip, Limits(max_duration_s=5), allow_trim=True)
    assert trimmed.max_frames == 50
    with pytest.raises(ClipRejected, match="Resolution"):
        inspect_clip(clip, Limits(max_width=100, max_height=100))


def test_truncated_video_is_rejected(tmp_path):
    good = make_clip(tmp_path / "g.mp4", 20).read_bytes()
    bad = tmp_path / "t.mp4"
    bad.write_bytes(good[:200])  # header only, no decodable frames
    with pytest.raises(ClipRejected):
        inspect_clip(bad, Limits())


def test_job_slots_are_non_blocking():
    slots = JobSlots(1)
    assert slots.try_acquire()
    assert not slots.try_acquire()
    slots.release()
    assert slots.try_acquire()


def test_limits_from_env(monkeypatch):
    monkeypatch.setenv("PITCHSENSE_MAX_DURATION_S", "12")
    monkeypatch.setenv("PITCHSENSE_MAX_CONCURRENT_JOBS", "0")
    lim = Limits.from_env()
    assert lim.max_duration_s == 12 and lim.max_concurrent_jobs == 1


def test_prune_only_touches_job_dirs(tmp_path):
    keep_me = tmp_path / "not_a_job"
    keep_me.mkdir()
    jobs = [new_job_dir(tmp_path) for _ in range(4)]
    for i, j in enumerate(jobs):  # oldest first
        t = time.time() - (10 - i) * 60
        os.utime(j, (t, t))
    removed = prune_jobs(tmp_path, keep=2, max_age_h=24)
    assert sorted(removed) == sorted(j.name for j in jobs[:2])
    assert keep_me.exists() and jobs[2].exists() and jobs[3].exists()
    old = time.time() - 48 * 3600
    os.utime(jobs[3], (old, old))
    assert prune_jobs(tmp_path, keep=5, max_age_h=24) == [jobs[3].name]
