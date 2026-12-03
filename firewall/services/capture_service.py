"""Serviço real de captura de pacotes nas interfaces do firewall via tcpdump."""

from __future__ import annotations

import ipaddress
import logging
import pathlib
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime
from typing import Any

logger = logging.getLogger("chatlab.firewall.capture")

MAX_CAPTURE_PACKETS = 200
MAX_CAPTURE_DURATION_SEC = 30
IFACE_RE = re.compile(r"^[a-zA-Z0-9_.\-]{1,15}$")

TCPDUMP_LINE_RE = re.compile(
    r"^(?P<ts>\d{2}:\d{2}:\d{2}\.\d+)\s+(?:(?P<ifname>\S+)\s+(?:In|Out|B|P)\s+)?IP\s+"
    r"(?P<src>[^\s>]+)\s+>\s+(?P<dst>[^:]+):\s+(?P<details>.*)$"
)
FLAGS_RE = re.compile(r"Flags\s+\[([^\]]+)\]")
LENGTH_RE = re.compile(r"length\s+(\d+)")


class CaptureValidationError(ValueError):
    """Erro de validação nos filtros da captura de pacotes."""


def _split_endpoint(endpoint: str, has_ports: bool) -> tuple[str, str]:
    cleaned = endpoint.strip().rstrip(":")
    if has_ports and cleaned.count(".") >= 4:
        ip_part, port_part = cleaned.rsplit(".", 1)
        if port_part.isdigit():
            return ip_part, port_part
    return cleaned, "—"


def parse_tcpdump_lines(lines: list[str], default_iface: str = "") -> list[dict[str, Any]]:
    """Extrai campos estruturados da saída real do tcpdump (-nn -tt / -n)."""
    packets: list[dict[str, Any]] = []
    for line in lines:
        raw = line.strip()
        if not raw or raw.startswith("tcpdump:") or "packets captured" in raw or "packets received" in raw:
            continue
        m = TCPDUMP_LINE_RE.match(raw)
        if not m:
            continue

        ts = m.group("ts")
        ifname = m.group("ifname") or default_iface
        details = m.group("details")

        upper_details = details.upper()
        if "ICMP" in upper_details:
            proto = "ICMP"
            has_ports = False
        elif "UDP" in upper_details or "DOMAIN" in upper_details:
            proto = "UDP"
            has_ports = True
        elif "FLAGS [" in upper_details or "TCP" in upper_details:
            proto = "TCP"
            has_ports = True
        else:
            proto = "IP"
            has_ports = True

        src_ip, src_port = _split_endpoint(m.group("src"), has_ports)
        dst_ip, dst_port = _split_endpoint(m.group("dst"), has_ports)

        flags_m = FLAGS_RE.search(details)
        tcp_flags = f"[{flags_m.group(1)}]" if flags_m else "—"

        len_m = LENGTH_RE.search(details)
        pkt_len = int(len_m.group(1)) if len_m else 0

        packets.append(
            {
                "timestamp": ts,
                "interface": ifname,
                "src_ip": src_ip,
                "src_port": src_port,
                "dst_ip": dst_ip,
                "dst_port": dst_port,
                "protocol": proto,
                "tcp_flags": tcp_flags,
                "length": pkt_len,
                "summary": details[:180],
            }
        )
    return packets


def build_safe_bpf_tokens(
    ip_filter: str = "",
    protocol: str = "",
    port: str | int | None = None,
) -> list[str]:
    """Constrói tokens de filtro BPF validados sem interpolação insegura."""
    clauses: list[list[str]] = []

    ip_clean = (ip_filter or "").strip()
    if ip_clean and ip_clean.lower() not in {"any", "all", "qualquer", "*"}:
        try:
            if "/" in ip_clean:
                net = ipaddress.ip_network(ip_clean, strict=False)
                if net.version != 4:
                    raise CaptureValidationError("Filtro de rede deve ser IPv4.")
                clauses.append(["net", str(net)])
            else:
                addr = ipaddress.ip_address(ip_clean)
                if addr.version != 4:
                    raise CaptureValidationError("Filtro de IP deve ser IPv4.")
                clauses.append(["host", str(addr)])
        except ValueError as exc:
            raise CaptureValidationError(f"Filtro IP inválido: '{ip_clean}'.") from exc

    proto_clean = (protocol or "").strip().lower()
    if proto_clean and proto_clean not in {"all", "any", "qualquer", "*"}:
        if proto_clean not in {"tcp", "udp", "icmp"}:
            raise CaptureValidationError("Protocolo de captura deve ser tcp, udp, icmp ou todos.")
        clauses.append([proto_clean])

    if port not in (None, "", "any", "qualquer", "*"):
        if proto_clean == "icmp":
            raise CaptureValidationError("Filtro de porta não se aplica ao protocolo ICMP.")
        try:
            port_num = int(str(port).strip())
        except ValueError as exc:
            raise CaptureValidationError("Porta de captura inválida.") from exc
        if not (1 <= port_num <= 65535):
            raise CaptureValidationError("Porta deve estar entre 1 e 65535.")
        clauses.append(["port", str(port_num)])
    elif proto_clean != "icmp":
        # Evita poluir capturas amplas com o próprio tráfego administrativo Web/diagnóstico
        clauses.append(["not", "port", "8080", "and", "not", "port", "8090"])

    tokens: list[str] = []
    for i, clause in enumerate(clauses):
        if i > 0:
            tokens.append("and")
        tokens.extend(clause)
    return tokens


class CaptureService:
    """Controla capturas tcpdump reais com limites de pacotes, duração e exportação PCAP."""

    def __init__(self, capture_dir: str = "/tmp/chatlab_captures") -> None:
        self.capture_dir = pathlib.Path(capture_dir)
        self.capture_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._active_procs: list[subprocess.Popen[bytes]] = []
        self._running = False
        self._session_id: str | None = None
        self._started_at: str | None = None
        self._mode: str = "single"
        self._interfaces: list[str] = []
        self._pcap_files: dict[str, pathlib.Path] = {}
        self._max_packets = 50
        self._max_duration = 10
        self._bpf_tokens: list[str] = []
        self._role_interfaces: dict[str, str] = {"rede_clientes": "eth0", "rede_servidor": "eth1"}
        self._last_error: str = ""

    def start_capture(
        self,
        config: dict[str, Any] | str = "any",
        ip_filter: str = "",
        protocol: str = "all",
        port: str | int | None = None,
        max_packets: int = 50,
        max_duration: int = 12,
        role_interfaces: dict[str, str] | None = None,
        interfaces_info: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if isinstance(config, dict):
            interface = str(config.get("interface", "any"))
            ip_filter = str(config.get("ip_filter") or config.get("ip") or "")
            protocol = str(config.get("protocol", "all"))
            port = config.get("port")
            max_packets = config.get("max_packets", 50)
            max_duration = config.get("max_duration", 12)
            if config.get("role_interfaces"):
                role_interfaces = config.get("role_interfaces")
        else:
            interface = str(config or "any")

        if role_interfaces is None and interfaces_info:
            derived: dict[str, str] = {}
            for iface in interfaces_info:
                role = iface.get("role")
                name = iface.get("name")
                if role in {"rede_clientes", "rede_servidor"} and name:
                    derived[role] = name
            if "rede_clientes" in derived and "rede_servidor" in derived:
                role_interfaces = derived

        with self._lock:
            if self._running:
                self._stop_locked()

            try:
                pkt_limit = max(1, min(int(max_packets), MAX_CAPTURE_PACKETS))
                dur_limit = max(1, min(int(max_duration), MAX_CAPTURE_DURATION_SEC))
            except (TypeError, ValueError) as exc:
                raise CaptureValidationError("Limites de captura inválidos.") from exc

            bpf_tokens = build_safe_bpf_tokens(ip_filter=ip_filter, protocol=protocol, port=port)
            iface_clean = (interface or "any").strip()

            # Limpa arquivos antigos mantendo disco enxuto
            for old in self.capture_dir.glob("*.pcap"):
                try:
                    old.unlink()
                except OSError:
                    pass

            session_id = uuid.uuid4().hex[:10]
            procs: list[subprocess.Popen[bytes]] = []
            pcap_map: dict[str, pathlib.Path] = {}
            self._last_error = ""

            if iface_clean == "comparative":
                mapping = role_interfaces or {"rede_clientes": "eth0", "rede_servidor": "eth1"}
                self._role_interfaces = dict(mapping)
                target_ifaces = [mapping["rede_clientes"], mapping["rede_servidor"]]
                mode = "comparative"
            else:
                if iface_clean != "any" and not IFACE_RE.match(iface_clean):
                    raise CaptureValidationError(f"Interface inválida: '{iface_clean}'.")
                if role_interfaces:
                    self._role_interfaces = dict(role_interfaces)
                target_ifaces = [iface_clean]
                mode = "single"

            for ifname in target_ifaces:
                pcap_path = self.capture_dir / f"chatlab_{session_id}_{ifname}.pcap"
                cmd = [
                    "tcpdump",
                    "-i",
                    ifname,
                    "-nn",
                    "-U",
                    "-s",
                    "256",
                    "-c",
                    str(pkt_limit),
                    "-w",
                    str(pcap_path),
                    *bpf_tokens,
                ]
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                )
                procs.append(proc)
                pcap_map[ifname] = pcap_path

            self._active_procs = procs
            self._running = True
            self._session_id = session_id
            self._started_at = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
            self._mode = mode
            self._interfaces = target_ifaces
            self._pcap_files = pcap_map
            self._max_packets = pkt_limit
            self._max_duration = dur_limit
            self._bpf_tokens = bpf_tokens

            # Pequena espera para capturar eventuais falhas imediatas de sintaxe/interface do tcpdump
            time.sleep(0.15)
            for proc in self._active_procs:
                rc = proc.poll()
                if rc is not None and rc != 0:
                    err_txt = ""
                    if proc.stderr:
                        err_txt = proc.stderr.read().decode("utf-8", errors="replace").strip()
                    self._last_error = err_txt or f"tcpdump encerrou com código {rc}."

            threading.Thread(
                target=self._watchdog_thread,
                args=(session_id, dur_limit),
                name=f"tcpdump-watchdog-{session_id}",
                daemon=True,
            ).start()

            return self.get_status()

    def _watchdog_thread(self, session_id: str, duration: int) -> None:
        deadline = time.monotonic() + duration
        while time.monotonic() < deadline:
            time.sleep(0.4)
            with self._lock:
                if not self._running or self._session_id != session_id:
                    return
                if all(p.poll() is not None for p in self._active_procs):
                    self._running = False
                    return
        with self._lock:
            if self._running and self._session_id == session_id:
                self._stop_locked()

    def _stop_locked(self) -> None:
        for proc in self._active_procs:
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        self._running = False

    def stop_capture(self, capture_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            if capture_id and self._session_id and capture_id != self._session_id:
                return self.get_status()
            self._stop_locked()
            return self.get_status()

    def _read_pcap_packets(self, pcap_path: pathlib.Path, iface_name: str) -> list[dict[str, Any]]:
        if not pcap_path.exists() or pcap_path.stat().st_size <= 24:
            return []
        try:
            proc = subprocess.run(
                ["tcpdump", "-nn", "-r", str(pcap_path)],
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
            )
            if proc.returncode != 0 and not proc.stdout:
                return []
            return parse_tcpdump_lines(proc.stdout.splitlines(), default_iface=iface_name)
        except Exception as exc:
            logger.warning("Erro ao decodificar PCAP %s: %s", pcap_path, exc)
            return []

    def get_capture_status(self, capture_id: str | None = None) -> dict[str, Any]:
        return self.get_status()

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            if self._running and all(p.poll() is not None for p in self._active_procs):
                self._running = False

            by_interface: dict[str, list[dict[str, Any]]] = {}
            all_packets: list[dict[str, Any]] = []
            available_pcaps: list[str] = []

            for ifname, path in self._pcap_files.items():
                pkts = self._read_pcap_packets(path, iface_name=ifname)
                by_interface[ifname] = pkts
                all_packets.extend(pkts)
                if path.exists() and path.stat().st_size > 0:
                    available_pcaps.append(ifname)

            all_packets.sort(key=lambda item: item.get("timestamp", ""))

            return {
                "has_capture": self._session_id is not None,
                "running": self._running,
                "capture_id": self._session_id,
                "session_id": self._session_id,
                "started_at": self._started_at,
                "mode": self._mode,
                "interfaces": list(self._interfaces),
                "role_interfaces": dict(self._role_interfaces),
                "max_packets": self._max_packets,
                "max_duration": self._max_duration,
                "bpf_expression": " ".join(self._bpf_tokens),
                "total_packets": len(all_packets),
                "packets": all_packets,
                "by_interface": by_interface,
                "available_pcaps": available_pcaps,
                "error": self._last_error,
            }

    def get_pcap_path(
        self, capture_id: str | None = None, ifname: str | None = None, interface: str | None = None
    ) -> pathlib.Path | None:
        with self._lock:
            if not self._pcap_files:
                return None
            if capture_id and self._session_id and capture_id != self._session_id:
                return None
            target_iface = ifname or interface
            if target_iface and target_iface in self._pcap_files:
                candidate = self._pcap_files[target_iface]
                return candidate if candidate.exists() else None
            first = next(iter(self._pcap_files.values()))
            return first if first.exists() else None
