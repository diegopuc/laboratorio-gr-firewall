"""Aplicação Web ChatLab — Firewall Manager (Flask + APIs reais do Linux)."""

from __future__ import annotations

import logging
import json
import os
import ipaddress
import subprocess
import urllib.request
import urllib.error
from collections import deque
from datetime import datetime
from typing import Any

from flask import Flask, jsonify, render_template, request, send_file

from services.capture_service import CaptureService, CaptureValidationError
from services.diagnostics_service import DiagnosticsError, DiagnosticsService
from services.firewall_service import (
    FirewallService,
    FirewallValidationError,
    format_educational_command,
    validate_rule_spec,
)
from services.network_service import NetworkService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("chatlab.firewall.app")

app = Flask(__name__)

CLIENT_SUBNET = os.environ.get("CLIENT_SUBNET", "172.28.10.0/24")
SERVER_SUBNET = os.environ.get("SERVER_SUBNET", "172.28.20.0/24")
CLIENTE01_IP = os.environ.get("CLIENTE01_IP", "172.28.10.10")
CLIENTE02_IP = os.environ.get("CLIENTE02_IP", "172.28.10.11")
CLIENTE03_IP = os.environ.get("CLIENTE03_IP", "172.28.10.12")
FIREWALL_CLIENT_IP = os.environ.get("FIREWALL_CLIENT_IP", "172.28.10.254")
FIREWALL_SERVER_IP = os.environ.get("FIREWALL_SERVER_IP", "172.28.20.254")
SERVIDOR_IP = os.environ.get("SERVIDOR_IP", "172.28.20.10")
CHAT_TCP_PORT = int(os.environ.get("CHAT_TCP_PORT", "5000"))
DIAG_UDP_PORT = int(os.environ.get("DIAG_UDP_PORT", "5001"))
DIAG_HTTP_PORT = int(os.environ.get("DIAG_HTTP_PORT", "8090"))
WEB_PORT = int(os.environ.get("WEB_PORT", "8080"))
DIAG_TOKEN = os.environ.get("CHATLAB_INTERNAL_TOKEN", "chatlab-internal-diag-token")
DRY_RUN = os.environ.get("CHATLAB_FIREWALL_DRY_RUN", "0") == "1"

DEVICES_CONFIG = [
    {"id": "cliente01", "name": "Cliente 01", "role": "client", "ip": CLIENTE01_IP},
    {"id": "cliente02", "name": "Cliente 02", "role": "client", "ip": CLIENTE02_IP},
    {"id": "cliente03", "name": "Cliente 03", "role": "client", "ip": CLIENTE03_IP},
    {
        "id": "firewall",
        "name": "Firewall Linux",
        "role": "firewall",
        "ip": FIREWALL_CLIENT_IP,
        "server_side_ip": FIREWALL_SERVER_IP,
    },
    {"id": "servidor", "name": "Servidor de Chat", "role": "server", "ip": SERVIDOR_IP},
]

if os.environ.get("CHATLAB_CLIENT_COUNT"):
    count = max(1, min(64, int(os.environ["CHATLAB_CLIENT_COUNT"])))
    first_ip = ipaddress.ip_address(os.environ.get("CHATLAB_CLIENT_FIRST_IP", "172.28.10.10"))
    DEVICES_CONFIG = [
        {"id": f"cliente{i:02d}", "name": f"Cliente {i:02d}", "role": "client", "ip": str(first_ip + i - 1)}
        for i in range(1, count + 1)
    ] + [device for device in DEVICES_CONFIG if device["role"] != "client"]

AUDIT_EVENTS = deque(maxlen=300)

@app.after_request
def record_changes(response):
    if request.method in {"POST", "PUT", "DELETE"} and request.path.startswith("/api/"):
        AUDIT_EVENTS.append({"time": datetime.now().isoformat(timespec="seconds"), "method": request.method,
                             "path": request.path, "status": response.status_code})
    return response

@app.get("/api/events")
def events():
    result = subprocess.run(["dmesg", "--color=never"], capture_output=True, text=True, timeout=5)
    kernel = [line for line in result.stdout.splitlines() if "CHATLAB-" in line][-100:]
    return jsonify(events=list(reversed(AUDIT_EVENTS)), kernel=kernel,
                   kernel_error=result.stderr.strip() if result.returncode else "")

@app.get("/api/chat-events")
def chat_events():
    try:
        req = urllib.request.Request(f"http://{SERVIDOR_IP}:{DIAG_HTTP_PORT}/chat-events",
                                     headers={"X-ChatLab-Token": DIAG_TOKEN})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=4) as response:
            return jsonify(json.load(response))
    except (OSError, urllib.error.URLError, ValueError) as exc:
        return jsonify(error=f"Não foi possível consultar eventos do servidor: {exc}"), 503

@app.route("/api/nat", methods=["GET", "POST"])
def nat_experiment():
    # SNAT limitado às duas redes do laboratório; não altera o firewall do host.
    rule = ["-s", CLIENT_SUBNET, "-d", SERVER_SUBNET, "-j", "SNAT", "--to-source", FIREWALL_SERVER_IP]
    base = ["iptables", "-w", "-t", "nat"]
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        if not isinstance(data.get("enabled"), bool):
            return jsonify(error="Informe enabled como verdadeiro ou falso."), 400
        exists = subprocess.run(base + ["-C", "POSTROUTING", *rule], capture_output=True).returncode == 0
        if data["enabled"] != exists:
            op = "-A" if data["enabled"] else "-D"
            result = subprocess.run(base + [op, "POSTROUTING", *rule], capture_output=True, text=True, timeout=5)
            if result.returncode:
                return jsonify(error=result.stderr), 500
    exists = subprocess.run(base + ["-C", "POSTROUTING", *rule], capture_output=True).returncode == 0
    output = subprocess.run(base + ["-L", "POSTROUTING", "-n", "-v", "-x"], capture_output=True, text=True, timeout=5)
    ct = subprocess.run(["conntrack", "-L", "-p", "tcp"], capture_output=True, text=True, timeout=5)
    return jsonify(enabled=exists, command=" ".join(base + ["-A", "POSTROUTING", *rule]), rules=output.stdout,
                   connections=ct.stdout[-30000:], error=ct.stderr if ct.returncode else "")

EXPERIMENTS_GUIDE: list[dict[str, Any]] = [
    {
        "number": 1,
        "title": "Comunicação normal",
        "category": "Arquitetura Cliente-Servidor e Sockets",
        "target_section": "topology",
        "objective": "Compreender o estabelecimento de sessões TCP reais entre sub-redes distintas passando por um gateway/firewall.",
        "procedure": [
            "Abra as interfaces Web do Cliente 01, Cliente 02 e Cliente 03 e conecte os três à sala.",
            "Envie mensagens públicas para 'Todos' e mensagens privadas selecionando um participante específico.",
            "Expanda o painel 'Informações da Comunicação' nos clientes e consulte as abas 'Conexões' e 'Monitoramento' no Firewall Manager.",
        ],
        "observations": [
            "Endereço IP e porta efêmera de origem utilizados por cada container cliente.",
            "Endereço IP e porta de destino do servidor de bate-papo.",
            "Evolução dos contadores de pacotes e bytes nas regras iniciais da cadeia FORWARD.",
            "Diferença entre o alcance das mensagens públicas e privadas nos três clientes.",
        ],
    },
    {
        "number": 2,
        "title": "Bloqueio por endereço IP",
        "category": "Filtragem na Camada de Rede (IP)",
        "target_section": "rules",
        "objective": "Avaliar a seletividade da filtragem por endereço IPv4 de origem na cadeia FORWARD.",
        "procedure": [
            "Com os três clientes conectados, acesse 'Regras de Firewall'.",
            f"Cadastre uma regra no topo da cadeia FORWARD com origem {CLIENTE02_IP} (Cliente 02), destino {SERVIDOR_IP} e ação DROP.",
            "Envie mensagens a partir do Cliente 01, Cliente 02 e Cliente 03.",
        ],
        "observations": [
            "Continuidade da troca de mensagens entre Cliente 01 e Cliente 03.",
            "Estado apresentado na interface do Cliente 02 ao tentar enviar mensagens.",
            "Incremento específico do contador de pacotes da regra aplicada ao IP do Cliente 02.",
        ],
    },
    {
        "number": 3,
        "title": "Bloqueio por porta",
        "category": "Filtragem na Camada de Transporte",
        "target_section": "rules",
        "objective": "Analisar o bloqueio seletivo de um serviço de aplicação específico por meio da porta TCP.",
        "procedure": [
            "Restaure a configuração inicial do firewall.",
            f"Crie uma regra na cadeia FORWARD bloqueando o protocolo TCP com porta de destino {CHAT_TCP_PORT} (DROP).",
            "Verifique o comportamento do bate-papo nos clientes.",
            f"Acesse 'Ferramentas de Diagnóstico' e execute testes de Ping (ICMP) e de comunicação UDP na porta {DIAG_UDP_PORT} a partir de um cliente para o servidor.",
        ],
        "observations": [
            f"Disponibilidade do serviço TCP na porta {CHAT_TCP_PORT} comparada aos demais protocolos.",
            f"Resultado obtido nos testes ICMP e UDP ({DIAG_UDP_PORT}) enquanto a porta TCP {CHAT_TCP_PORT} está filtrada.",
        ],
    },
    {
        "number": 4,
        "title": "DROP e REJECT",
        "category": "Políticas de Descarte Silencioso vs Rejeição Explícita",
        "target_section": "rules",
        "objective": "Comparar experimentalmente os efeitos temporais e de sinalização de rede entre as ações DROP e REJECT.",
        "procedure": [
            "Desconecte um cliente (ex.: Cliente 01) e restaure a configuração inicial.",
            f"Adicione no topo da cadeia FORWARD uma regra com origem {CLIENTE01_IP}, destino {SERVIDOR_IP}, protocolo TCP, porta {CHAT_TCP_PORT} e ação DROP.",
            "Tente conectar o Cliente 01 (ou execute o Teste TCP em Diagnóstico) e observe o tempo decorrido e a mensagem registrada.",
            "Edite ou substitua a regra alterando a ação para REJECT com modalidade 'tcp-reset'.",
            "Realize uma nova tentativa de conexão a partir do Cliente 01 e compare os resultados.",
        ],
        "observations": [
            "Tempo necessário para o cliente identificar a falha em cada abordagem.",
            "Diferença no retorno observado pelo socket TCP em cada tentativa.",
            "Pacotes de controle observados caso a ferramenta de Captura de Pacotes esteja ativa.",
        ],
    },
    {
        "number": 5,
        "title": "ICMP e TCP",
        "category": "Conectividade IP vs Disponibilidade de Aplicação",
        "target_section": "diagnostics",
        "objective": "Distinguir conectividade em nível de rede (ICMP/IP) de disponibilidade efetiva de um serviço na camada de aplicação/transporte.",
        "procedure": [
            "Restaure a configuração inicial do firewall.",
            f"Mantenha o protocolo ICMP permitido e crie uma regra bloqueando somente TCP na porta {CHAT_TCP_PORT} na cadeia FORWARD.",
            "Em 'Ferramentas de Diagnóstico', execute Ping a partir do Cliente 01 para o Servidor.",
            "Em seguida, tente conectar ou enviar mensagens pelo bate-papo no Cliente 01.",
        ],
        "observations": [
            "Resultado e tempo de resposta do comando ping entre Cliente 01 e Servidor.",
            "Estado da conexão do bate-papo no mesmo instante.",
            "Implicações práticas ao diagnosticar falhas de serviços utilizando apenas ping.",
        ],
    },
    {
        "number": 6,
        "title": "Ordem das regras",
        "category": "Processamento Sequencial (First-Match)",
        "target_section": "rules",
        "objective": "Verificar o impacto da ordem de avaliação das regras dentro de uma cadeia do iptables.",
        "procedure": [
            "Restaure a configuração inicial.",
            f"Crie uma regra explícita permitindo (ACCEPT) a comunicação TCP do Cliente 03 ({CLIENTE03_IP}) para {SERVIDOR_IP}:{CHAT_TCP_PORT}.",
            "Crie outra regra bloqueando (DROP) exatamente a mesma comunicação.",
            "Utilize os controles de ordenação para alternar qual das duas regras ocupa a posição superior e teste a comunicação em cada cenário.",
        ],
        "observations": [
            "Qual das duas regras recebe incremento de pacotes em cada ordenação.",
            "Comportamento da regra posicionada abaixo quando outra regra idêntica já foi acionada acima.",
        ],
    },
    {
        "number": 7,
        "title": "Conexões estabelecidas",
        "category": "Gerenciamento de Estado TCP e Heartbeat",
        "target_section": "connections",
        "objective": "Observar o efeito de uma regra de bloqueio inserida sobre uma conexão TCP já estabelecida e o papel do heartbeat da aplicação.",
        "procedure": [
            "Restaure a configuração inicial e conecte o Cliente 02 à sala, enviando algumas mensagens.",
            "Verifique a sessão registrada como ESTABLISHED na seção 'Conexões'.",
            f"Sem desconectar o Cliente 02, insira no topo da cadeia FORWARD uma regra DROP para a origem {CLIENTE02_IP}.",
            "Acompanhe a evolução do estado na interface do Cliente 02, o último heartbeat confirmado, a tabela de conexões e os contadores da regra.",
            "Por fim, exclua ou desabilite a regra de bloqueio e observe se a comunicação é retomada automaticamente ou se uma reconexão é necessária.",
        ],
        "observations": [
            "Diferença entre o estado do socket/conntrack (ESTABLISHED) e a efetiva entrega de mensagens.",
            "Transições de estado na interface do cliente ('Aguardando resposta', 'Comunicação indisponível').",
            "Comportamento das retransmissões TCP e da sessão ao remover o bloqueio.",
        ],
    },
    {
        "number": 8,
        "title": "TCP e UDP",
        "category": "Comparação entre Protocolos de Transporte",
        "target_section": "diagnostics",
        "objective": "Comparar testes de comunicação orientada a conexão (TCP) e não orientada a conexão (UDP) sob filtragem seletiva.",
        "procedure": [
            "Restaure a configuração inicial do firewall.",
            f"Em 'Ferramentas de Diagnóstico', teste a conexão TCP na porta {CHAT_TCP_PORT} e a comunicação UDP na porta {DIAG_UDP_PORT} a partir do Cliente 01 para o Servidor.",
            "Adicione uma regra bloqueando somente o protocolo TCP na cadeia FORWARD.",
            "Repita ambos os testes (TCP 5000 e UDP 5001) e registre os resultados.",
        ],
        "observations": [
            "Independência entre os filtros de protocolo TCP e UDP no netfilter.",
            "Diferenças na forma como falhas de entrega são percebidas em TCP e em UDP.",
        ],
    },
    {
        "number": 9,
        "title": "Captura de pacotes",
        "category": "Inspeção de Tráfego e Flags TCP",
        "target_section": "capture",
        "objective": "Analisar pacotes reais nas duas interfaces do firewall antes e depois da filtragem na cadeia FORWARD.",
        "procedure": [
            "Restaure a configuração inicial e acesse 'Captura de Pacotes'.",
            "Selecione o modo 'Comparar interfaces (entrada vs saída)', protocolo TCP, porta 5000 e inicie a captura.",
            "Conecte um cliente ou envie mensagens pelo bate-papo e observe os pacotes capturados nas duas interfaces.",
            "Aplique uma regra DROP na cadeia FORWARD para esse cliente, inicie uma nova captura comparativa e tente enviar mensagens.",
            "Exporte o arquivo PCAP caso deseje inspecionar os quadros detalhadamente no Wireshark.",
        ],
        "observations": [
            "Endereços IP, portas e flags TCP ([S], [S.], [P.], [.], [R], [F.]) observados.",
            "Presença dos pacotes na interface da rede dos clientes vs ausência na interface da rede do servidor quando a regra DROP está ativa.",
        ],
    },
    {
        "number": 10,
        "title": "Gerenciamento de redes (FCAPS)",
        "category": "Modelo Funcional ISO FCAPS",
        "target_section": "overview",
        "objective": "Correlacionar os mecanismos operacionais experimentados no laboratório às cinco áreas funcionais da gerência de redes (FCAPS).",
        "procedure": [
            "Percorra as seções Visão Geral, Topologia, Dispositivos, Regras, Conexões, Monitoramento, Captura e Diagnóstico.",
            "Identifique quais recursos atendem ao Gerenciamento de Falhas (Fault), Configuração (Configuration), Contabilização (Accounting), Desempenho (Performance) e Segurança (Security).",
            "Registre exemplos concretos observados durante os experimentos anteriores para cada uma das cinco dimensões.",
        ],
        "observations": [
            "Indicadores quantitativos (contadores de bytes/pacotes, RTT de aplicação, taxas por intervalo).",
            "Mecanismos de detecção e isolamento de falhas (heartbeat, ping, testes TCP/UDP, captura comparativa).",
            "Controles de configuração e segurança (regras iptables, isolamento entre sub-redes, restauração de baseline).",
        ],
    },
]

firewall_service = FirewallService(
    client_subnet=CLIENT_SUBNET,
    server_subnet=SERVER_SUBNET,
    web_port=WEB_PORT,
    diag_port=DIAG_HTTP_PORT,
    dry_run=DRY_RUN,
)
network_service = NetworkService(
    devices_config=DEVICES_CONFIG,
    client_subnet=CLIENT_SUBNET,
    server_subnet=SERVER_SUBNET,
    firewall_client_ip=FIREWALL_CLIENT_IP,
    firewall_server_ip=FIREWALL_SERVER_IP,
    diag_port=DIAG_HTTP_PORT,
    diag_token=DIAG_TOKEN,
)
capture_service = CaptureService()
diagnostics_service = DiagnosticsService(
    devices_config=DEVICES_CONFIG,
    firewall_service=firewall_service,
    network_service=network_service,
    diag_port=DIAG_HTTP_PORT,
    diag_token=DIAG_TOKEN,
)

try:
    firewall_service.initialize_default_firewall()
except Exception as exc:
    logger.error("Erro ao inicializar regras padrão do firewall: %s", exc)


@app.get("/")
def index() -> str:
    return render_template(
        "index.html",
        config={
            "client_subnet": CLIENT_SUBNET,
            "server_subnet": SERVER_SUBNET,
            "cliente01_ip": CLIENTE01_IP,
            "cliente02_ip": CLIENTE02_IP,
            "cliente03_ip": CLIENTE03_IP,
            "firewall_client_ip": FIREWALL_CLIENT_IP,
            "firewall_server_ip": FIREWALL_SERVER_IP,
            "servidor_ip": SERVIDOR_IP,
            "chat_tcp_port": CHAT_TCP_PORT,
            "diag_udp_port": DIAG_UDP_PORT,
            "devices": DEVICES_CONFIG,
            "public_ip": os.environ.get("CHATLAB_PUBLIC_IP", ""),
            "public_port_base": int(os.environ.get("CHATLAB_PUBLIC_PORT_BASE", "0")),
        },
        experiments=EXPERIMENTS_GUIDE,
    )


@app.get("/api/health")
def api_health() -> Any:
    return jsonify(
        {
            "status": "ok",
            "service": "firewall",
            "ip_forward": network_service.get_ip_forward_status(),
            "rules_count": len(firewall_service.list_rules()),
        }
    )


@app.get("/api/overview")
def api_overview() -> Any:
    metrics = firewall_service.get_consolidated_metrics()
    conns = network_service.get_conntrack_entries()
    ifaces = network_service.get_firewall_interfaces()
    ip_fwd = network_service.get_ip_forward_status()
    return jsonify(
        {
            "metrics": metrics,
            "connections_total": conns["total"],
            "established_tcp_count": conns["established_tcp_count"],
            "attempt_tcp_count": conns["attempt_tcp_count"],
            "ip_forward": ip_fwd,
            "interfaces": ifaces,
        }
    )


@app.get("/api/topology")
def api_topology() -> Any:
    verify = request.args.get("verify", "0").lower() in {"1", "true", "yes"}
    data = network_service.get_topology(verify_now=verify, chat_port=CHAT_TCP_PORT)
    return jsonify(data)


@app.post("/api/topology/verify")
def api_topology_verify() -> Any:
    data = network_service.get_topology(verify_now=True, chat_port=CHAT_TCP_PORT)
    return jsonify(data)


@app.get("/api/devices")
def api_devices() -> Any:
    return jsonify({"devices": network_service.list_devices()})


@app.get("/api/rules")
def api_list_rules() -> Any:
    return jsonify(
        {
            "rules": firewall_service.list_rules(),
            "metrics": firewall_service.get_consolidated_metrics(),
            "interfaces": [i["name"] for i in network_service.get_firewall_interfaces()],
        }
    )


@app.post("/api/rules/preview")
def api_preview_rule() -> Any:
    body = request.get_json(silent=True) or {}
    try:
        spec = validate_rule_spec(body)
        cmd = format_educational_command(spec, order=1)
        return jsonify({"ok": True, "iptables_command": cmd, "spec": spec})
    except FirewallValidationError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.post("/api/rules")
def api_create_rule() -> Any:
    body = request.get_json(silent=True) or {}
    try:
        created = firewall_service.create_rule(body)
        return jsonify(
            {
                "ok": True,
                "message": "Regra aplicada com sucesso ao iptables.",
                "rule": created,
                "rules": firewall_service.list_rules(),
            }
        ), 201
    except FirewallValidationError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.put("/api/rules/<rule_id>")
def api_update_rule(rule_id: str) -> Any:
    body = request.get_json(silent=True) or {}
    try:
        updated = firewall_service.update_rule(rule_id, body)
        return jsonify(
            {
                "ok": True,
                "message": "Regra atualizada com sucesso.",
                "rule": updated,
                "rules": firewall_service.list_rules(),
            }
        )
    except KeyError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except FirewallValidationError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.delete("/api/rules/<rule_id>")
def api_delete_rule(rule_id: str) -> Any:
    try:
        rules = firewall_service.delete_rule(rule_id)
        return jsonify(
            {
                "ok": True,
                "message": "Regra removida do iptables.",
                "rules": rules,
            }
        )
    except KeyError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.post("/api/rules/<rule_id>/toggle")
def api_toggle_rule(rule_id: str) -> Any:
    body = request.get_json(silent=True) or {}
    enabled = bool(body.get("enabled", True))
    try:
        rule = firewall_service.set_rule_enabled(rule_id, enabled=enabled)
        state_word = "habilitada" if enabled else "desabilitada"
        return jsonify(
            {
                "ok": True,
                "message": f"Regra {state_word} com sucesso.",
                "rule": rule,
                "rules": firewall_service.list_rules(),
            }
        )
    except KeyError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@app.post("/api/rules/<rule_id>/move")
@app.post("/api/rules/<rule_id>/reorder")
def api_move_rule(rule_id: str) -> Any:
    body = request.get_json(silent=True) or {}
    try:
        rules = firewall_service.move_rule(
            rule_id,
            direction=body.get("direction"),
            new_order=body.get("new_order"),
        )
        return jsonify(
            {
                "ok": True,
                "message": "Ordem das regras atualizada no iptables.",
                "rules": rules,
            }
        )
    except KeyError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except FirewallValidationError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.post("/api/rules/zero-counters")
def api_zero_counters() -> Any:
    rules = firewall_service.zero_counters()
    return jsonify(
        {
            "ok": True,
            "message": "Contadores de pacotes e bytes zerados no iptables.",
            "rules": rules,
        }
    )


@app.post("/api/rules/reset")
@app.post("/api/rules/restore")
def api_reset_rules() -> Any:
    rules = firewall_service.initialize_default_firewall()
    return jsonify(
        {
            "ok": True,
            "message": "Configuração inicial restaurada com sucesso.",
            "rules": rules,
        }
    )


@app.get("/api/connections")
def api_connections() -> Any:
    include_mgmt = request.args.get("all", "0") == "1"
    return jsonify(network_service.get_conntrack_entries(include_management=include_mgmt))


@app.get("/api/monitoring")
def api_monitoring() -> Any:
    return jsonify(
        {
            "metrics": firewall_service.get_consolidated_metrics(),
            "rules": firewall_service.list_rules(),
            "interfaces": network_service.get_firewall_interfaces(),
        }
    )


@app.post("/api/captures/start")
def api_capture_start() -> Any:
    body = request.get_json(silent=True) or {}
    try:
        ifaces = network_service.get_firewall_interfaces()
        status = capture_service.start_capture(body, interfaces_info=ifaces)
        return jsonify({"ok": True, "capture": status})
    except CaptureValidationError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.post("/api/captures/stop")
def api_capture_stop() -> Any:
    body = request.get_json(silent=True) or {}
    status = capture_service.stop_capture(body.get("capture_id"))
    return jsonify({"ok": True, "capture": status or {"has_capture": False, "running": False}})


@app.get("/api/captures/status")
def api_capture_status() -> Any:
    cid = request.args.get("capture_id")
    return jsonify(capture_service.get_capture_status(cid))


@app.get("/api/captures/<capture_id>/pcap")
def api_capture_download_pcap(capture_id: str) -> Any:
    ifname = request.args.get("iface")
    pcap_path = capture_service.get_pcap_path(capture_id, ifname=ifname)
    if pcap_path is None or not pcap_path.exists():
        return jsonify({"ok": False, "error": "Arquivo PCAP não encontrado ou captura vazia."}), 404
    return send_file(
        pcap_path,
        mimetype="application/vnd.tcpdump.pcap",
        as_attachment=True,
        download_name=pcap_path.name,
    )


@app.post("/api/diagnostics/run")
def api_diagnostics_run() -> Any:
    body = request.get_json(silent=True) or {}
    try:
        res = diagnostics_service.run_diagnostic(body)
        return jsonify({"ok": True, "result": res})
    except DiagnosticsError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 502


@app.get("/api/experiments")
def api_experiments() -> Any:
        return jsonify({"experiments": EXPERIMENTS_GUIDE})


@app.get("/api/settings")
def api_settings() -> Any:
    return jsonify(
        {
            "ip_forward": network_service.get_ip_forward_status(),
            "client_subnet": CLIENT_SUBNET,
            "server_subnet": SERVER_SUBNET,
            "devices": DEVICES_CONFIG,
            "chat_tcp_port": CHAT_TCP_PORT,
            "diag_udp_port": DIAG_UDP_PORT,
            "interfaces": network_service.get_firewall_interfaces(),
            "routes": network_service.get_firewall_routes(),
            "raw_iptables": firewall_service.raw_iptables_dump(),
        }
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=WEB_PORT, threaded=True)
