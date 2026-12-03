# Guia do Aluno — ChatLab

## Bem-vindo ao Laboratório

Neste laboratório você irá explorar na prática como aplicações cliente-servidor se comunicam utilizando sockets TCP/UDP reais através de redes IPv4 separadas por um firewall Linux (`iptables`).

### Endereços das Interfaces (após iniciar o ambiente)
- **Firewall Manager:** `http://127.0.0.1:18080`
- **Cliente 01 (`172.28.10.10`):** `http://127.0.0.1:18081`
- **Cliente 02 (`172.28.10.11`):** `http://127.0.0.1:18082`
- **Cliente 03 (`172.28.10.12`):** `http://127.0.0.1:18083`

> **Dica de trabalho:** Sempre que iniciar um novo experimento, utilize o botão **Restaurar configuração inicial** no Firewall Manager para garantir que regras anteriores não interfiram nas observações.

---

## Atividades Práticas

### Experimento 1 — Comunicação normal
1. Conecte os três clientes à sala de bate-papo (`Aluno01`, `Aluno02`, `Aluno03`).
2. Envie mensagens públicas para **Todos** e mensagens privadas selecionando um participante específico.
3. Expanda o painel **Informações da Comunicação** nos clientes e consulte **Conexões** e **Monitoramento** no Firewall Manager.
4. **Registre:** IPs de origem e destino, portas efêmeras utilizadas, protocolo, estado de confirmação das mensagens e variação dos contadores.

### Experimento 2 — Bloqueio por endereço IP
1. Com os três clientes conectados, acesse **Regras de Firewall**.
2. Cadastre uma regra no topo da cadeia `FORWARD` bloqueando (`DROP`) a origem `172.28.10.11` (Cliente 02) com destino `172.28.20.10`.
3. Envie mensagens nos três clientes.
4. **Registre:** o que acontece com Cliente 01, Cliente 02 e Cliente 03, e como evoluem os contadores da regra criada.

### Experimento 3 — Bloqueio por porta
1. Restaure a configuração inicial do firewall.
2. Crie uma regra na cadeia `FORWARD` bloqueando (`DROP`) o protocolo `TCP` na porta de destino `5000`.
3. Tente utilizar o bate-papo e, em seguida, acesse **Ferramentas de Diagnóstico** para executar **Ping (ICMP)** e **Teste UDP (porta 5001)** a partir do Cliente 01 para o Servidor.
4. **Registre:** a disponibilidade de cada protocolo/serviço testado.

### Experimento 4 — DROP e REJECT
1. Desconecte o Cliente 01 e restaure a configuração inicial.
2. Crie uma regra no topo da cadeia `FORWARD` para origem `172.28.10.10`, destino `172.28.20.10`, protocolo `TCP`, porta `5000`, ação `DROP`.
3. Tente conectar o Cliente 01 (ou execute Teste TCP em Diagnóstico) e anote o tempo decorrido e a mensagem exibida.
4. Edite a regra alterando a ação para `REJECT` com modalidade `tcp-reset` e repita o teste.
5. **Registre:** a comparação entre os tempos e os comportamentos observados.

### Experimento 5 — ICMP e TCP
1. Restaure a configuração inicial do firewall.
2. Crie uma regra bloqueando apenas `TCP` na porta `5000` na cadeia `FORWARD` (mantendo ICMP liberado).
3. Em **Ferramentas de Diagnóstico**, execute **Ping** do Cliente 01 para o Servidor e, em seguida, tente conectar ao bate-papo no Cliente 01.
4. **Registre:** os resultados obtidos em cada teste e reflita sobre o diagnóstico de falhas baseado apenas em `ping`.

### Experimento 6 — Ordem das regras
1. Restaure a configuração inicial.
2. Crie uma regra `ACCEPT` para `172.28.10.12` → `172.28.20.10` (`TCP`, porta `5000`).
3. Crie uma segunda regra `DROP` para exatamente o mesmo fluxo.
4. Alterne a ordem das duas regras usando os botões `↑` e `↓` e execute testes de conexão TCP em cada cenário.
5. **Registre:** qual regra teve seus contadores incrementados em cada ordenação.

### Experimento 7 — Conexões estabelecidas
1. Restaure a configuração inicial e conecte o Cliente 02 à sala, enviando uma mensagem.
2. Confira a conexão listada na aba **Conexões**.
3. Sem desconectar o Cliente 02, adicione no topo da cadeia `FORWARD` uma regra `DROP` para a origem `172.28.10.11`.
4. Observe a evolução do estado na interface do Cliente 02, o último heartbeat confirmado e a aba **Conexões**.
5. Remova ou desabilite a regra de bloqueio e observe o comportamento da sessão.

### Experimento 8 — TCP e UDP
1. Restaure a configuração inicial.
2. Em **Ferramentas de Diagnóstico**, teste `TCP` (porta `5000`) e `UDP` (porta `5001`) a partir do Cliente 01 para o Servidor.
3. Crie uma regra bloqueando somente o protocolo `TCP` na cadeia `FORWARD` e repita os dois testes.
4. **Registre:** os resultados comparativos entre TCP e UDP.

### Experimento 9 — Captura de pacotes
1. Restaure a configuração inicial e acesse **Captura de Pacotes**.
2. Selecione **Comparar interfaces (entrada vs saída)**, protocolo `TCP`, porta `5000`, e clique em **Iniciar captura**.
3. Conecte um cliente ou envie mensagens no chat e observe os pacotes capturados em cada interface.
4. Aplique uma regra `DROP` na cadeia `FORWARD` para esse cliente, faça uma nova captura comparativa e tente enviar/conectar novamente.
5. Caso desejado, exporte o arquivo `.pcap` para análise no Wireshark.

### Experimento 10 — Gerenciamento de redes (FCAPS)
1. Percorra todas as seções do Firewall Manager (**Visão Geral**, **Topologia**, **Dispositivos**, **Regras**, **Conexões**, **Monitoramento**, **Captura** e **Diagnóstico**).
2. Classifique os recursos e evidências observadas ao longo dos experimentos nas cinco áreas do modelo **FCAPS** (*Fault, Configuration, Accounting, Performance, Security*).
