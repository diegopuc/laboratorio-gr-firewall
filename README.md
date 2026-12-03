# ChatLab — Laboratório de Redes, Sockets e Firewall

## Laboratório em grupo na rede local

Para configurar o grupo pela interface gráfica do computador anfitrião, execute `bash configurar-grupo.sh` no Linux ou `configurar-grupo.bat` no Windows. A tela permite selecionar a quantidade de clientes, a interface de rede e uma faixa de portas; **Iniciar laboratório** constrói e inicia os containers e apresenta os endereços. Requer Python com Tkinter (`python3-tk` no Linux), Docker acessível ao usuário e uma sessão gráfica. A preparação do Docker pode ser feita anteriormente por `bash iniciar-grupo.sh`. Em SSH sem ambiente gráfico, use o menu em terminal.

No Linux, `bash iniciar-grupo.sh` executa primeiro `scripts/preparar-linux.sh`. Essa preparação solicita `sudo`, habilita o serviço Docker, adiciona o usuário atual ao grupo `docker` e torna executáveis os arquivos `.sh` do projeto. O acesso ao grupo `docker` concede privilégios equivalentes aos de administrador. Se a sessão ainda não tiver recebido a permissão, o inicializador tenta executar o menu com o grupo atualizado automaticamente; se não conseguir, mostra o erro do Docker.

Para administrar via SSH, escolha **5 - Controlar firewall pelo terminal** no menu do grupo. É possível listar regras e contadores, bloquear chat ou HTTPS por cliente, visualizar o comando, remover ou restaurar regras e consultar SNAT e eventos. A opção 10 captura cabeçalhos TCP do chat durante 20 segundos; a opção 11 acompanha remetentes e destinatários aos quais o servidor encaminhou mensagens. Nenhuma delas exibe o conteúdo. Um envio ao socket não comprova recebimento pelo destinatário. O painel gráfico é opcional, na opção 7.

Execute os menus como usuário normal, sem `sudo`, para que o navegador possa abrir com sua proteção de segurança ativa. Se uma execução antiga tiver deixado `compose.grupo.json` sem permissão de escrita, o inicializador solicita `sudo` para corrigir apenas esse arquivo. A pasta do projeto também precisa permitir escrita ao usuário. Se o menu estiver como root, ele exibirá o endereço para abrir manualmente em vez de iniciar o navegador.

1. No computador escolhido para hospedar o grupo, inicie o Docker e tenha Docker Compose e Python 3 instalados. Todos devem estar na mesma rede local.
2. No Linux, execute `bash iniciar-grupo.sh`. No Windows, execute `iniciar-grupo.bat`. Escolha **1 - Pelo terminal** ou **2 - Pela interface web**. Na web, mantenha o terminal aberto e configure o grupo na página local que será aberta.
3. O programa detecta o IPv4 automaticamente. Se houver várias interfaces, escolha a que está conectada à rede do grupo. O programa verifica as portas e apresenta faixas disponíveis naquele momento; escolha uma delas. Aguarde a construção e inicialização.
   O menu usa por padrão a API Docker 1.44; para outro ambiente, defina `CHATLAB_DOCKER_API_VERSION` antes de executá-lo.
4. Abra o painel do professor no endereço exibido nesse computador. Distribua aos alunos os endereços mostrados pelo programa: com o padrão, os clientes começam na porta 18081. Cada aluno deve usar um cliente diferente.
5. Em cada cliente, escolha um apelido diferente e conecte. Experimente conversas e o botão de teste HTTPS. No painel, crie uma regra pronta para bloquear TCP do chat ou HTTPS, informando o IP do cliente para restringir o bloqueio. Consulte os contadores.
6. Na visão geral do painel, ative SNAT e reconecte os clientes para observar a regra e as entradas originais e de resposta no conntrack. O endereço visto pelo servidor será o endereço do firewall na rede do servidor. Desative o SNAT e reconecte para comparar. Os eventos administrativos são mantidos em memória; a leitura dos registros LOG do kernel depende das permissões disponibilizadas pelo Docker.

Para parar o grupo, execute `docker compose -f compose.grupo.json down` na pasta do projeto. Caso o computador possua um firewall local, ele deve permitir as portas dos clientes na rede de sala; o ChatLab não altera as regras do sistema hospedeiro. As páginas dos clientes não possuem controle individual de acesso, portanto use uma rede de laboratório confiável.

### Menu do aluno

Para configurar IP, porta e apelido em uma tela gráfica, execute `bash aluno.sh` (Linux) ou `aluno.bat` (Windows) e escolha **3 - Tela gráfica de entrada**. Informe o IP e a porta fornecidos pelo grupo e o apelido, clique em **Abrir chat** e depois em **Conectar**. Mantenha o terminal da tela de entrada aberto até abrir o chat. O aluno precisa de Python e de um navegador gráfico; não precisa de Docker.

Para usar somente o terminal, o responsável fornece o endereço completo de um cliente diferente para cada aluno. Na pasta do projeto, execute, por exemplo, `python3 scripts/chat_terminal.py http://10.132.3.3:18081 Aluno01` (no Windows, use `py` em vez de `python3`). Digite as mensagens e use `/sair` para terminar. Para mensagem privada, use `/privado APELIDO MENSAGEM`. Se uma regra REJECT encerrar a conexão, remova a regra e use `/reconectar`. Esse comando acessa pela rede a aplicação do cliente no anfitrião; ela mantém o socket TCP que atravessa o firewall. Os alunos não precisam de Docker.

O responsável pelo grupo informa o IP do anfitrião e a porta de cliente de cada aluno, exibidos na opção 4 do menu do anfitrião. Com uma cópia do projeto e Python 3 no computador do aluno, execute `bash aluno.sh` no Linux ou `aluno.bat` no Windows. Escolha **1 - Conversar no terminal** ou **2 - Abrir no navegador**. O menu detecta o endereço local da rota padrão e sugere seus três primeiros números; informe o último número do IP do anfitrião e a porta do cliente. Confira o prefixo: se o anfitrião estiver em outra rede ou a detecção escolher outra interface, informe o IP completo. Também é possível definir `CHATLAB_REDE_ALUNO` com o prefixo desejado. No terminal, `/ajuda` apresenta os comandos disponíveis. O aluno não precisa de Docker.

### Roteiro de teste no laboratório

Cada grupo escolhe um computador anfitrião e uma pessoa para administrar o firewall. O anfitrião precisa de Docker, Docker Compose e Python 3; no Linux, a detecção automática também usa `ip` (iproute2). Os demais computadores precisam apenas de navegador e acesso ao anfitrião pela rede local. Se o administrador também quiser conversar, conte-o entre os clientes.

1. **Inicie o grupo.** No anfitrião, inicie o Docker. No Linux, execute `bash iniciar-grupo.sh`; no Windows, execute `iniciar-grupo.bat`. A configuração começa automaticamente. Ao criar uma configuração, informe a quantidade de participantes que conversarão. Se houver várias interfaces, escolha a que mostra o endereço da rede do laboratório, por exemplo `10.132.3.25`. Aguarde a inicialização; o painel será aberto e os endereços mostrados. Use a opção 3 para verificar os containers.
2. **Distribua os clientes.** No exemplo acima, os primeiros endereços são `http://10.132.3.25:18081`, `:18082`, `:18083` e `:18084`. Cada aluno abre um endereço diferente em seu próprio computador. O administrador abre `http://127.0.0.1:18080` no anfitrião.
3. **Conversem.** Cada aluno informa um apelido distinto e clica em **Conectar**. Enviem mensagens para Todos e mensagens privadas. Em **Informações da Comunicação**, observem o IP interno, a porta de origem e o destino TCP. Os IPs internos dos clientes, como `172.28.10.10`, são distintos dos IPs `10.132.3.X` dos computadores físicos.
4. **Bloqueiem um cliente.** No painel, abram **Regras de Firewall**, escolham **Bloquear chat TCP**, selecionem um cliente e confiram a prévia do comando. Apliquem a regra no topo. Tentem enviar mensagens do cliente escolhido e dos demais; observem o estado da conexão e os contadores. Removam a regra e, se necessário, reconectem o cliente.
5. **Bloqueiem HTTPS.** No cliente escolhido, cliquem em **Testar HTTPS do container** e observem o resultado. No firewall, selecionem **Bloquear HTTPS TCP 443** e o mesmo cliente, apliquem a regra e repitam o teste. Consultem os contadores e depois removam a regra. O destino é um serviço HTTPS interno com certificado próprio para o experimento.
6. **Observem NAT.** Na visão geral, cliquem em **Ativar SNAT** e estabeleçam novas conexões, reconectando os clientes. Cliquem em **Atualizar registros** e comparem os dados originais e de resposta apresentados pelo conntrack. Desativem o SNAT e estabeleçam novas conexões para comparar. Uma conexão anterior pode manter sua tradução até ser encerrada.
7. **Examinem os registros.** Na visão geral, consultem os eventos administrativos e as regras NAT. Em **Regras de Firewall** e **Monitoramento**, observem os contadores; em **Conexões**, consultem o conntrack. Para registrar pacotes no kernel, adicionem uma regra `LOG` antes da regra terminal. A disponibilidade desse registro no painel depende das permissões do Docker; `LOG` sozinho não bloqueia o pacote.
8. **Encerrem.** Removam as regras de experimento ou restaurem a configuração inicial. No anfitrião, na pasta do projeto, executem `docker compose -f compose.grupo.json down`.

Se outro computador não abrir o cliente, verifiquem se o IPv4 escolhido é o da rede da sala, se a rede permite comunicação entre alunos e se o firewall do anfitrião permite as portas usadas. Se um grupo usar quatro clientes, serão as portas TCP 18081 a 18084. O painel administrativo é acessível somente no anfitrião. A disponibilidade entre computadores da rede `10.132.3.X` deve ser confirmada no próprio laboratório.

Aplicação educacional local em Docker Compose para aulas práticas de **Gerência de Redes**, combinando um sistema de bate-papo multi-cliente inspirado nas antigas salas de bate-papo (com **sockets TCP reais** em Python) e um **Firewall Linux real (`iptables`)** com roteamento entre sub-redes isoladas, rastreamento `conntrack` e captura de pacotes `tcpdump`.

---

## Objetivos Educacionais

- Comunicação cliente-servidor com sockets TCP reais e protocolo JSON delimitado por `\n`.
- Diferenças práticas entre TCP, UDP e ICMP.
- Endereçamento IPv4, sub-redes, portas efêmeras/de serviço, gateway e roteamento explícito.
- Filtragem Linux (`iptables`) nas cadeias `FORWARD`, `INPUT` e `OUTPUT`.
- Políticas `ACCEPT`, `DROP`, `REJECT` (`tcp-reset` / ICMP) e `LOG`.
- Ordem de processamento (*first-match*) e bloqueio de conexões TCP já estabelecidas.
- Monitoramento de contadores, captura comparativa de pacotes (`tcpdump` / PCAP) e modelo **FCAPS**.

---

## Pré-requisitos

- **Docker** (Docker Desktop no Windows/macOS ou Docker Engine no Linux).
- **Docker Compose v2** (`docker compose version`).
- **Windows:** PowerShell (incluso no Windows) para executar `menu.bat` / `menu.ps1`.
- **Linux:** Bash para executar `menu.sh` e os scripts em `scripts/`.
- Para executar a suíte de testes automatizados no host: Python 3.12+ com `pytest`, `requests` e `playwright`.

---

## Arquitetura e Topologia de Rede

O ambiente cria **5 containers** distribuídos em **2 redes bridge Docker**:

```text
REDE DOS CLIENTES (rede_clientes — 172.28.10.0/24)
  ├── cliente01 (172.28.10.10) ─┐
  ├── cliente02 (172.28.10.11) ─┼──► firewall (172.28.10.254 | 172.28.20.254)
  └── cliente03 (172.28.10.12) ─┘           │
                                            ▼
                              servidor (172.28.20.10)
                     REDE DO SERVIDOR (rede_servidor — 172.28.20.0/24)
```

- O navegador comunica-se com a interface Web de cada cliente via **HTTP / WebSocket** (`127.0.0.1:18081..18083`).
- Cada container cliente mantém uma **conexão socket TCP real** até `172.28.20.10:5000`, atravessando obrigatoriamente o container `firewall`.
- Não há `network_mode: host`, `privileged: true` nem montagem do socket Docker. As portas internas `5000/tcp` e `5001/udp` não são publicadas no host.

Consulte também [docs/arquitetura.md](docs/arquitetura.md) e [docs/protocolo-chat.md](docs/protocolo-chat.md).

---

## Tecnologias Utilizadas

- Docker & Docker Compose
- Python 3.12 (`python:3.12-slim-bookworm`)
- Biblioteca padrão `socket` (TCP e UDP) + `threading`
- Flask, `flask-sock`, `simple-websocket`, `requests`
- HTML5, CSS3 e JavaScript puro (100% locais, sem CDNs externas)
- Linux `iptables`, `conntrack`, `iproute2`, `tcpdump`, `iputils-ping`
- `pytest` e `playwright`

---

## Instalação e Inicialização

### 1. Clonar / extrair e configurar variáveis (opcional)
As portas e sub-redes padrão podem ser ajustadas copiando `.env.example` para `.env` (os menus criam `.env` automaticamente se não existir):

### 2. Inicialização no Windows
Execute na raiz do projeto:
```bat
menu.bat
```
Ou diretamente via PowerShell:
```powershell
.\menu.ps1
```
Escolha a opção **1 - Iniciar laboratorio**. O script verifica Docker, Compose, conflitos de porta e sub-rede, constrói os containers e aguarda todos os healthchecks antes de exibir os endereços.

### 3. Inicialização no Linux
```bash
chmod +x menu.sh scripts/*.sh
./menu.sh
```
Escolha a opção **1 - Iniciar laboratorio**.

### 4. Inicialização direta via Docker Compose
```bash
docker compose up -d --build
```

---

## Endereços de Acesso (Somente Localhost `127.0.0.1`)

| Interface | Endereço padrão | Container | IP interno |
|---|---|---|---|
| **Firewall Manager** | `http://127.0.0.1:18080` | `firewall` | `172.28.10.254` / `172.28.20.254` |
| **Cliente 01** | `http://127.0.0.1:18081` | `cliente01` | `172.28.10.10` |
| **Cliente 02** | `http://127.0.0.1:18082` | `cliente02` | `172.28.10.11` |
| **Cliente 03** | `http://127.0.0.1:18083` | `cliente03` | `172.28.10.12` |
| **Servidor de Chat** | *(interno — sem porta Web no host)* | `servidor` | `172.28.20.10` (`5000/tcp`, `5001/udp`) |

*(Nota: o Cliente 03 responde em `http://127.0.0.1:18083`.)*

---

## Funcionamento dos Sockets e do Firewall

### Sockets (`servidor/` e `cliente/`)
- O servidor TCP (`servidor/server.py`) aceita conexões na porta `5000`, enquadra mensagens JSON delimitadas por `\n` (`LineFrameBuffer`), impede apelidos duplicados, roteia mensagens públicas/privadas e emite `message_ack` e `heartbeat_ack`.
- O cliente (`cliente/socket_client.py`) monitora confirmações e envia heartbeats a cada `4s` (timeout padrão `10s`), permitindo detectar falhas silenciosas causadas por regras `DROP` mesmo com o socket TCP aberto.
- O serviço UDP auxiliar (`servidor/udp_server.py`, porta `5001`) permite experimentos comparativos entre TCP e UDP.

### Firewall Linux (`firewall/`)
- A cadeia padrão `FORWARD` possui política `DROP` e delega a avaliação para a cadeia dedicada `CHATLAB_FORWARD`.
- Não há regra genérica `ESTABLISHED,RELATED` antes das regras do laboratório, permitindo bloquear conexões já estabelecidas em tempo real.
- Exemplos de regras geradas pelo painel:

```bash
# Bloquear Cliente 02 na porta do chat com DROP
iptables -I FORWARD 1 \
  -s 172.28.10.11 \
  -d 172.28.20.10 \
  -p tcp \
  --dport 5000 \
  -j DROP

# Rejeitar conexões TCP com TCP RST imediato
iptables -I FORWARD 1 \
  -s 172.28.10.10 \
  -d 172.28.20.10 \
  -p tcp \
  --dport 5000 \
  -j REJECT --reject-with tcp-reset
```

---

## Experimentos e Guias

- **Guia do Aluno (sem respostas conceituais):** [docs/guia-aluno.md](docs/guia-aluno.md)
- **Guia do Professor (resultados esperados):** [docs/guia-professor.md](docs/guia-professor.md)
- **Catálogo dos 10 Experimentos:** [docs/experimentos.md](docs/experimentos.md)

---

## Testes Automatizados

Com o ambiente Docker em execução:

```bash
# Testes unitários (sem depender do Docker)
pytest tests/unit -v

# Testes de integração + teste obrigatório de isolamento (Docker real)
pytest tests/integration -v

# Testes ponta a ponta com Playwright (navegador real + backend real)
pytest tests/e2e -v
```

---

## Solução de Problemas

Consulte [docs/troubleshooting.md](docs/troubleshooting.md) ou execute a opção **8 - Executar testes de conectividade** no menu (`./scripts/check-network.sh` no Linux).

---

## Remoção do Ambiente

Pelo menu interativo, escolha a opção **9 - Remover ambiente**, ou execute:

```bash
docker compose down --rmi local --volumes --remove-orphans
```
