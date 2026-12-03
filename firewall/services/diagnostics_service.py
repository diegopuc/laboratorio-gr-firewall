"""Serviço unificado de diagnóstico executado a partir do dispositivo selecionado."""

from __future__ import annotations

import errno
import ipaddress
import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from typing import Any

from services.firewall_service import FirewallService
from services.network_service import NetworkService


class DiagnosticsError(ValueError):
    """Erro de validação nos parâmetros da ferramenta de diagnóstico."""


class DiagnosticsService:
    """Executa diagnósticos reais (Ping, TCP, UDP, interfaces, rotas, regras, contadores)."""

    def __init__(
        self,
        devices_config: list[dict[str, Any]],
        firewall_service: FirewallService,
        network_service: NetworkService,
        diag_port: int = 8090,
        diag_token: str = "chatlab-internal-diag-token",
    ) -> None:
        self.devices_by_id = {d["id"]: d for d in devices_config}
        self.firewall_service = firewall_service
        self.network_service = network_service
        self.diag_port = diag_port
        self.diag_token = diag_token

    def _resolve_source_device(self, source_id: str) -> dict[str, Any]:
        dev = self.devices_by_id.get((source_id or "").strip())
        if not dev:
            raise DiagnosticsError(f"Dispositivo de origem desconhecido: '{source_id}'.")
        return dev

    def _resolve_target_ip(self, target: str, source_dev: dict[str, Any]) -> str:
        raw = (target or "").strip()
        if raw in self.devices_by_id:
            target_dev = self.devices_by_id[raw]
            if target_dev["role"] == "firewall":
                if source_dev["role"] == "server":
                    return target_dev["server_side_ip"]
                return target_dev["ip"]
            return target_dev["ip"]
        try:
            ip_obj = ipaddress.ip_address(raw)
            if ip_obj.version != 4:
                raise DiagnosticsError("Informe um endereço IPv4 válido.")
            return str(ip_obj)
        except ValueError as exc:
            raise DiagnosticsError(
                f"Destino inválido: '{raw}'. Selecione um container ou informe um IPv4 válido."
            ) from exc

    def run_diagnostic(self, payload: dict[str, Any]) -> dict[str, Any]:
        tool = str(payload.get("tool", "ping")).strip().lower()
        source_id = str(
            payload.get("source") or payload.get("source_device") or "cliente01"
        ).strip()

        if tool == "rules":
            return {
                "tool": "rules",
                "source": "firewall",
                "ok": True,
                "output": self.firewall_service.raw_iptables_dump(),
                "rules": self.firewall_service.list_rules(),
            }

        if tool == "counters":
            metrics = self.firewall_service.get_consolidated_metrics()
            return {
                "tool": "counters",
                "source": "firewall",
                "ok": True,
                "metrics": metrics,
                "rules": self.firewall_service.list_rules(),
            }

        source_dev = self._resolve_source_device(source_id)

        if tool in {"interfaces", "routes"}:
            if source_dev["role"] == "firewall":
                data = (
                    self.network_service.get_firewall_interfaces()
                    if tool == "interfaces"
                    else self.network_service.get_firewall_routes()
                )
                return {
                    "tool": tool,
                    "source": source_dev["id"],
                    "source_name": source_dev["name"],
                    "ok": True,
                    "data": data,
                }
            info = self._agent_get(source_dev["ip"], "/info")
            return {
                "tool": tool,
                "source": source_dev["id"],
                "source_name": source_dev["name"],
                "ok": True,
                "data": info.get("interfaces" if tool == "interfaces" else "routes", []),
            }

        raw_target = (
            payload.get("target_ip")
            or payload.get("target")
            or payload.get("target_device")
            or "servidor"
        )
        target_ip = self._resolve_target_ip(str(raw_target), source_dev)

        if tool == "ping":
            count = max(1, min(int(payload.get("count", 2)), 4))
            if source_dev["role"] == "firewall":
                res = self._local_ping(target_ip, count=count)
            else:
                res = self._agent_post(
                    source_dev["ip"],
                    "/diag/ping",
                    {"target_ip": target_ip, "count": count, "timeout": 2},
                )
            return {
                "tool": "ping",
                "source": source_dev["id"],
                "source_name": source_dev["name"],
                "target_ip": target_ip,
                **res,
            }

        if tool == "tcp":
            port = self._validate_port(payload.get("port", 5000))
            if source_dev["role"] == "firewall":
                res = self._local_tcp(target_ip, port)
            else:
                res = self._agent_post(
                    source_dev["ip"],
                    "/diag/tcp",
                    {"target_ip": target_ip, "port": port, "timeout": 2.5},
                )
            return {
                "tool": "tcp",
                "source": source_dev["id"],
                "source_name": source_dev["name"],
                "target_ip": target_ip,
                "target_port": port,
                **res,
            }

        if tool == "udp":
            port = self._validate_port(payload.get("port", 5001))
            if source_dev["role"] == "firewall":
                res = self._local_udp(target_ip, port)
            else:
                res = self._agent_post(
                    source_dev["ip"],
                    "/diag/udp",
                    {"target_ip": target_ip, "port": port, "timeout": 2.5},
                )
            return {
                "tool": "udp",
                "source": source_dev["id"],
                "source_name": source_dev["name"],
                "target_ip": target_ip,
                "target_port": port,
                **res,
            }

        raise DiagnosticsError(f"Ferramenta de diagnóstico desconhecida: '{tool}'.")

    def _validate_port(self, raw_port: Any) -> int:
        try:
            port = int(raw_port)
        except (TypeError, ValueError) as exc:
            raise DiagnosticsError("Número de porta inválido.") from exc
        if not (1 <= port <= 65535):
            raise DiagnosticsError("A porta deve estar entre 1 e 65535.")
        return port

    def _agent_get(self, ip: str, path: str) -> dict[str, Any]:
        url = f"http://{ip}:{self.diag_port}{path}"
        req = urllib.request.Request(
            url, headers={"X-ChatLab-Token": self.diag_token}, method="GET"
        )
        try:
            with urllib.request.urlopen(req, timeout=3.5) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            raise RuntimeError(
                f"Não foi possível consultar o agente do dispositivo ({ip}): {exc}"
            ) from exc

    def _agent_post(self, ip: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
        url = f"http://{ip}:{self.diag_port}{path}"
        raw = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=raw,
            headers={"Content-Type": "application/json", "X-ChatLab-Token": self.diag_token},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=12.0) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            raise DiagnosticsError(f"Erro reportado pelo dispositivo: {err_body}") from exc
        except Exception as exc:
            raise RuntimeError(
                f"Falha ao executar diagnóstico remoto a partir de {ip}: {exc}"
            ) from exc

    def _local_ping(self, target_ip: str, count: int = 2) -> dict[str, Any]:
        started = time.perf_counter()
        proc = subprocess.run(
            ["ping", "-c", str(count), "-W", "2", target_ip],
            capture_output=True,
            text=True,
            timeout=count * 2 + 3,
            check=False,
        )
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        output = ((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")).strip()
        return {
            "protocol": "ICMP",
            "reachable": proc.returncode == 0,
            "elapsed_ms": elapsed_ms,
            "output": output,
        }

    def _local_tcp(self, target_ip: str, port: int) -> dict[str, Any]:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(2.5)
        started = time.perf_counter()
        try:
            err = sock.connect_ex((target_ip, port))
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            if err == 0:
                return {
                    "protocol": "TCP",
                    "reachable": True,
                    "status": "connected",
                    "elapsed_ms": elapsed_ms,
                    "detail": f"Conexão TCP estabelecida a partir do firewall em {elapsed_ms} ms.",
                }
            if err == errno.ECONNREFUSED:
                return {
                    "protocol": "TCP",
                    "reachable": False,
                    "status": "refused",
                    "elapsed_ms": elapsed_ms,
                    "detail": "Conexão recusada (TCP RST ou porta fechada).",
                }
            if err in {errno.ETIMEDOUT, errno.EAGAIN, errno.EWOULDBLOCK, errno.EINPROGRESS}:
                return {
                    "protocol": "TCP",
                    "reachable": False,
                    "status": "timeout",
                    "elapsed_ms": elapsed_ms,
                    "detail": f"Tempo limite esgotado após {elapsed_ms} ms sem resposta.",
                }
            return {
                "protocol": "TCP",
                "reachable": False,
                "status": "unreachable",
                "elapsed_ms": elapsed_ms,
                "detail": f"Falha na conexão TCP: {os.strerror(err)}.",
            }
        except socket.timeout:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            return {
                "protocol": "TCP",
                "reachable": False,
                "status": "timeout",
                "elapsed_ms": elapsed_ms,
                "detail": f"Tempo limite esgotado após {elapsed_ms} ms.",
            }
        finally:
            sock.close()

    def _local_udp(self, target_ip: str, port: int) -> dict[str, Any]:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(2.5)
        started = time.perf_counter()
        try:
            sock.connect((target_ip, port))
            sock.send(b"CHATLAB_FIREWALL_UDP_PROBE")
            data = sock.recv(2048)
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            return {
                "protocol": "UDP",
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
                "reachable": False,
                "status": "rejected",
                "elapsed_ms": elapsed_ms,
                "detail": "Rejeição ICMP Port Unreachable recebida.",
            }
        except socket.timeout:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            return {
                "protocol": "UDP",
                "reachable": False,
                "status": "timeout",
                "elapsed_ms": elapsed_ms,
                "detail": f"Sem resposta UDP após {elapsed_ms} ms.",
            }
        finally:
            sock.close()
