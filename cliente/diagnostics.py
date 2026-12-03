"""Módulo restrito de diagnóstico de rede para os containers clientes."""

from __future__ import annotations

import errno
import ipaddress
import json
import logging
import os
import socket
import subprocess
import time
from typing import Any

logger = logging.getLogger("chatlab.cliente.diag")


def validate_ipv4(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Endereço IP deve ser uma string.")
    ip_obj = ipaddress.ip_address(value.strip())
    if ip_obj.version != 4:
        raise ValueError("Somente endereços IPv4 são suportados.")
    return str(ip_obj)


def validate_port(value: Any) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Porta inválida.") from exc
    if not (1 <= port <= 65535):
        raise ValueError("Porta deve estar entre 1 e 65535.")
    return port


def get_network_details() -> dict[str, Any]:
    """Coleta interfaces e rotas efetivas do container cliente via iproute2."""
    interfaces: list[dict[str, Any]] = []
    routes: list[dict[str, Any]] = []

    try:
        proc_addr = subprocess.run(
            ["ip", "-j", "addr", "show"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if proc_addr.returncode == 0 and proc_addr.stdout.strip():
            for iface in json.loads(proc_addr.stdout):
                if iface.get("ifname") == "lo":
                    continue
                ipv4 = [
                    f"{addr['local']}/{addr['prefixlen']}"
                    for addr in iface.get("addr_info", [])
                    if addr.get("family") == "inet"
                ]
                interfaces.append(
                    {
                        "name": iface.get("ifname", ""),
                        "state": iface.get("operstate", "UNKNOWN"),
                        "mac": iface.get("address", ""),
                        "ipv4": ipv4,
                    }
                )
    except Exception as exc:
        logger.warning("Falha ao consultar interfaces: %s", exc)

    try:
        proc_route = subprocess.run(
            ["ip", "-j", "route", "show"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if proc_route.returncode == 0 and proc_route.stdout.strip():
            for route in json.loads(proc_route.stdout):
                routes.append(
                    {
                        "dst": route.get("dst", ""),
                        "gateway": route.get("gateway", ""),
                        "dev": route.get("dev", ""),
                        "prefsrc": route.get("prefsrc", ""),
                        "scope": route.get("scope", ""),
                    }
                )
    except Exception as exc:
        logger.warning("Falha ao consultar rotas: %s", exc)

    return {
        "hostname": socket.gethostname(),
        "interfaces": interfaces,
        "routes": routes,
    }


def diag_ping(target_ip: str, count: int = 2, timeout_sec: int = 2) -> dict[str, Any]:
    ip_str = validate_ipv4(target_ip)
    count = max(1, min(int(count), 4))
    timeout_sec = max(1, min(int(timeout_sec), 3))
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            ["ping", "-c", str(count), "-W", str(timeout_sec), ip_str],
            capture_output=True,
            text=True,
            timeout=count * timeout_sec + 3,
            check=False,
        )
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        output = ((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")).strip()
        return {
            "protocol": "ICMP",
            "target_ip": ip_str,
            "reachable": proc.returncode == 0,
            "return_code": proc.returncode,
            "elapsed_ms": elapsed_ms,
            "output": output,
        }
    except subprocess.TimeoutExpired:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        return {
            "protocol": "ICMP",
            "target_ip": ip_str,
            "reachable": False,
            "return_code": -1,
            "elapsed_ms": elapsed_ms,
            "output": "Tempo limite esgotado na execução do ping.",
        }


def diag_tcp(target_ip: str, port: int, timeout_sec: float = 2.5) -> dict[str, Any]:
    ip_str = validate_ipv4(target_ip)
    port_num = validate_port(port)
    timeout_sec = max(0.5, min(float(timeout_sec), 4.0))

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout_sec)
    started = time.perf_counter()
    try:
        err = sock.connect_ex((ip_str, port_num))
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        if err == 0:
            src_ip, src_port = sock.getsockname()
            return {
                "protocol": "TCP",
                "target_ip": ip_str,
                "target_port": port_num,
                "source_ip": src_ip,
                "source_port": src_port,
                "reachable": True,
                "status": "connected",
                "elapsed_ms": elapsed_ms,
                "detail": f"Conexão TCP estabelecida em {elapsed_ms} ms.",
            }
        if err == errno.ECONNREFUSED:
            return {
                "protocol": "TCP",
                "target_ip": ip_str,
                "target_port": port_num,
                "reachable": False,
                "status": "refused",
                "elapsed_ms": elapsed_ms,
                "detail": "Conexão recusada imediatamente (TCP RST / REJECT ou porta fechada).",
            }
        if err in {errno.ETIMEDOUT, errno.EAGAIN, errno.EWOULDBLOCK, errno.EINPROGRESS}:
            return {
                "protocol": "TCP",
                "target_ip": ip_str,
                "target_port": port_num,
                "reachable": False,
                "status": "timeout",
                "elapsed_ms": elapsed_ms,
                "detail": f"Tempo limite esgotado após {elapsed_ms} ms sem resposta (pacotes descartados ou destino silencioso).",
            }
        return {
            "protocol": "TCP",
            "target_ip": ip_str,
            "target_port": port_num,
            "reachable": False,
            "status": "unreachable",
            "elapsed_ms": elapsed_ms,
            "detail": f"Falha na conexão TCP (código {err}: {os.strerror(err)}).",
        }
    except socket.timeout:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        return {
            "protocol": "TCP",
            "target_ip": ip_str,
            "target_port": port_num,
            "reachable": False,
            "status": "timeout",
            "elapsed_ms": elapsed_ms,
            "detail": f"Tempo limite esgotado após {elapsed_ms} ms sem resposta.",
        }
    except OSError as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        return {
            "protocol": "TCP",
            "target_ip": ip_str,
            "target_port": port_num,
            "reachable": False,
            "status": "error",
            "elapsed_ms": elapsed_ms,
            "detail": f"Erro de socket TCP: {exc}",
        }
    finally:
        try:
            sock.close()
        except OSError:
            pass


def diag_udp(
    target_ip: str, port: int, payload: str = "CHATLAB_UDP_PROBE", timeout_sec: float = 2.5
) -> dict[str, Any]:
    ip_str = validate_ipv4(target_ip)
    port_num = validate_port(port)
    timeout_sec = max(0.5, min(float(timeout_sec), 4.0))
    safe_payload = (payload or "CHATLAB_UDP_PROBE")[:128]

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout_sec)
    started = time.perf_counter()
    try:
        sock.connect((ip_str, port_num))
        sock.send(safe_payload.encode("utf-8"))
        data = sock.recv(2048)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        return {
            "protocol": "UDP",
            "target_ip": ip_str,
            "target_port": port_num,
            "reachable": True,
            "status": "replied",
            "elapsed_ms": elapsed_ms,
            "response": data.decode("utf-8", errors="replace"),
            "detail": f"Resposta UDP recebida em {elapsed_ms} ms.",
        }
    except ConnectionRefusedError:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        return {
            "protocol": "UDP",
            "target_ip": ip_str,
            "target_port": port_num,
            "reachable": False,
            "status": "rejected",
            "elapsed_ms": elapsed_ms,
            "detail": "Rejeição ICMP recebida (Destination/Port Unreachable ou REJECT).",
        }
    except socket.timeout:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        return {
            "protocol": "UDP",
            "target_ip": ip_str,
            "target_port": port_num,
            "reachable": False,
            "status": "timeout",
            "elapsed_ms": elapsed_ms,
            "detail": f"Sem resposta UDP após {elapsed_ms} ms (pacote descartado ou sem retorno).",
        }
    except OSError as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        return {
            "protocol": "UDP",
            "target_ip": ip_str,
            "target_port": port_num,
            "reachable": False,
            "status": "error",
            "elapsed_ms": elapsed_ms,
            "detail": f"Erro UDP: {exc}",
        }
    finally:
        try:
            sock.close()
        except OSError:
            pass
