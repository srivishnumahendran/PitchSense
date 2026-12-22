# Milestones

## Milestone 1: reproducible, tested, deployment-ready (closed 2026-12-22)

Public deployment is **deferred by the owner**. No server was bought, changed or deployed to.

### Delivered

The details are under *My work on PitchSense* in the README.

- **Reproducible runtime:** a locked Python 3.12 environment, and a CPU Docker image with hash-checked models and preflight checks.
- **Reliability fixes:** H.264 output verification, upload limits, a single job slot with cancel, the memory fix, and the demo, job-slot and mobile fixes.
- **Features:** the tracking CSV/JSON export and the Data Quality card.
- **Testing:** 61 tests, with CI on this repository (secret scan, tests, Docker test build).
- **Deployment preparation:** base path `/pitchsense/`, Compose with limits, a proxy snippet, and a deploy/upgrade/rollback runbook. All were checked through a local proxy, including an 11-minute job.
- **Measurements:** recorded in [PERFORMANCE.md](PERFORMANCE.md), on Mac Docker with contention noted. The thread-quota change gave **no measurable speed-up**.
- **Model acquisition:** `scripts/fetch_models.py` downloads the four runtime models from their published sources and verifies their hashes.

### Security

ClearML credentials had been exposed in the upstream repository's Git history. They have been **revoked, as confirmed by the credential owner** on 2026-12-22. This confirmation was not independently verified, and the old keys were never tested. That history is not part of this repository, and the secret scan found no credentials here.

### Open questions for the deployment review (not resolved by this milestone)

1. **Permission for the custom models.** Aditya Anil trained the keypoint, player and segmentation models, and the upstream repository has no licence. Get his permission before using them in a public service. See [ATTRIBUTION.md](../ATTRIBUTION.md).
2. **Licensing.**
   - Ultralytics and the YOLO26x weights are AGPL-3.0, so decide how to meet the obligations of a network service, including making the corresponding source available.
   - This repository grants no licence.
3. **Footage rights.** Any demo footage to be served publicly needs rights established; none is included here.
4. **Host sizing.**
   - Plan memory above the 3 GiB container limit: a second job in the same process reached that limit.
   - PitchSense does not fit the current shared host.
   - No Linux-server benchmark exists yet.
5. **Hosting.** Hosting is reassessed at the portfolio level. A$60/month is a combined target, not an approved budget.

No further features, optimisation or server changes are planned for this milestone.
