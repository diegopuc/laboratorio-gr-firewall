#!/bin/sh
set -e

echo "[firewall] Verificando encaminhamento IPv4 (net.ipv4.ip_forward)..."
sysctl -w net.ipv4.ip_forward=1 2>/dev/null || true
FWD_STATE=$(cat /proc/sys/net/ipv4/ip_forward)
echo "[firewall] net.ipv4.ip_forward = ${FWD_STATE}"

if [ "${FWD_STATE}" != "1" ]; then
    echo "[firewall] ERRO CRÍTICO: Encaminhamento IPv4 desabilitado!" >&2
    exit 1
fi

echo "[firewall] Interfaces conectadas:"
ip -br addr show

echo "[firewall] Tabela de rotas:"
ip route show

exec python -u /app/app.py
