#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
bash scripts/preparar-linux.sh .
if ! docker info >/dev/null 2>&1; then
  echo "Docker ainda não está acessível nesta sessão. Se você acabou de entrar no grupo docker, execute 'newgrp docker' e inicie novamente."
  exit 1
fi
python3 scripts/menu_grupo.py
