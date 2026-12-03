# Arquitetura e Topologia — ChatLab

## 1. Visão Geral da Topologia

O ambiente ChatLab é composto por **5 containers Docker** distribuídos em **2 redes bridge distintas**, sem `network_mode: host` e sem `privileged: true`:

```text
REDE DOS CLIENTES (rede_clientes: 172.28.10.0/24)
  ├── cliente01 (172.28.10.10) ─┐
  ├── cliente02 (172.28.10.11) ─┼──► firewall (172.28.10.254 | 172.28.20.254)
  └── cliente03 (172.28.10.12) ─┘           │
                                            ▼
                              servidor (172.28.20.10)
                        REDE DO SERVIDOR (rede_servidor: 172.28.20.0/24)
```

## 2. Roteamento Explícito e Isolamento

- **Clientes (`cliente01`, `cliente02`, `cliente03`)**: conectados exclusivamente à rede `rede_clientes`. No `entrypoint.sh`, cada cliente executa:
  `ip route replace 172.28.20.0/24 via 172.28.10.254`
- **Servidor (`servidor`)**: conectado exclusivamente à rede `rede_servidor`. No `entrypoint.sh`, o servidor configura rota explícita de retorno e substitui a rota default para apontar ao firewall:
  `ip route replace 172.28.10.0/24 via 172.28.20.254` e `ip route add default via 172.28.20.254`
- **Firewall (`firewall`)**: conectado simultaneamente a `rede_clientes` e `rede_servidor`, com `net.ipv4.ip_forward=1` e capacidades restritas (`NET_ADMIN`, `NET_RAW`). Todo tráfego entre clientes e servidor atravessa obrigatoriamente a cadeia `FORWARD` do `iptables` desse container.

## 3. Fluxo de Comunicação dos Clientes

```text
Navegador (127.0.0.1:18081..18083)
    │  HTTP / WebSocket (/ws)
    ▼
Aplicação Flask do Cliente (porta interna 8080)
    │  Socket TCP real (socket.AF_INET, socket.SOCK_STREAM)
    ▼
Firewall Linux (iptables cadeia FORWARD -> CHATLAB_FORWARD)
    │  Roteamento IPv4 entre sub-redes
    ▼
Servidor de Bate-papo (172.28.20.10:5000/tcp e 5001/udp)
```

## 4. Segurança e Controle Administrativo

- As portas Web (`18080`–`18083`) são vinculadas exclusivamente a `127.0.0.1`.
- As portas do laboratório (`5000/tcp` e `5001/udp`) não são publicadas no host.
- O socket Docker (`/var/run/docker.sock`) não é montado em nenhum container.
- A comunicação de diagnóstico entre o Firewall Manager e os demais containers utiliza agentes HTTP restritos na porta `8090` autenticados por `X-ChatLab-Token`, sem execução arbitrária de comandos de shell.
- Na cadeia `INPUT` e `OUTPUT` do firewall existem regras fixas protegendo o acesso Web (`8080`) e os agentes de diagnóstico (`8090`) para evitar bloqueio acidental do painel durante os experimentos.
