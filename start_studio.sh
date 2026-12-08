#!/usr/bin/env bash
set -euo pipefail

STUDIO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$STUDIO_DIR"

PORT="${PORT:-8420}"

echo "========================================================"
echo "  CineFlow Studio — Cinéma -> Google Flow (Veo & Omni)"
echo "  URL Locale : http://localhost:${PORT}"
echo "========================================================"

exec "$STUDIO_DIR/.venv/bin/uvicorn" backend.server:app --host 127.0.0.1 --port "$PORT" --reload
