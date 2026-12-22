"""Physical-unit metrics must respect timing and reject impossible values."""
from __future__ import annotations

import numpy as np
import pytest

from game_analyzer import GameAnalyzer, SPEED_MAX_PLAUSIBLE_M_S

FPS = 25.0


def track(speed_m_s: float, seconds: float, start=(10.0, 30.0)):
    n = int(seconds * FPS) + 1
    xs = start[0] + np.arange(n) * speed_m_s / FPS
    ys = np.full(n, start[1])
    return xs.astype(np.float32), ys.astype(np.float32), np.arange(n, dtype=float)


def test_constant_speed_is_recovered():
    xs, ys, fi = track(6.0, 4.0)
    d, avg, top = GameAnalyzer._distance_and_speeds(xs, ys, fi, FPS)
    assert d == pytest.approx(24.0, rel=1e-3)
    assert avg == pytest.approx(6.0, rel=1e-3)
    assert top == pytest.approx(6.0, rel=1e-3)


def test_single_frame_jump_does_not_create_superhuman_speed():
    xs, ys, fi = track(5.0, 3.0)
    xs = xs.copy()
    xs[40] += 5.0  # 5 m projection glitch for one frame (old code: 125 m/s)
    d, avg, top = GameAnalyzer._distance_and_speeds(xs, ys, fi, FPS)
    assert top <= SPEED_MAX_PLAUSIBLE_M_S
    assert top == pytest.approx(5.0, rel=0.05)


def test_tracking_gaps_are_not_bridged():
    xs, ys, fi = track(4.0, 2.0)
    # second segment appears 3 s later, 20 m away: must not count as movement
    xs2, ys2, fi2 = track(4.0, 2.0, start=(xs[-1] + 20.0, 30.0))
    fi2 = fi2 + fi[-1] + 3 * FPS
    d, avg, _ = GameAnalyzer._distance_and_speeds(
        np.concatenate([xs, xs2]), np.concatenate([ys, ys2]), np.concatenate([fi, fi2]), FPS)
    assert d == pytest.approx(16.0, rel=1e-3)
    assert avg == pytest.approx(4.0, rel=1e-3)


def test_too_short_track_has_no_top_speed():
    xs, ys, fi = track(7.0, 0.5)  # shorter than the 1 s top-speed window
    _, _, top = GameAnalyzer._distance_and_speeds(xs, ys, fi, FPS)
    assert top == 0.0
