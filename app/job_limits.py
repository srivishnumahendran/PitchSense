"""job_limits.py — bounds and housekeeping for user-submitted clips.

Everything here is framework-free so it can be unit-tested without Streamlit.

* ``Limits``           — all bounds, overridable with ``PITCHSENSE_*`` env vars.
* ``sniff_container``  — identifies the container from magic bytes (the file
                         extension is never trusted).
* ``inspect_clip``     — decodes the clip with OpenCV and enforces size,
                         resolution and duration limits.
* ``JobSlots``         — process-wide concurrency limit (non-blocking).
* ``new_job_dir`` / ``prune_jobs`` — per-job directories and retention.
"""
from __future__ import annotations

import os
import re
import shutil
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2


def _env_num(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Limits:
    max_upload_mb: float = 100.0
    max_duration_s: float = 30.0
    max_width: int = 1920
    max_height: int = 1080
    min_fps: float = 5.0
    max_fps: float = 60.0
    max_processing_s: float = 900.0
    max_concurrent_jobs: int = 1
    keep_jobs: int = 5
    job_max_age_h: float = 24.0

    @classmethod
    def from_env(cls) -> "Limits":
        d = cls()
        return cls(
            max_upload_mb=_env_num("PITCHSENSE_MAX_UPLOAD_MB", d.max_upload_mb),
            max_duration_s=_env_num("PITCHSENSE_MAX_DURATION_S", d.max_duration_s),
            max_width=int(_env_num("PITCHSENSE_MAX_WIDTH", d.max_width)),
            max_height=int(_env_num("PITCHSENSE_MAX_HEIGHT", d.max_height)),
            min_fps=_env_num("PITCHSENSE_MIN_FPS", d.min_fps),
            max_fps=_env_num("PITCHSENSE_MAX_FPS", d.max_fps),
            max_processing_s=_env_num("PITCHSENSE_MAX_PROCESSING_S", d.max_processing_s),
            max_concurrent_jobs=max(1, int(_env_num("PITCHSENSE_MAX_CONCURRENT_JOBS", d.max_concurrent_jobs))),
            keep_jobs=max(1, int(_env_num("PITCHSENSE_KEEP_JOBS", d.keep_jobs))),
            job_max_age_h=_env_num("PITCHSENSE_JOB_MAX_AGE_H", d.job_max_age_h),
        )

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * 1024 * 1024)


class ClipRejected(ValueError):
    """User-facing reason a clip cannot be processed."""


# ─── Content sniffing ─────────────────────────────────────────────────────────
_EXT_FOR_CONTAINER = {"mp4": ".mp4", "mov": ".mov", "webm": ".webm", "mkv": ".mkv", "avi": ".avi"}


def sniff_container(head: bytes) -> Optional[str]:
    """Return 'mp4' | 'mov' | 'webm' | 'mkv' | 'avi' from the first bytes, else None."""
    if len(head) >= 12 and head[4:8] == b"ftyp":
        brand = head[8:12]
        return "mov" if brand == b"qt  " else "mp4"
    if len(head) >= 8 and head[4:8] in (b"moov", b"mdat", b"wide", b"free", b"skip"):
        return "mov"
    if head[:4] == b"\x1a\x45\xdf\xa3":  # EBML
        return "webm" if b"webm" in head[:64] else "mkv"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return "avi"
    return None


def safe_ext_for(container: str) -> str:
    return _EXT_FOR_CONTAINER[container]


@dataclass
class ClipInfo:
    container: str
    width: int
    height: int
    fps: float
    frame_count: int          # container estimate (may be 0 when unknown)
    duration_s: float         # estimate; processing is also capped by max_frames
    max_frames: int           # hard cap passed to the pipeline
    size_bytes: int


def inspect_clip(path: Path, limits: Limits, allow_trim: bool = False) -> ClipInfo:
    """Validate a clip by content. Raises ``ClipRejected``.

    ``allow_trim`` (used for local library videos) processes only the first
    ``max_duration_s`` seconds instead of rejecting longer videos.
    """
    path = Path(path)
    size = path.stat().st_size
    if size == 0:
        raise ClipRejected("The file is empty.")
    if size > limits.max_upload_bytes and not allow_trim:
        raise ClipRejected(f"File is {size / 1048576:.1f} MB; the limit is {limits.max_upload_mb:.0f} MB.")
    with open(path, "rb") as fh:
        container = sniff_container(fh.read(64))
    if container is None:
        raise ClipRejected("Not a recognised video file (expected MP4, MOV, WebM, MKV or AVI content).")

    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise ClipRejected("The video could not be opened for decoding.")
        ok, frame = cap.read()
        if not ok or frame is None:
            raise ClipRejected("No decodable video frames were found.")
        h, w = frame.shape[:2]
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    finally:
        cap.release()

    if w > limits.max_width or h > limits.max_height:
        raise ClipRejected(f"Resolution {w}x{h} exceeds the {limits.max_width}x{limits.max_height} limit.")
    if not (limits.min_fps <= fps <= limits.max_fps):
        raise ClipRejected(f"Frame rate {fps:.1f} fps is outside {limits.min_fps:.0f}–{limits.max_fps:.0f} fps.")
    max_frames = int(limits.max_duration_s * fps)
    duration = count / fps if count > 0 else 0.0
    if duration > limits.max_duration_s + 0.5 and not allow_trim:
        raise ClipRejected(
            f"Clip is {duration:.1f}s long; the limit is {limits.max_duration_s:.0f}s. Trim it and try again.")
    # Some containers (e.g. WebM) report no frame count; ``max_frames`` caps
    # processing at the duration limit regardless.
    return ClipInfo(container=container, width=w, height=h, fps=fps, frame_count=max(count, 0),
                    duration_s=duration, max_frames=max_frames, size_bytes=size)


# ─── Concurrency ──────────────────────────────────────────────────────────────
class JobSlots:
    """Non-blocking process-wide limit on simultaneous processing jobs."""

    def __init__(self, n: int):
        self._sem = threading.BoundedSemaphore(max(1, int(n)))

    def try_acquire(self) -> bool:
        return self._sem.acquire(blocking=False)

    def release(self) -> None:
        self._sem.release()


# ─── Job directories & retention ──────────────────────────────────────────────
_JOB_RE = re.compile(r"^job_\d{8}T\d{6}_[0-9a-f]{8}$")


def new_job_dir(jobs_root: Path) -> Path:
    jobs_root = Path(jobs_root)
    jobs_root.mkdir(parents=True, exist_ok=True)
    name = f"job_{time.strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"
    d = jobs_root / name
    d.mkdir()
    return d


def prune_jobs(jobs_root: Path, keep: int, max_age_h: float,
               protect: Optional[set[str]] = None, now: Optional[float] = None) -> list[str]:
    """Delete old job directories. Only names matching the job pattern are
    ever considered, so nothing else under ``jobs_root`` can be removed."""
    jobs_root = Path(jobs_root)
    if not jobs_root.exists():
        return []
    protect = protect or set()
    now = time.time() if now is None else now
    jobs = sorted((p for p in jobs_root.iterdir() if p.is_dir() and _JOB_RE.match(p.name)),
                  key=lambda p: p.stat().st_mtime, reverse=True)
    removed = []
    for i, d in enumerate(jobs):
        if d.name in protect:
            continue
        too_old = (now - d.stat().st_mtime) > max_age_h * 3600
        if i >= keep or too_old:
            shutil.rmtree(d, ignore_errors=True)
            removed.append(d.name)
    return removed
