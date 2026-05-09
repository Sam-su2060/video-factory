#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUTPUT_DIR="${PROJECT_ROOT}/out"

mkdir -p "${OUTPUT_DIR}"

echo "Rendering 5-minute template video..."
remotion render MainVideo "${OUTPUT_DIR}/skills-usage-with-ai-5m.mp4"
echo "Render complete: ${OUTPUT_DIR}/skills-usage-with-ai-5m.mp4"
