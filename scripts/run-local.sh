#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
app_python=${VOXAM_PYTHON:-.venv/bin/python}
if [[ ! -x "$app_python" ]]; then
  echo 'Install Voxam with ./scripts/build-local.sh.' >&2
  exit 1
fi
umask 077
load_settings() {
  local file=$1 name value
  [[ -f "$file" ]] || return 0
  while IFS='=' read -r name value || [[ -n "$name" ]]; do
    case "$name" in
      GROQ_API_KEY|GROQ_MODEL|SARVAM_API_KEY|SARVAM_STT_MODEL|SARVAM_TTS_MODEL|VOXAM_ADMIN_EMAIL|VOXAM_ADMIN_PASSWORD|VOXAM_DB_PASSWORD|VOXAM_DB_URL|VOXAM_DB_USER|VOXAM_DATA_DIR|VOXAM_PORT|VOXAM_FAKE_PROVIDERS|SERVER_ADDRESS|SERVER_SERVLET_SESSION_COOKIE_SECURE)
        value=${value%$'\r'}
        if [[ "$value" == \"*\" || "$value" == \'*\' ]]; then
          value=${value:1:-1}
        fi
        if [[ ! -v "$name" && -n "$value" ]]; then
          export "$name=$value"
        fi
        ;;
    esac
  done < "$file"
}
load_settings .env
load_settings .voxam/local.env
if [[ -n "${GROQ_API_KEY:-}" && -z "${GROQ_MODEL:-}" ]]; then
  export GROQ_MODEL=openai/gpt-oss-20b
fi
if [[ -n "${VOXAM_DB_URL:-}" ]]; then
  exec "$app_python" -m voxam.main
fi

pg_bin=${VOXAM_PG_BIN:-}
if [[ -z "$pg_bin" ]]; then
  if [[ -x "$PWD/.voxam/tools/postgres/bin/initdb" ]]; then
    pg_bin="$PWD/.voxam/tools/postgres/bin"
  elif command -v initdb >/dev/null; then
    pg_bin=$(dirname "$(command -v initdb)")
  elif command -v pg_config >/dev/null; then
    pg_bin=$(pg_config --bindir)
  fi
fi
if [[ ! -x "$pg_bin/initdb" || ! -x "$pg_bin/pg_ctl" ]]; then
  echo 'Set VOXAM_PG_BIN to the PostgreSQL server bin directory or configure VOXAM_DB_URL.' >&2
  exit 1
fi
runtime=${VOXAM_LOCAL_DIR:-"$PWD/.voxam"}
port=${VOXAM_PG_PORT:-55437}
if [[ ! "$port" =~ ^[0-9]{1,5}$ ]]; then
  echo 'VOXAM_PG_PORT must be a numeric port.' >&2
  exit 1
fi
mkdir -p "$runtime/run"
data="$runtime/postgres"
export VOXAM_DB_USER=voxam_local
export VOXAM_DB_URL="jdbc:postgresql://127.0.0.1:${port}/postgres?currentSchema=voxam"
if [[ -z "${VOXAM_DB_PASSWORD:-}" ]]; then
  read -r -s -p 'Local PostgreSQL password: ' VOXAM_DB_PASSWORD
  printf '\n'
  export VOXAM_DB_PASSWORD
fi
if [[ -z "$VOXAM_DB_PASSWORD" ]]; then
  echo 'A PostgreSQL password is required.' >&2
  exit 1
fi
if [[ ! -f "$data/PG_VERSION" ]]; then
  "$pg_bin/initdb" -D "$data" -U "$VOXAM_DB_USER" --auth-local=trust --auth-host=scram-sha-256 \
    --pwfile=<(printf '%s\n' "$VOXAM_DB_PASSWORD")
fi
owned=false
cleanup() {
  if [[ -n "${app_pid:-}" ]]; then
    kill "$app_pid" 2>/dev/null || true
    wait "$app_pid" 2>/dev/null || true
  fi
  if [[ "$owned" == true ]]; then "$pg_bin/pg_ctl" -D "$data" -m fast stop; fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if ! "$pg_bin/pg_ctl" -D "$data" status >/dev/null; then
  "$pg_bin/pg_ctl" -D "$data" -l "$runtime/postgres.log" \
    -o "-h 127.0.0.1 -p $port -k '$runtime/run'" start
  owned=true
fi
"$app_python" -m voxam.main &
app_pid=$!
wait "$app_pid"
