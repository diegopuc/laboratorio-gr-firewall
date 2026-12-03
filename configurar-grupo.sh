#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ "$(id -u)" -eq 0 ]; then
  echo 'Execute como usuário normal: bash configurar-grupo.sh'
  exit 1
fi
python3 scripts/configurar_grafico.py
