#!/usr/bin/env bash
#
# Deploy repo video-factory overrides to the live runtime and restart the service.
#
# The video-factory.service unit mounts these three files directly into the
# container (read-only volumes), so NO image rebuild is required — updating the
# files under /var/lib/video-factory/overrides/ and restarting picks them up:
#
#   overrides/server.py                                  -> /app/server.py
#   overrides/remotion/src/Root.tsx                      -> /app/remotion/src/Root.tsx
#   overrides/remotion/src/compositions/AgentSkillsVideo.tsx -> /app/.../AgentSkillsVideo.tsx
#
# This script is idempotent and reversible: it backs up the currently deployed
# files before overwriting, and validates server.py compiles before swapping.
#
# Run as root (the deploy target is root-owned and the service is system-scoped):
#   sudo bash /home/user3/n8n_srv/scripts/deploy_video_factory_overrides.sh
#
# Optional: also pin the script model to gpt-4o (review item #1 — "ultimate
# professional quality" lever) via a systemd drop-in. The base unit currently
# forces VIDEO_FACTORY_OPENROUTER_MODEL=openai/gpt-4o-mini, which overrides the
# code default. Enable with:
#   UPGRADE_SCRIPT_MODEL=1 sudo -E bash .../deploy_video_factory_overrides.sh
#
set -euo pipefail

REPO_OVERRIDES="/home/user3/n8n_srv/video-factory/overrides"
REPO_BUILD="/home/user3/n8n_srv/video-factory/build"
DATA_DIR="/home/user3/n8n_srv/video-factory/data"
DEPLOY_DIR="/var/lib/video-factory/overrides"
SERVICE="video-factory.service"
HEALTH_URL="http://127.0.0.1:50090/health"
UPGRADE_SCRIPT_MODEL="${UPGRADE_SCRIPT_MODEL:-0}"
FORCE="${FORCE:-0}"
SKIP_TYPECHECK="${SKIP_TYPECHECK:-0}"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "ERROR: must run as root (deploy target is root-owned, service is system-scoped)." >&2
  echo "Try: sudo bash $0" >&2
  exit 1
fi

echo "==> Checking for in-flight render jobs (restart kills them)"
active="$(DATA_DIR="${DATA_DIR}" python3 - <<'PY'
import json, os, pathlib
data = pathlib.Path(os.environ["DATA_DIR"])
active = []
for status_file in sorted(data.glob("job_*/status.json")):
    try:
        status = json.loads(status_file.read_text(encoding="utf-8"))
    except Exception:
        continue
    state = str(status.get("status", "")).strip().lower()
    if state in {"queued", "running", "processing"}:
        active.append(f"{status_file.parent.name}={state}")
print(" ".join(active))
PY
)"
if [[ -n "${active}" && "${FORCE}" != "1" ]]; then
  echo "ERROR: deploy aborted — in-flight jobs would be killed by the restart: ${active}" >&2
  echo "Wait for them to finish, or re-run with FORCE=1 to deploy anyway." >&2
  exit 1
fi

echo "==> Validating repo server.py compiles"
python3 -m py_compile "${REPO_OVERRIDES}/server.py"

echo "==> Verifying build/ and overrides/ copies match"
for rel in server.py remotion/src/Root.tsx remotion/src/compositions/AgentSkillsVideo.tsx; do
  if ! cmp -s "${REPO_OVERRIDES}/${rel}" "${REPO_BUILD}/${rel}"; then
    echo "ERROR: ${rel} differs between overrides/ and build/ — sync them before deploying." >&2
    exit 1
  fi
done

# The TSX overrides are mounted raw into the container, so a type error would
# only surface at render time. The build/ copies are byte-identical (checked
# above), so typechecking the build Remotion project validates the deploy.
if [[ "${SKIP_TYPECHECK}" != "1" && -d "${REPO_BUILD}/remotion/node_modules" ]]; then
  echo "==> Typechecking Remotion sources"
  remotion_owner="$(stat -c %U "${REPO_BUILD}/remotion")"
  # Login shell so the owner's PATH (npm/node) is available under runuser.
  runuser -u "${remotion_owner}" -- bash -lc "npm --prefix '${REPO_BUILD}/remotion' run typecheck"
fi

ts="$(date +%Y%m%d-%H%M%S)"
backup_dir="${DEPLOY_DIR}/backup-${ts}"
echo "==> Backing up current deployment to ${backup_dir}"
install -d -m 0755 "${backup_dir}/remotion/src/compositions"
cp -a "${DEPLOY_DIR}/server.py" "${backup_dir}/server.py" 2>/dev/null || true
cp -a "${DEPLOY_DIR}/remotion/src/Root.tsx" "${backup_dir}/remotion/src/Root.tsx" 2>/dev/null || true
cp -a "${DEPLOY_DIR}/remotion/src/compositions/AgentSkillsVideo.tsx" \
      "${backup_dir}/remotion/src/compositions/AgentSkillsVideo.tsx" 2>/dev/null || true

echo "==> Installing repo overrides"
install -D -m 0644 -o root -g root "${REPO_OVERRIDES}/server.py" "${DEPLOY_DIR}/server.py"
install -D -m 0644 -o root -g root "${REPO_OVERRIDES}/remotion/src/Root.tsx" "${DEPLOY_DIR}/remotion/src/Root.tsx"
install -D -m 0644 -o root -g root "${REPO_OVERRIDES}/remotion/src/compositions/AgentSkillsVideo.tsx" \
        "${DEPLOY_DIR}/remotion/src/compositions/AgentSkillsVideo.tsx"

if [[ "${UPGRADE_SCRIPT_MODEL}" == "1" ]]; then
  echo "==> Pinning script model to openai/gpt-4o via systemd drop-in"
  dropin_dir="/etc/systemd/system/${SERVICE}.d"
  install -d -m 0755 "${dropin_dir}"
  cat > "${dropin_dir}/10-script-model.conf" <<'EOF'
[Service]
Environment=VIDEO_FACTORY_OPENROUTER_MODEL=openai/gpt-4o
EOF
  systemctl daemon-reload
fi

echo "==> Restarting ${SERVICE}"
systemctl restart "${SERVICE}"

echo "==> Waiting for health"
ok=0
for _ in $(seq 1 30); do
  if curl -fsS "${HEALTH_URL}" >/dev/null 2>&1; then ok=1; break; fi
  sleep 1
done
if [[ "${ok}" -eq 1 ]]; then
  echo "==> OK: $(curl -fsS "${HEALTH_URL}")"
  echo "==> Deployed. Backup at ${backup_dir}"
  echo "    Roll back with: cp -a ${backup_dir}/server.py ${DEPLOY_DIR}/server.py (etc) && systemctl restart ${SERVICE}"
else
  echo "ERROR: health check failed after restart. Rolling back from ${backup_dir}" >&2
  cp -a "${backup_dir}/server.py" "${DEPLOY_DIR}/server.py" 2>/dev/null || true
  cp -a "${backup_dir}/remotion/src/Root.tsx" "${DEPLOY_DIR}/remotion/src/Root.tsx" 2>/dev/null || true
  cp -a "${backup_dir}/remotion/src/compositions/AgentSkillsVideo.tsx" \
        "${DEPLOY_DIR}/remotion/src/compositions/AgentSkillsVideo.tsx" 2>/dev/null || true
  systemctl restart "${SERVICE}" || true
  exit 1
fi
