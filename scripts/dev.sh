#!/usr/bin/env bash
# Build and run everything for local use: Postgres + API (Docker) and the UI (Vite).
#
#   scripts/dev.sh          build, start, seed if empty, then run the UI
#   scripts/dev.sh stop     stop Docker services
#   scripts/dev.sh reset    wipe the database and seed again (asks first)
#
# Why the API runs in Docker but the UI does not: the UI is edited all day and
# Vite's hot reload is much faster on the host than inside a container.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

API_URL="http://localhost:8000"
UI_URL="http://localhost:5173"

say() { printf "\n==> %s\n" "$1"; }
die() { printf "ERROR: %s\n" "$1" >&2; exit 1; }

command -v docker >/dev/null || die "Docker is not installed or not on PATH."
docker info >/dev/null 2>&1 || die "Docker is not running. Start Docker Desktop first."

if [[ "${1:-}" == "stop" ]]; then
    say "Stopping Docker services (data is kept)"
    docker compose down
    exit 0
fi

if [[ "${1:-}" == "reset" ]]; then
    read -r -p "This DELETES all data in the app database and reseeds. Continue? [y/N] " answer
    [[ "${answer}" == "y" || "${answer}" == "Y" ]] || die "Cancelled."
    RESET_FLAG="--reset"
else
    RESET_FLAG=""
fi

say "Building and starting database + API"
docker compose up -d --build

say "Waiting for the API (${API_URL}/health)"
for _ in $(seq 1 60); do
    if curl -fsS "${API_URL}/health" >/dev/null 2>&1; then break; fi
    sleep 1
done
curl -fsS "${API_URL}/health" >/dev/null 2>&1 || {
    docker compose logs --tail=30 app
    die "API did not become healthy within 60 seconds."
}

say "Seeding sample data"
# The seed script refuses to run on a non-empty database. That is expected on
# every run after the first, so that one message is not treated as a failure.
if ! SEED_OUTPUT="$(docker compose exec -T app python -m scripts.seed ${RESET_FLAG} 2>&1)"; then
    if [[ "${SEED_OUTPUT}" == *"sudah berisi data"* ]]; then
        echo "Database already has data, seed skipped. Use 'scripts/dev.sh reset' to start over."
    else
        echo "${SEED_OUTPUT}" >&2
        die "Seeding failed."
    fi
else
    echo "${SEED_OUTPUT}"
fi

say "Preparing the UI"
cd frontend
# frappe-ui needs Node >= 20.19, so use the version pinned in frontend/.nvmrc.
if [[ -s "${HOME}/.nvm/nvm.sh" ]]; then
    # shellcheck disable=SC1091
    source "${HOME}/.nvm/nvm.sh"
    nvm install >/dev/null
    nvm use >/dev/null
fi
command -v node >/dev/null || die "Node is not installed. Install nvm, then run this script again."
[[ "$(node -p 'process.versions.node.split(".")[0]')" -ge 20 ]] \
    || die "Node $(node -v) is too old; frontend needs >= 20.19 (see frontend/.nvmrc)."

if [[ ! -d node_modules ]]; then
    npm install
fi

say "Ready"
echo "  UI:        ${UI_URL}"
echo "  API docs:  ${API_URL}/docs"
echo "  Stop with: Ctrl+C (UI) and 'scripts/dev.sh stop' (API + database)"
echo
exec npm run dev
