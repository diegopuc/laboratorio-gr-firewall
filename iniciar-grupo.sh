#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
printf 'ChatLab - laboratorio de grupo\n'
read -r -p 'Quantidade de clientes (1 a 64): ' quantidade
python3 scripts/gerar_grupo.py "$quantidade"
docker compose -f compose.grupo.json up -d --build
printf '\nUse os enderecos dos alunos apresentados acima.\nPainel do professor: http://127.0.0.1:18080\n'
