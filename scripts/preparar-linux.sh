#!/usr/bin/env bash
set -e

DIRETORIO_ALVO="${1:-.}"

echo "=== 1. Configurando permissão do Docker para o usuário: $USER ==="
sudo groupadd docker 2>/dev/null || true
sudo usermod -aG docker "$USER"
sudo systemctl enable --now docker

echo "=== 2. Aplicando chmod +x recursivo em arquivos .sh em: $DIRETORIO_ALVO ==="
find "$DIRETORIO_ALVO" -type f -name '*.sh' -exec chmod +x {} +

echo "=== 3. Arquivos .sh atualizados ==="
find "$DIRETORIO_ALVO" -type f -name '*.sh' -exec ls -lh {} +

echo ""
echo "Concluído."
echo "Nota: Para que o grupo 'docker' passe a valer no terminal atual, execute: newgrp docker"
echo "Para valer no sistema todo (e no VS Code), faça logout e login novamente."
