# PitchSense ⚽

**PitchSense** turns ordinary football match footage into tactical telemetry. From one standard video file, with no GPS vests, sensor rigs or manual tagging, it produces:

- player and ball coordinates projected onto a real pitch;
- stabilised team identities;
- possession and spatial analytics;
- synchronised review videos.

This is a portfolio project I maintain. It builds on an earlier PitchSense codebase and models created by Aditya Anil. [ATTRIBUTION.md](ATTRIBUTION.md) records exactly what came from that work, what I added, and the third-party components.

---

## My work on PitchSense

I took the original computer-vision pipeline and Streamlit app and made them a reproducible, tested and deployable application. Everything below is verified by the test suite or the measurements in [docs/](docs/).

### Runtime and packaging

- **Pinned runtime.** A Python 3.12 environment with locked dependencies (`requirements.lock.txt`, CPU PyTorch) replaces an unpinned setup.
- **Production Docker image:**
  - runs as a non-root user;
  - Ultralytics runs offline and never auto-installs;
  - model SHA-256 checks at build and start-up;
  - a preflight check of models, FFmpeg and the runtime folder;
  - a health check that respects the URL base path.
- **Video output.** Output video is browser-playable H.264 via FFmpeg. Every file is checked with ffprobe (codec, frame count, duration) before it is published. Partial files are cleaned up on failure or cancel.

### Reliability and memory

- **Safe uploads.** Uploads are identified by their content, not their extension. Duration, resolution and fps limits are enforced, along with a processing deadline.
- **One job at a time.** A single-job slot uses a "busy" message instead of queueing. Cancel always frees the slot, and old jobs are pruned.
- **Memory fix.** Per-frame copies of the image were being retained. Peak RSS fell from 2.9 GB to 1.7 GB on an 8 s 1080p clip, and a regression test guards it.
- **Bug fixes:**
  - the cached-demo picker marked a demo "Loaded" without loading it;
  - the job slot was not released after cancel;
  - on phones the sidebar covered the page.

### New features

- **Tracking export:** a ZIP containing a per-object, per-frame CSV and a JSON summary.
- **Data Quality card** in Match Centre: ball-detection, calibration and team-label coverage, labelled *Live result* or *Cached demo*.

### Testing and CI

- 61 deterministic tests: pipeline contracts with stubbed inference, encoding and cancellation, upload limits, exports, metrics guards, model manifests, and a secret/private-data scanner.
- GitHub Actions CI.

### Deployment preparation and measurement

- **Deployment preparation:**
  - configurable URL base path (`/pitchsense/`);
  - Compose project with resource limits, read-only root, data volume and restart policy;
  - reverse-proxy snippet;
  - deploy/upgrade/rollback runbook;
  - all checked through a local proxy with a browser journey and an 11-minute job ([docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)).
- **Measurement:** before/after benchmarks, an output-equality check and memory profiles, with hardware and contention recorded ([docs/PERFORMANCE.md](docs/PERFORMANCE.md)).
  - One change I tested, sizing threads to the CPU quota, gave **no measurable speed-up**, and it is reported as such.

Public deployment is deferred for now; the app is deployment-ready. Milestone 1 is closed; the questions left open for the deployment review are listed in [docs/MILESTONES.md](docs/MILESTONES.md).

---

## Current Capabilities

PitchSense processes tactical or broadcast footage to produce:

- **Keypoint detection** -> pitch registration via homography
- **Player detection and tracking** -> ByteTrack plus full-sequence team stabilization
- **Ball detection** -> COCO YOLO26x "sports ball" class plus trajectory trail
- **Pitch segmentation** -> region overlay for penalty areas, center circle, and pitch halves
- **Top-down pitch map** -> projected player and ball positions with trail
- **Game analytics** -> possession, heatmaps, formation, territory control, pass networks, pressing, set pieces, match stats

---

## Status (December 2026)

| Area | State |
|------|-------|
| Cached demo | Loads and plays; labelled **"Cached demo · not live"** everywhere it appears. |
| Live processing | Upload a short clip (content-sniffed, size/duration/resolution limits), progress ring, cancel, results, downloads. |
| Video output | Browser-playable H.264 via FFmpeg (`libx264`, `yuv420p`, `+faststart`); every file is verified (codec, frame count, duration) before it is published. |
| Tracking export | ZIP with `tracking.csv` (one row per detected object per frame) + `summary.json` (data-quality coverage and metric definitions). |
| Data quality card | Match Centre shows ball-detection, calibration and team-label coverage for the result being viewed. |
| Accuracy | **Not measured.** There is no labelled evaluation set in this repository; nothing here is an accuracy claim. See [docs/METRICS.md](docs/METRICS.md). |

---

## Quick start (Docker, recommended)

Requires Docker and the four runtime model files: run `python scripts/fetch_models.py` after cloning (see *Clean checkout*).

```bash
docker build -t pitchsense .                       # runs nothing heavy; verifies model SHA-256s
docker run -d --name pitchsense -p 8501:8501 \
  --cpus=2 --memory=4g --restart unless-stopped \
  -v pitchsense-data:/data \
  -v "$PWD/demo_cache:/app/demo_cache:ro" \
  pitchsense
# the demo_cache mount is optional (cached demo bundles, read-only)
# open http://localhost:8501 ; health: curl -fsS localhost:8501/_stcore/health
```

The container runs as a non-root user, starts with a preflight check (models present and not LFS
pointers, hashes match [`models/runtime-models.sha256`](models/runtime-models.sha256), `ffmpeg` with
`libx264`, writable runtime dir) and refuses to start if any check fails. Ultralytics is put in offline
mode (`YOLO_OFFLINE=True`, `YOLO_AUTOINSTALL=False`): nothing is downloaded or pip-installed at runtime.
The demo cache is not baked into the image (derived broadcast footage — see *Assets and permissions*).

### Limits (environment variables)

| Variable | Default | Meaning |
|----------|---------|---------|
| `PITCHSENSE_MAX_UPLOAD_MB` | 100 | Upload size cap (also `server.maxUploadSize` in `.streamlit/config.toml`) |
| `PITCHSENSE_MAX_DURATION_S` | 30 (15 in Docker) | Longer clips are rejected (uploads) |
| `PITCHSENSE_MAX_WIDTH` / `_MAX_HEIGHT` | 1920 / 1080 | Resolution cap |
| `PITCHSENSE_MIN_FPS` / `_MAX_FPS` | 5 / 60 | Frame-rate sanity bounds |
| `PITCHSENSE_MAX_PROCESSING_S` | 900 (1800 in Docker) | Job deadline; the job is aborted and cleaned up after this |
| `PITCHSENSE_MAX_CONCURRENT_JOBS` | 1 | Extra sessions get a "busy" message instead of queueing |
| `PITCHSENSE_KEEP_JOBS` / `_JOB_MAX_AGE_H` | 5 / 24 | Finished job folders kept on disk |
| `PITCHSENSE_ENABLE_LIBRARY` | 1 (0 in Docker) | Show the server-side `data/matches` picker |
| `PITCHSENSE_RUNTIME_DIR`, `PITCHSENSE_MODELS_DIR`, `PITCHSENSE_DEMO_CACHE_DIR` | repo paths | Storage locations |
| `PITCHSENSE_FFMPEG`, `PITCHSENSE_ENCODE_TIMEOUT_S` | `PATH` / auto | Encoder binary and per-file timeout |

Uploads are identified by their magic bytes (MP4/MOV/WebM/MKV/AVI), not their extension, then decoded
with OpenCV to check resolution, fps and duration. The upload is deleted when the job ends; a failed or
cancelled job's folder is removed entirely. No URL fetching and no shell interpolation (FFmpeg is called
with an argument list and a timeout).

---

## Local setup (without Docker)

Python **3.12** (tested 3.12.x). Use a separate virtual environment:

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.lock.txt --no-deps
pip install -r requirements-dev.txt             # pytest
# FFmpeg with libx264 must be on PATH (brew install ffmpeg / apt install ffmpeg)
python app/preflight.py                         # checks models, hashes, ffmpeg
streamlit run app/streamlit_app.py
```

- `requirements.txt` — top-level pins; `requirements.lock.txt` — full verified set (used by Docker and CI).
- On Apple Silicon / CUDA machines you may install the matching non-CPU torch wheel instead.

### Clean checkout: models, demo cache, config

Nothing here depends on uncommitted files.

1. **Models.**
   - The four runtime weights are **not stored in this repository**. Download them from their published sources and verify them:

     ```bash
     python scripts/fetch_models.py      # downloads, then checks models/runtime-models.sha256
     ```

   - **Ball model:** the official Ultralytics YOLO26x COCO release (`yolo26x.pt`, v8.4.0, AGPL-3.0). It is byte-identical to the pinned hash; the release asset's published SHA-256 digest matches.
   - **Keypoint, player and segmentation models:** trained by Aditya Anil and published in the upstream repository (Git LFS, pinned commit). That repository has no licence, so use these weights only with the author's permission. See [ATTRIBUTION.md](ATTRIBUTION.md).
   - Checked on 2026-12-22: all four downloaded and matched their pinned hashes.
   - The Docker build, `app/preflight.py` and `tests/test_models.py` refuse a missing file or a hash mismatch.
2. **Demo cache (optional).**
   - No footage or derived video is in this repository.
   - To build cached demos from clips you have the rights to:
     - put them in `data/matches/`;
     - run `python scripts/setup_demo_cache.py --all`, which runs the pipeline into `demo_cache/`.
   - `--list` shows what is cached. Without a demo cache the app still works in Live mode.
3. **Config.**
   - The app needs **no secrets**.
   - Server settings come from [`deploy/app.env.example`](deploy/app.env.example): copy it to `deploy/app.env`, which is git-ignored.

---

## Models and provenance

| Role | Path | Task / classes | Provenance |
|------|------|----------------|------------|
| Keypoints | `models/keypoint_model/26n_pipeline/no_aug/weights/best.pt` | Pose, 1 class (`pitch`), 29 keypoints | Trained by Aditya Anil (upstream project) |
| Players | `models/player_model/best.pt` | Detection, 6 classes: player, goalkeeper, referee, ball, staff, other | Trained by Aditya Anil (upstream project) |
| Segmentation | `models/segmentation/best.pt` | Segmentation, 7 classes: 18Yard, 18Yard Circle, 5Yard, First/Second Half Central Circle, First/Second Half Field (halves merged in code) | Trained by Aditya Anil (upstream project) |
| Ball | `models/ball_model/yolo26_best.pt` | **Ultralytics YOLO26x COCO** (80 classes); the app uses class 32 "sports ball" | Ultralytics release weights (AGPL-3.0), not a custom ball model |

Exact files are pinned by SHA-256 in [`models/runtime-models.sha256`](models/runtime-models.sha256) and checked
by the Docker build, the preflight and `tests/test_models.py`. Get them with `scripts/fetch_models.py`.
I have not trained or retrained any model.

---

## Usage

Opens a browser UI with five tabs:

1. **Processing** — upload a clip (or, locally, pick one from `data/matches/`), run the pipeline, or switch the sidebar to **Demo** and load a cached result
2. **Match Centre** — data-quality card, possession estimate, momentum timeline, team DNA radar, territory control
3. **Pitch Analysis** — heatmaps, formation scatter, ball trail, segmentation regions, zone timelines
4. **Player Analytics** — passing networks, pressing by region, distance/speed by third, set pieces
5. **Outputs** — generated videos with downloads, tracking-data ZIP, frame-by-frame inspector

### Processing Options (sidebar)

| Option | Default | Description |
|--------|---------|-------------|
| Max frames | 0 (all, within the duration limit) | Limit processing to N frames for testing |
| Team colour clustering | Enabled | Run jersey colour analysis and team assignment |
| Flip projection X | Off | Mirror the long pitch axis if the camera orientation is reversed |
| Flip projection Y | Off | Mirror the short pitch axis if players appear on the wrong side |
| Advanced team calibration | Empty JSON | Optional seed colours and track/identity overrides |

### Interpreting the numbers

Possession, distance, speed, pressing and pass figures are **estimates** from automatic detection on
broadcast video. Metres and m/s are only reported for frames with a pitch calibration (homography); frames
without one contribute no physical measurements. Definitions and known limitations:
[docs/METRICS.md](docs/METRICS.md).

---

## Measured performance (CPU only)

Full measurements are in [docs/PERFORMANCE.md](docs/PERFORMANCE.md): the before/after thread A/B (**no measurable speed-up**), output equality, proxy runs, memory across successive jobs, and contention notes. The table below is the uncontended 2026-12-21 run.

Measured 2026-12-21 in the production image (`--cpus=2 --memory=4g`) on an Intel i9-8950HK host, using an
8 s, 1920×1080, 25 fps broadcast clip (200 frames). One run per configuration; treat these as indicative.

| Measure | Value |
|---------|-------|
| Model load | 1.1 s |
| Analysis (pass 1, 4 models) | 357 s — **1.8 s per frame** |
| Stabilise + render + encode (5 videos) | 0.3 s + 34 s + 37 s |
| **Total** | **435 s ≈ 54× real time** (an 8 s clip takes ~7 min; the 30 s cap ≈ 27 min at 2 CPUs) |
| CPU time | 800 s user + 11 s system (≈ 1.9 cores busy throughout) |
| Peak memory | 1.66 GB Python RSS; 2.3 GB container (cgroup, includes page cache) |
| 2 GB container limit, no swap | **OOM-killed** — not viable |
| Output | 12.1 MB for the five videos; ~4.6 MB per 3 s job on disk |
| Image size | 3.9 GB (CPU PyTorch ≈ 0.9 GB of it) |

Before this round of fixes peak RSS was 2.9 GB (3.8 GB cgroup): every first-pass record kept a full
copy of the frame. Because of the measured speed the Docker image defaults to **15 s clips and a 30 min
deadline** (a 15 s 25 fps clip ≈ 13–14 min at 2 CPUs); the non-Docker defaults stay 30 s / 15 min for
faster local machines.

---

## Verification

**Automated tests** (`pytest`, 61 tests; 60 pass + 1 skipped in the container, where `.git` is absent; 2026-12-22).
Functional checks, not accuracy measurements:
- pipeline contracts with stubbed inference: frame counts / fps / alignment of all 5 videos, `max_frames`, no
  ball, no calibration, cancellation during analysis / render / encoding, unreadable input, memory regression;
- FFmpeg encode → ffprobe verification (H.264, frame count, duration), atomic publish, cleanup on failure;
- upload sniffing and limits, job-slot and job-folder pruning;
- demo-cache tooling never touches the real `demo_cache/` / `output/`;
- model files: hashes, LFS-pointer detection, exact class maps (skipped when weights are absent, e.g. in CI);
- speed/distance metric guards, export CSV/JSON, secret scanner.

**Through the reverse proxy (2026-12-22).** The checks ran at `/pitchsense/` via `deploy/local-proxy`; details are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

- The desktop journey passed 13/13, including WebSocket, downloads and no CSP violations.
- An 8 s long job ran about 11.3 min with no WebSocket drop.
- The scripts are in [`scripts/e2e/`](scripts/e2e/).

**Browser journey** (Playwright against the production container, 2026-12-21):

| Check | Desktop Chrome 1440×900 | iPhone 13 (WebKit) |
|-------|:---:|:---:|
| App loads, health endpoint OK | ✅ | ✅ |
| Random bytes named `.mp4` rejected with a clear message | ✅ | ✅ |
| Upload real 3 s 1080p clip → progress ring (analysis / render / encoding) → finished | ✅ (~2 min at 4 CPUs) | — |
| Match Centre data-quality card labelled *Live result* / *Cached demo* | ✅ | ✅ |
| Output video plays (`currentTime` advances), MP4 download is a valid MP4 | ✅ | ✅ (play) |
| Tracking ZIP download (CSV 15 columns + summary JSON) | ✅ | ✅ |
| Cached demo loads, labelled "CACHED DEMO" / "Cached demo · not live" | ✅ | ✅ |
| Second session while a job runs → "busy" message | ✅ | — |
| Cancel mid-run → "cancelled" message, job folder removed, CPU back to idle, slot freed | ✅ | — |
| App process killed → container restarts (`unless-stopped`) and is healthy again in ~9 s | ✅ | — |

Bugs found and fixed by the browser run: the demo sidebar marked a demo "Loaded" without loading its data
(every tab was blank); a cancelled job could leave the job slot held; on phones the sidebar opened over
the whole page.

**Not done:** any quantitative accuracy evaluation (no labelled data), GPU runs, long-running soak tests,
tests on real mobile hardware (emulated viewport/WebKit only), and a Linux-host benchmark (Docker Desktop on macOS).

---

## Deployment

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) and [docs/PERFORMANCE.md](docs/PERFORMANCE.md).

**Deployment-ready; public deployment is deferred by the owner.** What's prepared:

- `deploy/compose.yaml`: limits, health check, read-only root, data volume;
- `deploy/app.env.example`: settings (no secrets needed);
- `deploy/Caddyfile.pitchsense.snippet`: route for the shared proxy;
- `deploy/local-proxy/`: a local rehearsal at `http://127.0.0.1:8088/pitchsense/`.

The app is served under a base path (`PITCHSENSE_BASE_PATH`), and its health check follows it.

It does not fit the existing shared server: it needs about 1.5 GiB with models loaded and about 2.4 GiB during a job.
---

## Attribution, licences and asset permissions

See [ATTRIBUTION.md](ATTRIBUTION.md).

**Origin.** The original pipeline design, most of the computer-vision and analytics code, and the three custom models are Aditya Anil's work in the upstream project. My additions and changes are listed under *My work on PitchSense*.

**Licensing.**
- No licence is granted. The upstream project has no licence file and none is added here.
- Ultralytics (runtime) and the YOLO26x COCO weights are **AGPL-3.0**. Offering the app as a network service carries AGPL obligations, so check them before any public deployment.

**Footage.** No match footage or derived video is included. Use only footage you have the rights to.

---

## Pipeline Architecture

All source files are in [`app/`](app/). The pipeline flows through these modules:

```
[Video Frame]
    │
    ├── segmentation.Segmentor ─────────► pitch region masks + overlay
    │
    ├── keypoint_service.KeypointHomographyComputer
    │       └── YOLO-Pose → 29 keypoints → filter → DLT → homography H
    │
    ├── player_service.PlayerDetector
    │       └── YOLO detection + ByteTrack → bboxes → bottom-center → project via H
    │       └── team_analyzer.TeamColorAnalyzer → robust kit feature extraction
    │       └── team_stabilizer.TeamSequenceStabilizer → stable identity/team/role labels
    │
    ├── ball_service.BallDetector
    │       └── YOLO ball model → bbox → bottom-center → project via H → trajectory
    │
    ├── pitch.PitchArtist
    │       └── Draw top-down pitch canvas with players, ball, trail, legend
    │
    └── keypoint_pipeline.KeypointPipeline.process_video()
            └── Pass 1: inference + compact metadata
            └── Pass 2: stabilized rendering + 5 output videos
```

### Output Videos

| File | Content |
|------|---------|
| `final_draft.mp4` | Original frame + PiP top-down pitch map |
| `annotated_video.mp4` | Keypoints + team bboxes + ball bbox |
| `deep_analysis.mp4` | Segmentation overlay + team bboxes + ball |
| `full_pitch_debug_map.mp4` | Top-down pitch view with players + ball + trajectory |
| `keypoint_annotations.mp4` | Keypoint skeleton on original frame |

---

## File Overview

| File | Purpose |
|------|---------|
| [`streamlit_app.py`](app/streamlit_app.py) | Streamlit UI (Processing, Match Centre, Pitch Analysis, Player Analytics, Outputs) |
| [`keypoint_pipeline.py`](app/keypoint_pipeline.py) | Core pipeline orchestrator, two-pass video processing, rendering, video writers |
| [`team_stabilizer.py`](app/team_stabilizer.py) | Sequence-level identity linking, stable team membership, role assignment, diagnostics |
| [`game_analyzer.py`](app/game_analyzer.py) | Possession, heatmaps, formation, territory, match stats, player profiles |
| [`team_analyzer.py`](app/team_analyzer.py) | Robust jersey/shorts feature extraction and best-effort online fallback |
| [`keypoint_service.py`](app/keypoint_service.py) | YOLO-Pose → homography (DLT + EMA smoothing) |
| [`pitch.py`](app/pitch.py) | Top-down pitch canvas drawing (lines, players, ball, trail) |
| [`ball_service.py`](app/ball_service.py) | Ball detection + pitch projection |
| [`segmentation.py`](app/segmentation.py) | YOLO-seg → quad extraction for pitch regions |
| [`seg_helpers.py`](app/seg_helpers.py) | Canvas coordinate mapping for segmentation regions |
| [`player_service.py`](app/player_service.py) | YOLO player detection + ByteTrack + projection |
| [`constants.py`](app/constants.py) | Configurable thresholds, geometry, colors, team/role schema constants |
| [`director.py`](app/director.py) | Video writer factory (returns `video_io.SafeVideoWriter`) |
| [`video_io.py`](app/video_io.py) | FFmpeg H.264 encoding, ffprobe verification, atomic publish |
| [`job_limits.py`](app/job_limits.py) | Upload sniffing, clip limits, job slots, job-folder pruning |
| [`exports.py`](app/exports.py) | Tracking CSV / summary JSON export and data-quality coverage |
| [`preflight.py`](app/preflight.py) | Startup checks (models, hashes, ffmpeg, writable storage) |

---

## Configuration

All tunable parameters are in [`app/constants.py`](app/constants.py):

| Constant | Default | Description |
|----------|---------|-------------|
| `SEG_CONF` | 0.8 | Segmentation confidence threshold |
| `PLAYER_CONF` | 0.25 | Player detection confidence |
| `KEYPOINT_CONF` | 0.3 | Keypoint confidence threshold |
| `BALL_CONF` | 0.25 | Ball detection confidence |
| `SMOOTHING_ALPHA` | 0.4 | EMA factor for homography smoothing |
| `H_STABILITY_THRESHOLD` | 0.15 | Max relative change to accept new homography |
| `BALL_TRAIL_LENGTH` | 50 | Number of past ball positions for trajectory |
| `TEAM_N_CLUSTERS` | 2 | Number of teams for K-means clustering |

---

## Data Structure

Place input videos in [`data/matches/`](data/matches/). Supported formats: `.webm`, `.mp4`, `.avi`, `.mov`, `.mkv`.

Outputs are saved to [`output/processed_{video_name}/`](output/) with 5 video files per run.

### Per-frame game data dict

Collected during processing for the analytics dashboard tabs:

```python
{
    "frame_idx": int,
    "player_positions": np.ndarray  # (N, 2) pitch-coordinates in meters
    "track_ids": np.ndarray         # (N,) raw ByteTrack IDs
    "identity_ids": np.ndarray      # (N,) canonical full-sequence identity IDs
    "team_ids": np.ndarray          # (N,) int: 0=Team1, 1=Team2, -1=NO_TEAM
    "role_ids": np.ndarray          # (N,) int: 0=Outfield, 1=GK, 2=Ref, -1=Unknown
    "ball_position": np.ndarray    # (2,) or None — ball pitch-coordinate
    "player_conf": np.ndarray      # (N,) detection confidences
}
```

`team_ids` now represents actual team membership only. Goalkeepers keep their team membership (`0` or `1`) and are identified by `role_ids == 1`. Referees/unknowns use `team_ids == -1` and `role_ids == 2` or `-1`.

Full-video processing uses a two-pass stabilizer. The zero-switch guarantee applies to `KeypointPipeline.process_video()`, where each canonical `identity_id` receives one stable team assignment for the whole sequence. `process_frame()` remains available as best-effort online behavior.

---

## Analytics Outputs

**Match Centre tab:**
- Ball possession % using bbox overlap and sticky carry-forward logic
- Rolling possession timeline and possession donut
- Team DNA radar, attacking direction, and 9-zone territory control

**Pitch Analysis tab:**
- Player density heatmaps per team on a pitch outline
- Formation scatter, average spread, and ball trajectory trail
- Region detection frequency charts and pitch-zone timelines

**Player Analytics tab:**
- Passing networks by team and pitch third
- Pressing intensity by pitch region
- Per-player distance, top speed, dominant third, and set-piece counts

**Outputs tab:**
- Generated analysis videos
- Frame inspector with synchronized previews, ball location, possession, and region tags

---

## Notes

- ByteTrack tracking is built into Ultralytics `model.track()` — no separate tracker installation needed
- For best results, use tactical (high-angle) camera footage
- Homography EMA smoothing reduces jitter; adjust `SMOOTHING_ALPHA` in [`constants.py`](app/constants.py) if needed
