# Guia do Professor — Resultados Esperados (ChatLab)

Este documento apresenta os resultados técnicos e conceituais esperados para cada experimento do laboratório, auxiliando na condução da aula e correção dos relatórios dos alunos.

## Experimento 1 — Comunicação normal
- **Resultado esperado:** Os três clientes estabelecem sockets TCP reais para `172.28.20.10:5000` com portas efêmeras distintas (ex.: `38000`–`60999`). Mensagens públicas são confirmadas (`message_ack`) ao remetente e entregues aos demais; mensagens privadas chegam apenas ao destinatário selecionado.
- **Indicadores:** Na cadeia `CHATLAB_FORWARD`, os contadores das duas regras iniciais (`172.28.10.0/24 -> 172.28.20.0/24` e retorno) aumentam continuamente com o tráfego de mensagens e heartbeats (a cada 4s em ociosidade). Na aba **Conexões**, aparecem 3 fluxos TCP em estado `ESTABLISHED`.

## Experimento 2 — Bloqueio por endereço IP
- **Resultado esperado:** Após inserir `DROP` para `172.28.10.11` no topo de `FORWARD`, o **Cliente 02** deixa de receber `message_ack` e `heartbeat_ack`, transitando para *Aguardando resposta* e, após `HEARTBEAT_TIMEOUT` (`10s`), para *Comunicação indisponível*.
- **Isolamento seletivo:** **Cliente 01** e **Cliente 03** continuam trocando mensagens normalmente (após eventual notificação de saída se o servidor encerrar a sessão inativa do Cliente 02). Os contadores da regra específica para `172.28.10.11` sobem a cada tentativa/retransmissão TCP.

## Experimento 3 — Bloqueio por porta
- **Resultado esperado:** A regra `DROP` para `tcp --dport 5000` impede novas conexões e envio de mensagens do chat, mas **não** afeta outros serviços/protocolos.
- **Diagnóstico:** `Ping` (ICMP) e teste `UDP` na porta `5001` respondem normalmente (`reachable = true`), demonstrando filtragem granular na camada de transporte.

## Experimento 4 — DROP e REJECT
- **DROP:** O firewall descarta silenciosamente o pacote `SYN`. O cliente aguarda até o esgotamento do timeout de conexão (`~2.5s` no diagnóstico / `~4s` no socket do chat) sem retorno explícito.
- **REJECT (`tcp-reset`):** O firewall responde imediatamente com um pacote `TCP RST` ao cliente. O socket falha em poucos milissegundos (`< 5ms`) com `ECONNREFUSED` (*Conexão recusada imediatamente*).

## Experimento 5 — ICMP e TCP
- **Resultado esperado:** O comando `ping` funciona com baixa latência (`< 1ms`), enquanto a tentativa de conexão/envio na porta TCP `5000` falha.
- **Conceito-chave:** Conectividade IP (camada 3 / ICMP) não garante disponibilidade da aplicação (camada 4/7). Ferramentas como `ping` não substituem testes na porta do serviço.

## Experimento 6 — Ordem das regras
- **Resultado esperado:** O `iptables` avalia regras sequencialmente (*first-match*).
  - Quando `ACCEPT` está na ordem 1 e `DROP` na ordem 2: o tráfego passa e **somente** o contador da regra `ACCEPT` incrementa.
  - Quando `DROP` é movida para a ordem 1: o tráfego é bloqueado, o contador da regra `DROP` incrementa e a regra `ACCEPT` abaixo permanece estacionada.

## Experimento 7 — Conexões estabelecidas
- **Resultado esperado:** Como não há regra genérica `ESTABLISHED,RELATED ACCEPT` posicionada antes das regras experimentais, inserir `DROP` no topo de `FORWARD` bloqueia imediatamente uma sessão já estabelecida.
- **Conceito-chave:** O `conntrack` ainda pode listar a entrada como `ESTABLISHED` até expirar o temporizador, mas a aplicação entra em *Aguardando resposta* → *Comunicação indisponível* por ausência de `heartbeat_ack` e `message_ack`. Ao remover a regra rapidamente (antes do fechamento por retransmissão/reaper), o socket pode retomar; se o socket TCP já tiver caído ou excedido retransmissões, exige clicar em **Reconectar**.

## Experimento 8 — TCP e UDP
- **Resultado esperado:** Ao bloquear somente `TCP` na cadeia `FORWARD`, o teste TCP (`5000`) falha, enquanto o teste UDP (`5001`) continua recebendo resposta JSON do `UDPTestServer`. Mostra independência entre filtros por protocolo no Netfilter.

## Experimento 9 — Captura de pacotes
- **Sem bloqueio:** Os mesmos pacotes (`[S]`, `[S.]`, `[P.]`, `[.]`) são observados tanto na interface `rede_clientes` quanto na interface `rede_servidor` do firewall.
- **Com `DROP` ativo:** Os pacotes `SYN` ou dados enviados pelo cliente aparecem entrando na interface `rede_clientes`, porém **não aparecem** saindo pela interface `rede_servidor`, comprovando visualmente o descarte ocorrido na cadeia `FORWARD`.

## Experimento 10 — Gerenciamento de redes (FCAPS)
- **Fault (Falhas):** Heartbeat da aplicação, estados de conexão do cliente, ferramentas Ping/TCP/UDP, captura comparativa `tcpdump`.
- **Configuration (Configuração):** CRUD de regras `iptables`, ordenação, ativação/desativação, restauração de configuração inicial, tabelas de rotas e interfaces.
- **Accounting (Contabilização):** Contadores de pacotes e bytes por regra e consolidados (`ACCEPT`, `DROP`, `REJECT`), volume por interface (RX/TX).
- **Performance (Desempenho):** RTT em nível de aplicação no cliente, tempo de resposta nos testes de diagnóstico, gráficos de taxa por intervalo (`pct/s`, `B/s`) em Monitoramento.
- **Security (Segurança):** Segmentação em duas sub-redes, política padrão `FORWARD DROP`, filtragem por IP/sub-rede/protocolo/porta, bloqueio de sessões ativas, proteção das cadeias administrativas e ausência de exposição direta das portas internas.
