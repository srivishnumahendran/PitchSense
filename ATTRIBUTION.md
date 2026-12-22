# Attribution

## Upstream project

PitchSense builds on an earlier PitchSense codebase and models created by **Aditya Anil**. They were published at <https://github.com/SkaarFacee/pitch_sense_wip>. This repository is a fresh snapshot: it **does not include that repository's Git history**, its footage, or its model weights.

### From the upstream project

- The PitchSense concept and the two-pass pipeline design:
  - keypoints → homography → player/ball projection;
  - tracking;
  - team stabilisation;
  - analytics;
  - rendering.
- Most of the computer-vision and analytics code in `app/`, and the original Streamlit dashboard:
  - `keypoint_pipeline.py`, `keypoint_service.py`, `player_service.py`, `ball_service.py`, `segmentation.py`, `seg_helpers.py`, `pitch.py`;
  - `team_analyzer.py`, `team_stabilizer.py`, `game_analyzer.py`, `charts.py`, `constants.py`;
  - `demo_loader.py`, `frame_scrubber.py`, `ui_theme.py`, `streamlit_app.py`.
- The three custom-trained models, which are not stored here:
  - keypoint (YOLO-Pose, 29 pitch keypoints);
  - player detection (6 classes);
  - pitch segmentation (7 classes).
- `scripts/setup_demo_cache.py` and `scripts/smoke_test_demo_cache.py`.

The upstream repository has **no licence file**. No licence is granted here. The custom models may be used only with their author's permission.

### Added or changed by Sri Vishnu Mahendran (maintainer)

**New files**

| Area | Files |
|---|---|
| App modules | `app/video_io.py`, `app/job_limits.py`, `app/exports.py`, `app/preflight.py`, `app/runtime_tuning.py` |
| Tests and CI | the whole `tests/` suite; CI (`.github/workflows/ci.yml`) |
| Packaging | dependency manifests (`requirements*.txt`, `requirements.lock.txt`); `Dockerfile`, `.dockerignore`, `docker/` |
| Deployment | `deploy/` |
| Scripts | `scripts/check_secrets.py`, `scripts/fetch_models.py`, `scripts/bench/`, `scripts/e2e/` |
| Models | `models/runtime-models.sha256` |
| Docs | `docs/` |

**Changes to upstream files**

- Fixes and changes in `streamlit_app.py`, `keypoint_pipeline.py`, `segmentation.py`, `demo_loader.py`, `game_analyzer.py`, `config.py`, `director.py` and the demo-cache scripts.
- These changes include:
  - the memory fix;
  - the demo-picker, job-slot and mobile-layout fixes;
  - the tracking export and the Data Quality card;
  - the H.264 output path;
  - the upload limits.

The README section *My work on PitchSense* summarises these changes. Unchanged upstream files remain Aditya Anil's work.

## Third-party components

| Component | Use | Licence / source |
|---|---|---|
| [Ultralytics](https://github.com/ultralytics/ultralytics) | YOLO inference, ByteTrack | **AGPL-3.0**. Running PitchSense as a network service carries AGPL obligations, including making the corresponding source available to users. |
| Ultralytics YOLO26x COCO weights (`yolo26x.pt`, assets release v8.4.0) | Ball detection (COCO class 32 "sports ball"), stored as `models/ball_model/yolo26_best.pt` | **AGPL-3.0**. Byte-identical to the official release asset; SHA-256 `9fdd44a3…7003e92`, published digest. |
| PyTorch, torchvision (CPU builds) | Inference | BSD-style |
| OpenCV (`opencv-python-headless`) | Video I/O, image processing | Apache-2.0 |
| Streamlit | Web UI | Apache-2.0 |
| Plotly, pandas, NumPy, SciPy, scikit-learn, Matplotlib | Analytics and charts | Their respective open-source licences |
| FFmpeg with libx264 (Debian package, in the Docker image) | H.264 encoding | GPL (libx264), LGPL/GPL (FFmpeg) |
| Google Fonts: Inter | UI font, loaded by the browser | SIL Open Font License |

The exact versions are pinned in `requirements.lock.txt`. Each package's own licence file is authoritative.

## Footage

No match footage or derived video is included. Broadcast footage used during development is not redistributed. Supply your own clips that you have the rights to.
