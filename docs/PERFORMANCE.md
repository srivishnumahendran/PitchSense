# PitchSense performance and resource measurements

Commit IDs and image tags below (`41b63d8`, `4cd9b1d`, `before-41b63d8`, `opt`, `prep`) refer to the development history these measurements were taken in. That history is not part of this repository; the code measured as `prep` / `4cd9b1d` is the code in this snapshot.

All figures below come from **Docker Desktop on macOS**, not from a Linux server. They are indicative, and each configuration was run once unless stated. The raw outputs are in [`docs/evidence/`](evidence/).

## Benchmark environment

| Item | Value |
|---|---|
| Host | MacBook Pro, Intel Core i9-8950HK (6 cores / 12 threads, 2.9 GHz), 32 GB RAM |
| Docker | Docker Desktop, Engine 29.10.1, LinuxKit VM, kernel 7.0.14, **12 vCPU / 7.75 GiB shared by every container on the machine** |
| Container limits | `--cpus=2`; `--memory=4g` (benchmarks) or `3g` (Compose / proxy runs) |
| Image | `python:3.12-slim-bookworm`, CPU-only PyTorch, 3.9 GB |
| Runtime models | 4 files, 209 MB total (hashes in `models/runtime-models.sha256`) |
| Benchmark clip | 8 s, 1920×1080, 25 fps broadcast clip (200 frames). Not committed (footage rights). |

### Contention

**Contention is the main source of variation between runs.**

- On 2026-12-22 another project's container (`gs-rollouts`) ran at about 600–690% CPU on the same Docker VM during **every** run on that date.
- Each record in the evidence files lists the CPU of the other containers, sampled when the run started.
- The 2026-12-21 run had no such load.

Runs from the two dates are **not comparable** and are not combined below.

## Timing boundaries

| Name | Covers |
|---|---|
| Analysis | Pass 1: four YOLO models per frame, plus team features. Reported as seconds per frame. |
| Total | Model load + analysis + stabilisation + render + FFmpeg encode of the 5 videos, as measured by `bench.py` inside the container. Excludes upload and the browser. |
| Browser job | Wall time from clicking **Process Video** to **Processing finished** in the UI, through the reverse proxy. Includes everything in Total, plus Streamlit progress updates. |
| Memory | `peak whole-container` = cgroup `memory.peak` (anonymous memory plus page cache) for the container. `RSS` = Python process resident memory. |

## Results

### A. Uncontended baseline: 2026-12-21, image of the memory-fix commit, 8 s clip

| Measure | Value |
|---|---|
| Analysis | 1.8 s per frame (357 s) |
| Total | **435 s** (about 54× real time) |
| CPU | 800 s user + 11 s system |
| Peak | 1.66 GB RSS; **2.3 GB whole-container** |
| 2 GB container limit, no swap | OOM-killed (exit 137) |

### B. Before/after the thread change: 2026-12-22, **under contention**, 8 s clip

These two images differ only by `app/runtime_tuning.py`, which sizes torch and OpenCV threads to the cgroup CPU quota.

| Image | Total | Analysis s/frame | CPU user | Peak RSS | Peak whole-container |
|---|---|---|---|---|---|
| `before-41b63d8` | 698 s | 2.89 | 1,262 s | 1,791 MB | 2,528 MB |
| `opt` (thread change) | 1,029 s | 4.61 | 1,899 s | 1,714 MB | 2,365 MB |

The two runs went in sequence, not interleaved, while the background load varied. They do **not** show that the change made things slower. An interleaved A/B was run to settle the question.

#### Interleaved A/B (40 analysis frames after 3 warm-up frames, alternating images, 2 rounds)

| Round | Image | s/frame | CPU s/frame | cgroup throttled |
|---|---|---|---|---|
| 1 | before | 6.16 | 11.12 | 62.6 s |
| 1 | opt | 3.57 | 6.26 | 165.3 s |
| 2 | before | 2.93 | 5.61 | 11.5 s |
| 2 | opt | 2.80 | 5.38 | 13.1 s |

**Conclusion: no measurable speed-up from the thread change.**

- Round 1 was dominated by the background load.
- In round 2 the throttling was similar for both images (11–13 s), and the difference (2.80 vs 2.93 s/frame, about 4%) is within run-to-run noise.

**Why:**

- Torch starts with 12 threads (the VM's CPU count) in both images. In the baseline, Ultralytics' first `predict()` call already lowers torch to 2 threads.
- So the change only affects model warm-up and OpenCV's thread pool.
- It is kept because it is harmless and adds the `PITCHSENSE_TORCH_THREADS` override. It is not claimed as an optimisation.

### Why the timings differ between runs

- **Outputs are bit-identical** (see C), so every run does exactly the same work.
- The differences are therefore environmental.
  - CPU-seconds per frame rise with contention: 4.0 → 6.3 → 9.5 for 800 → 1,262 → 1,899 s user over 200 frames.
  - That pattern fits shared hyper-threads and cache contention with the other workload, not extra computation.
- Peak whole-container memory varies by about 160 MB between runs, mostly page cache. Process RSS varies by less than 80 MB.

### C. Output equality (tested configuration only)

`compare.py` compared the complete outputs of the two runs in B: the same 8 s clip, the same models, `--cpus=2`.

- All 16 arrays in `game_data.npz` were **identical**.
- All 5 videos (200 frames each) had a mean absolute difference of 0.0.

This holds for that clip and that configuration. Other clips, CPU counts or library builds were not compared, and floating-point results can differ across them.

### D. Through the reverse proxy: 2026-12-22, under contention, `pitchsense:prep` image, Compose limits 3 GiB / 2 CPU, read-only root

| Measure | Value |
|---|---|
| Idle at startup (models not loaded yet; they load on the first job) | 73–75 MiB |
| Idle with models loaded, after a job | 1.43 GiB (`docker stats`); 1,637 MiB cgroup current (1,420 MiB anonymous + 196 MiB file); 1,585 MiB Streamlit RSS |
| 3 s clip (75 frames), browser job | **about 4.7 min** (upload click to "Processing finished": 286 s minus about 6 s of setup) |
| Peak whole-container after the 3 s job | 2,384 MiB |
| 8 s clip (200 frames), browser job, same app process, second job | **about 11.3 min** (job slot held 03:12:50 → 03:24:06). Other load was present only for the first ~2.5 min. All 5 outputs are H.264, 200 frames, 8.0 s. |
| Peak whole-container during the 8 s job | About 2.8 GiB during analysis. **It reached the 3 GiB limit during render/encode.** The cgroup recorded 383 `max` reclaim events, 0 OOM and 0 OOM kills. The container stayed healthy. |
| Idle after the second job | 2,341 MiB cgroup current (1,809 MiB anonymous); 2.0 GB RSS. It had not fallen about 2 min after the browser session closed. |

### Memory caveat: successive jobs in one process

- The idle anonymous memory grew from 1,420 MiB (after the first job) to 1,809 MiB (after the second job).
- The second job then reached the 3 GiB limit, sustained by page-cache reclaim.
- A fresh process peaks at about 2.3–2.5 GB (runs A and B).
- So a long-running container needs more headroom than a single benchmark suggests:
  - keep the 3 GiB limit as the minimum;
  - give the host spare memory beyond it;
  - expect reclaim pressure after several jobs.
- The cause (allocator retention or cached state) was not investigated; that would be another optimisation round.
- The restart policy and `oom_score_adj` bound the impact if the limit is ever exceeded.

### Not measured

- A Linux server benchmark.
- GPU runs (GPU is optional, not required).
- More than one concurrent job (the app allows one; other sessions get "busy").
- A long soak test.
- Accuracy (no labelled data).
