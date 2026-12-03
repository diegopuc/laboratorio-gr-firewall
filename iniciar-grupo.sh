#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ "$(id -u)" -eq 0 ]; then
  echo "Execute este script como usuário normal: bash iniciar-grupo.sh"
  echo "A preparação solicitará sudo apenas quando necessário."
  exit 1
fi
if [ ! -w . ]; then
  echo "A pasta do projeto não permite escrita para o usuário atual: $(pwd)"
  echo "Peça ao administrador para corrigir a propriedade ou copie o projeto para uma pasta do seu usuário."
  exit 1
fi
if [ -f compose.grupo.json ] && [ ! -L compose.grupo.json ] && [ ! -w compose.grupo.json ]; then
  echo "Corrigindo a propriedade da configuração criada por uma execução anterior..."
  sudo chown "$(id -u):$(id -g)" -- compose.grupo.json
fi
bash scripts/preparar-linux.sh .
if ! DOCKER_API_VERSION="${CHATLAB_DOCKER_API_VERSION:-1.44}" docker info >/dev/null 2>&1; then
  if command -v sg >/dev/null 2>&1 && sg docker -c 'DOCKER_API_VERSION="${CHATLAB_DOCKER_API_VERSION:-1.44}" docker info >/dev/null 2>&1'; then
    echo "Permissão Docker ativada para este menu."
    exec sg docker -c 'exec python3 scripts/menu_grupo.py --iniciar'
  fi
  echo "Não foi possível acessar o Docker, mesmo após verificar o grupo. Detalhes:"
  DOCKER_API_VERSION="${CHATLAB_DOCKER_API_VERSION:-1.44}" docker info 2>&1 || true
  echo "Verifique o serviço Docker e a permissão do usuário; não é possível concluir a inicialização automaticamente."
  exit 1
fi
python3 scripts/menu_grupo.py --iniciar
