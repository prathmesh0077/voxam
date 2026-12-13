#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
env_file=.env
network=voxam-local
database=voxam-local-db
application=voxam-local-app
require_settings() {
  if [[ ! -f "$env_file" ]] || ! grep -Eq '^VOXAM_DB_PASSWORD=.+$' "$env_file"; then
    echo 'Set VOXAM_DB_PASSWORD in .env before starting Voxam.' >&2
    exit 1
  fi
}

case "${1:-}" in
  build)
    exec podman build --tag localhost/voxam:local .
    ;;
  up)
    require_settings
    podman network exists "$network" || podman network create "$network"
    if ! podman container exists "$database"; then
      db_password=$(sed -n 's/^VOXAM_DB_PASSWORD=//p' "$env_file" | tail -n 1)
      db_password=${db_password%$'\r'}
      if [[ "$db_password" == \"*\" || "$db_password" == \'*\' ]]; then
        db_password=${db_password:1:-1}
      fi
      POSTGRES_PASSWORD="$db_password" podman run --detach --name "$database" --network "$network" --network-alias db \
        --env POSTGRES_PASSWORD --env POSTGRES_DB=voxam --env POSTGRES_USER=voxam \
        --volume voxam-local-database:/var/lib/postgresql/data docker.io/library/postgres:17-alpine
    else
      podman start "$database" >/dev/null
    fi

    for attempt in {1..30}; do
      if podman exec "$database" pg_isready -h 127.0.0.1 -U voxam -d voxam >/dev/null 2>&1; then
        break
      fi
      if [[ "$attempt" == 30 ]]; then
        echo 'PostgreSQL did not become ready. Check podman logs voxam-local-db.' >&2
        exit 1
      fi
      sleep 1
    done

    if podman container exists "$application"; then
      echo 'The Voxam container already exists. Use podman start voxam-local-app to reuse it.' >&2
      exit 1
    fi
    port=${VOXAM_PORT:-$(sed -n 's/^VOXAM_PORT=//p' "$env_file" | tail -n 1)}
    port=${port:-8080}
    exec podman run --detach --name "$application" --network "$network" \
      --publish "127.0.0.1:$port:8080" --volume voxam-local-data:/data \
      --env VOXAM_DB_URL=postgresql://db:5432/voxam --env VOXAM_DB_USER=voxam \
      --env SERVER_SERVLET_SESSION_COOKIE_SECURE=false --env-file "$env_file" --env VOXAM_PORT=8080 \
      localhost/voxam:local
    ;;
  *)
    echo 'Usage: ./scripts/podman-local.sh {build|up}' >&2
    exit 2
    ;;
esac
