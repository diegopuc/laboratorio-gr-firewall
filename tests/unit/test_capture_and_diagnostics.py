"""Testes unitários de captura tcpdump (BPF/parser) e validações de diagnóstico."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[2]
FIREWALL_DIR = ROOT_DIR / "firewall"
if str(FIREWALL_DIR) not in sys.path:
    sys.path.insert(0, str(FIREWALL_DIR))

from services.capture_service import (  # noqa: E402
    CaptureValidationError,
    build_safe_bpf_tokens,
    parse_tcpdump_lines,
)
from services.diagnostics_service import DiagnosticsError, DiagnosticsService  # noqa: E402
from services.firewall_service import FirewallService  # noqa: E402
from services.network_service import NetworkService  # noqa: E402


def test_safe_bpf_tokens_construction_and_validation() -> None:
    tokens = build_safe_bpf_tokens(ip_filter="172.28.10.10", protocol="tcp", port=5000)
    assert tokens == ["host", "172.28.10.10", "and", "tcp", "and", "port", "5000"]

    icmp_tokens = build_safe_bpf_tokens(ip_filter="172.28.10.0/24", protocol="icmp")
    assert icmp_tokens == ["net", "172.28.10.0/24", "and", "icmp"]

    with pytest.raises(CaptureValidationError):
        build_safe_bpf_tokens(ip_filter="172.28.10.10 && id")
    with pytest.raises(CaptureValidationError):
        build_safe_bpf_tokens(protocol="icmp", port=5000)
    with pytest.raises(CaptureValidationError):
        build_safe_bpf_tokens(protocol="tcp", port=70000)


def test_parse_tcpdump_lines() -> None:
    sample = [
        "12:30:25.187504 IP 172.28.10.10.54321 > 172.28.20.10.5000: Flags [S], seq 123, win 64240, length 0",
        "12:30:25.188100 eth1 In IP 172.28.10.10 > 172.28.20.10: ICMP echo request, id 2, seq 1, length 64",
        "12:30:25.189000 IP 172.28.10.10.40001 > 172.28.20.10.5001: UDP, length 17",
    ]
    parsed = parse_tcpdump_lines(sample, default_iface="eth0")
    assert len(parsed) == 3

    assert parsed[0]["protocol"] == "TCP"
    assert parsed[0]["src_ip"] == "172.28.10.10"
    assert parsed[0]["src_port"] == "54321"
    assert parsed[0]["dst_ip"] == "172.28.20.10"
    assert parsed[0]["dst_port"] == "5000"
    assert parsed[0]["tcp_flags"] == "[S]"
    assert parsed[0]["interface"] == "eth0"

    assert parsed[1]["protocol"] == "ICMP"
    assert parsed[1]["interface"] == "eth1"
    assert parsed[1]["length"] == 64

    assert parsed[2]["protocol"] == "UDP"
    assert parsed[2]["dst_port"] == "5001"


def test_diagnostics_validation() -> None:
    devices = [
        {"id": "cliente01", "name": "Cliente 01", "role": "client", "ip": "172.28.10.10"},
        {"id": "firewall", "name": "Firewall", "role": "firewall", "ip": "172.28.10.254", "server_side_ip": "172.28.20.254"},
        {"id": "servidor", "name": "Servidor", "role": "server", "ip": "172.28.20.10"},
    ]
    fw = FirewallService(dry_run=True)
    fw.initialize_default_firewall()
    net = NetworkService(devices_config=devices)
    diag = DiagnosticsService(devices, fw, net)

    res_rules = diag.run_diagnostic({"tool": "rules"})
    assert res_rules["ok"] is True
    assert len(res_rules["rules"]) == 2

    with pytest.raises(DiagnosticsError):
        diag.run_diagnostic({"tool": "ping", "source": "desconhecido", "target": "servidor"})
    with pytest.raises(DiagnosticsError):
        diag.run_diagnostic({"tool": "tcp", "source": "cliente01", "target": "servidor", "port": 99999})
