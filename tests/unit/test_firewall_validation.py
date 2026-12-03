"""Testes unitários de validação de IPs, portas, regras e construção segura de argumentos iptables."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[2]
FIREWALL_DIR = ROOT_DIR / "firewall"
if str(FIREWALL_DIR) not in sys.path:
    sys.path.insert(0, str(FIREWALL_DIR))

from services.firewall_service import (  # noqa: E402
    FirewallService,
    FirewallValidationError,
    build_iptables_match_args,
    format_educational_command,
    normalize_ip_or_subnet,
    normalize_port,
    validate_rule_spec,
)


def test_ip_and_subnet_validation() -> None:
    assert normalize_ip_or_subnet("172.28.10.11") == "172.28.10.11"
    assert normalize_ip_or_subnet("172.28.10.0/24") == "172.28.10.0/24"
    assert normalize_ip_or_subnet("0.0.0.0/0") == ""
    assert normalize_ip_or_subnet("any") == ""

    with pytest.raises(FirewallValidationError):
        normalize_ip_or_subnet("999.10.10.1")
    with pytest.raises(FirewallValidationError):
        normalize_ip_or_subnet("172.28.10.10; rm -rf /")
    with pytest.raises(FirewallValidationError):
        normalize_ip_or_subnet("2001:db8::1")


def test_port_validation() -> None:
    assert normalize_port("5000", "tcp") == "5000"
    assert normalize_port("5000:5010", "udp") == "5000:5010"
    assert normalize_port("", "icmp") == ""

    with pytest.raises(FirewallValidationError):
        normalize_port("5000", "icmp")
    with pytest.raises(FirewallValidationError):
        normalize_port("0", "tcp")
    with pytest.raises(FirewallValidationError):
        normalize_port("70000", "tcp")
    with pytest.raises(FirewallValidationError):
        normalize_port("5010:5000", "tcp")


def test_rule_validation_and_safe_iptables_args() -> None:
    spec = validate_rule_spec(
        {
            "chain": "FORWARD",
            "src": "172.28.10.11",
            "dst": "172.28.20.10",
            "protocol": "tcp",
            "dport": "5000",
            "action": "REJECT",
            "reject_with": "tcp-reset",
        },
        allowed_interfaces={"eth0", "eth1"},
    )
    args = build_iptables_match_args(spec)
    assert args == [
        "-s",
        "172.28.10.11",
        "-d",
        "172.28.20.10",
        "-p",
        "tcp",
        "--dport",
        "5000",
        "-j",
        "REJECT",
        "--reject-with",
        "tcp-reset",
    ]
    cmd_str = format_educational_command(spec, order=1)
    assert "iptables -I FORWARD 1" in cmd_str
    assert "--dport 5000" in cmd_str
    assert "--reject-with tcp-reset" in cmd_str


def test_invalid_rule_combinations_rejected() -> None:
    # tcp-reset exige protocolo tcp
    with pytest.raises(FirewallValidationError):
        validate_rule_spec(
            {
                "chain": "FORWARD",
                "protocol": "udp",
                "dport": "5001",
                "action": "REJECT",
                "reject_with": "tcp-reset",
            }
        )

    # INPUT não aceita interface de saída
    with pytest.raises(FirewallValidationError):
        validate_rule_spec(
            {"chain": "INPUT", "out_iface": "eth0", "action": "DROP"},
            allowed_interfaces={"eth0", "eth1"},
        )

    # Tentativa de injeção em interface ou cadeia é bloqueada
    with pytest.raises(FirewallValidationError):
        validate_rule_spec(
            {"chain": "FORWARD", "in_iface": "eth0;id", "action": "DROP"}
        )


def test_firewall_service_dry_run_crud_and_reordering() -> None:
    svc = FirewallService(dry_run=True)
    initial = svc.initialize_default_firewall()
    assert len(initial) == 2

    r1 = svc.create_rule(
        {
            "chain": "FORWARD",
            "src": "172.28.10.11",
            "dst": "172.28.20.10",
            "protocol": "tcp",
            "dport": 5000,
            "action": "DROP",
        }
    )
    assert r1["order"] == 1
    assert r1["action"] == "DROP"

    rules_after_move = svc.move_rule(r1["id"], direction="down")
    moved = next(r for r in rules_after_move if r["id"] == r1["id"])
    assert moved["order"] == 2

    toggled = svc.set_rule_enabled(r1["id"], False)
    assert toggled["enabled"] is False

    remaining = svc.delete_rule(r1["id"])
    assert len(remaining) == 2
