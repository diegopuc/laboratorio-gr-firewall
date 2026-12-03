#!/usr/bin/env bash
# ChatLab — Verificacao de pre-requisitos, portas e sub-redes (Linux)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

for req in docker-compose.yml .env.example; do
  if [[ ! -f "$req" ]]; then
    echo "[ERRO] Arquivo obrigatorio nao encontrado: $req" >&2
    exit 1
  fi
done

if ! command -v docker >/dev/null 2>&1; then
  echo "[ERRO] Docker nao encontrado. Instale o Docker Engine antes de continuar." >&2
  exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
  echo "[ERRO] Docker Compose v2 nao disponivel ('docker compose version' falhou)." >&2
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "[ERRO] O daemon Docker nao esta em execucao." >&2
  exit 1
fi

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "[ChatLab] Arquivo .env criado a partir de .env.example."
fi

set -a
# shellcheck disable=SC1091
source .env
set +a

port_in_use() {
  local port="$1"
  if command -v ss >/dev/null 2>&1; then
    ss -tuln 2>/dev/null | grep -qE "[:.]${port}[[:space:]]"
  elif command -v lsof >/dev/null 2>&1; then
    lsof -iTCP:"${port}" -sTCP:LISTEN >/dev/null 2>&1
  else
    return 1
  fi
}

find_free_port() {
  local p="$(( $1 + 10 ))"
  while port_in_use "$p"; do
    p="$(( p + 1 ))"
  done
  echo "$p"
}

update_env_key() {
  local key="$1"
  local val="$2"
  if grep -qE "^${key}=" .env; then
    sed -i "s|^${key}=.*|${key}=${val}|" .env
  else
    echo "${key}=${val}" >> .env
  fi
}

RUNNING_IDS="$(docker compose ps -q 2>/dev/null || true)"
if [[ -z "$RUNNING_IDS" ]]; then
  for pair in \
    "FIREWALL_WEB_PORT:${FIREWALL_WEB_PORT:-18080}:Firewall Manager" \
    "CLIENTE01_WEB_PORT:${CLIENTE01_WEB_PORT:-18081}:Cliente 01" \
    "CLIENTE02_WEB_PORT:${CLIENTE02_WEB_PORT:-18082}:Cliente 02" \
    "CLIENTE03_WEB_PORT:${CLIENTE03_WEB_PORT:-18083}:Cliente 03"
  do
    IFS=":" read -r key cur_port label <<< "$pair"
    if port_in_use "$cur_port"; then
      suggested="$(find_free_port "$cur_port")"
      echo "[AVISO] A porta ${cur_port} (${label}) ja esta ocupada."
      if [[ "${CHATLAB_NON_INTERACTIVE:-0}" == "1" ]]; then
        new_port="$suggested"
      else
        read -rp "Informe outra porta disponivel para ${label} [Enter para ${suggested}]: " ans
        new_port="${ans:-$suggested}"
      fi
      update_env_key "$key" "$new_port"
      echo "[ChatLab] ${key} atualizado para ${new_port}."
    fi
  done
fi

echo "[ChatLab] Pre-requisitos verificados com sucesso."
