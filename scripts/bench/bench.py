"""Benchmark the real pipeline on one clip inside the container.

Reports wall time per phase, peak memory (cgroup, includes ffmpeg children),
CPU time, output sizes, and verifies every output video.
"""
import json, os, resource, shutil, sys, time
from pathlib import Path

sys.path.insert(0, "/app/app")
from config import MODEL_PATHS
from keypoint_pipeline import KeypointPipeline
from video_io import probe_video

src, out = sys.argv[1], Path(sys.argv[2])
shutil.rmtree(out, ignore_errors=True)


def cg(name):
    for p in (f"/sys/fs/cgroup/{name}",):
        try:
            return open(p).read().strip()
        except OSError:
            pass
    return None


t0 = time.monotonic()
pipe = KeypointPipeline(
    keypoint_model_path=MODEL_PATHS["keypoint"], player_model_path=MODEL_PATHS["player"],
    seg_model_path=MODEL_PATHS["seg"], ball_model_path=MODEL_PATHS["ball"],
)
t_load = time.monotonic() - t0
phase_t, last, cur = {}, time.monotonic(), None
renders = 0
ball = 0
modes = {}
for r in pipe.process_video(src, output_dir=str(out)):
    ph = r.get("phase", "render")
    now = time.monotonic()
    if ph != cur:
        if cur:
            phase_t[cur] = phase_t.get(cur, 0) + (now - last)
        cur, last = ph, now
    if ph == "render":
        renders += 1
        ball += len(r.get("ball_xyxy", [])) > 0
        m = str((r.get("H_info") or {}).get("mode", "none"))
        key = "fresh" if m.startswith("keypoint") else ("reused" if m == "fallback-last" else "none")
        modes[key] = modes.get(key, 0) + 1
now = time.monotonic()
phase_t[cur] = phase_t.get(cur, 0) + (now - last)
total = time.monotonic() - t0
ru, ruc = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
videos = {p.name: probe_video(p) for p in sorted(out.glob("*.mp4"))}
print(json.dumps({
    "clip": os.path.basename(src), "frames_rendered": renders,
    "model_load_s": round(t_load, 1), "phase_s": {k: round(v, 1) for k, v in phase_t.items()},
    "total_s": round(total, 1),
    "s_per_frame_analysis": round(phase_t.get("analysis", 0) / max(renders, 1), 3),
    "cpu_user_s": round(ru.ru_utime + ruc.ru_utime, 1), "cpu_sys_s": round(ru.ru_stime + ruc.ru_stime, 1),
    "peak_rss_python_mb": round(ru.ru_maxrss / 1024, 0),
    "peak_rss_children_mb": round(ruc.ru_maxrss / 1024, 0),
    "cgroup_memory_peak_mb": (round(int(cg("memory.peak")) / 1048576) if cg("memory.peak") else None),
    "ball_frames": ball, "homography_frames": modes,
    "output_mb": round(sum(p.stat().st_size for p in out.rglob("*") if p.is_file()) / 1048576, 1),
    "videos": {k: {kk: v[kk] for kk in ("codec", "frames", "duration_s", "width", "height")} for k, v in videos.items()},
    "temp_leftovers": [p.name for p in out.iterdir() if p.name.startswith(".")],
}, indent=1))
