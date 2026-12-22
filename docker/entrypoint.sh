#!/bin/sh
# Verify models/ffmpeg/runtime dir, then start Streamlit. A failed pre-flight
# exits non-zero so the container's restart policy / health check report it.
#   PITCHSENSE_BASE_PATH   URL prefix when served behind a proxy, e.g. "pitchsense"
#                          (app at /pitchsense/, health at /pitchsense/_stcore/health)
#   PITCHSENSE_MAX_UPLOAD_MB  single source for both Streamlit's and the app's upload cap
set -eu
cd /app
python app/preflight.py
BASE_PATH=$(printf '%s' "${PITCHSENSE_BASE_PATH:-}" | sed 's#^/*##; s#/*$##')
exec streamlit run app/streamlit_app.py \
  --server.address=0.0.0.0 \
  --server.port="${PORT:-8501}" \
  --server.baseUrlPath="$BASE_PATH" \
  --server.maxUploadSize="${PITCHSENSE_MAX_UPLOAD_MB:-100}"
