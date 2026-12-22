# syntax=docker/dockerfile:1.7
# PitchSense — production image (CPU inference, Streamlit UI on :8501).
#
#   docker build -t pitchsense:latest .                 # runtime image
#   docker build --target test -t pitchsense:test .     # test image (CI)
#
# Only the four runtime weights listed in models/runtime-models.sha256 enter the
# build context (see .dockerignore) and their hashes are verified at build time.

ARG PYTHON_IMAGE=python:3.12-slim-bookworm

FROM ${PYTHON_IMAGE} AS base
# MALLOC_ARENA_MAX=2: glibc per-thread arenas fragmented to ~0.9 MB/frame of
# steady RSS growth under torch's thread pool; with 2 arenas growth was ~0.
ENV MALLOC_ARENA_MAX=2 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
# ffmpeg (Debian build includes libx264) for browser-playable H.264 output;
# libglib2.0-0 / libgomp1 are runtime libs needed by OpenCV / PyTorch.
# HTTPS mirrors: plain-HTTP package downloads were observed being corrupted in transit.
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
 && apt-get -o Acquire::Retries=5 update \
 && apt-get -o Acquire::Retries=5 install -y --no-install-recommends ffmpeg libglib2.0-0 libgomp1 \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.lock.txt .
RUN pip install --no-deps --extra-index-url https://download.pytorch.org/whl/cpu \
        -r requirements.lock.txt
# Never let Ultralytics pip-install or download anything at runtime.
ENV YOLO_AUTOINSTALL=False \
    YOLO_OFFLINE=True \
    YOLO_CONFIG_DIR=/tmp/ultralytics \
    MPLCONFIGDIR=/tmp/matplotlib

# ── Test stage: runs the deterministic test suite (models tests skip if absent)
FROM base AS test
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY . .
RUN python -m compileall -q app scripts
CMD ["python", "-m", "pytest", "-q"]

# ── Runtime stage ─────────────────────────────────────────────────────────────
FROM base AS runtime
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin app \
 && mkdir -p /data/runtime /app/demo_cache \
 && chown -R app:app /data
COPY --chown=root:root models/ ./models/
RUN sha256sum -c models/runtime-models.sha256
COPY --chown=root:root app/ ./app/
COPY --chown=root:root .streamlit/ ./.streamlit/
COPY --chown=root:root docker/entrypoint.sh /usr/local/bin/pitchsense-entrypoint
COPY --chown=root:root docker/healthcheck.py /usr/local/bin/pitchsense-healthcheck.py
RUN chmod 0755 /usr/local/bin/pitchsense-entrypoint

# Runtime configuration (override with -e). Cached demos are NOT baked into the
# image: mount a demo_cache/ read-only at /app/demo_cache if you have the rights.
ENV PITCHSENSE_RUNTIME_DIR=/data/runtime \
    PITCHSENSE_ENABLE_LIBRARY=0 \
    PITCHSENSE_MAX_UPLOAD_MB=100 \
    PITCHSENSE_MAX_DURATION_S=15 \
    PITCHSENSE_MAX_PROCESSING_S=1800 \
    PITCHSENSE_MAX_CONCURRENT_JOBS=1 \
    PITCHSENSE_KEEP_JOBS=5 \
    PITCHSENSE_JOB_MAX_AGE_H=24 \
    PITCHSENSE_BASE_PATH=

USER app
VOLUME ["/data"]
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python", "/usr/local/bin/pitchsense-healthcheck.py"]
ENTRYPOINT ["pitchsense-entrypoint"]
