"""Tracking export and data-quality summary."""
from __future__ import annotations

import csv
import io
import json
import zipfile

import numpy as np
import pytest

from exports import CSV_COLUMNS, data_quality, export_zip, tracking_csv


def entry(i, ball=True, calib=1, pitch=True):
    return {
        "frame_idx": i,
        "player_xyxy": np.array([[10, 20, 30, 60], [100, 20, 120, 70]], np.float32),
        "player_positions": (np.array([[40.0, 30.0], [60.0, 20.0]], np.float32) if pitch
                             else np.empty((0, 2), np.float32)),
        "track_ids": np.array([3, 9]), "identity_ids": np.array([1, 2]),
        "team_ids": np.array([0, 1]), "role_ids": np.array([0, 1]),
        "player_conf": np.array([0.9, 0.8], np.float32),
        "ball_xyxy": (np.array([[50, 50, 55, 55]], np.float32) if ball else np.empty((0, 4), np.float32)),
        "ball_conf": np.array([0.7], np.float32) if ball else np.empty((0,), np.float32),
        "ball_position": np.array([52.5, 34.0]) if (ball and pitch) else None,
        "calibration": calib,
    }


def test_data_quality_counts():
    gd = [entry(1), entry(2, ball=False), entry(3, calib=2), entry(4, calib=0, pitch=False)]
    dq = data_quality(gd, 25.0)
    assert dq["frames"] == 4 and dq["duration_s"] == pytest.approx(0.16)
    assert dq["ball_detected_pct"] == 75.0
    assert dq["calibration_pct"] == {"none": 25.0, "fresh": 50.0, "reused": 25.0}
    assert dq["distinct_identities"] == 2 and dq["team_labelled_pct"] == 100.0


def test_bundles_without_calibration_field_report_not_recorded():
    gd = [entry(1, calib=None)]
    dq = data_quality(gd, 25.0)
    assert dq["calibration_recorded"] is False and "calibration_pct" not in dq


def test_csv_rows_and_times():
    gd = [entry(1), entry(26, ball=False, calib=0, pitch=False)]
    rows = list(csv.DictReader(io.StringIO(tracking_csv(gd, 25.0))))
    assert list(rows[0].keys()) == CSV_COLUMNS
    assert len(rows) == 2 + 1 + 2  # 2 players + ball, then 2 players
    assert rows[0]["time_s"] == "0.0" and rows[3]["time_s"] == "1.0"
    assert rows[0]["team"] == "team1" and rows[1]["role"] == "goalkeeper"
    assert rows[2]["object"] == "ball" and rows[2]["pitch_x_m"] == "52.5"
    # uncalibrated frame: image boxes present, pitch coordinates blank
    assert rows[3]["pitch_x_m"] == "" and rows[3]["calibration"] == "none"


def test_zip_contents_label_result_type():
    data = export_zip([entry(1)], 25.0, source="clip", cached_demo=True)
    z = zipfile.ZipFile(io.BytesIO(data))
    assert set(z.namelist()) == {"tracking.csv", "summary.json", "README.txt"}
    summary = json.loads(z.read("summary.json"))
    assert summary["result_type"] == "cached_demo"
    assert "caveat" in summary["definitions"]
    assert summary["data_quality"]["frames"] == 1


def test_empty_game_data():
    assert data_quality([], 25.0) == {"frames": 0}
    assert tracking_csv([], 25.0).strip() == ",".join(CSV_COLUMNS)
