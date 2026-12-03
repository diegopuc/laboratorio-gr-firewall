# ChatLab — Laboratório de Redes, Sockets e Firewall

## 1. Contexto do projeto

Desenvolver uma aplicação educacional para utilização em aulas práticas da disciplina de Gerência de Redes do curso de Ciência da Computação.

O projeto deverá consistir em um ambiente de comunicação em rede, inspirado nas antigas salas de bate-papo do UOL, utilizando sockets TCP reais e um firewall Linux responsável pelo encaminhamento e pela filtragem dos pacotes.

O objetivo não é desenvolver uma rede social comercial, mas proporcionar um ambiente de experimentação no qual os alunos possam compreender o funcionamento da comunicação em rede e observar os efeitos da aplicação de regras de firewall.

Todo o ambiente deverá funcionar localmente utilizando Docker e Docker Compose, sem depender de serviços externos durante sua execução.

## 2. Objetivos educacionais

O laboratório deverá permitir a experimentação dos seguintes conceitos:

- Comunicação cliente-servidor.
- Programação utilizando sockets.
- Protocolos TCP, UDP e ICMP.
- Endereçamento IPv4.
- Portas de comunicação.
- Redes e sub-redes.
- Encaminhamento de pacotes.
- Gateway.
- Firewall.
- Filtragem por endereço IP de origem e destino.
- Filtragem por protocolo e porta.
- Cadeias INPUT, OUTPUT e FORWARD.
- Diferenças entre ACCEPT, DROP e REJECT.
- Ordem de processamento das regras.
- Conexões TCP estabelecidas.
- Monitoramento de tráfego.
- Captura e análise de pacotes.
- Gerenciamento de falhas, configuração, desempenho e segurança.

## 3. Requisitos obrigatórios de infraestrutura

Utilizar Docker Compose para criar cinco containers principais:

| Container | Endereço IP | Responsabilidade |
|---|---|---|
| cliente01 | 172.28.10.10 | Cliente de bate-papo |
| cliente02 | 172.28.10.11 | Cliente de bate-papo |
| cliente03 | 172.28.10.12 | Cliente de bate-papo |
| firewall | 172.28.10.254 e 172.28.20.254 | Roteamento e filtragem |
| servidor | 172.28.20.10 | Servidor de bate-papo |

Criar duas redes Docker distintas:

- rede_clientes: 172.28.10.0/24.
- rede_servidor: 172.28.20.0/24.

Os endereços apresentados são valores iniciais e deverão ser configuráveis caso exista conflito com redes Docker ou redes locais já existentes.

A topologia deverá seguir a seguinte organização:

```text
REDE DOS CLIENTES
172.28.10.0/24

Cliente 01 ─────┐
Cliente 02 ─────┼──── Firewall
Cliente 03 ─────┘        │
                         │
                         │
                  Servidor de Chat

REDE DO SERVIDOR
172.28.20.0/24
```

O firewall deverá possuir duas interfaces de rede, estando conectado simultaneamente às duas redes.

Os clientes não deverão estar conectados diretamente à rede do servidor.

O servidor não deverá estar conectado diretamente à rede dos clientes.

Configurar explicitamente as rotas necessárias para que os pacotes destinados à outra sub-rede sejam encaminhados pelo container firewall.

Habilitar o encaminhamento IPv4 no firewall.

Não utilizar o gateway padrão do Docker como caminho alternativo para a comunicação entre clientes e servidor.

Verificar a configuração efetiva das rotas em todos os containers.

Não utilizar network_mode: host.

Não utilizar privileged: true indiscriminadamente. Conceder somente as capacidades necessárias, como NET_ADMIN e NET_RAW, aos containers que efetivamente precisarem delas.

A comunicação entre os clientes e o servidor deverá passar obrigatoriamente pelo firewall.

## 4. Tecnologias

Utilizar preferencialmente:

- Docker.
- Docker Compose.
- Alpine Linux ou Python Slim.
- Python 3.
- Biblioteca socket do Python.
- Flask.
- WebSocket.
- HTML5.
- CSS3.
- JavaScript.
- iptables.
- iproute2.
- tcpdump.
- iputils.
- Pytest.
- Playwright.

Utilizar imagens Docker leves e dependências com versões definidas.

Não utilizar frameworks pesados de frontend, banco de dados, Redis, serviços de autenticação externos ou plataformas de mensageria.

Priorizar simplicidade, estabilidade, facilidade de instalação e utilização em computadores de laboratório.

## 5. Servidor de bate-papo

Implementar um servidor utilizando a biblioteca socket do Python.

O servidor deverá utilizar sockets TCP reais, escutando inicialmente na porta 5000.

Não substituir a comunicação TCP entre containers por requisições HTTP, chamadas REST ou comunicação simulada.

O servidor deverá suportar múltiplos clientes simultaneamente, utilizando threads, asyncio ou outra abordagem adequada.

Implementar um protocolo de aplicação simples, utilizando mensagens JSON delimitadas por quebra de linha.

Considerar corretamente que o TCP é um fluxo de bytes e que uma chamada recv() não corresponde necessariamente a uma mensagem completa.

Exemplo de mensagem:

```json
{
    "type": "message",
    "sender": "Aluno01",
    "recipient": "all",
    "content": "Boa noite, pessoal!",
    "timestamp": "2026-12-02T20:00:00"
}
```

Implementar os seguintes tipos de mensagens:

- join
- leave
- message
- private_message
- users
- heartbeat
- heartbeat_ack
- message_ack
- error

O servidor deverá controlar os usuários conectados e impedir apelidos duplicados dentro da mesma sala.

Implementar mensagens públicas, mensagens privadas, entrada e saída de participantes e atualização da lista de usuários conectados.

As mensagens privadas deverão ser encaminhadas somente aos participantes envolvidos.

Implementar heartbeat em nível de aplicação para identificar situações nas quais a conexão TCP permanece aparentemente estabelecida, mas não existe comunicação efetiva.

Não considerar uma mensagem entregue apenas porque a chamada send() foi executada com sucesso.

Implementar confirmação de recebimento pelo servidor e apresentar corretamente o estado de entrega da mensagem.

Manter os dados em memória. Não utilizar banco de dados.

## 6. Clientes de bate-papo

Implementar três clientes independentes.

Cada cliente deverá possuir:

- Seu próprio container.
- Seu próprio endereço IPv4.
- Sua própria conexão TCP com o servidor.
- Sua própria interface Web.
- Seu próprio estado de conexão.
- Seu próprio histórico local de mensagens.

O navegador não deverá estabelecer diretamente a conexão TCP convencional com o servidor.

Utilizar a seguinte arquitetura:

```text
Navegador
    |
HTTP / WebSocket
    |
Aplicação Python do cliente
    |
Socket TCP
    |
Firewall Linux
    |
Socket TCP
    |
Servidor de bate-papo
```

O WebSocket deverá ser utilizado exclusivamente para a comunicação entre o navegador e a aplicação intermediária do cliente.

A comunicação entre o container cliente e o container servidor deverá utilizar a biblioteca socket do Python.

Não permitir que o navegador acesse diretamente o servidor de bate-papo, contornando o firewall.

## 7. Interface do bate-papo

Desenvolver uma interface inspirada nas antigas salas de bate-papo do UOL, sem utilizar marcas, logotipos ou elementos proprietários.

Utilizar o nome:

ChatLab — Bate-papo em Rede

A interface deverá ser visualmente organizada, moderna, responsiva e simples de utilizar.

Utilizar português do Brasil em todos os textos apresentados aos usuários.

Organizar a interface nas seguintes áreas:

### 7.1. Cabeçalho

Apresentar:

- Nome da aplicação.
- Nome da sala.
- Identificação do container.
- Endereço IP do cliente.
- Endereço IP do servidor.
- Protocolo utilizado.
- Porta de comunicação.
- Estado da conexão.

### 7.2. Área de mensagens

Apresentar:

- Mensagens públicas.
- Mensagens privadas.
- Nome do remetente.
- Horário.
- Notificações de entrada e saída.
- Mensagens de erro.
- Estado de envio e confirmação de recebimento.

Diferenciar visualmente mensagens públicas, privadas e mensagens do sistema.

### 7.3. Participantes

Apresentar uma lista lateral contendo:

- Apelidos dos participantes.
- Quantidade de usuários conectados.
- Indicação dos usuários disponíveis.
- Seleção de destinatário para mensagem privada.

### 7.4. Envio de mensagens

Disponibilizar:

- Campo para digitação.
- Seleção de destinatário.
- Opção Todos.
- Botão Enviar.
- Botão Conectar.
- Botão Desconectar.
- Botão Reconectar.

Permitir envio utilizando a tecla Enter.

### 7.5. Informações técnicas

Criar uma área expansível denominada Informações da Comunicação.

Apresentar:

- IP de origem.
- Porta de origem efetivamente utilizada.
- IP de destino.
- Porta de destino.
- Protocolo.
- Estado da conexão.
- Último heartbeat confirmado.
- Tempo de resposta em nível de aplicação.
- Quantidade de mensagens enviadas.
- Quantidade de mensagens confirmadas.
- Quantidade de mensagens recebidas.

As informações deverão ser obtidas da comunicação efetiva, não de valores fictícios.

### 7.6. Estados de comunicação

Apresentar visualmente os seguintes estados:

- Desconectado.
- Conectando.
- Conectado.
- Aguardando resposta.
- Comunicação indisponível.
- Reconectando.

A interface não deverá afirmar que o firewall bloqueou a comunicação apenas porque ocorreu um timeout. O cliente pode identificar a indisponibilidade, mas a confirmação da causa deverá ser realizada por meio das informações do firewall.

## 8. Firewall Linux

Implementar um firewall real utilizando iptables dentro de um container Linux.

Não implementar um firewall simulado por condicionais em Python ou JavaScript.

As regras deverão ser aplicadas efetivamente ao subsistema de filtragem de pacotes do Linux.

A cadeia FORWARD deverá ser utilizada para controlar a comunicação entre os clientes e o servidor.

As cadeias INPUT e OUTPUT também deverão ser apresentadas para fins educacionais.

A interface de gerenciamento deverá deixar claro qual cadeia está sendo utilizada.

As regras de experimentação não deverão interromper o acesso administrativo à interface Web do firewall.

Criar cadeias específicas para o laboratório, quando necessário, evitando alterações indiscriminadas nas regras do sistema.

Implementar inicialmente:

- ACCEPT.
- DROP.
- REJECT.
- LOG.

Explicar na interface que LOG registra informações sobre os pacotes, mas não determina sozinho se o pacote será permitido ou bloqueado.

Permitir a filtragem por:

- Endereço IP de origem.
- Endereço IP de destino.
- Sub-rede de origem.
- Sub-rede de destino.
- Protocolo TCP.
- Protocolo UDP.
- Protocolo ICMP.
- Porta de origem.
- Porta de destino.
- Interface de entrada.
- Interface de saída.
- Estado da conexão, quando aplicável.

Implementar regras relacionadas ao acompanhamento de conexões utilizando conntrack, quando necessário.

A ordem das regras deverá permitir que os alunos observem os efeitos da primeira regra aplicável.

Não inserir uma regra genérica ESTABLISHED,RELATED antes das regras experimentais de maneira que impossibilite o bloqueio de conexões já estabelecidas.

O aluno deverá conseguir bloquear um cliente que já esteja conectado ao bate-papo.

Implementar uma configuração inicial funcional, permitindo a comunicação entre todos os clientes e o servidor.

## 9. Interface Web do firewall

Desenvolver uma interface independente denominada:

ChatLab — Firewall Manager

A interface deverá possuir menu lateral e as seguintes seções:

- Visão Geral.
- Topologia.
- Dispositivos.
- Regras de Firewall.
- Conexões.
- Monitoramento.
- Captura de Pacotes.
- Ferramentas de Diagnóstico.
- Experimentos.
- Configurações.

### 9.1. Visão geral

Apresentar indicadores reais:

- Quantidade de regras configuradas.
- Pacotes permitidos.
- Pacotes descartados.
- Pacotes rejeitados.
- Bytes processados.
- Conexões TCP observadas.
- Estado do encaminhamento IPv4.
- Estado das interfaces de rede.

Os valores deverão ser obtidos das ferramentas do sistema operacional.

Não utilizar dados aleatórios ou simulados.

### 9.2. Topologia

Apresentar um diagrama visual da infraestrutura.

Exibir os três clientes, o firewall, o servidor, as duas redes e os respectivos endereços IP.

Representar visualmente as interfaces do firewall.

Indicar o estado observado da comunicação entre cada cliente e o servidor.

Diferenciar:

- Comunicação confirmada.
- Comunicação indisponível.
- Estado ainda não verificado.

Não inferir o estado da comunicação apenas pela existência de uma regra.

Utilizar testes efetivos de conectividade e informações do sistema.

### 9.3. Dispositivos

Apresentar:

- Nome do dispositivo.
- Endereço IP.
- Rede.
- Interfaces.
- Gateway ou rota utilizada para alcançar a outra sub-rede.
- Estado observado da conectividade.

Permitir consultar as informações técnicas dos containers.

Não disponibilizar o socket Docker para a aplicação Web.

Utilizar mecanismos internos e restritos para obter as informações necessárias.

### 9.4. Regras de firewall

Criar uma tabela contendo:

| Ordem | Cadeia | Origem | Destino | Protocolo | Porta | Ação | Pacotes | Bytes |
|---|---|---|---|---|---|---|---|---|

Disponibilizar funcionalidades para:

- Criar regras.
- Editar regras.
- Excluir regras.
- Habilitar regras.
- Desabilitar regras.
- Alterar a ordem.
- Zerar contadores.
- Restaurar a configuração inicial.

Ao cadastrar uma regra, apresentar o comando iptables correspondente.

Exemplo:

```bash
iptables -I FORWARD 1 \
  -s 172.28.10.11 \
  -d 172.28.20.10 \
  -p tcp \
  --dport 5000 \
  -j DROP
```

A interface deverá executar comandos equivalentes de maneira segura, utilizando argumentos estruturados, sem concatenação de entradas em comandos de shell.

Validar endereços IP, protocolos, portas, interfaces e ações.

Não permitir a execução arbitrária de comandos pelo usuário.

Apresentar mensagens claras de sucesso e erro.

As alterações deverão produzir efeitos reais na comunicação.

### 9.5. Conexões

Apresentar informações obtidas de conntrack ou mecanismos equivalentes:

- IP de origem.
- Porta de origem.
- IP de destino.
- Porta de destino.
- Protocolo.
- Estado observado da conexão.
- Tempo restante, quando disponível.

Diferenciar conexões TCP estabelecidas de tentativas de conexão.

Explicar que uma conexão registrada como estabelecida não garante que a aplicação esteja conseguindo trocar mensagens naquele momento.

### 9.6. Monitoramento

Apresentar os contadores reais das regras do firewall.

Permitir atualização periódica.

Disponibilizar gráficos simples de:

- Pacotes processados.
- Bytes processados.
- Pacotes permitidos.
- Pacotes bloqueados.

Identificar claramente se o valor representa um contador acumulado ou uma taxa calculada por intervalo.

Evitar contabilizar o mesmo pacote mais de uma vez ao consolidar indicadores.

### 9.7. Captura de pacotes

Integrar a ferramenta tcpdump.

Permitir selecionar:

- Interface de rede.
- Endereço IP.
- Protocolo.
- Porta.
- Quantidade máxima de pacotes.
- Duração máxima da captura.

Apresentar informações como:

- Horário.
- IP de origem.
- Porta de origem.
- IP de destino.
- Porta de destino.
- Protocolo.
- Flags TCP.
- Tamanho do pacote.

Permitir iniciar e interromper uma captura.

Limitar o consumo de recursos e a duração das capturas.

Permitir exportar capturas em formato PCAP para análise posterior no Wireshark.

A captura deverá ocorrer efetivamente nas interfaces do firewall.

Permitir comparar os pacotes observados na interface de entrada com os pacotes observados na interface de saída.

### 9.8. Ferramentas de diagnóstico

Disponibilizar ferramentas para:

- Ping.
- Teste de conexão TCP.
- Teste de comunicação UDP.
- Consulta de interfaces.
- Consulta de rotas.
- Consulta das regras.
- Consulta dos contadores.

Permitir selecionar o dispositivo de origem e o dispositivo de destino.

O teste deverá ser executado a partir do dispositivo selecionado, não apenas a partir do firewall.

Implementar mecanismos restritos de diagnóstico nos clientes e no servidor, sem disponibilizar execução arbitrária de comandos.

Criar um pequeno serviço UDP de teste no servidor, utilizando inicialmente a porta 5001, para permitir experimentos com esse protocolo.

O serviço UDP não deverá substituir o servidor TCP do bate-papo.

## 10. Experimentos educacionais

Criar uma seção denominada Experimentos, contendo atividades práticas guiadas.

Não apresentar automaticamente as respostas conceituais das atividades.

Cada experimento deverá apresentar objetivo, procedimento e informações que deverão ser observadas.

### Experimento 1 — Comunicação normal

Conectar os três clientes.

Enviar mensagens públicas e privadas.

Observar os endereços IP, as portas e o protocolo utilizado.

### Experimento 2 — Bloqueio por endereço IP

Bloquear somente o Cliente 02.

Verificar se os demais clientes continuam conversando.

Analisar os contadores da regra.

### Experimento 3 — Bloqueio por porta

Bloquear a porta TCP 5000.

Verificar o comportamento do bate-papo.

Testar outros protocolos e serviços.

### Experimento 4 — DROP e REJECT

Aplicar uma regra DROP.

Realizar uma nova tentativa de conexão.

Registrar o comportamento observado.

Substituir a regra por REJECT.

Realizar uma nova tentativa de conexão.

Comparar os resultados.

Para TCP, utilizar tcp-reset como modalidade de rejeição quando adequado ao experimento.

### Experimento 5 — ICMP e TCP

Permitir ICMP e bloquear TCP na porta 5000.

Executar ping a partir de um cliente.

Tentar utilizar o bate-papo.

Analisar a diferença entre conectividade IP e disponibilidade de uma aplicação.

### Experimento 6 — Ordem das regras

Criar uma regra permitindo a comunicação de determinado cliente.

Criar uma regra bloqueando a mesma comunicação.

Alterar a ordem das regras.

Observar o comportamento.

### Experimento 7 — Conexões estabelecidas

Estabelecer uma conexão com o servidor.

Enviar mensagens normalmente.

Adicionar uma regra de bloqueio sem desconectar o cliente.

Observar o comportamento do socket, do heartbeat e dos contadores do firewall.

Remover a regra e verificar se a comunicação é retomada ou se uma reconexão é necessária.

### Experimento 8 — TCP e UDP

Testar a comunicação TCP na porta 5000.

Testar a comunicação UDP na porta 5001.

Bloquear somente TCP.

Verificar o comportamento dos dois protocolos.

### Experimento 9 — Captura de pacotes

Capturar pacotes nas duas interfaces do firewall.

Enviar mensagens pelo bate-papo.

Identificar endereços IP, portas e flags TCP.

Aplicar uma regra de bloqueio.

Comparar os pacotes observados antes e depois do encaminhamento.

### Experimento 10 — Gerenciamento de redes

Relacionar as informações obtidas durante os experimentos às áreas do FCAPS.

Considerar gerenciamento de falhas, configuração, contabilização, desempenho e segurança.

## 11. Organização visual

Utilizar uma identidade visual consistente entre o bate-papo e o painel do firewall.

Priorizar:

- Interface profissional.
- Organização clara.
- Boa legibilidade.
- Navegação simples.
- Contraste adequado.
- Indicadores de estado.
- Tabelas organizadas.
- Diagramas de rede.
- Ícones relacionados a redes e segurança.

Utilizar cores com significado funcional:

- Verde: comunicação confirmada ou ação permitida.
- Vermelho: bloqueio ou falha.
- Amarelo: atenção ou aguardando resposta.
- Azul: informações gerais.
- Cinza: estado desconhecido ou indisponível.

Não utilizar animações excessivas.

Não utilizar bibliotecas, fontes, imagens ou scripts hospedados em CDNs externas. Todos os recursos necessários deverão estar disponíveis localmente.

## 12. Inicialização do ambiente

Criar os seguintes arquivos na raiz do projeto:

- docker-compose.yml
- .env.example
- menu.bat
- menu.ps1
- menu.sh
- README.md

Os menus deverão oferecer:

```text
========================================
 CHATLAB - LABORATORIO DE REDES
========================================

1 - Iniciar laboratorio
2 - Parar laboratorio
3 - Reiniciar laboratorio
4 - Verificar containers
5 - Abrir interfaces no navegador
6 - Visualizar logs
7 - Restaurar configuracao inicial
8 - Executar testes de conectividade
9 - Remover ambiente
0 - Sair
```

O arquivo menu.bat deverá funcionar no Windows e poderá utilizar o PowerShell como implementação interna.

O arquivo menu.sh deverá funcionar no Linux.

Antes de iniciar, verificar:

- Disponibilidade do Docker.
- Disponibilidade do Docker Compose.
- Estado do serviço Docker.
- Conflitos de portas.
- Conflitos de sub-redes.
- Existência dos arquivos necessários.

As portas das interfaces Web deverão ser configuráveis por meio do arquivo .env.

Utilizar inicialmente:

| Interface | Porta local |
|---|---|
| Cliente 01 | 18081 |
| Cliente 02 | 18082 |
| Cliente 03 | 18083 |
| Firewall Manager | 18080 |

Expor as interfaces Web somente em 127.0.0.1.

Não publicar diretamente a porta TCP 5000 ou a porta UDP 5001 do servidor de bate-papo no computador hospedeiro.

Caso alguma porta esteja ocupada, oferecer outra porta disponível ou permitir que o usuário informe a porta desejada.

Após a inicialização, apresentar os endereços efetivamente utilizados.

Exemplo:

```text
Firewall Manager:
http://127.0.0.1:18080

Cliente 01:
http://127.0.0.1:18081

Cliente 02:
http://127.0.0.1:18082

Cliente 03:
http://127.0.0.1:18083
```

Não considerar o ambiente disponível apenas porque os containers foram iniciados.

Implementar healthchecks e aguardar a disponibilidade efetiva dos serviços.

## 13. Estrutura do projeto

Organizar o projeto aproximadamente da seguinte forma:

```text
chatlab/
├── docker-compose.yml
├── .env.example
├── .gitignore
├── README.md
├── menu.bat
├── menu.ps1
├── menu.sh
│
├── cliente/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── entrypoint.sh
│   ├── app.py
│   ├── socket_client.py
│   ├── diagnostics.py
│   ├── templates/
│   └── static/
│
├── servidor/
│   ├── Dockerfile
│   ├── entrypoint.sh
│   ├── server.py
│   ├── protocol.py
│   ├── udp_server.py
│   └── diagnostics.py
│
├── firewall/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── entrypoint.sh
│   ├── app.py
│   ├── services/
│   │   ├── firewall_service.py
│   │   ├── capture_service.py
│   │   ├── network_service.py
│   │   └── diagnostics_service.py
│   ├── templates/
│   └── static/
│
├── scripts/
│   ├── setup.ps1
│   ├── setup.sh
│   ├── reset.sh
│   └── check-network.sh
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── e2e/
│
└── docs/
    ├── arquitetura.md
    ├── protocolo-chat.md
    ├── experimentos.md
    ├── guia-professor.md
    ├── guia-aluno.md
    └── troubleshooting.md
```

Reutilizar a mesma implementação para os três clientes, diferenciando-os por variáveis de ambiente.

Não duplicar desnecessariamente o código-fonte.

## 14. Segurança e isolamento

O laboratório deverá ser restrito ao ambiente local.

Não alterar as regras de firewall do computador hospedeiro.

Não alterar configurações de rede do Windows ou Linux hospedeiro.

Não utilizar o socket Docker dentro dos containers.

Não disponibilizar terminais administrativos irrestritos nas interfaces Web.

Não permitir injeção de comandos.

Validar todas as entradas.

Escapar corretamente as mensagens do bate-papo para evitar XSS.

Limitar o tamanho das mensagens.

Limitar a duração dos testes de conectividade.

Limitar a duração e o tamanho das capturas de pacotes.

Não armazenar credenciais desnecessárias.

Não expor serviços internos à rede externa.

As permissões adicionais necessárias para roteamento, filtragem e captura deverão permanecer restritas aos containers correspondentes.

## 15. Testes obrigatórios

Não finalizar o projeto sem realizar testes.

### 15.1. Testes unitários

Testar:

- Serialização e desserialização das mensagens.
- Delimitação das mensagens TCP.
- Validação de endereços IP.
- Validação de portas.
- Validação das regras.
- Construção segura dos argumentos iptables.
- Controle de usuários.
- Mensagens privadas.
- Heartbeat.
- Confirmação de recebimento.

### 15.2. Testes de integração

Executar efetivamente o ambiente Docker e validar:

| Teste | Resultado esperado |
|---|---|
| Inicialização | Todos os containers disponíveis |
| Comunicação TCP | Clientes conseguem conectar |
| Mensagem pública | Participantes recebem a mensagem |
| Mensagem privada | Somente participantes envolvidos recebem |
| Bloqueio por IP | Somente o cliente selecionado é afetado |
| Bloqueio por porta | Serviço TCP 5000 indisponível |
| DROP | Pacotes descartados e ausência de resposta esperada |
| REJECT | Resposta de rejeição observável |
| ICMP permitido | Ping funciona |
| UDP permitido | Serviço UDP responde |
| Ordem das regras | Comportamento acompanha a primeira regra aplicável |
| Contadores | Valores aumentam conforme o tráfego |
| Captura | Pacotes reais são apresentados |
| Reconexão | Comunicação pode ser restabelecida |
| Restauração | Regras iniciais recuperadas |

### 15.3. Teste obrigatório de isolamento

Comprovar que não existe caminho alternativo entre os clientes e o servidor.

Executar testes de conectividade com o firewall permitindo a comunicação.

Em seguida, aplicar uma política ou regra que bloqueie integralmente o encaminhamento entre as redes.

Comprovar que os clientes não conseguem acessar o servidor.

Verificar que as interfaces Web locais continuam disponíveis.

Restaurar a configuração inicial.

Apresentar evidências das rotas, das interfaces, dos contadores e dos testes executados.

Este é um requisito crítico do projeto.

### 15.4. Testes de interface

Utilizar Playwright para validar:

- Abertura das interfaces.
- Entrada na sala.
- Envio de mensagens.
- Recebimento de mensagens.
- Seleção de destinatário.
- Criação de regras.
- Exclusão de regras.
- Alteração da ordem.
- Bloqueio efetivo da comunicação.
- Atualização dos estados de conexão.
- Restauração da configuração inicial.

Capturar screenshots das principais interfaces funcionando.

Os testes de interface deverão interagir com o backend real.

Não utilizar mocks para substituir o funcionamento do firewall nos testes de integração e ponta a ponta.

## 16. Documentação

Criar um README.md completo, em português do Brasil, contendo:

- Apresentação do projeto.
- Objetivos educacionais.
- Pré-requisitos.
- Arquitetura.
- Topologia de rede.
- Tecnologias.
- Instruções de instalação.
- Inicialização no Windows.
- Inicialização no Linux.
- Endereços de acesso.
- Descrição dos containers.
- Funcionamento dos sockets.
- Funcionamento do firewall.
- Exemplos de regras.
- Experimentos.
- Solução de problemas.
- Procedimento de remoção do ambiente.

Criar um guia específico para o professor contendo os resultados esperados dos experimentos.

Criar um guia para os alunos contendo somente as orientações necessárias para realizar as atividades, sem apresentar antecipadamente as respostas conceituais.

## 17. Processo de desenvolvimento

Organizar o desenvolvimento nas seguintes etapas:

1. Planejamento da arquitetura.
2. Implementação das redes Docker.
3. Configuração do roteamento.
4. Implementação do servidor TCP.
5. Implementação dos clientes.
6. Validação da comunicação.
7. Implementação do firewall.
8. Validação do bloqueio real.
9. Desenvolvimento das interfaces Web.
10. Implementação do monitoramento.
11. Implementação da captura de pacotes.
12. Implementação dos menus de inicialização.
13. Testes unitários.
14. Testes de integração.
15. Testes ponta a ponta.
16. Correção dos problemas identificados.
17. Documentação.
18. Empacotamento final.

Priorizar a validação da infraestrutura e do roteamento antes do desenvolvimento das interfaces gráficas.

Não avançar para o desenvolvimento completo da interface enquanto a comunicação TCP e o bloqueio real pelo firewall não estiverem funcionando.

## 18. Critérios de aceite

O projeto somente deverá ser considerado concluído quando:

- Os cinco containers estiverem funcionando.
- Os três clientes conseguirem conversar.
- As mensagens forem transmitidas por sockets TCP reais.
- A comunicação passar obrigatoriamente pelo firewall.
- O firewall conseguir bloquear individualmente cada cliente.
- O firewall conseguir bloquear conexões já estabelecidas.
- As regras forem aplicadas efetivamente pelo iptables.
- Os contadores corresponderem ao tráfego real.
- As capturas forem realizadas efetivamente pelo tcpdump.
- Os testes TCP, UDP e ICMP estiverem funcionando.
- As interfaces Web estiverem funcionais.
- A configuração inicial puder ser restaurada.
- Os menus de inicialização estiverem disponíveis.
- A documentação estiver completa.
- Os testes de integração e ponta a ponta tiverem sido executados.

Não apresentar funcionalidades simuladas como se fossem reais.

Não declarar que um teste foi aprovado sem executá-lo.

Caso alguma limitação do ambiente impeça a execução de determinado teste, registrar explicitamente a limitação e classificar o teste como não executado.

## 19. Entrega final

Entregar:

- Código-fonte completo.
- Arquivos Docker.
- Scripts de inicialização.
- Interfaces Web.
- Documentação.
- Testes automatizados.
- Relatório de execução dos testes.
- Evidências de funcionamento.
- Screenshots das interfaces.
- Arquivo chatlab.zip contendo o projeto completo.

Apresentar um relatório final contendo:

- Funcionalidades implementadas.
- Decisões arquiteturais.
- Testes executados.
- Testes aprovados.
- Testes reprovados.
- Testes não executados.
- Problemas encontrados.
- Correções realizadas.
- Limitações conhecidas.
- Instruções para execução.

Iniciar agora o desenvolvimento efetivo do projeto no workspace.

Não entregar somente um planejamento, protótipo visual, exemplos isolados de código ou descrição da arquitetura.

Utilizar os recursos de terminal, edição de arquivos e navegador disponíveis no ambiente para implementar, executar, testar e corrigir o projeto.

Priorizar o funcionamento real, a simplicidade de instalação e a confiabilidade do laboratório.