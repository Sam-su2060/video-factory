#!/usr/bin/env bash
# Historical entry point, now activates complete immutable canonical releases.
# Stage first with video_factory_release.py. No image build or latest mutation.
# Managed rollback: ROLLBACK=1 sudo -E bash scripts/deploy_video_factory_overrides.sh
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RELEASE_ROOT="${RELEASE_ROOT:-/var/lib/video-factory}"
DATA_DIR="/home/user3/n8n_srv/video-factory/data"
SERVICE_USER="openclawsvc"
SERVICE="video-factory.service"
HEALTH_URL="http://127.0.0.1:50090/health"
BRIDGE_HEALTH="http://127.0.0.1:50092/health"
STUDIO_HEALTH="http://127.0.0.1:50094/health"
KOKORO_HEALTH="http://127.0.0.1:50093/health"
TOOL="${REPO_ROOT}/scripts/video_factory_release.py"
APP="${REPO_ROOT}/video-factory/app"
STATE_HELPER="${APP}/video_factory/state.py"
FORCE="${FORCE:-0}"
BOOTSTRAP_DRAIN="${BOOTSTRAP_DRAIN:-0}"
SKIP_TYPECHECK="${SKIP_TYPECHECK:-0}"
if [[ "$(id -u)" -ne 0 ]]; then echo "ERROR: must run as root." >&2; exit 1; fi
if [[ "${ROLLBACK:-0}" == "1" ]]; then RELEASE="$(readlink -f "${RELEASE_ROOT}/previous")"; fi
: "${RELEASE:?Stage a release first and set RELEASE to its absolute directory}"
python3 "${TOOL}" verify "${RELEASE}" >/dev/null
image="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["image"])' "${RELEASE}/manifest.json")"
if ! runuser -u "${SERVICE_USER}" -- env XDG_RUNTIME_DIR=/run/openclaw/xdg HOME=/var/lib/zeroclaw-workspace podman image exists "${image}"; then
  echo "ERROR: the immutable image is not present in the service account's storage; promote/verify it before deployment." >&2
  exit 1
fi
if ! systemctl show -p ExecStart --value "${SERVICE}" | grep -Fq '/app/video_factory:ro'; then
  echo "ERROR: approve/stage the canonical unit migration first; do not restart the old unit prematurely." >&2
  exit 1
fi
supported="$(curl --max-time 10 -fsS "${HEALTH_URL}" | python3 -c 'import json,sys; print(int(json.load(sys.stdin).get("drain_supported") is True))')"
if [[ "${supported}" != "1" && "${BOOTSTRAP_DRAIN}" != "1" ]]; then
  echo "ERROR: old runtime requires an approved quiet window, paused clients and BOOTSTRAP_DRAIN=1." >&2
  exit 1
fi
if [[ "${supported}" != "1" ]]; then echo "WARNING: bootstrap cannot prevent races in old code; clients must already be paused." >&2; fi
owner="deploy-$(date +%Y%m%d-%H%M%S)-$$"
runuser -u "${SERVICE_USER}" -- python3 "${STATE_HELPER}" --data-dir "${DATA_DIR}" --drain on --owner "${owner}"
allow_clear=1
cleanup() {
  if [[ "${allow_clear}" != "1" ]] || ! curl --max-time 10 -fsS "${HEALTH_URL}" >/dev/null; then
    echo "WARNING: admission remains drained for operator recovery (owner ${owner})." >&2
    return
  fi
  runuser -u "${SERVICE_USER}" -- python3 "${STATE_HELPER}" --data-dir "${DATA_DIR}" --drain off --owner "${owner}"
}
trap cleanup EXIT
active="$(runuser -u "${SERVICE_USER}" -- env DATA_DIR="${DATA_DIR}" PYTHONPATH="${APP}" python3 - <<'PY'
import os
from pathlib import Path
from video_factory.state import job_lock, read_json
active = []
for job in sorted(Path(os.environ['DATA_DIR']).glob('job_*')):
    try:
        with job_lock(job, blocking=False, create=False):
            lifecycle = read_json(job / 'status.json').get('status')
            if lifecycle not in ('completed', 'failed'):
                active.append(job.name + '=active-or-unknown')
    except Exception:
        active.append(job.name + '=locked-or-unreadable')
print(' '.join(active))
PY
)"
if [[ -n "${active}" && "${FORCE}" != "1" ]]; then
  echo "ERROR: deploy aborted — in-flight jobs would be killed: ${active}" >&2
  exit 1
fi
# The typecheck reads the working checkout, not the rollback target, so a rollback skips it.
if [[ "${SKIP_TYPECHECK}" != "1" && "${ROLLBACK:-0}" != "1" && -d "${REPO_ROOT}/video-factory/remotion/node_modules" ]]; then
  remotion_owner="$(stat -c %U "${REPO_ROOT}/video-factory/remotion")"
  runuser -u "${remotion_owner}" -- bash -lc "npm --prefix '${REPO_ROOT}/video-factory/remotion' run typecheck"
fi
backup="${RELEASE_ROOT}/backups/$(date +%Y%m%d-%H%M%S)-$$"
install -d -m 0700 "${backup}/helpers" "${backup}/units"
for name in videojob youtube-upload n8n-bridge; do cp -a "/usr/local/bin/${name}" "${backup}/helpers/${name}" 2>/dev/null || true; done
for name in video-factory n8n-bridge video-factory-studio kokoro-tts video-factory-prune; do
  cp -a "/etc/systemd/system/${name}.service" "${backup}/units/" 2>/dev/null || true
  cp -a "/etc/systemd/system/${name}.service.d" "${backup}/units/" 2>/dev/null || true
done
old="$(readlink -f "${RELEASE_ROOT}/current" || true)"
if [[ "${BOOTSTRAP_DRAIN}" == "1" ]]; then old=""; fi
allow_clear=0
python3 "${TOOL}" select --root "${RELEASE_ROOT}" "${RELEASE}"
for pair in 'videojob:videojob.py' 'youtube-upload:youtube-upload' 'n8n-bridge:n8n_bridge.py'; do
  ln -sfn "${RELEASE_ROOT}/current/helpers/${pair#*:}" "/usr/local/bin/${pair%%:*}"
done
restart_units=("${SERVICE}" "n8n-bridge.service")
check_studio=0
check_kokoro=0
if [[ -f /etc/systemd/system/video-factory-studio.service ]] || systemctl is-active --quiet video-factory-studio.service 2>/dev/null; then
  restart_units+=("video-factory-studio.service")
  check_studio=1
fi
if { [[ -f /etc/systemd/system/kokoro-tts.service ]] || systemctl is-active --quiet kokoro-tts.service 2>/dev/null; } && { [[ -z "${old}" ]] || ! cmp -s "${old}/helpers/kokoro_tts_service.py" "${RELEASE}/helpers/kokoro_tts_service.py" 2>/dev/null; }; then
  restart_units+=("kokoro-tts.service")
  check_kokoro=1
fi
factory_worker_alive() {
  # HTTP 200 alone can hide a dead worker. Admission is still drained here, so only the worker is checked.
  # While the service restarts curl returns nothing; treat that as "not yet" without a traceback.
  curl --max-time 5 -fsS "${HEALTH_URL}" 2>/dev/null | python3 -c '
import json, sys
try:
    alive = json.load(sys.stdin).get("worker_alive") is True
except ValueError:
    alive = False
sys.exit(0 if alive else 1)'
}
healthy() {
  local attempt
  for attempt in $(seq 1 30); do
    if factory_worker_alive \
        && curl --max-time 5 -fsS "${BRIDGE_HEALTH}" >/dev/null \
        && { [[ "${check_studio}" != "1" ]] || curl --max-time 5 -fsS "${STUDIO_HEALTH}" >/dev/null; } \
        && { [[ "${check_kokoro}" != "1" ]] || curl --max-time 5 -fsS "${KOKORO_HEALTH}" >/dev/null; }; then
      return 0
    fi
    sleep 1
  done
  return 1
}
if systemctl restart "${restart_units[@]}" && healthy; then
  allow_clear=1
  echo "Release activated: ${RELEASE}; prior helper/unit snapshot: ${backup}"
  echo "Managed rollback: ROLLBACK=1 sudo -E bash $0"
else
  echo "ERROR: release failed; attempting prior managed release." >&2
  if [[ -n "${old}" && -f "${old}/manifest.json" ]]; then
    python3 "${TOOL}" select --root "${RELEASE_ROOT}" "${old}"
    if systemctl restart "${restart_units[@]}" && healthy; then allow_clear=1; fi
  fi
  echo "First legacy-layout migration requires restoring its saved units/helpers manually; clients stay paused." >&2
  exit 1
fi
