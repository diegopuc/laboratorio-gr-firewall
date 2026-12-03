"""Serviço de inspeção de rede, encaminhamento IPv4 e conexões conntrack no firewall."""

from __future__ import annotations

import ipaddress
import json
import logging
import pathlib
import re
import subprocess
import time
import urllib.request
from typing import Any

logger = logging.getLogger("chatlab.firewall.network")

CONNTRACK_LINE_RE = re.compile(
    r"^(?P<family>\S+)\s+\d+\s+(?P<proto>tcp|udp|icmp)\s+\d+\s+(?P<ttl>\d+)?\s*(?P<rest>.*)$"
)


class NetworkService:
    """Obtém estado real das interfaces, rotas, encaminhamento IPv4 e conntrack."""

    def __init__(
        self,
        devices_config: list[dict[str, Any]] | None = None,
        client_subnet: str = "172.28.10.0/24",
        server_subnet: str = "172.28.20.0/24",
        firewall_client_ip: str = "172.28.10.254",
        firewall_server_ip: str = "172.28.20.254",
        diag_port: int = 8090,
        diag_token: str = "chatlab-internal-diag-token",
    ) -> None:
        self.devices_config = devices_config or []
        self.client_subnet = client_subnet
        self.server_subnet = server_subnet
        self.firewall_client_ip = firewall_client_ip
        self.firewall_server_ip = firewall_server_ip
        self.diag_port = diag_port
        self.diag_token = diag_token
        self._client_net = ipaddress.ip_network(client_subnet, strict=False)
        self._server_net = ipaddress.ip_network(server_subnet, strict=False)
        self._topology_cache: dict[str, dict[str, Any]] = {}
        self._last_verified_at: str | None = None

    def get_ip_forward_enabled(self) -> bool:
        try:
            val = pathlib.Path("/proc/sys/net/ipv4/ip_forward").read_text(encoding="utf-8").strip()
            return val == "1"
        except OSError:
            return False

    def get_ip_forward_status(self) -> dict[str, Any]:
        enabled = self.get_ip_forward_enabled()
        return {
            "enabled": enabled,
            "value": "1" if enabled else "0",
            "label": "Ativo (ip_forward = 1)" if enabled else "Desativado (ip_forward = 0)",
        }

    def get_firewall_interfaces(self) -> list[dict[str, Any]]:
        return self.get_interfaces()

    def get_firewall_routes(self) -> list[dict[str, Any]]:
        return self.get_routes()

    def get_interfaces(self) -> list[dict[str, Any]]:
        """Retorna interfaces de rede reais do firewall com estatísticas RX/TX e papel na topologia."""
        try:
            proc = subprocess.run(
                ["ip", "-j", "-s", "addr", "show"],
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return []
            raw_list = json.loads(proc.stdout)
        except Exception as exc:
            logger.warning("Erro ao ler interfaces: %s", exc)
            return []

        interfaces: list[dict[str, Any]] = []
        for item in raw_list:
            ifname = item.get("ifname", "")
            if ifname == "lo":
                continue
            ipv4_addrs: list[str] = []
            primary_ip = ""
            role = "auxiliar"
            network_name = ""

            for addr in item.get("addr_info", []):
                if addr.get("family") == "inet":
                    local_ip = addr.get("local", "")
                    prefix = addr.get("prefixlen", 24)
                    ipv4_addrs.append(f"{local_ip}/{prefix}")
                    if not primary_ip:
                        primary_ip = local_ip
                    try:
                        ip_obj = ipaddress.ip_address(local_ip)
                        if ip_obj in self._client_net:
                            role = "rede_clientes"
                            network_name = f"rede_clientes ({self.client_subnet})"
                        elif ip_obj in self._server_net:
                            role = "rede_servidor"
                            network_name = f"rede_servidor ({self.server_subnet})"
                    except ValueError:
                        pass

            stats = item.get("stats64", {}) or item.get("stats", {})
            rx = stats.get("rx", {})
            tx = stats.get("tx", {})

            interfaces.append(
                {
                    "name": ifname,
                    "state": item.get("operstate", "UNKNOWN"),
                    "mac": item.get("address", ""),
                    "mtu": item.get("mtu", 1500),
                    "primary_ip": primary_ip,
                    "ipv4": ipv4_addrs,
                    "role": role,
                    "network_label": network_name or "Rede local",
                    "rx_packets": rx.get("packets", 0),
                    "rx_bytes": rx.get("bytes", 0),
                    "tx_packets": tx.get("packets", 0),
                    "tx_bytes": tx.get("bytes", 0),
                }
            )
        return interfaces

    def get_role_interfaces(self) -> dict[str, str]:
        """Mapeia dinamicamente qual interface corresponde à rede dos clientes e à do servidor."""
        mapping = {"rede_clientes": "eth0", "rede_servidor": "eth1"}
        for iface in self.get_interfaces():
            if iface["role"] in mapping:
                mapping[iface["role"]] = iface["name"]
        return mapping

    def get_routes(self) -> list[dict[str, Any]]:
        try:
            proc = subprocess.run(
                ["ip", "-j", "route", "show"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return []
            raw_routes = json.loads(proc.stdout)
            return [
                {
                    "dst": r.get("dst", ""),
                    "gateway": r.get("gateway", ""),
                    "dev": r.get("dev", ""),
                    "prefsrc": r.get("prefsrc", ""),
                    "protocol": r.get("protocol", ""),
                    "scope": r.get("scope", ""),
                }
                for r in raw_routes
            ]
        except Exception as exc:
            logger.warning("Erro ao consultar rotas do firewall: %s", exc)
            return []

    def _is_lab_flow(self, src_ip: str, dst_ip: str, sport: str, dport: str) -> bool:
        """Filtra conexões internas administrativas (8080/8090/127.0.0.1) para destacar tráfego do laboratório."""
        if sport in {"8080", "8090"} or dport in {"8080", "8090"}:
            return False
        try:
            s_obj = ipaddress.ip_address(src_ip)
            d_obj = ipaddress.ip_address(dst_ip)
            if s_obj.is_loopback or d_obj.is_loopback:
                return False
            return (s_obj in self._client_net or s_obj in self._server_net) and (
                d_obj in self._client_net or d_obj in self._server_net
            )
        except ValueError:
            return False

    def get_conntrack_connections(self, include_admin: bool = False) -> list[dict[str, Any]]:
        """Obtém conexões acompanhadas pelo Netfilter via conntrack ou /proc/net/nf_conntrack."""
        raw_lines: list[str] = []

        try:
            proc = subprocess.run(
                ["conntrack", "-L", "-o", "extended"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                raw_lines = proc.stdout.splitlines()
        except FileNotFoundError:
            pass
        except Exception as exc:
            logger.debug("conntrack CLI indisponível: %s", exc)

        if not raw_lines:
            nf_path = pathlib.Path("/proc/net/nf_conntrack")
            if nf_path.exists():
                try:
                    raw_lines = nf_path.read_text(encoding="utf-8", errors="replace").splitlines()
                except OSError:
                    raw_lines = []

        connections = self._parse_conntrack_lines(raw_lines, include_admin=include_admin)
        if connections:
            return connections

        # Caso o kernel do host não exponha nf_conntrack ao namespace não privilegiado,
        # complementa com sockets observados localmente sem fabricar dados fictícios.
        return self._fallback_ss_connections(include_admin=include_admin)

    def _parse_conntrack_lines(
        self, lines: list[str], include_admin: bool = False
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        kv_re = re.compile(r"(\w+)=([^\s]+)")

        for line in lines:
            text = line.strip()
            if not text or not text.startswith("ipv4"):
                continue
            m = CONNTRACK_LINE_RE.match(text)
            if not m:
                continue
            proto = m.group("proto").upper()
            ttl_str = m.group("ttl")
            ttl = int(ttl_str) if ttl_str and ttl_str.isdigit() else None
            rest = m.group("rest")

            tokens = rest.split()
            state = "ACTIVE"
            if tokens and tokens[0].isupper() and "=" not in tokens[0]:
                state = tokens[0]

            pairs = kv_re.findall(rest)
            # Pega a primeira tupla (direção original: origem -> destino)
            src_ip = next((v for k, v in pairs if k == "src"), "")
            dst_ip = next((v for k, v in pairs if k == "dst"), "")
            sport = next((v for k, v in pairs if k == "sport"), "—")
            dport = next((v for k, v in pairs if k == "dport"), "—")

            if not src_ip or not dst_ip:
                continue
            if not include_admin and not self._is_lab_flow(src_ip, dst_ip, sport, dport):
                continue

            flags: list[str] = []
            if "[UNREPLIED]" in rest:
                flags.append("UNREPLIED")
            if "[ASSURED]" in rest:
                flags.append("ASSURED")

            if proto == "TCP":
                if state == "ESTABLISHED":
                    category = "established"
                elif state in {"SYN_SENT", "SYN_RECV"}:
                    category = "attempt"
                else:
                    category = "closing"
            else:
                category = "attempt" if "UNREPLIED" in flags else "established"

            results.append(
                {
                    "protocol": proto,
                    "src_ip": src_ip,
                    "src_port": sport,
                    "dst_ip": dst_ip,
                    "dst_port": dport,
                    "state": state,
                    "flags": flags,
                    "ttl_sec": ttl,
                    "category": category,
                    "source": "conntrack",
                }
            )
        return results

    def _fallback_ss_connections(self, include_admin: bool = False) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        try:
            proc = subprocess.run(
                ["ss", "-tunap"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if proc.returncode != 0:
                return results
            for line in proc.stdout.splitlines()[1:]:
                cols = line.split()
                if len(cols) < 5:
                    continue
                proto = cols[0].upper()
                state = cols[1]
                local = cols[4]
                peer = cols[5] if len(cols) > 5 else ""
                if ":" not in local or ":" not in peer or peer.startswith("*"):
                    continue
                src_ip, sport = local.rsplit(":", 1)
                dst_ip, dport = peer.rsplit(":", 1)
                if src_ip.startswith("0.0.0.0") or dst_ip.startswith("0.0.0.0"):
                    continue
                if not include_admin and not self._is_lab_flow(src_ip, dst_ip, sport, dport):
                    continue
                results.append(
                    {
                        "protocol": proto,
                        "src_ip": src_ip,
                        "src_port": sport,
                        "dst_ip": dst_ip,
                        "dst_port": dport,
                        "state": state,
                        "flags": [],
                        "ttl_sec": None,
                        "category": "established" if state == "ESTAB" else "attempt",
                        "source": "ss",
                    }
                )
        except Exception:
            pass
        return results

    def get_conntrack_entries(self, include_management: bool = False) -> dict[str, Any]:
        """Retorna conexões conntrack e contadores agregados por categoria."""
        items = self.get_conntrack_connections(include_admin=include_management)
        return {
            "connections": items,
            "total": len(items),
            "established_tcp_count": sum(
                1 for c in items if c["protocol"] == "TCP" and c["category"] == "established"
            ),
            "attempt_tcp_count": sum(
                1 for c in items if c["protocol"] == "TCP" and c["category"] == "attempt"
            ),
            "closing_tcp_count": sum(
                1 for c in items if c["protocol"] == "TCP" and c["category"] == "closing"
            ),
            "udp_count": sum(1 for c in items if c["protocol"] == "UDP"),
            "icmp_count": sum(1 for c in items if c["protocol"] == "ICMP"),
        }

    def _agent_request(
        self, ip: str, path: str, method: str = "GET", body: dict[str, Any] | None = None, timeout: float = 3.0
    ) -> dict[str, Any]:
        url = f"http://{ip}:{self.diag_port}{path}"
        headers = {"X-ChatLab-Token": self.diag_token}
        raw: bytes | None = None
        if body is not None:
            raw = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=raw, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _extract_cross_subnet_gateway(self, role: str, routes: list[dict[str, Any]]) -> str:
        target_dst = self.server_subnet if role == "client" else self.client_subnet
        for r in routes:
            if r.get("dst") == target_dst and r.get("gateway"):
                dev = r.get("dev") or "eth0"
                return f"{r['gateway']} via {dev} (para {target_dst})"
        for r in routes:
            if r.get("dst") == "default" and r.get("gateway"):
                dev = r.get("dev") or "eth0"
                return f"{r['gateway']} via {dev} (default)"
        return "Não configurado"

    def list_devices(self) -> list[dict[str, Any]]:
        """Consulta informações técnicas reais dos 5 containers via agentes restritos."""
        devices_out: list[dict[str, Any]] = []
        for dev in self.devices_config:
            dev_id = dev["id"]
            role = dev["role"]
            if role == "firewall":
                ifaces = self.get_interfaces()
                routes = self.get_routes()
                ip_fwd = self.get_ip_forward_enabled()
                devices_out.append(
                    {
                        "id": dev_id,
                        "name": dev["name"],
                        "role": role,
                        "ip": dev["ip"],
                        "server_side_ip": dev.get("server_side_ip", self.firewall_server_ip),
                        "network": f"{self.client_subnet} ↔ {self.server_subnet}",
                        "interfaces": ifaces,
                        "routes": routes,
                        "gateway": f"Roteador/Firewall (ip_forward={'1' if ip_fwd else '0'})",
                        "connectivity_status": "confirmed" if ip_fwd else "unavailable",
                        "connectivity_label": (
                            "Encaminhamento IPv4 ativo" if ip_fwd else "Encaminhamento desativado"
                        ),
                        "agent_online": True,
                        "service_status": {"ip_forward": ip_fwd},
                    }
                )
                continue

            network_label = (
                f"rede_clientes ({self.client_subnet})"
                if role == "client"
                else f"rede_servidor ({self.server_subnet})"
            )
            try:
                info = self._agent_request(dev["ip"], "/info", method="GET", timeout=2.5)
                routes = info.get("routes", [])
                ifaces = info.get("interfaces", [])
                gateway = self._extract_cross_subnet_gateway(role, routes)
                svc_status = info.get("chat_client") or info.get("service_status") or {}

                cached_link = self._topology_cache.get(dev_id)
                if role == "client":
                    chat_state = (svc_status or {}).get("state")
                    if cached_link:
                        conn_status = cached_link["status"]
                        conn_label = cached_link["status_label"]
                    elif chat_state == "connected":
                        conn_status = "confirmed"
                        conn_label = "Sessão TCP conectada"
                    elif chat_state == "unavailable":
                        conn_status = "unavailable"
                        conn_label = "Comunicação indisponível"
                    else:
                        conn_status = "unverified"
                        conn_label = "Estado ainda não verificado"
                else:
                    chat_info = (svc_status or {}).get("chat", {})
                    conn_status = "confirmed" if chat_info.get("running") else "unavailable"
                    conn_label = (
                        f"Servidor TCP :{chat_info.get('tcp_port', 5000)} ativo"
                        if chat_info.get("running")
                        else "Serviço parado"
                    )

                devices_out.append(
                    {
                        "id": dev_id,
                        "name": dev["name"],
                        "role": role,
                        "ip": dev["ip"],
                        "network": network_label,
                        "hostname": info.get("hostname", dev_id),
                        "interfaces": ifaces,
                        "routes": routes,
                        "gateway": gateway,
                        "connectivity_status": conn_status,
                        "connectivity_label": conn_label,
                        "agent_online": True,
                        "service_status": svc_status,
                    }
                )
            except Exception as exc:
                devices_out.append(
                    {
                        "id": dev_id,
                        "name": dev["name"],
                        "role": role,
                        "ip": dev["ip"],
                        "network": network_label,
                        "interfaces": [],
                        "routes": [],
                        "gateway": "Indisponível",
                        "connectivity_status": "unavailable",
                        "connectivity_label": "Agente interno inacessível",
                        "agent_online": False,
                        "error": str(exc),
                    }
                )
        return devices_out

    def get_topology(self, verify_now: bool = False, chat_port: int = 5000) -> dict[str, Any]:
        """Retorna topologia completa com estado real de comunicação observado (sem inferir por regra)."""
        server_dev = next((d for d in self.devices_config if d["role"] == "server"), None)
        server_ip = server_dev["ip"] if server_dev else "172.28.20.10"
        clients = [d for d in self.devices_config if d["role"] == "client"]

        server_online = False
        server_status: dict[str, Any] = {}
        try:
            health = self._agent_request(server_ip, "/health", method="GET", timeout=2.0)
            server_online = health.get("status") == "ok"
            server_status = health.get("chat", {})
        except Exception:
            server_online = False

        links: list[dict[str, Any]] = []
        for client in clients:
            cid = client["id"]
            cip = client["ip"]
            chat_state = None
            try:
                cinfo = self._agent_request(cip, "/info", method="GET", timeout=2.0)
                chat_state = (cinfo.get("chat_client") or {}).get("state")
            except Exception:
                chat_state = None

            if verify_now:
                try:
                    probe = self._agent_request(
                        cip,
                        "/diag/tcp",
                        method="POST",
                        body={"target_ip": server_ip, "port": chat_port, "timeout": 2.2},
                        timeout=4.5,
                    )
                    if probe.get("reachable"):
                        link_obj = {
                            "client_id": cid,
                            "client_name": client["name"],
                            "client_ip": cip,
                            "server_ip": server_ip,
                            "port": chat_port,
                            "status": "confirmed",
                            "status_label": "Comunicação confirmada",
                            "detail": probe.get("detail", "Teste TCP bem-sucedido."),
                            "elapsed_ms": probe.get("elapsed_ms"),
                            "chat_state": chat_state,
                        }
                    else:
                        link_obj = {
                            "client_id": cid,
                            "client_name": client["name"],
                            "client_ip": cip,
                            "server_ip": server_ip,
                            "port": chat_port,
                            "status": "unavailable",
                            "status_label": "Comunicação indisponível",
                            "detail": probe.get("detail", "Teste TCP falhou."),
                            "elapsed_ms": probe.get("elapsed_ms"),
                            "chat_state": chat_state,
                        }
                except Exception as exc:
                    link_obj = {
                        "client_id": cid,
                        "client_name": client["name"],
                        "client_ip": cip,
                        "server_ip": server_ip,
                        "port": chat_port,
                        "status": "unavailable",
                        "status_label": "Comunicação indisponível",
                        "detail": f"Falha ao executar sonda no cliente: {exc}",
                        "elapsed_ms": None,
                        "chat_state": chat_state,
                    }
                self._topology_cache[cid] = link_obj
                links.append(link_obj)
            else:
                cached = self._topology_cache.get(cid)
                if cached:
                    links.append({**cached, "chat_state": chat_state})
                else:
                    links.append(
                        {
                            "client_id": cid,
                            "client_name": client["name"],
                            "client_ip": cip,
                            "server_ip": server_ip,
                            "port": chat_port,
                            "status": "unverified",
                            "status_label": "Estado ainda não verificado",
                            "detail": "Clique em 'Verificar conectividade' para testar via socket TCP real.",
                            "elapsed_ms": None,
                            "chat_state": chat_state,
                        }
                    )

        if verify_now:
            self._last_verified_at = time.strftime("%H:%M:%S")

        return {
            "client_subnet": self.client_subnet,
            "server_subnet": self.server_subnet,
            "firewall": {
                "client_ip": self.firewall_client_ip,
                "server_ip": self.firewall_server_ip,
                "ip_forward": self.get_ip_forward_enabled(),
                "interfaces": self.get_interfaces(),
            },
            "server": {
                "ip": server_ip,
                "port": chat_port,
                "online": server_online,
                "status": server_status,
            },
            "links": links,
            "last_verified_at": self._last_verified_at,
        }
