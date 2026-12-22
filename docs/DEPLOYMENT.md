# Deploying PitchSense

**Status (2026-12-22): deployment-ready, NOT deployed. Public deployment is deferred by the owner.**

- No server was created, resized or changed.
- The shared TraceLens/CareerOS host and its Caddyfile were not touched.
- Hosting is reassessed at the portfolio level; see `../HOSTING_PLAN.md` in the shared projects folder.

## What is prepared

| File | Purpose |
|---|---|
| `Dockerfile` | Production image, described in the table below. |
| `docker/entrypoint.sh` | Runs the preflight, then Streamlit. `PITCHSENSE_BASE_PATH` sets the URL prefix. `PITCHSENSE_MAX_UPLOAD_MB` sets both Streamlit's and the app's upload cap. |
| `docker/healthcheck.py` | Health check against `/<base>/_stcore/health`. |
| `deploy/compose.yaml` | Server Compose project `pitchsense`, described in the table below. |
| `deploy/app.env.example` | Settings, described in the table below. Copy to `deploy/app.env`, which is git-ignored, with `chmod 600`. **No secrets are needed at runtime.** |
| `deploy/Caddyfile.pitchsense.snippet` | Route for the shared Caddy site block, described in the table below. |
| `deploy/local-proxy/` | Local rehearsal at `http://127.0.0.1:8088/pitchsense/`: the same Caddy version, timeouts, body limit and `encode` setting as the shared proxy, with the snippet imported unchanged. |

| File | Settings |
|---|---|
| `Dockerfile` | Non-root (uid 10001). Model SHA-256s checked at build time. Ultralytics offline. `HEALTHCHECK` every 30 s, with 60 s start grace. `MALLOC_ARENA_MAX=2`. |
| `deploy/compose.yaml` | **Restart:** `unless-stopped`. **Network:** loopback-only port. **Filesystem:** read-only root; 256 MB `/tmp` tmpfs; named volume `/data` for job outputs. **Limits:** 3 GiB memory, 2 CPU, 256 pids. **Stopping:** 30 s grace; `oom_score_adj 500`, so the kernel kills this before co-hosted apps. **Logs:** rotated. **Replicas:** one only; the job slot is per process. |
| `deploy/app.env.example` | Base path `pitchsense`. Upload cap 24 MB, below the shared Caddy's 25 MB site-wide limit. Clips up to 15 s; 30 min job deadline. One concurrent job. Job retention 5 jobs or 24 h. Optional `PITCHSENSE_TORCH_THREADS`. |
| `deploy/Caddyfile.pitchsense.snippet` | `redir /pitchsense → /pitchsense/`. `handle /pitchsense/*` keeps the prefix (Streamlit serves under it). Security headers, including a CSP checked in Chrome. |

## Resource needs (measured; see [PERFORMANCE.md](PERFORMANCE.md))

These are from Mac Docker Desktop with `--cpus=2`; there is no Linux-server measurement yet.

| Resource | Need |
|---|---|
| Memory at startup | About 75 MiB before the first job |
| Memory with models loaded | About 1.4–1.6 GiB |
| Memory during one job | About 2.3–2.5 GiB peak whole-container (fresh process). A second job in the same process reached the 3 GiB limit, sustained by reclaim with no OOM. |
| 2 GiB memory limit | OOM-killed. **Use a 3 GiB limit; 4 GB host minimum if co-hosted.** |
| CPU | Pins 2 CPUs for the whole job. |
| CPU, uncontended | 1.8 s per 1080p frame; an 8 s clip takes about 7 min. |
| CPU, contended (browser) | A 3 s clip took about 4.7 min. |
| Disk | 3.9 GB image (keep the previous one for rollback). About 5–12 MB per kept job. Optional demo cache about 17 MB. |
| Network | Uploads ≤ 24 MB behind the shared proxy. A WebSocket stays open for the whole session. |

### Shared TraceLens/CareerOS host: does not fit

- At the co-hosted apps' worst cases, that host has about 667–820 MiB available, and about 1,159 MiB when TraceLens is idle.
- PitchSense needs about 1.5 GiB just to hold its models, and about 2.4 GiB during a job.
- A job also pins both burstable vCPUs for many minutes.
- No load was run on that host to test this.

## Verified locally through `/pitchsense/` (2026-12-22)

**Routing**

| Check | Result |
|---|---|
| `GET /pitchsense` | 308 redirect to `/pitchsense/` |
| `/pitchsense/`, `/_stcore/health`, `/_stcore/host-config`, static JS | 200 |
| Other paths | 404 |
| gzip on assets | yes |
| CSP and other security headers | present |
| Container | `healthy`; read-only root; 3 GiB and 2 CPU limits applied |

**Browser journey (desktop Chrome): 13/13 passed**

- App loads.
- Fake `.mp4` rejected.
- Live 3 s clip: upload → processing → finished.
- Live result: Match Centre Data Quality card shows *Live result*; video plays (1920×1080); MP4 and tracking ZIP download.
- Cached demo: loads with its label, plays, and its ZIP downloads.
- No page errors and **no CSP violations**.
- WebSocket connects at `ws://…/pitchsense/_stcore/stream`.

**Long job past Caddy's timeouts (`write 5m`, `idle 2m`)**

**Long job: Caddy's timeouts did not affect it.**

- **Run:** an 8 s clip as the second job in the same app process. It ran **about 11.3 min**, more than twice the `write 5m` timeout and far beyond `idle 2m`.
- **Connection:** the browser's single WebSocket stayed open from upload to "Processing finished". No close and no reconnect occurred. There was exactly one "job slot acquired" and the job ended `success=True`, so there was no duplicate job.
- **Outputs:** all 5 videos were written and verified (H.264, 200 frames, 8.0 s) in the `/data` volume.
- **Why the timeouts don't apply:**
  - Caddy's `write` and `idle` timeouts govern ordinary HTTP request/response exchanges.
  - Once Streamlit upgrades to a WebSocket, the hijacked connection carries regular messages during the job: progress updates and pings.
- **Reconnection:** because no disconnect happened, the reconnect path was not exercised in this run. No timeout setting was changed.
- **Two incidental findings:**
  1. The test script's final playback check picked a hidden `<video>` element and timed out after the job had finished. The selector is fixed in `scripts/e2e/longjob.js`. Playback through the proxy is covered by the 3 s journey above.
  2. When that script crashed and killed its browser about 1 min later, Caddy 2.11.9 logged one recovered `http: panic serving … nil pointer` in its flush path, for that closed connection. Caddy kept serving and health stayed 200. Watch for it, but it did not affect any request.
- **Memory:** this run reached the 3 GiB container limit during render/encode, with no OOM. See PERFORMANCE.md, "Memory caveat".

**Proxy findings**

- The snippet's CSP originally blocked the theme's Google Fonts stylesheet. It now allows `fonts.googleapis.com` (styles) and `fonts.gstatic.com` (fonts).
- On the Mac used for testing, Chrome's WebSocket to **host port 8080** was closed with code 1002. The identical stack on any other port worked, including with the shared proxy's `encode zstd gzip`.
- The rehearsal therefore uses port 8088. This is a local-machine effect, not a Caddy or app setting.

## Deploy (when the owner approves a host): not run

Preconditions:

- an approved host with at least 4 GB RAM if co-hosted;
- a decision on AGPL-3.0 obligations (Ultralytics);
- rights to any footage served as a demo;
- this repository's commit available on the host.

```bash
# on the host, as the deploy user, in /opt/pitchsense
git clone <repo> src && cd src && python3 scripts/fetch_models.py   # 4 runtime models, hash-checked
shasum -a 256 -c models/runtime-models.sha256
TAG=$(git rev-parse --short HEAD)
docker build -t pitchsense:$TAG .                 # fails if any model hash differs
cd deploy
cp app.env.example app.env && chmod 600 app.env  # edit limits if needed
printf 'PITCHSENSE_TAG=%s\n' "$TAG" > .env && chmod 600 .env
docker compose up -d
docker compose ps                                 # wait for "healthy"
curl -fsS http://127.0.0.1:8501/pitchsense/_stcore/health
```

**Proxy**

- Paste `deploy/Caddyfile.pitchsense.snippet` into the site block.
- Behind the shared TraceLens Caddy, which reaches apps by Docker network name, also:
  - remove the `ports:` entry;
  - add the external network the proxy uses to `compose.yaml`.
- Reload Caddy using that proxy's own procedure.
- Don't change the other apps' routes.

**Smoke test**

- Open `/pitchsense/`.
- Upload a short clip, cancel it, upload again and let it finish.
- Play and download one output.
- Watch `docker stats`.

## Upgrade

1. Build the new commit as `pitchsense:<new-sha>`. Keep the old image.
2. Set `PITCHSENSE_TAG=<new-sha>` in `deploy/.env`, then run `docker compose up -d`.
   - This recreates the container.
   - A job running at that moment is lost, so upgrade when idle.
3. Wait for `healthy` and repeat the smoke test.

## Rollback

- Set `PITCHSENSE_TAG` back to the previous SHA, then run `docker compose up -d`.
- Job outputs in the `pitchsense_data` volume are unaffected.

**Remove completely**

1. `docker compose down`
2. `docker volume rm pitchsense_pitchsense_data`
3. Delete the snippet from the Caddy site block and reload Caddy.
4. Remove `pitchsense:*` images.
