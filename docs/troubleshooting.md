# Solução de Problemas (Troubleshooting)

## 1. Docker ou Docker Compose não disponível / parado
- **Sintoma:** `scripts/setup.ps1` ou `scripts/setup.sh` informa que o Docker não está respondendo.
- **Solução:** Inicie o Docker Desktop (Windows/macOS) ou o serviço `docker` (`sudo systemctl start docker`) no Linux e execute `docker info` para confirmar.

## 2. Conflito de portas locais (`18080`–`18083`)
- **Sintoma:** Erro de bind (`port is already allocated`) ao subir os containers.
- **Solução:** Execute `menu.ps1` / `menu.sh` (opção 1) para detectar portas ocupadas e atualizar automaticamente o arquivo `.env`, ou edite `FIREWALL_WEB_PORT`, `CLIENTE01_WEB_PORT`, `CLIENTE02_WEB_PORT` e `CLIENTE03_WEB_PORT` no `.env`.

## 3. Conflito de sub-redes (`172.28.10.0/24` ou `172.28.20.0/24`)
- **Sintoma:** Erro `Pool overlaps with other one on this address space` ao criar `rede_clientes` ou `rede_servidor`.
- **Solução:** Altere `CLIENT_SUBNET`, `SERVER_SUBNET` e os respectivos IPs no arquivo `.env`, depois execute `docker compose down` e suba novamente o ambiente.

## 4. Cliente fica em "Aguardando resposta" ou "Comunicação indisponível"
- **Causa provável:** Uma regra `DROP` ou `REJECT` está ativa na cadeia `FORWARD` do firewall, ou o servidor TCP foi interrompido.
- **Verificação:** No **Firewall Manager**, acesse **Regras de Firewall** e **Monitoramento** para conferir se há contadores aumentando em regras de bloqueio. Clique em **Restaurar configuração inicial** para retornar ao estado funcional.

## 5. Captura `tcpdump` não mostra pacotes esperados
- **Verificação:** Confira o filtro IP/protocolo/porta configurado e certifique-se de selecionar o modo **Comparar interfaces (entrada vs saída)** para visualizar o tráfego antes (`rede_clientes`) e depois (`rede_servidor`) da filtragem `FORWARD`.

## 6. Erro de permissão ou `ip_forward = 0` no firewall
- **Causa:** O container `firewall` precisa das capacidades `NET_ADMIN` e `NET_RAW` e do sysctl `net.ipv4.ip_forward=1`, já declarados no `docker-compose.yml`. Caso o ambiente Docker restrinja sysctls, verifique as configurações do daemon Docker.
