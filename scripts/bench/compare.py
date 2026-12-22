"""Compare two pipeline output folders: game data arrays and video frames."""
import json, sys
from pathlib import Path
import cv2, numpy as np
a, b = Path(sys.argv[1]), Path(sys.argv[2])
res = {"data": {}, "videos": {}}
za, zb = np.load(a / "data/game_data.npz", allow_pickle=True), np.load(b / "data/game_data.npz", allow_pickle=True)
for k in sorted(set(za.files) | set(zb.files)):
    if k not in za.files or k not in zb.files:
        res["data"][k] = "missing on one side"; continue
    x, y = za[k], zb[k]
    if x.shape != y.shape:
        res["data"][k] = f"shape {x.shape} vs {y.shape}"; continue
    if x.dtype.kind in "fc":
        d = np.nanmax(np.abs(x.astype(float) - y.astype(float))) if x.size else 0.0
        same_nan = bool(np.array_equal(np.isnan(x), np.isnan(y)))
        res["data"][k] = "identical" if d == 0 and same_nan else f"max abs diff {d:.4g} (nan pattern same: {same_nan})"
    else:
        try: eq = bool(np.array_equal(x, y))
        except ValueError: eq = repr(x.tolist()) == repr(y.tolist())
        res["data"][k] = "identical" if eq else f"{int((x != y).sum())} of {x.size} elements differ"
for v in sorted(p.name for p in a.glob("*.mp4")):
    ca, cb = cv2.VideoCapture(str(a / v)), cv2.VideoCapture(str(b / v))
    n = 0; worst = 0.0; diff_frames = 0; mean_abs = []
    while True:
        oa, fa = ca.read(); ob, fb = cb.read()
        if not oa or not ob:
            break
        d = np.abs(fa.astype(np.int16) - fb.astype(np.int16)); m = float(d.mean()); mean_abs.append(m)
        if m > 0.5: diff_frames += 1
        mse = float((d.astype(np.float32) ** 2).mean())
        psnr = 99.0 if mse == 0 else 10 * np.log10(255 ** 2 / mse); worst = max(worst, 99.0 - psnr) if psnr < 99 else worst
        n += 1
    res["videos"][v] = {"frames_compared": n, "frames_mean_abs_diff_gt_0.5": diff_frames,
                        "mean_abs_diff": round(float(np.mean(mean_abs)), 3), "min_psnr_db": round(99.0 - worst, 1)}
print(json.dumps(res, indent=1))
