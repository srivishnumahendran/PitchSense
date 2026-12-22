# Measurement evidence

Raw outputs behind [../PERFORMANCE.md](../PERFORMANCE.md) and [../DEPLOYMENT.md](../DEPLOYMENT.md).

- **Environment:** every file comes from Docker Desktop on an Intel MacBook Pro (12 vCPU VM), not a Linux server.
- **Contention:** the 2026-12-22 runs shared the VM with another project's container at about 600% CPU.
- **Clips:** the source clips are broadcast footage and are not committed.

| File | What it is |
|---|---|
| `bench_2026-12-21_uncontended_4g.txt` | `scripts/bench/bench.py`, 8 s clip, `--cpus=2 --memory=4g`, no background load |
| `bench_2026-12-22_before-41b63d8.txt` | Same benchmark, image of commit 41b63d8, under contention |
| `bench_2026-12-22_opt.txt` | Same benchmark, with the thread-quota change, under contention |
| `ab_threads_2026-12-22.log` | `scripts/bench/ab.py`, interleaved A/B of 40 analysis frames per image, plus other containers' CPU at start |
| `output_equality_2026-12-22.json` | `scripts/bench/compare.py`, comparing the before and opt outputs: arrays and per-frame video difference |
| `browser_proxy_desktop_2026-12-22.log` | `scripts/e2e/journey.js desktop` through `deploy/local-proxy` at `/pitchsense/` |
| `longjob_proxy_2026-12-22.json` / `longjob_memory_2026-12-22.log` | `scripts/e2e/longjob.js`: an 8 s clip through the proxy, with container memory sampled every 2 s |

## How to rerun

1. Build the image.
2. Start `deploy/local-proxy`.
3. Run:

   ```bash
   cd scripts/e2e && npm i playwright
   APP_URL=http://127.0.0.1:8088/pitchsense/ node journey.js desktop
   ```

   The journey needs `scripts/clips/croatia_3s.mp4`, `scripts/clips/croatia_8s.mp4` and `scripts/clips/fake_video.mp4`, which are not provided. Benchmark scripts run inside the image:

   ```bash
   docker run --rm --cpus=2 -v "$PWD/scripts/bench:/b:ro" -v <clips>:/clips:ro --entrypoint python pitchsense /b/bench.py /clips/<clip> /tmp/out
   ```
