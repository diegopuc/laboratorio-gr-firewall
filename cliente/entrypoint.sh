#!/bin/sh
set -e

SERVER_SUBNET="${SERVER_SUBNET:-172.28.20.0/24}"
FIREWALL_CLIENT_IP="${FIREWALL_CLIENT_IP:-172.28.10.254}"

echo "[${CONTAINER_NAME:-cliente}] Configurando rota explícita para ${SERVER_SUBNET} via firewall (${FIREWALL_CLIENT_IP})..."
ip route replace "${SERVER_SUBNET}" via "${FIREWALL_CLIENT_IP}"

echo "[${CONTAINER_NAME:-cliente}] Tabela de rotas ativa:"
ip route show

exec python -u /app/app.py
