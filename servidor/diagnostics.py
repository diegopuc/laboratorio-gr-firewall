"""Agente restrito de diagnóstico para o container servidor (sem execução arbitrária)."""

from __future__ import annotations

import errno
import ipaddress
import json
import logging
import os
import socket
import subprocess
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

logger = logging.getLogger("chatlab.servidor.diag")


def _validate_ip(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Endereço IP deve ser uma string.")
    ip_obj = ipaddress.ip_address(value.strip())
    if ip_obj.version != 4:
        raise ValueError("Somente endereços IPv4 são suportados neste laboratório.")
    return str(ip_obj)


def _validate_port(value: Any) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Porta deve ser um número inteiro.") from exc
    if not (1 <= port <= 65535):
        raise ValueError("Porta deve estar entre 1 e 65535.")
    return port


def collect_local_network_info() -> dict[str, Any]:
    """Obtém interfaces e rotas reais do container via iproute2."""
    interfaces: list[dict[str, Any]] = []
    routes: list[dict[str, Any]] = []

    try:
        res_addr = subprocess.run(
            ["ip", "-j", "addr", "show"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if res_addr.returncode == 0 and res_addr.stdout.strip():
            raw_ifaces = json.loads(res_addr.stdout)
            for iface in raw_ifaces:
                ifname = iface.get("ifname", "")
                if ifname == "lo":
                    continue
                ipv4_list = [
                    f"{a['local']}/{a['prefixlen']}"
                    for a in iface.get("addr_info", [])
                    if a.get("family") == "inet"
                ]
                interfaces.append(
                    {
                        "name": ifname,
                        "state": iface.get("operstate", "UNKNOWN"),
                        "mac": iface.get("address", ""),
                        "ipv4": ipv4_list,
                    }
                )
    except Exception as exc:
        logger.warning("Erro ao consultar interfaces: %s", exc)

    try:
        res_route = subprocess.run(
            ["ip", "-j", "route", "show"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if res_route.returncode == 0 and res_route.stdout.strip():
            raw_routes = json.loads(res_route.stdout)
            for r in raw_routes:
                routes.append(
                    {
                        "dst": r.get("dst", ""),
                        "gateway": r.get("gateway", ""),
                        "dev": r.get("dev", ""),
                        "prefsrc": r.get("prefsrc", ""),
                        "scope": r.get("scope", ""),
                    }
                )
    except Exception as exc:
        logger.warning("Erro ao consultar rotas: %s", exc)

    return {
        "hostname": socket.gethostname(),
        "interfaces": interfaces,
        "routes": routes,
    }


def run_ping_check(target_ip: str, count: int = 2, timeout_sec: int = 2) -> dict[str, Any]:
    ip_str = _validate_ip(target_ip)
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
        output = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
        return {
            "protocol": "ICMP",
            "target_ip": ip_str,
            "reachable": proc.returncode == 0,
            "return_code": proc.returncode,
            "elapsed_ms": elapsed_ms,
            "output": output.strip(),
        }
    except subprocess.TimeoutExpired:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        return {
            "protocol": "ICMP",
            "target_ip": ip_str,
            "reachable": False,
            "return_code": -1,
            "elapsed_ms": elapsed_ms,
            "output": "Tempo limite esgotado durante a execução do ping.",
        }


def run_tcp_check(target_ip: str, port: int, timeout_sec: float = 2.5) -> dict[str, Any]:
    ip_str = _validate_ip(target_ip)
    port_num = _validate_port(port)
    timeout_sec = max(0.5, min(float(timeout_sec), 4.0))

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout_sec)
    started = time.perf_counter()
    try:
        err = sock.connect_ex((ip_str, port_num))
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        if err == 0:
            local_ip, local_port = sock.getsockname()
            return {
                "protocol": "TCP",
                "target_ip": ip_str,
                "target_port": port_num,
                "source_ip": local_ip,
                "source_port": local_port,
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
                "detail": "Conexão recusada (TCP RST / REJECT ou porta fechada).",
            }
        if err in {errno.ETIMEDOUT, errno.EAGAIN, errno.EWOULDBLOCK, errno.EINPROGRESS}:
            return {
                "protocol": "TCP",
                "target_ip": ip_str,
                "target_port": port_num,
                "reachable": False,
                "status": "timeout",
                "elapsed_ms": elapsed_ms,
                "detail": f"Tempo limite esgotado após {elapsed_ms} ms sem resposta.",
            }
        return {
            "protocol": "TCP",
            "target_ip": ip_str,
            "target_port": port_num,
            "reachable": False,
            "status": "unreachable",
            "elapsed_ms": elapsed_ms,
            "detail": f"Falha ao conectar (código OS {err}: {os.strerror(err)}).",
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
            "detail": f"Erro de rede: {exc}",
        }
    finally:
        try:
            sock.close()
        except OSError:
            pass


def run_udp_check(
    target_ip: str, port: int, payload: str = "CHATLAB_UDP_PROBE", timeout_sec: float = 2.5
) -> dict[str, Any]:
    ip_str = _validate_ip(target_ip)
    port_num = _validate_port(port)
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
            "detail": f"Nenhuma resposta UDP recebida em {elapsed_ms} ms (pacote descartado ou serviço silencioso).",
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
            "detail": f"Erro no envio/recebimento UDP: {exc}",
        }
    finally:
        try:
            sock.close()
        except OSError:
            pass


class DiagnosticsHTTPServer:
    """Servidor HTTP interno restrito para consultas de diagnóstico do laboratório."""

    def __init__(
        self,
        host: str,
        port: int,
        token: str,
        status_provider: Callable[[], dict[str, Any]],
        events_provider: Callable[[], list[dict[str, Any]]] | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.token = token
        self.status_provider = status_provider
        self.events_provider = events_provider
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def _authorized(self) -> bool:
                if self.path == "/health" and self.client_address[0] == "127.0.0.1":
                    return True
                req_token = self.headers.get("X-ChatLab-Token", "")
                return bool(parent.token) and req_token == parent.token

            def _send_json(self, status: int, body: dict[str, Any]) -> None:
                raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                if self.path == "/health":
                    self._send_json(HTTPStatus.OK, {"status": "ok", **parent.status_provider()})
                    return
                if not self._authorized():
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "Acesso interno restrito."})
                    return
                if self.path == "/chat-events":
                    self._send_json(HTTPStatus.OK, {"events": parent.events_provider() if parent.events_provider else []})
                    return
                if self.path == "/info":
                    info = collect_local_network_info()
                    info["service_status"] = parent.status_provider()
                    self._send_json(HTTPStatus.OK, info)
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Rota não encontrada."})

            def do_POST(self) -> None:
                if not self._authorized():
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "Acesso interno restrito."})
                    return
                length = int(self.headers.get("Content-Length", "0"))
                if length > 4096:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Payload excessivo."})
                    return
                try:
                    payload = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
                except Exception:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "JSON inválido."})
                    return

                try:
                    if self.path == "/diag/ping":
                        res = run_ping_check(
                            payload.get("target_ip", ""),
                            count=payload.get("count", 2),
                            timeout_sec=payload.get("timeout", 2),
                        )
                        self._send_json(HTTPStatus.OK, res)
                    elif self.path == "/diag/tcp":
                        res = run_tcp_check(
                            payload.get("target_ip", ""),
                            payload.get("port", 5000),
                            timeout_sec=payload.get("timeout", 2.5),
                        )
                        self._send_json(HTTPStatus.OK, res)
                    elif self.path == "/diag/udp":
                        res = run_udp_check(
                            payload.get("target_ip", ""),
                            payload.get("port", 5001),
                            payload=payload.get("payload", "CHATLAB_UDP_PROBE"),
                            timeout_sec=payload.get("timeout", 2.5),
                        )
                        self._send_json(HTTPStatus.OK, res)
                    else:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Diagnóstico desconhecido."})
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

        self._httpd = ThreadingHTTPServer((self.host, self.port), Handler)
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, name="diag-http-server", daemon=True
        )
        self._thread.start()
        logger.info("Agente de diagnóstico interno ativo em %s:%d", self.host, self.port)

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
