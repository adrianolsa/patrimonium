#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

if [[ ! -f .env ]]; then
  cp .env.example .env
fi

set -a
# shellcheck disable=SC1091
source .env
set +a

if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  docker compose up --build
  exit 0
fi

echo "Docker Compose não está disponível. Subindo Postgres local e um único processo da aplicação."

if command -v pg_isready >/dev/null 2>&1; then
  if ! pg_isready -h 127.0.0.1 -p 5432 >/dev/null 2>&1; then
    if command -v pg_ctlcluster >/dev/null 2>&1; then
      sudo pg_ctlcluster 16 main start || true
    fi
  fi
fi

if [[ ! -d frontend/node_modules ]]; then
  (cd frontend && npm install)
fi
(cd frontend && npm run build)

if [[ ! -d backend/.venv ]]; then
  python3 -m venv backend/.venv
fi
# shellcheck disable=SC1091
source backend/.venv/bin/activate
pip install -q -r backend/requirements.txt
if ! command -v tesseract >/dev/null 2>&1; then
  echo "Aviso: tesseract não está instalado. Fotos e PDFs digitalizados podem não ser lidos."
fi

export DATABASE_URL="${DATABASE_URL:-postgresql+psycopg://patrimonium:patrimonium_local@localhost:5432/patrimonium}"
export UPLOAD_DIR="${UPLOAD_DIR:-$ROOT/data/uploads}"
mkdir -p "$UPLOAD_DIR"

cd backend
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
