"""exports.py — data-quality summary and downloadable tracking data.

Pure functions over the per-frame ``game_data`` list used by the dashboard,
so they work identically for live results and cached demos.
"""
from __future__ import annotations

import csv
import io
import json
import zipfile
from typing import Optional

import numpy as np

from game_analyzer import GameAnalyzer

TEAM_LABEL = {0: "team1", 1: "team2"}
ROLE_LABEL = {0: "outfield", 1: "goalkeeper", 2: "referee"}
CALIB_LABEL = {0: "none", 1: "fresh", 2: "reused"}

CSV_COLUMNS = [
    "frame", "time_s", "object", "track_id", "identity_id", "team", "role",
    "confidence", "x1", "y1", "x2", "y2", "pitch_x_m", "pitch_y_m", "calibration",
]

DEFINITIONS = {
    "pitch_x_m / pitch_y_m": "Bottom-centre of the box projected by the frame's homography onto a "
                             "105 x 68 m pitch. Blank when the frame had no pitch calibration.",
    "calibration": "fresh = homography fitted on this frame's keypoints; reused = previous frame's "
                   "homography; none = no homography. Empty for bundles recorded before this field.",
    "time_s": "(frame - 1) / fps of the source video.",
    "possession_pct": "Share of frames with a ball owner (box overlap, sticky carry-forward). "
                      "An estimate, not official possession.",
    "xg": "Tracking-proxy chance value from ball danger peaks; not calibrated event-data xG.",
    "caveat": "All values are model estimates from a single camera view; no accuracy is claimed. "
              "See docs/METRICS.md.",
}


def _arr(v, shape_tail: tuple[int, ...] = ()) -> np.ndarray:
    if v is None:
        return np.empty((0, *shape_tail))
    a = np.asarray(v)
    return a.reshape(-1, *shape_tail) if shape_tail else a.reshape(-1)


def data_quality(game_data: list[dict], fps: float) -> dict:
    """Coverage statistics that tell the viewer how far to trust the metrics."""
    n = len(game_data or [])
    fps = float(fps) if fps and fps > 0 else 0.0
    if n == 0:
        return {"frames": 0}
    ball = sum(1 for e in game_data if e.get("ball_position") is not None)
    ball_box = sum(1 for e in game_data if len(_arr(e.get("ball_xyxy"), (4,))) > 0)
    calib = [e.get("calibration") for e in game_data]
    recorded = [c for c in calib if c is not None]
    players = [len(_arr(e.get("player_xyxy"), (4,))) for e in game_data]
    ids: set[int] = set()
    labelled = total = 0
    for e in game_data:
        ident = e.get("identity_ids")
        if ident is None:
            ident = e.get("track_ids")
        ids.update(int(i) for i in _arr(ident) if int(i) >= 0)
        teams = _arr(e.get("team_ids"))
        total += len(teams)
        labelled += int(np.sum((teams == 0) | (teams == 1))) if len(teams) else 0
    out = {
        "frames": n,
        "fps": round(fps, 3),
        "duration_s": round(n / fps, 2) if fps else None,
        "ball_detected_pct": round(100.0 * ball_box / n, 1),
        "ball_on_pitch_pct": round(100.0 * ball / n, 1),
        "calibration_recorded": bool(recorded),
        "mean_players_per_frame": round(float(np.mean(players)), 1),
        "distinct_identities": len(ids),
        "team_labelled_pct": round(100.0 * labelled / total, 1) if total else 0.0,
    }
    if recorded:
        out["calibration_pct"] = {
            label: round(100.0 * sum(1 for c in recorded if c == code) / len(recorded), 1)
            for code, label in CALIB_LABEL.items()
        }
    return out


def tracking_rows(game_data: list[dict], fps: float):
    """Yield one dict per detected player and ball, in CSV_COLUMNS order."""
    fps = float(fps) if fps and fps > 0 else 0.0
    for e in game_data or []:
        frame = int(e.get("frame_idx", 0))
        t = round((frame - 1) / fps, 3) if fps else ""
        calib = CALIB_LABEL.get(e.get("calibration"), "") if e.get("calibration") is not None else ""
        boxes = _arr(e.get("player_xyxy"), (4,))
        n = len(boxes)
        pitch = _arr(e.get("player_positions"), (2,))
        pitch = pitch if len(pitch) == n else None
        tids = _arr(e.get("track_ids"))
        idents = _arr(e.get("identity_ids"))
        teams = _arr(e.get("team_ids"))
        roles = _arr(e.get("role_ids"))
        confs = _arr(e.get("player_conf"))

        def at(a, i):
            return a[i] if a is not None and len(a) == n else None

        for i in range(n):
            team, role = at(teams, i), at(roles, i)
            px = at(pitch, i) if pitch is not None else None
            conf = at(confs, i)
            yield {
                "frame": frame, "time_s": t, "object": "player",
                "track_id": "" if at(tids, i) is None else int(at(tids, i)),
                "identity_id": "" if at(idents, i) is None else int(at(idents, i)),
                "team": TEAM_LABEL.get(None if team is None else int(team), "none"),
                "role": ROLE_LABEL.get(None if role is None else int(role), "unknown"),
                "confidence": "" if conf is None else round(float(conf), 3),
                "x1": round(float(boxes[i][0]), 1), "y1": round(float(boxes[i][1]), 1),
                "x2": round(float(boxes[i][2]), 1), "y2": round(float(boxes[i][3]), 1),
                "pitch_x_m": "" if px is None else round(float(px[0]), 2),
                "pitch_y_m": "" if px is None else round(float(px[1]), 2),
                "calibration": calib,
            }
        bb = _arr(e.get("ball_xyxy"), (4,))
        if len(bb):
            bc = _arr(e.get("ball_conf"))
            bp = e.get("ball_position")
            bp = None if bp is None else np.asarray(bp, dtype=float).reshape(-1)
            yield {
                "frame": frame, "time_s": t, "object": "ball", "track_id": "", "identity_id": "",
                "team": "", "role": "", "confidence": round(float(bc[0]), 3) if len(bc) else "",
                "x1": round(float(bb[0][0]), 1), "y1": round(float(bb[0][1]), 1),
                "x2": round(float(bb[0][2]), 1), "y2": round(float(bb[0][3]), 1),
                "pitch_x_m": "" if bp is None or len(bp) < 2 else round(float(bp[0]), 2),
                "pitch_y_m": "" if bp is None or len(bp) < 2 else round(float(bp[1]), 2),
                "calibration": calib,
            }


def tracking_csv(game_data: list[dict], fps: float) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, lineterminator="\n")
    w.writeheader()
    for row in tracking_rows(game_data, fps):
        w.writerow(row)
    return buf.getvalue()


def summary(game_data: list[dict], fps: float, source: Optional[str] = None,
            cached_demo: bool = False) -> dict:
    poss = GameAnalyzer.compute_possession(game_data)
    xg = GameAnalyzer.compute_expected_goals(game_data, fps=fps)
    return {
        "source": source,
        "result_type": "cached_demo" if cached_demo else "live_processing",
        "data_quality": data_quality(game_data, fps),
        "estimates": {
            "possession_pct": {"team1": poss["team1_possession_pct"],
                               "team2": poss["team2_possession_pct"],
                               "frames_with_owner": poss["total_ball_frames"]},
            "xg_tracking_proxy": {"team1": round(float(xg.get("team1_xg", 0.0)), 3),
                                  "team2": round(float(xg.get("team2_xg", 0.0)), 3),
                                  "warnings": xg.get("warnings", [])},
        },
        "definitions": DEFINITIONS,
    }


def export_zip(game_data: list[dict], fps: float, source: Optional[str] = None,
               cached_demo: bool = False) -> bytes:
    """ZIP with tracking.csv + summary.json (+ a short README)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("tracking.csv", tracking_csv(game_data, fps))
        z.writestr("summary.json", json.dumps(summary(game_data, fps, source, cached_demo), indent=2))
        z.writestr("README.txt",
                   "PitchSense tracking export\n\n"
                   "tracking.csv  one row per detected player / ball per frame\n"
                   "summary.json  data-quality coverage, headline estimates and definitions\n\n"
                   + DEFINITIONS["caveat"] + "\n")
    return buf.getvalue()
