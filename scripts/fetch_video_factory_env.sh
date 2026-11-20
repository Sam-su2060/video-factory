#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then echo "run as root" >&2; exit 1; fi

BWS_BIN="/usr/local/bin/bws"
RUN_DIR="/run/video-factory"
ENV_FILE="${RUN_DIR}/video-factory.env"
TG_ENV_FILE="${RUN_DIR}/telegram.env"

[[ -x "${BWS_BIN}" ]] || { echo "${BWS_BIN} missing" >&2; exit 1; }
[[ -n "${CREDENTIALS_DIRECTORY:-}" ]] || { echo "CREDENTIALS_DIRECTORY not set" >&2; exit 1; }

TOKEN_FILE="${CREDENTIALS_DIRECTORY}/bws_token"
[[ -r "${TOKEN_FILE}" ]] || { echo "${TOKEN_FILE} missing" >&2; exit 1; }

mkdir -p "${RUN_DIR}"
RAW_FILE="$(mktemp "${RUN_DIR}/vf.raw.XXXXXX")"
BWS_STATE_DIR="$(mktemp -d "${RUN_DIR}/bws-state.XXXXXX")"
TMP_ENV="$(mktemp "${RUN_DIR}/vf.env.XXXXXX")"
TMP_TG_ENV="$(mktemp "${RUN_DIR}/tg.env.XXXXXX")"
trap 'rm -f "${RAW_FILE}" "${RAW_FILE}.err" "${TMP_ENV}" "${TMP_TG_ENV}"; rm -rf "${BWS_STATE_DIR}"' EXIT

umask 077
TOKEN=$(cat "${TOKEN_FILE}")
# At boot, network-online.target can be reached before DNS actually resolves,
# so retry transient bws failures instead of failing the unit immediately
# (a failed oneshot takes video-factory.service down with it via Requires=).
BWS_ATTEMPTS="${BWS_ATTEMPTS:-8}"
BWS_RETRY_DELAY="${BWS_RETRY_DELAY:-15}"
BWS_EXIT=0
for attempt in $(seq 1 "${BWS_ATTEMPTS}"); do
  BWS_EXIT=0
  HOME="${BWS_STATE_DIR}" BWS_ACCESS_TOKEN="${TOKEN}" "${BWS_BIN}" secret list -o env \
    > "${RAW_FILE}" 2>"${RAW_FILE}.err" || BWS_EXIT=$?
  [[ ${BWS_EXIT} -eq 0 ]] && break
  echo "bws attempt ${attempt}/${BWS_ATTEMPTS} failed (code ${BWS_EXIT})" >&2
  cat "${RAW_FILE}.err" >&2
  if [[ ${attempt} -lt ${BWS_ATTEMPTS} ]]; then sleep "${BWS_RETRY_DELAY}"; fi
done
unset TOKEN

if [[ ${BWS_EXIT} -ne 0 ]]; then
  echo "bws failed after ${BWS_ATTEMPTS} attempts (code ${BWS_EXIT})" >&2; exit 1
fi

OPENROUTER_API_KEY=""
OPENAI_API_KEY=""
TAVILY_API_KEY=""
TELEGRAM_BOT_TOKEN=""
TELEGRAM_CHAT_ID=""
ZEROCLAW_TELEGRAM_CHAT_ID=""
while IFS= read -r line; do
  key="${line%%=*}"; value="${line#*=}"
  if [[ "${value}" == \"*\" && "${value}" == *\" ]]; then value="${value:1:-1}"; fi
  case "${key}" in
    OPENROUTER_API_KEY) OPENROUTER_API_KEY="${value}" ;;
    OPENAI_API_KEY) OPENAI_API_KEY="${value}" ;;
    TAVILY_API_KEY) TAVILY_API_KEY="${value}" ;;
    TELEGRAM_BOT_TOKEN) TELEGRAM_BOT_TOKEN="${value}" ;;
    TELEGRAM_CHAT_ID) TELEGRAM_CHAT_ID="${value}" ;;
    ZEROCLAW_TELEGRAM_CHAT_ID) ZEROCLAW_TELEGRAM_CHAT_ID="${value}" ;;
  esac
done < "${RAW_FILE}"

[[ -n "${OPENROUTER_API_KEY}" ]] || { echo "OPENROUTER_API_KEY not in BWS" >&2; exit 1; }

printf 'OPENROUTER_API_KEY=%s\n' "${OPENROUTER_API_KEY}" > "${TMP_ENV}"
if [[ -n "${OPENAI_API_KEY}" ]]; then
  printf 'OPENAI_API_KEY=%s\n' "${OPENAI_API_KEY}" >> "${TMP_ENV}"
  printf 'VIDEO_FACTORY_OPENAI_TTS_MODEL=tts-1-hd\n' >> "${TMP_ENV}"
  printf 'VIDEO_FACTORY_OPENAI_TTS_VOICE=onyx\n' >> "${TMP_ENV}"
fi
# Source-grounding research stage: enable it exactly when its key is provisioned.
# Defaults (open web + preferred tech tier + corroboration + junk exclude) live in
# server.py; override via VIDEO_FACTORY_RESEARCH_* in the service environment.
if [[ -n "${TAVILY_API_KEY}" ]]; then
  printf 'TAVILY_API_KEY=%s\n' "${TAVILY_API_KEY}" >> "${TMP_ENV}"
  printf 'VIDEO_FACTORY_RESEARCH=true\n' >> "${TMP_ENV}"
fi
mv "${TMP_ENV}" "${ENV_FILE}"
chmod 640 "${ENV_FILE}"
chown root:openclawsvc "${ENV_FILE}"
echo "video-factory env written to ${ENV_FILE}"

if [[ -n "${TELEGRAM_BOT_TOKEN}" || -n "${TELEGRAM_CHAT_ID}" || -n "${ZEROCLAW_TELEGRAM_CHAT_ID}" ]]; then
  : > "${TMP_TG_ENV}"
  if [[ -n "${TELEGRAM_BOT_TOKEN}" ]]; then
    printf 'TELEGRAM_BOT_TOKEN=%s\n' "${TELEGRAM_BOT_TOKEN}" >> "${TMP_TG_ENV}"
  fi
  if [[ -n "${TELEGRAM_CHAT_ID}" ]]; then
    printf 'TELEGRAM_CHAT_ID=%s\n' "${TELEGRAM_CHAT_ID}" >> "${TMP_TG_ENV}"
  fi
  if [[ -n "${ZEROCLAW_TELEGRAM_CHAT_ID}" ]]; then
    printf 'ZEROCLAW_TELEGRAM_CHAT_ID=%s\n' "${ZEROCLAW_TELEGRAM_CHAT_ID}" >> "${TMP_TG_ENV}"
  fi
  mv "${TMP_TG_ENV}" "${TG_ENV_FILE}"
  chmod 640 "${TG_ENV_FILE}"
  chown root:openclawsvc "${TG_ENV_FILE}"
  echo "telegram env written to ${TG_ENV_FILE}"
else
  rm -f "${TG_ENV_FILE}"
fi
