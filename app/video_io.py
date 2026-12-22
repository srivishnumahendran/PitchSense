"""video_io.py — verified, browser-playable MP4 writing.

Why this exists
---------------
The original writer asked OpenCV for an ``avc1`` (H.264) VideoWriter. That
works with macOS builds of OpenCV but the Linux ``opencv-python`` wheels ship
no H.264 encoder, so ``VideoWriter.isOpened()`` fails there (or, with some
builds, silently produces an unplayable file).

Strategy
--------
1. Frames are written with OpenCV's always-available ``mp4v`` (MPEG-4 Part 2)
   encoder to a private temporary file next to the destination.
2. On ``release()`` the file is transcoded by FFmpeg to H.264 / yuv420p with
   ``+faststart`` (plays in every mainstream browser). FFmpeg is invoked with
   an argument list (no shell), a bounded timeout and its return code checked.
3. The result is verified (exists, non-empty, H.264, decoded frame count and
   duration match what was written) and only then atomically moved onto the
   final path. Temporary files are always removed.
4. If FFmpeg is not available, OpenCV's ``avc1`` writer is tried directly
   (macOS) and the output is verified the same way. If neither works a
   ``VideoEncodingError`` is raised — an empty, truncated or unplayable file
   is never returned silently.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import cv2
import numpy as np


class VideoEncodingError(RuntimeError):
    """Raised when a video cannot be written, encoded or verified."""


def find_ffmpeg() -> Optional[str]:
    return os.environ.get("PITCHSENSE_FFMPEG") or shutil.which("ffmpeg")


def find_ffprobe() -> Optional[str]:
    return os.environ.get("PITCHSENSE_FFPROBE") or shutil.which("ffprobe")


def _encode_timeout_s(frames: int) -> float:
    env = os.environ.get("PITCHSENSE_ENCODE_TIMEOUT_S")
    if env:
        return float(env)
    # Generous but bounded: x264 "veryfast" is far quicker than this.
    return min(1800.0, 60.0 + 0.25 * frames)


def probe_video(path: str | Path) -> dict:
    """Return codec / frame count / duration / size for ``path``.

    Uses ffprobe when available (decodes every frame for an exact count);
    otherwise falls back to decoding with OpenCV.
    """
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        raise VideoEncodingError(f"video missing or empty: {path.name}")
    ffprobe = find_ffprobe()
    if ffprobe:
        cmd = [ffprobe, "-v", "error", "-select_streams", "v:0", "-count_frames",
               "-show_entries", "stream=codec_name,nb_read_frames,width,height,pix_fmt,avg_frame_rate",
               "-show_entries", "format=duration", "-of", "json", str(path)]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
        except subprocess.TimeoutExpired as exc:
            raise VideoEncodingError(f"ffprobe timed out on {path.name}") from exc
        if res.returncode != 0:
            raise VideoEncodingError(f"ffprobe failed on {path.name}: {res.stderr.strip()[:300]}")
        data = json.loads(res.stdout or "{}")
        streams = data.get("streams") or []
        if not streams:
            raise VideoEncodingError(f"no video stream in {path.name}")
        st = streams[0]
        num, _, den = str(st.get("avg_frame_rate", "0/1")).partition("/")
        fps = float(num) / float(den) if den and float(den) else 0.0
        return {
            "codec": st.get("codec_name"),
            "frames": int(st.get("nb_read_frames") or 0),
            "width": int(st.get("width") or 0),
            "height": int(st.get("height") or 0),
            "pix_fmt": st.get("pix_fmt"),
            "fps": fps,
            "duration_s": float((data.get("format") or {}).get("duration") or 0.0),
            "bytes": path.stat().st_size,
        }
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise VideoEncodingError(f"cannot decode {path.name}")
        fourcc = int(cap.get(cv2.CAP_PROP_FOURCC))
        codec = "".join(chr((fourcc >> (8 * i)) & 0xFF) for i in range(4)).strip().lower()
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frames = 0
        while True:
            ok, _ = cap.read()
            if not ok:
                break
            frames += 1
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    finally:
        cap.release()
    codec = {"avc1": "h264", "h264": "h264"}.get(codec, codec)
    return {"codec": codec, "frames": frames, "width": w, "height": h, "pix_fmt": None,
            "fps": fps, "duration_s": frames / fps if fps else 0.0, "bytes": path.stat().st_size}


def verify_video(path: str | Path, expected_frames: int, fps: float,
                 require_h264: bool = True) -> dict:
    """Raise ``VideoEncodingError`` unless ``path`` is a complete, playable video."""
    info = probe_video(path)
    if require_h264 and info["codec"] != "h264":
        raise VideoEncodingError(f"{Path(path).name}: codec {info['codec']!r}, expected h264")
    if info["frames"] != int(expected_frames):
        raise VideoEncodingError(
            f"{Path(path).name}: decoded {info['frames']} frames, expected {expected_frames}")
    if fps > 0 and info["duration_s"] > 0:
        expected_s = expected_frames / fps
        if abs(info["duration_s"] - expected_s) > max(0.25, 2.0 / fps):
            raise VideoEncodingError(
                f"{Path(path).name}: duration {info['duration_s']:.2f}s, expected {expected_s:.2f}s")
    return info


class SafeVideoWriter:
    """Drop-in replacement for ``cv2.VideoWriter`` (write / release / isOpened)
    that only ever publishes a verified H.264 MP4 at ``path``.

    Call ``abort()`` instead of ``release()`` when processing was cancelled or
    failed: the temporary files are removed and ``path`` is left untouched.
    """

    def __init__(self, path: str | Path, fps: float, size: tuple[int, int]):
        self.path = Path(path)
        self.fps = float(fps) if fps and fps > 0 else 30.0
        self.size = (int(size[0]), int(size[1]))
        self.frames = 0
        self.info: Optional[dict] = None
        self._closed = False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._tmp_dir = Path(tempfile.mkdtemp(prefix=f".{self.path.stem}.", dir=self.path.parent))
        self._ffmpeg = find_ffmpeg()
        if self._ffmpeg:
            self.mode = "ffmpeg"
            self._raw_path = self._tmp_dir / "raw.mp4"
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        else:
            self.mode = "opencv-avc1"
            self._raw_path = self._tmp_dir / "out.mp4"
            fourcc = cv2.VideoWriter_fourcc(*"avc1")
        self._writer = cv2.VideoWriter(str(self._raw_path), fourcc, self.fps, self.size)
        if not self._writer.isOpened():
            self._cleanup()
            hint = ("install FFmpeg (apt-get install ffmpeg) or set PITCHSENSE_FFMPEG"
                    if self.mode == "opencv-avc1" else "OpenCV could not open an mp4v writer")
            raise VideoEncodingError(f"Could not open video writer for {self.path.name}: {hint}")

    # cv2.VideoWriter-compatible surface -------------------------------------
    def isOpened(self) -> bool:  # noqa: N802 (OpenCV naming)
        return not self._closed

    def write(self, frame: np.ndarray) -> None:
        if self._closed:
            raise VideoEncodingError(f"write after close: {self.path.name}")
        h, w = frame.shape[:2]
        if (w, h) != self.size:
            raise VideoEncodingError(
                f"{self.path.name}: frame size {w}x{h} != writer size {self.size[0]}x{self.size[1]}")
        self._writer.write(frame)
        self.frames += 1

    def release(self) -> dict:
        """Finalize: encode, verify and atomically publish. Returns probe info."""
        if self._closed:
            if self.info is None:
                raise VideoEncodingError(f"{self.path.name} was aborted")
            return self.info
        self._closed = True
        try:
            self._writer.release()
            if self.frames == 0:
                raise VideoEncodingError(f"{self.path.name}: no frames were written")
            if self.mode == "ffmpeg":
                encoded = self._tmp_dir / "encoded.mp4"
                cmd = [self._ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                       "-i", str(self._raw_path),
                       "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                       "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                       "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an",
                       str(encoded)]
                try:
                    res = subprocess.run(cmd, capture_output=True, text=True,
                                         timeout=_encode_timeout_s(self.frames), check=False)
                except subprocess.TimeoutExpired as exc:
                    raise VideoEncodingError(f"FFmpeg timed out encoding {self.path.name}") from exc
                if res.returncode != 0:
                    raise VideoEncodingError(
                        f"FFmpeg failed ({res.returncode}) for {self.path.name}: {res.stderr.strip()[:400]}")
            else:
                encoded = self._raw_path
            self.info = verify_video(encoded, self.frames, self.fps)
            os.replace(encoded, self.path)
            return self.info
        finally:
            self._cleanup()

    def abort(self) -> None:
        """Discard everything written so far; never touches ``self.path``."""
        if not self._closed:
            self._closed = True
            try:
                self._writer.release()
            except Exception:
                pass
        self._cleanup()

    def _cleanup(self) -> None:
        shutil.rmtree(self._tmp_dir, ignore_errors=True)
