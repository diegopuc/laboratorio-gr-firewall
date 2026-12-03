#!/usr/bin/env bash
# ChatLab — Restaura as regras iniciais do firewall via API interna do container
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

FW_PORT="${FIREWALL_WEB_PORT:-18080}"
echo "[ChatLab] Restaurando configuracao inicial do firewall..."
if command -v curl >/dev/null 2>&1; then
  curl -fsS -X POST "http://127.0.0.1:${FW_PORT}/api/rules/reset"
  echo ""
else
  docker exec firewall python -c "import urllib.request; req=urllib.request.Request('http://127.0.0.1:8080/api/rules/reset', method='POST'); print(urllib.request.urlopen(req, timeout=5).read().decode())"
fi
echo "[ChatLab] Configuracao inicial restaurada."
