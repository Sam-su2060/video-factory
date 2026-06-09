#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then echo "run as root" >&2; exit 1; fi

BWS_BIN="/usr/local/bin/bws"
RUN_DIR="/run/video-factory"
ENV_FILE="${RUN_DIR}/video-factory.env"

[[ -x "${BWS_BIN}" ]] || { echo "${BWS_BIN} missing" >&2; exit 1; }
[[ -n "${CREDENTIALS_DIRECTORY:-}" ]] || { echo "CREDENTIALS_DIRECTORY not set" >&2; exit 1; }

TOKEN_FILE="${CREDENTIALS_DIRECTORY}/bws_token"
[[ -r "${TOKEN_FILE}" ]] || { echo "${TOKEN_FILE} missing" >&2; exit 1; }

mkdir -p "${RUN_DIR}"
RAW_FILE="$(mktemp "${RUN_DIR}/vf.raw.XXXXXX")"
BWS_STATE_DIR="$(mktemp -d "${RUN_DIR}/bws-state.XXXXXX")"
TMP_ENV="$(mktemp "${RUN_DIR}/vf.env.XXXXXX")"
trap 'rm -f "${RAW_FILE}" "${RAW_FILE}.err" "${TMP_ENV}"; rm -rf "${BWS_STATE_DIR}"' EXIT

umask 077
TOKEN=$(cat "${TOKEN_FILE}")
BWS_EXIT=0
HOME="${BWS_STATE_DIR}" BWS_ACCESS_TOKEN="${TOKEN}" "${BWS_BIN}" secret list -o env \
  > "${RAW_FILE}" 2>"${RAW_FILE}.err" || BWS_EXIT=$?
unset TOKEN

if [[ ${BWS_EXIT} -ne 0 ]]; then
  echo "bws failed (code ${BWS_EXIT})" >&2; cat "${RAW_FILE}.err" >&2; exit 1
fi

OPENROUTER_API_KEY=""
OPENAI_API_KEY=""
while IFS= read -r line; do
  key="${line%%=*}"; value="${line#*=}"
  if [[ "${value}" == \"*\" && "${value}" == *\" ]]; then value="${value:1:-1}"; fi
  case "${key}" in
    OPENROUTER_API_KEY) OPENROUTER_API_KEY="${value}" ;;
    OPENAI_API_KEY) OPENAI_API_KEY="${value}" ;;
  esac
done < "${RAW_FILE}"

[[ -n "${OPENROUTER_API_KEY}" ]] || { echo "OPENROUTER_API_KEY not in BWS" >&2; exit 1; }

printf 'OPENROUTER_API_KEY=%s\n' "${OPENROUTER_API_KEY}" > "${TMP_ENV}"
if [[ -n "${OPENAI_API_KEY}" ]]; then
  printf 'OPENAI_API_KEY=%s\n' "${OPENAI_API_KEY}" >> "${TMP_ENV}"
  printf 'VIDEO_FACTORY_OPENAI_TTS_MODEL=tts-1-hd\n' >> "${TMP_ENV}"
  printf 'VIDEO_FACTORY_OPENAI_TTS_VOICE=onyx\n' >> "${TMP_ENV}"
fi
mv "${TMP_ENV}" "${ENV_FILE}"
chmod 640 "${ENV_FILE}"
chown root:openclawsvc "${ENV_FILE}"
echo "video-factory env written to ${ENV_FILE}"
