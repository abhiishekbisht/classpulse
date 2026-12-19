#!/usr/bin/env bash
# Reproducible local RTSP test fixture for ClassPulse (macOS Apple Silicon).
# Downloads & SHA-256 verifies official MediaMTX if missing, then streams an
# authorized sample clip to rtsp://127.0.0.1:8554/classroom.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MTX_DIR="$ROOT_DIR/private-data/runtime/mediamtx"
MTX_BIN="$MTX_DIR/mediamtx"
MTX_CFG="$MTX_DIR/mediamtx.yml"
VIDEO_PATH="${1:-$ROOT_DIR/private-data/external-testing/normalized/development/mit_a1.mp4}"

if [[ ! -f "$VIDEO_PATH" ]]; then
  echo "Sample video not found: $VIDEO_PATH" >&2
  exit 1
fi

if [[ ! -x "$MTX_BIN" ]]; then
  mkdir -p "$MTX_DIR"
  TAG="${MEDIAMTX_VERSION:-v1.22.1}"
  TAR="mediamtx_${TAG}_darwin_arm64.tar.gz"
  curl -fsSL -o "$MTX_DIR/checksums.sha256" "https://github.com/bluenviron/mediamtx/releases/download/${TAG}/checksums.sha256"
  curl -fsSL -o "$MTX_DIR/${TAR}" "https://github.com/bluenviron/mediamtx/releases/download/${TAG}/${TAR}"
  (cd "$MTX_DIR" && grep "${TAR}" checksums.sha256 | shasum -a 256 -c -)
  tar -xzf "$MTX_DIR/${TAR}" -C "$MTX_DIR" mediamtx
  chmod +x "$MTX_BIN"
fi

cat > "$MTX_CFG" <<'EOF'
paths:
  all_others:
EOF

"$MTX_BIN" "$MTX_CFG" >/tmp/classpulse_mediamtx.log 2>&1 &
MTX_PID=$!
trap 'kill "$MTX_PID" 2>/dev/null || true' EXIT

sleep 1
echo "Publishing $VIDEO_PATH -> rtsp://127.0.0.1:8554/classroom (Ctrl+C to stop)..."
ffmpeg -re -stream_loop -1 -i "$VIDEO_PATH" -an -r 10 -c:v libx264 -preset ultrafast -tune zerolatency \
  -bf 0 -g 10 -keyint_min 10 -sc_threshold 0 \
  -f rtsp -rtsp_transport tcp rtsp://127.0.0.1:8554/classroom
