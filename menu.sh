#!/usr/bin/env bash
# ChatLab — Menu interativo de operacao do laboratorio (Linux)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

load_env() {
  local env_file=".env"
  [[ -f "$env_file" ]] || env_file=".env.example"
  if [[ -f "$env_file" ]]; then
    set -a
    # shellcheck disable=SC1090
    source "$env_file"
    set +a
  fi
}

show_urls() {
  load_env
  echo ""
  echo "Firewall Manager:"
  echo "http://127.0.0.1:${FIREWALL_WEB_PORT:-18080}"
  echo ""
  echo "Cliente 01:"
  echo "http://127.0.0.1:${CLIENTE01_WEB_PORT:-18081}"
  echo ""
  echo "Cliente 02:"
  echo "http://127.0.0.1:${CLIENTE02_WEB_PORT:-18082}"
  echo ""
  echo "Cliente 03:"
  echo "http://127.0.0.1:${CLIENTE03_WEB_PORT:-18083}"
  echo ""
}

wait_lab_ready() {
  load_env
  local fw_p="${FIREWALL_WEB_PORT:-18080}"
  local c1_p="${CLIENTE01_WEB_PORT:-18081}"
  local c2_p="${CLIENTE02_WEB_PORT:-18082}"
  local c3_p="${CLIENTE03_WEB_PORT:-18083}"
  echo "[ChatLab] Aguardando healthchecks dos 5 containers..."

  local deadline=$(( $(date +%s) + 90 ))
  while [[ $(date +%s) -lt $deadline ]]; do
    local ok=1
    for svc in firewall servidor cliente01 cliente02 cliente03; do
      local st
      st="$(docker inspect -f '{{.State.Health.Status}}' "$svc" 2>/dev/null || echo "starting")"
      if [[ "$st" != "healthy" ]]; then
        ok=0
        break
      fi
    done
    if [[ "$ok" == "1" ]]; then
      if command -v curl >/dev/null 2>&1; then
        for port in "$fw_p" "$c1_p" "$c2_p" "$c3_p"; do
          if ! curl -fsS "http://127.0.0.1:${port}/api/health" >/dev/null 2>&1; then
            ok=0
            break
          fi
        done
      fi
    fi
    if [[ "$ok" == "1" ]]; then
      echo "[ChatLab] Todos os servicos estao saudaveis e disponiveis!"
      show_urls
      return 0
    fi
    sleep 2
  done
  echo "[AVISO] Tempo limite aguardando healthchecks. Confira com 'docker compose ps'."
}

open_browsers() {
  load_env
  local opener=""
  if command -v xdg-open >/dev/null 2>&1; then
    opener="xdg-open"
  elif command -v open >/dev/null 2>&1; then
    opener="open"
  fi
  show_urls
  if [[ -n "$opener" ]]; then
    "$opener" "http://127.0.0.1:${FIREWALL_WEB_PORT:-18080}" >/dev/null 2>&1 || true
    "$opener" "http://127.0.0.1:${CLIENTE01_WEB_PORT:-18081}" >/dev/null 2>&1 || true
    "$opener" "http://127.0.0.1:${CLIENTE02_WEB_PORT:-18082}" >/dev/null 2>&1 || true
    "$opener" "http://127.0.0.1:${CLIENTE03_WEB_PORT:-18083}" >/dev/null 2>&1 || true
  fi
}

run_connectivity_tests() {
  load_env
  local fw_p="${FIREWALL_WEB_PORT:-18080}"
  echo "[ChatLab] Executando testes de conectividade..."
  bash "$ROOT_DIR/scripts/check-network.sh"
  if command -v curl >/dev/null 2>&1; then
    echo ""
    echo "=== Verificacao de Topologia via API do Firewall ==="
    curl -fsS -X POST "http://127.0.0.1:${fw_p}/api/topology/verify"
    echo ""
  fi
}

while true; do
  echo ""
  echo "========================================"
  echo " CHATLAB - LABORATORIO DE REDES"
  echo "========================================"
  echo ""
  echo "1 - Iniciar laboratorio"
  echo "2 - Parar laboratorio"
  echo "3 - Reiniciar laboratorio"
  echo "4 - Verificar containers"
  echo "5 - Abrir interfaces no navegador"
  echo "6 - Visualizar logs"
  echo "7 - Restaurar configuracao inicial"
  echo "8 - Executar testes de conectividade"
  echo "9 - Remover ambiente"
  echo "0 - Sair"
  echo ""
  read -rp "Escolha uma opcao: " choice

  case "$choice" in
    1)
      bash "$ROOT_DIR/scripts/setup.sh"
      docker compose up -d --build
      wait_lab_ready
      ;;
    2)
      docker compose stop
      ;;
    3)
      docker compose restart
      wait_lab_ready
      ;;
    4)
      docker compose ps
      ;;
    5)
      open_browsers
      ;;
    6)
      docker compose logs --tail=80 -f
      ;;
    7)
      bash "$ROOT_DIR/scripts/reset.sh"
      ;;
    8)
      run_connectivity_tests
      ;;
    9)
      read -rp "Remover containers, redes e imagens locais do ChatLab? (s/N): " confirm
      if [[ "$confirm" =~ ^[sS]$ ]]; then
        docker compose down --rmi local --volumes --remove-orphans
      fi
      ;;
    0)
      exit 0
      ;;
    *)
      echo "Opcao invalida."
      ;;
  esac
done
