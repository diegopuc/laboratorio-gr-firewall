#!/usr/bin/env bash
# ChatLab — Verifica rotas, encaminhamento IPv4 e conectividade real entre containers
set -euo pipefail

echo "=== Estado dos containers ==="
docker compose ps

echo ""
echo "=== Encaminhamento IPv4 e regras no Firewall ==="
docker exec firewall cat /proc/sys/net/ipv4/ip_forward
docker exec firewall iptables -L FORWARD -v -n
docker exec firewall iptables -L CHATLAB_FORWARD -v -n

echo ""
echo "=== Tabela de rotas dos containers ==="
for c in cliente01 cliente02 cliente03 firewall servidor; do
  echo "--- $c ---"
  docker exec "$c" ip route show
done

echo ""
echo "=== Testes de conectividade a partir de cliente01 ==="
docker exec cliente01 ping -c 2 -W 2 "${SERVIDOR_IP:-172.28.20.10}"
docker exec cliente01 python -c "import socket; s=socket.create_connection(('${SERVIDOR_IP:-172.28.20.10}', ${CHAT_TCP_PORT:-5000}), timeout=3); print('TCP 5000 OK:', s.getsockname(), '->', s.getpeername()); s.close()"
