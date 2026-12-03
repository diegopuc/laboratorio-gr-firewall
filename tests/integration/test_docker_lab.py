"""Testes de integracao e isolamento obrigatorio executados contra o ambiente Docker real."""

from __future__ import annotations

import subprocess
import time
from typing import Any

import pytest
import requests

FW_URL = "http://127.0.0.1:18080"
C1_URL = "http://127.0.0.1:18081"
C2_URL = "http://127.0.0.1:18082"
C3_URL = "http://127.0.0.1:18083"


def _reset_lab() -> None:
    requests.post(f"{FW_URL}/api/rules/reset", timeout=5).raise_for_status()
    for url in (C1_URL, C2_URL, C3_URL):
        requests.post(f"{url}/api/disconnect", timeout=5)


@pytest.fixture(autouse=True)
def clean_lab_state() -> Any:
    _reset_lab()
    yield
    _reset_lab()


def _wait_for_history(client_url: str, needle: str, timeout: float = 6.0) -> dict[str, Any] | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        snap = requests.get(f"{client_url}/api/state", timeout=5).json()
        for item in snap.get("history", []):
            if needle in (item.get("content") or ""):
                return item
        time.sleep(0.25)
    return None


def test_01_containers_health_and_initial_connectivity() -> None:
    for url in (FW_URL, C1_URL, C2_URL, C3_URL):
        resp = requests.get(f"{url}/api/health", timeout=5)
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    topo = requests.post(f"{FW_URL}/api/topology/verify", timeout=15).json()
    assert topo["server"]["online"] is True
    assert topo["firewall"]["ip_forward"] is True
    for link in topo["links"]:
        assert link["status"] == "confirmed"


def test_02_tcp_chat_public_and_private_messages_and_acks() -> None:
    assert requests.post(f"{C1_URL}/api/connect", json={"nickname": "Aluno01"}, timeout=6).json()["ok"]
    assert requests.post(f"{C2_URL}/api/connect", json={"nickname": "Aluno02"}, timeout=6).json()["ok"]
    assert requests.post(f"{C3_URL}/api/connect", json={"nickname": "Aluno03"}, timeout=6).json()["ok"]

    pub = requests.post(
        f"{C1_URL}/api/message",
        json={"content": "Mensagem publica integracao", "recipient": "all"},
        timeout=5,
    ).json()
    assert pub["ok"] is True

    assert _wait_for_history(C2_URL, "Mensagem publica integracao") is not None
    assert _wait_for_history(C3_URL, "Mensagem publica integracao") is not None

    # Confirma recebimento no remetente
    deadline = time.time() + 5
    confirmed = False
    while time.time() < deadline:
        c1_state = requests.get(f"{C1_URL}/api/state", timeout=5).json()
        if c1_state["info"]["messages_confirmed"] >= 1:
            confirmed = True
            break
        time.sleep(0.2)
    assert confirmed is True

    # Mensagem privada apenas de Aluno01 -> Aluno02
    priv = requests.post(
        f"{C1_URL}/api/message",
        json={"content": "Segredo privado C1->C2", "recipient": "Aluno02"},
        timeout=5,
    ).json()
    assert priv["ok"] is True
    assert _wait_for_history(C2_URL, "Segredo privado C1->C2") is not None
    assert _wait_for_history(C3_URL, "Segredo privado C1->C2", timeout=1.2) is None


def test_03_block_by_ip_selective_and_counters() -> None:
    assert requests.post(f"{C1_URL}/api/connect", json={"nickname": "Aluno01"}, timeout=6).json()["ok"]
    assert requests.post(f"{C2_URL}/api/connect", json={"nickname": "Aluno02"}, timeout=6).json()["ok"]
    assert requests.post(f"{C3_URL}/api/connect", json={"nickname": "Aluno03"}, timeout=6).json()["ok"]

    rule_resp = requests.post(
        f"{FW_URL}/api/rules",
        json={
            "chain": "FORWARD",
            "position": "top",
            "src": "172.28.10.11",
            "dst": "172.28.20.10",
            "protocol": "tcp",
            "dport": 5000,
            "action": "DROP",
        },
        timeout=5,
    ).json()
    assert rule_resp["ok"] is True
    rule_id = rule_resp["rule"]["id"]

    # Cliente 01 e Cliente 03 continuam conversando normalmente
    requests.post(
        f"{C1_URL}/api/message",
        json={"content": "C1 ativo durante bloqueio C2", "recipient": "all"},
        timeout=5,
    )
    assert _wait_for_history(C3_URL, "C1 ativo durante bloqueio C2") is not None

    # Cliente 02 nao consegue confirmar mensagens / fica indisponivel
    requests.post(
        f"{C2_URL}/api/message",
        json={"content": "Tentativa C2 bloqueado", "recipient": "all"},
        timeout=5,
    )
    time.sleep(1.5)
    assert _wait_for_history(C1_URL, "Tentativa C2 bloqueado", timeout=1.0) is None

    rules_now = requests.get(f"{FW_URL}/api/rules", timeout=5).json()["rules"]
    target_rule = next(r for r in rules_now if r["id"] == rule_id)
    assert target_rule["packets"] > 0


def test_04_block_by_port_drop_vs_reject_icmp_and_udp() -> None:
    # Bloqueia TCP 5000 com DROP -> timeout
    r_drop = requests.post(
        f"{FW_URL}/api/rules",
        json={
            "chain": "FORWARD",
            "position": "top",
            "protocol": "tcp",
            "dport": 5000,
            "action": "DROP",
        },
        timeout=5,
    ).json()
    assert r_drop["ok"] is True
    rule_id = r_drop["rule"]["id"]

    tcp_drop = requests.post(
        f"{FW_URL}/api/diagnostics/run",
        json={"tool": "tcp", "source": "cliente01", "target": "servidor", "port": 5000},
        timeout=10,
    ).json()["result"]
    assert tcp_drop["reachable"] is False
    assert tcp_drop["status"] == "timeout"

    # ICMP e UDP 5001 continuam funcionando
    ping_ok = requests.post(
        f"{FW_URL}/api/diagnostics/run",
        json={"tool": "ping", "source": "cliente01", "target": "servidor"},
        timeout=10,
    ).json()["result"]
    assert ping_ok["reachable"] is True

    udp_ok = requests.post(
        f"{FW_URL}/api/diagnostics/run",
        json={"tool": "udp", "source": "cliente01", "target": "servidor", "port": 5001},
        timeout=10,
    ).json()["result"]
    assert udp_ok["reachable"] is True

    # Substitui DROP por REJECT com tcp-reset -> recusa imediata
    upd = requests.put(
        f"{FW_URL}/api/rules/{rule_id}",
        json={"action": "REJECT", "reject_with": "tcp-reset"},
        timeout=5,
    ).json()
    assert upd["ok"] is True

    tcp_reject = requests.post(
        f"{FW_URL}/api/diagnostics/run",
        json={"tool": "tcp", "source": "cliente01", "target": "servidor", "port": 5000},
        timeout=10,
    ).json()["result"]
    assert tcp_reject["reachable"] is False
    assert tcp_reject["status"] == "refused"


def test_05_rule_order_first_match_and_capture() -> None:
    # Cria ACCEPT e DROP para o mesmo fluxo (Cliente 01 -> Servidor TCP 5000)
    r_accept = requests.post(
        f"{FW_URL}/api/rules",
        json={
            "chain": "FORWARD",
            "position": "top",
            "src": "172.28.10.10",
            "dst": "172.28.20.10",
            "protocol": "tcp",
            "dport": 5000,
            "action": "ACCEPT",
        },
        timeout=5,
    ).json()["rule"]
    r_drop = requests.post(
        f"{FW_URL}/api/rules",
        json={
            "chain": "FORWARD",
            "position": 2,
            "src": "172.28.10.10",
            "dst": "172.28.20.10",
            "protocol": "tcp",
            "dport": 5000,
            "action": "DROP",
        },
        timeout=5,
    ).json()["rule"]

    # ACCEPT primeiro: TCP funciona
    res1 = requests.post(
        f"{FW_URL}/api/diagnostics/run",
        json={"tool": "tcp", "source": "cliente01", "target": "servidor", "port": 5000},
        timeout=10,
    ).json()["result"]
    assert res1["reachable"] is True

    # Move DROP para o topo: TCP bloqueia
    requests.post(
        f"{FW_URL}/api/rules/{r_drop['id']}/move",
        json={"new_order": 1},
        timeout=5,
    ).raise_for_status()

    # Inicia captura comparativa real com tcpdump
    cap_start = requests.post(
        f"{FW_URL}/api/captures/start",
        json={
            "interface": "comparative",
            "ip_filter": "172.28.10.10",
            "protocol": "tcp",
            "port": 5000,
            "max_packets": 20,
            "max_duration": 8,
        },
        timeout=5,
    ).json()["capture"]
    cap_id = cap_start["capture_id"]

    res2 = requests.post(
        f"{FW_URL}/api/diagnostics/run",
        json={"tool": "tcp", "source": "cliente01", "target": "servidor", "port": 5000},
        timeout=10,
    ).json()["result"]
    assert res2["reachable"] is False

    cap_stop = requests.post(
        f"{FW_URL}/api/captures/stop",
        json={"capture_id": cap_id},
        timeout=5,
    ).json()["capture"]

    roles = cap_stop["role_interfaces"]
    client_if = roles["rede_clientes"]
    server_if = roles["rede_servidor"]
    # Pacote SYN entra na interface do cliente, mas nao sai na interface do servidor por causa do DROP!
    assert len(cap_stop["by_interface"][client_if]) >= 1
    assert len(cap_stop["by_interface"][server_if]) == 0

    pcap_resp = requests.get(
        f"{FW_URL}/api/captures/{cap_id}/pcap?iface={client_if}",
        timeout=5,
    )
    assert pcap_resp.status_code == 200
    assert len(pcap_resp.content) > 24

    # Reconexao apos restauracao
    requests.post(f"{FW_URL}/api/rules/reset", timeout=5).raise_for_status()
    assert requests.post(f"{C1_URL}/api/reconnect", json={"nickname": "Aluno01"}, timeout=6).json()["ok"]


def test_06_mandatory_isolation_no_alternative_path() -> None:
    """Teste obrigatorio de isolamento (Secao 15.3): comprova passagem exclusiva pelo firewall."""
    # 1. Evidencia de rotas: cliente -> servidor via 172.28.10.254; servidor -> cliente via 172.28.20.254
    c1_routes = subprocess.check_output(["docker", "exec", "cliente01", "ip", "route", "show"], text=True)
    srv_routes = subprocess.check_output(["docker", "exec", "servidor", "ip", "route", "show"], text=True)
    assert "172.28.20.0/24 via 172.28.10.254" in c1_routes
    assert "172.28.10.0/24 via 172.28.20.254" in srv_routes

    # 2. Com firewall liberado, cliente01 acessa servidor
    tcp_ok = requests.post(
        f"{FW_URL}/api/diagnostics/run",
        json={"tool": "tcp", "source": "cliente01", "target": "servidor", "port": 5000},
        timeout=10,
    ).json()["result"]
    assert tcp_ok["reachable"] is True

    # 3. Bloqueia integralmente o encaminhamento no firewall
    requests.post(
        f"{FW_URL}/api/rules",
        json={"chain": "FORWARD", "position": "top", "action": "DROP"},
        timeout=5,
    ).raise_for_status()

    # Ping e TCP falham
    ping_blocked = requests.post(
        f"{FW_URL}/api/diagnostics/run",
        json={"tool": "ping", "source": "cliente01", "target": "servidor"},
        timeout=10,
    ).json()["result"]
    assert ping_blocked["reachable"] is False

    tcp_blocked = requests.post(
        f"{FW_URL}/api/diagnostics/run",
        json={"tool": "tcp", "source": "cliente01", "target": "servidor", "port": 5000},
        timeout=10,
    ).json()["result"]
    assert tcp_blocked["reachable"] is False

    # 4. Interfaces Web locais continuam acessiveis mesmo com FORWARD bloqueado
    for url in (FW_URL, C1_URL, C2_URL, C3_URL):
        assert requests.get(f"{url}/api/health", timeout=5).status_code == 200

    # 5. Restaura configuracao inicial e confirma retomada
    requests.post(f"{FW_URL}/api/rules/reset", timeout=5).raise_for_status()
    tcp_restored = requests.post(
        f"{FW_URL}/api/diagnostics/run",
        json={"tool": "tcp", "source": "cliente01", "target": "servidor", "port": 5000},
        timeout=10,
    ).json()["result"]
    assert tcp_restored["reachable"] is True
