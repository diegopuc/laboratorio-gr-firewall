#!/bin/sh
set -e

CLIENT_SUBNET="${CLIENT_SUBNET:-172.28.10.0/24}"
FIREWALL_SERVER_IP="${FIREWALL_SERVER_IP:-172.28.20.254}"

echo "[servidor] Configurando rota explícita para ${CLIENT_SUBNET} via firewall (${FIREWALL_SERVER_IP})..."
ip route replace "${CLIENT_SUBNET}" via "${FIREWALL_SERVER_IP}"

# Remover qualquer rota default pelo gateway Docker caso exista na rede interna,
# garantindo que todo tráfego externo à sub-rede do servidor passe pelo firewall.
ip route del default 2>/dev/null || true
ip route add default via "${FIREWALL_SERVER_IP}" 2>/dev/null || true

echo "[servidor] Tabela de rotas ativa:"
ip route show

exec python -u /app/server.py
