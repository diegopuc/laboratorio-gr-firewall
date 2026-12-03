"""Gerenciamento real e seguro de regras iptables para o ChatLab Firewall Manager."""

from __future__ import annotations

import ipaddress
import logging
import re
import subprocess
import threading
import time
import uuid
from typing import Any

logger = logging.getLogger("chatlab.firewall.iptables")

VALID_CHAINS = ("FORWARD", "INPUT", "OUTPUT")
LAB_CHAIN_MAP = {
    "FORWARD": "CHATLAB_FORWARD",
    "INPUT": "CHATLAB_INPUT",
    "OUTPUT": "CHATLAB_OUTPUT",
}
VALID_PROTOCOLS = ("all", "tcp", "udp", "icmp")
VALID_ACTIONS = ("ACCEPT", "DROP", "REJECT", "LOG")
VALID_REJECT_TYPES = (
    "",
    "tcp-reset",
    "icmp-port-unreachable",
    "icmp-host-unreachable",
    "icmp-net-unreachable",
    "icmp-admin-prohibited",
)
VALID_CTSTATES = frozenset({"NEW", "ESTABLISHED", "RELATED", "INVALID"})
IFACE_PATTERN = re.compile(r"^[a-zA-Z0-9_.\-]{1,15}$")


class FirewallValidationError(ValueError):
    """Erro de validação nos parâmetros de uma regra de firewall."""


def normalize_ip_or_subnet(value: Any, field_name: str = "endereço") -> str:
    """Valida e normaliza um IPv4 ou sub-rede CIDR IPv4 (vazio/'any' = qualquer)."""
    if value is None:
        return ""
    cleaned = str(value).strip()
    if not cleaned or cleaned.lower() in {"any", "all", "todos", "qualquer", "0.0.0.0/0", "*"}:
        return ""
    try:
        if "/" in cleaned:
            net = ipaddress.ip_network(cleaned, strict=False)
            if net.version != 4:
                raise FirewallValidationError(f"O campo {field_name} deve usar IPv4.")
            if net.prefixlen == 0:
                return ""
            return str(net)
        addr = ipaddress.ip_address(cleaned)
        if addr.version != 4:
            raise FirewallValidationError(f"O campo {field_name} deve usar IPv4.")
        return str(addr)
    except ValueError as exc:
        raise FirewallValidationError(
            f"Valor inválido para {field_name}: '{cleaned}'. Informe um endereço IPv4 ou CIDR válido."
        ) from exc


def normalize_port(value: Any, protocol: str, field_name: str = "porta") -> str:
    """Valida número de porta (1-65535) ou intervalo start:end para TCP/UDP."""
    if value is None:
        return ""
    cleaned = str(value).strip()
    if not cleaned or cleaned.lower() in {"any", "all", "qualquer", "*"}:
        return ""
    if protocol not in {"tcp", "udp"}:
        raise FirewallValidationError(
            f"Filtro de {field_name} exige protocolo TCP ou UDP (protocolo atual: {protocol.upper()})."
        )
    if ":" in cleaned:
        parts = cleaned.split(":")
        if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
            raise FirewallValidationError(
                f"Intervalo de {field_name} inválido: '{cleaned}'. Use o formato inicio:fim (ex.: 5000:5010)."
            )
        start_p, end_p = int(parts[0]), int(parts[1])
        if not (1 <= start_p <= end_p <= 65535):
            raise FirewallValidationError(
                f"Intervalo de {field_name} fora dos limites permitidos (1 a 65535)."
            )
        return f"{start_p}:{end_p}"
    if not cleaned.isdigit():
        raise FirewallValidationError(f"O campo {field_name} deve conter um número entre 1 e 65535.")
    port_num = int(cleaned)
    if not (1 <= port_num <= 65535):
        raise FirewallValidationError(f"O campo {field_name} deve estar entre 1 e 65535.")
    return str(port_num)


def normalize_interface(
    value: Any, chain: str, direction: str, allowed_interfaces: set[str] | None = None
) -> str:
    if value is None:
        return ""
    cleaned = str(value).strip()
    if not cleaned or cleaned.lower() in {"any", "all", "qualquer", "*"}:
        return ""
    if cleaned == "lo" or not IFACE_PATTERN.match(cleaned):
        raise FirewallValidationError(f"Nome de interface inválido: '{cleaned}'.")
    if direction == "in" and chain == "OUTPUT":
        raise FirewallValidationError("A cadeia OUTPUT não permite filtro por interface de entrada (-i).")
    if direction == "out" and chain == "INPUT":
        raise FirewallValidationError("A cadeia INPUT não permite filtro por interface de saída (-o).")
    if allowed_interfaces is not None and cleaned not in allowed_interfaces:
        raise FirewallValidationError(
            f"Interface '{cleaned}' não encontrada no firewall. Interfaces válidas: {', '.join(sorted(allowed_interfaces))}."
        )
    return cleaned


def normalize_ctstate(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        tokens = [str(v).strip().upper() for v in value if str(v).strip()]
    else:
        cleaned = str(value).strip()
        if not cleaned or cleaned.lower() in {"any", "all", "qualquer"}:
            return ""
        tokens = [t.strip().upper() for t in cleaned.split(",") if t.strip()]
    if not tokens:
        return ""
    invalid = [t for t in tokens if t not in VALID_CTSTATES]
    if invalid:
        raise FirewallValidationError(
            f"Estado(s) conntrack inválido(s): {', '.join(invalid)}. "
            f"Permitidos: {', '.join(sorted(VALID_CTSTATES))}."
        )
    deduped = list(dict.fromkeys(tokens))
    return ",".join(deduped)


def _pick_first(raw: dict[str, Any], *keys: str) -> Any:
    for k in keys:
        if k in raw and raw[k] is not None:
            return raw[k]
    return None


def validate_rule_spec(
    raw: dict[str, Any], allowed_interfaces: set[str] | None = None
) -> dict[str, Any]:
    """Valida integralmente uma especificação de regra e retorna dicionário normalizado."""
    chain = str(raw.get("chain", "FORWARD")).strip().upper()
    if chain not in VALID_CHAINS:
        raise FirewallValidationError(
            f"Cadeia inválida: '{chain}'. Utilize FORWARD, INPUT ou OUTPUT."
        )

    protocol = str(raw.get("protocol", "all")).strip().lower()
    if protocol in {"any", "qualquer", "*"} or not protocol:
        protocol = "all"
    if protocol not in VALID_PROTOCOLS:
        raise FirewallValidationError(
            f"Protocolo inválido: '{protocol}'. Utilize all, tcp, udp ou icmp."
        )

    src_val = _pick_first(raw, "src", "src_ip", "raw_src")
    dst_val = _pick_first(raw, "dst", "dst_ip", "raw_dst")
    sport_val = _pick_first(raw, "sport", "src_port")
    dport_val = _pick_first(raw, "dport", "dst_port")
    in_iface_val = _pick_first(raw, "in_iface", "in_interface")
    out_iface_val = _pick_first(raw, "out_iface", "out_interface")

    src = normalize_ip_or_subnet(src_val, "endereço/sub-rede de origem")
    dst = normalize_ip_or_subnet(dst_val, "endereço/sub-rede de destino")
    sport = normalize_port(sport_val, protocol, "porta de origem")
    dport = normalize_port(dport_val, protocol, "porta de destino")
    in_iface = normalize_interface(in_iface_val, chain, "in", allowed_interfaces)
    out_iface = normalize_interface(out_iface_val, chain, "out", allowed_interfaces)
    ctstate = normalize_ctstate(raw.get("ctstate"))

    action = str(raw.get("action", "DROP")).strip().upper()
    if action not in VALID_ACTIONS:
        raise FirewallValidationError(
            f"Ação inválida: '{action}'. Utilize ACCEPT, DROP, REJECT ou LOG."
        )

    reject_with = str(raw.get("reject_with", "")).strip().lower()
    if action == "REJECT":
        if not reject_with:
            reject_with = "tcp-reset" if protocol == "tcp" else "icmp-port-unreachable"
        if reject_with not in VALID_REJECT_TYPES:
            raise FirewallValidationError(f"Modalidade de REJECT inválida: '{reject_with}'.")
        if reject_with == "tcp-reset" and protocol != "tcp":
            raise FirewallValidationError(
                "A modalidade 'tcp-reset' somente pode ser utilizada quando o protocolo é TCP."
            )
    else:
        reject_with = ""

    description = "".join(
        ch for ch in str(raw.get("description", "")) if ch >= " "
    ).strip()[:140]

    enabled = bool(raw.get("enabled", True))

    return {
        "chain": chain,
        "src": src,
        "dst": dst,
        "protocol": protocol,
        "sport": sport,
        "dport": dport,
        "in_iface": in_iface,
        "out_iface": out_iface,
        "ctstate": ctstate,
        "action": action,
        "reject_with": reject_with,
        "description": description,
        "enabled": enabled,
    }


def build_iptables_match_args(rule: dict[str, Any]) -> list[str]:
    """Constrói lista segura de argumentos de correspondência e alvo para o comando iptables."""
    args: list[str] = []

    if rule.get("in_iface"):
        args.extend(["-i", rule["in_iface"]])
    if rule.get("out_iface"):
        args.extend(["-o", rule["out_iface"]])
    if rule.get("src"):
        args.extend(["-s", rule["src"]])
    if rule.get("dst"):
        args.extend(["-d", rule["dst"]])

    proto = rule.get("protocol", "all")
    if proto and proto != "all":
        args.extend(["-p", proto])

    if rule.get("sport"):
        args.extend(["--sport", str(rule["sport"])])
    if rule.get("dport"):
        args.extend(["--dport", str(rule["dport"])])

    if rule.get("ctstate"):
        args.extend(["-m", "conntrack", "--ctstate", rule["ctstate"]])

    action = rule["action"]
    args.extend(["-j", action])
    if action == "REJECT" and rule.get("reject_with"):
        args.extend(["--reject-with", rule["reject_with"]])
    elif action == "LOG":
        prefix = f"CHATLAB-{rule['chain']}: "
        args.extend(["--log-prefix", prefix, "--log-level", "4"])

    return args


def format_educational_command(rule: dict[str, Any], order: int = 1) -> str:
    """Gera a representação didática do comando iptables equivalente para exibição ao aluno."""
    args = ["iptables", "-I", rule["chain"], str(order)] + build_iptables_match_args(rule)
    if len(args) <= 6:
        return " ".join(args)
    lines = [f"{args[0]} {args[1]} {args[2]} {args[3]} \\"]
    i = 4
    while i < len(args):
        flag = args[i]
        if i + 1 < len(args) and flag.startswith("-"):
            pair = f"  {flag} {args[i + 1]}"
            i += 2
            if i + 1 < len(args) and args[i] in {"--ctstate", "--reject-with", "--log-prefix"}:
                val = f'"{args[i + 1]}"' if " " in args[i + 1] else args[i + 1]
                pair += f" {args[i]} {val}"
                i += 2
                if i + 1 < len(args) and args[i] == "--log-level":
                    pair += f" {args[i]} {args[i + 1]}"
                    i += 2
        else:
            pair = f"  {flag}"
            i += 1
        suffix = " \\" if i < len(args) else ""
        lines.append(pair + suffix)
    return "\n".join(lines)


class FirewallService:
    """Serviço principal de manipulação do subsistema Linux iptables do container firewall."""

    def __init__(
        self,
        client_subnet: str = "172.28.10.0/24",
        server_subnet: str = "172.28.20.0/24",
        web_port: int = 8080,
        diag_port: int = 8090,
        dry_run: bool = False,
    ) -> None:
        self.client_subnet = client_subnet
        self.server_subnet = server_subnet
        self.web_port = web_port
        self.diag_port = diag_port
        self.dry_run = dry_run

        self._lock = threading.RLock()
        self._rules: list[dict[str, Any]] = []
        self._history_samples: list[dict[str, Any]] = []

    def _run_iptables(self, args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
        if self.dry_run:
            return subprocess.CompletedProcess(
                args=["iptables", *args], returncode=0, stdout="", stderr=""
            )
        cmd = ["iptables", "-w", "3", *args]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if check and proc.returncode != 0:
            err_msg = (proc.stderr or proc.stdout or "erro desconhecido").strip()
            raise RuntimeError(f"Falha ao executar iptables ({' '.join(args)}): {err_msg}")
        return proc

    def get_system_interfaces(self) -> set[str]:
        if self.dry_run:
            return {"eth0", "eth1"}
        try:
            proc = subprocess.run(
                ["ip", "-o", "link", "show"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            names: set[str] = set()
            for line in proc.stdout.splitlines():
                parts = line.split(":", 2)
                if len(parts) >= 2:
                    ifname = parts[1].split("@")[0].strip()
                    if ifname and ifname != "lo":
                        names.add(ifname)
            return names or {"eth0", "eth1"}
        except Exception:
            return {"eth0", "eth1"}

    def initialize_default_firewall(self) -> list[dict[str, Any]]:
        """Configura cadeias dedicadas do laboratório, proteção administrativa e regras iniciais."""
        with self._lock:
            if not self.dry_run:
                self._setup_base_chains()

            self._rules = [
                {
                    "id": "init-fwd-c2s",
                    "chain": "FORWARD",
                    "src": self.client_subnet,
                    "dst": self.server_subnet,
                    "protocol": "all",
                    "sport": "",
                    "dport": "",
                    "in_iface": "",
                    "out_iface": "",
                    "ctstate": "",
                    "action": "ACCEPT",
                    "reject_with": "",
                    "description": "Configuração inicial: permite tráfego da rede dos clientes para a rede do servidor",
                    "enabled": True,
                    "saved_packets": 0,
                    "saved_bytes": 0,
                },
                {
                    "id": "init-fwd-s2c",
                    "chain": "FORWARD",
                    "src": self.server_subnet,
                    "dst": self.client_subnet,
                    "protocol": "all",
                    "sport": "",
                    "dport": "",
                    "in_iface": "",
                    "out_iface": "",
                    "ctstate": "",
                    "action": "ACCEPT",
                    "reject_with": "",
                    "description": "Configuração inicial: permite tráfego de retorno da rede do servidor para os clientes",
                    "enabled": True,
                    "saved_packets": 0,
                    "saved_bytes": 0,
                },
            ]
            self._sync_all_chains_locked(preserve_counters=False)
            self._history_samples.clear()
            return self.list_rules()

    def _setup_base_chains(self) -> None:
        self._run_iptables(["-P", "INPUT", "ACCEPT"])
        self._run_iptables(["-P", "OUTPUT", "ACCEPT"])
        self._run_iptables(["-P", "FORWARD", "DROP"])

        self._run_iptables(["-F", "INPUT"])
        self._run_iptables(["-F", "OUTPUT"])
        self._run_iptables(["-F", "FORWARD"])

        for lab_chain in LAB_CHAIN_MAP.values():
            self._run_iptables(["-N", lab_chain], check=False)
            self._run_iptables(["-F", lab_chain])

        self._run_iptables(["-N", "CHATLAB_CT_TOUCH"], check=False)
        self._run_iptables(["-F", "CHATLAB_CT_TOUCH"], check=False)

        # Proteção administrativa fixa na cadeia INPUT
        self._run_iptables(["-A", "INPUT", "-i", "lo", "-j", "ACCEPT"])
        self._run_iptables(
            ["-A", "INPUT", "-p", "tcp", "--dport", str(self.web_port), "-j", "ACCEPT"]
        )
        self._run_iptables(
            ["-A", "INPUT", "-p", "tcp", "--sport", str(self.diag_port), "-j", "ACCEPT"]
        )
        self._run_iptables(["-A", "INPUT", "-p", "udp", "--sport", "53", "-j", "ACCEPT"])
        self._run_iptables(["-A", "INPUT", "-j", LAB_CHAIN_MAP["INPUT"]])

        # Proteção administrativa fixa na cadeia OUTPUT
        self._run_iptables(["-A", "OUTPUT", "-o", "lo", "-j", "ACCEPT"])
        self._run_iptables(
            ["-A", "OUTPUT", "-p", "tcp", "--sport", str(self.web_port), "-j", "ACCEPT"]
        )
        self._run_iptables(
            ["-A", "OUTPUT", "-p", "tcp", "--dport", str(self.diag_port), "-j", "ACCEPT"]
        )
        self._run_iptables(["-A", "OUTPUT", "-p", "udp", "--dport", "53", "-j", "ACCEPT"])
        self._run_iptables(["-A", "OUTPUT", "-j", LAB_CHAIN_MAP["OUTPUT"]])

        # Ativa observação conntrack sem aceitar/descartar pacotes antes das regras experimentais
        self._run_iptables(
            [
                "-A",
                "FORWARD",
                "-m",
                "conntrack",
                "--ctstate",
                "NEW,ESTABLISHED,RELATED,INVALID",
                "-j",
                "CHATLAB_CT_TOUCH",
            ],
            check=False,
        )
        self._run_iptables(["-A", "FORWARD", "-j", LAB_CHAIN_MAP["FORWARD"]])

    def _read_chain_kernel_counters(
        self, chain: str
    ) -> tuple[list[tuple[int, int]], tuple[int, int]]:
        if self.dry_run:
            enabled = [r for r in self._rules if r["chain"] == chain and r["enabled"]]
            return [(r.get("saved_packets", 0), r.get("saved_bytes", 0)) for r in enabled], (0, 0)

        lab_chain = LAB_CHAIN_MAP[chain]
        proc = self._run_iptables(["-L", lab_chain, "-v", "-n", "-x"], check=False)
        rule_counters: list[tuple[int, int]] = []
        if proc.returncode == 0:
            lines = proc.stdout.splitlines()
            for line in lines[2:]:
                parts = line.split()
                if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
                    rule_counters.append((int(parts[0]), int(parts[1])))

        policy_counters = (0, 0)
        proc_base = self._run_iptables(["-L", chain, "-v", "-n", "-x"], check=False)
        if proc_base.returncode == 0 and proc_base.stdout:
            first_line = proc_base.stdout.splitlines()[0]
            m = re.search(r"policy\s+\w+\s+(\d+)\s+packets,\s+(\d+)\s+bytes", first_line)
            if m:
                policy_counters = (int(m.group(1)), int(m.group(2)))

        return rule_counters, policy_counters

    def _snapshot_counters_into_memory_locked(self) -> None:
        for chain in VALID_CHAINS:
            counters, _ = self._read_chain_kernel_counters(chain)
            enabled_rules = [r for r in self._rules if r["chain"] == chain and r["enabled"]]
            for idx, r in enumerate(enabled_rules):
                if idx < len(counters):
                    r["saved_packets"], r["saved_bytes"] = counters[idx]

    def _sync_chain_locked(self, chain: str, preserve_counters: bool = True) -> None:
        if self.dry_run:
            return
        lab_chain = LAB_CHAIN_MAP[chain]
        self._run_iptables(["-F", lab_chain])

        enabled_rules = [r for r in self._rules if r["chain"] == chain and r["enabled"]]
        for rule in enabled_rules:
            match_args = build_iptables_match_args(rule)
            pkts = int(rule.get("saved_packets", 0)) if preserve_counters else 0
            bts = int(rule.get("saved_bytes", 0)) if preserve_counters else 0
            if pkts > 0 or bts > 0:
                res = self._run_iptables(
                    ["-A", lab_chain, "-c", str(pkts), str(bts), *match_args],
                    check=False,
                )
                if res.returncode == 0:
                    continue
            self._run_iptables(["-A", lab_chain, *match_args], check=True)

    def _sync_all_chains_locked(self, preserve_counters: bool = True) -> None:
        for chain in VALID_CHAINS:
            self._sync_chain_locked(chain, preserve_counters=preserve_counters)

    def list_rules(self) -> list[dict[str, Any]]:
        with self._lock:
            chain_counters: dict[str, list[tuple[int, int]]] = {}
            for chain in VALID_CHAINS:
                cnts, _ = self._read_chain_kernel_counters(chain)
                chain_counters[chain] = cnts

            enabled_idx_by_chain = {c: 0 for c in VALID_CHAINS}
            order_by_chain = {c: 0 for c in VALID_CHAINS}
            result: list[dict[str, Any]] = []

            for global_idx, rule in enumerate(self._rules, start=1):
                ch = rule["chain"]
                order_by_chain[ch] += 1
                chain_order = order_by_chain[ch]

                if rule["enabled"]:
                    e_idx = enabled_idx_by_chain[ch]
                    enabled_idx_by_chain[ch] += 1
                    cnt_list = chain_counters[ch]
                    pkts, bts = cnt_list[e_idx] if e_idx < len(cnt_list) else (0, 0)
                    rule["saved_packets"] = pkts
                    rule["saved_bytes"] = bts
                else:
                    pkts = int(rule.get("saved_packets", 0))
                    bts = int(rule.get("saved_bytes", 0))

                port_summary = "Qualquer"
                if rule["sport"] and rule["dport"]:
                    port_summary = f"orig:{rule['sport']} -> dest:{rule['dport']}"
                elif rule["dport"]:
                    port_summary = f"{rule['dport']}"
                elif rule["sport"]:
                    port_summary = f"orig:{rule['sport']}"

                result.append(
                    {
                        "id": rule["id"],
                        "global_order": global_idx,
                        "order": chain_order,
                        "chain": ch,
                        "lab_chain": LAB_CHAIN_MAP[ch],
                        "src": rule["src"] or "0.0.0.0/0",
                        "raw_src": rule["src"],
                        "dst": rule["dst"] or "0.0.0.0/0",
                        "raw_dst": rule["dst"],
                        "protocol": rule["protocol"].upper(),
                        "raw_protocol": rule["protocol"],
                        "sport": rule["sport"],
                        "dport": rule["dport"],
                        "port_display": port_summary,
                        "in_iface": rule["in_iface"],
                        "out_iface": rule["out_iface"],
                        "ctstate": rule["ctstate"],
                        "action": rule["action"],
                        "reject_with": rule["reject_with"],
                        "description": rule["description"],
                        "enabled": rule["enabled"],
                        "packets": pkts,
                        "bytes": bts,
                        "iptables_command": format_educational_command(rule, order=chain_order),
                        "iptables_cmd": format_educational_command(rule, order=chain_order),
                    }
                )
            return result

    def initialize_chains_and_defaults(self) -> list[dict[str, Any]]:
        return self.initialize_default_firewall()

    def restore_initial_rules(self) -> list[dict[str, Any]]:
        return self.initialize_default_firewall()

    def add_rule(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.create_rule(payload)

    def reorder_rule(self, rule_id: str, new_order: int) -> list[dict[str, Any]]:
        return self.move_rule(rule_id, new_order=int(new_order))

    def set_forward_default_policy(self, policy: str) -> dict[str, Any]:
        cleaned = str(policy).strip().upper()
        if cleaned not in {"ACCEPT", "DROP"}:
            raise FirewallValidationError("Política padrão de FORWARD deve ser ACCEPT ou DROP.")
        with self._lock:
            if not self.dry_run:
                self._run_iptables(["-P", "FORWARD", cleaned])
        return {"ok": True, "forward_policy": cleaned}

    def get_summary_metrics(self) -> dict[str, Any]:
        m = self.get_consolidated_metrics()
        return {
            **m,
            "packets_allowed": m["allowed_packets"],
            "packets_dropped": m["dropped_packets"],
            "packets_rejected": m["rejected_packets"],
            "packets_blocked": m["blocked_packets"],
            "packets_logged": m["logged_packets"],
            "packets_processed": m["total_packets"],
            "bytes_allowed": m["allowed_bytes"],
            "bytes_blocked": m["blocked_bytes"],
            "bytes_processed": m["total_bytes"],
        }

    def get_raw_iptables_output(self) -> str:
        return self.raw_iptables_dump()

    def create_rule(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            ifaces = self.get_system_interfaces()
            spec = validate_rule_spec(payload, allowed_interfaces=ifaces)
            self._snapshot_counters_into_memory_locked()

            new_rule = {
                "id": f"rule-{uuid.uuid4().hex[:8]}",
                **spec,
                "saved_packets": 0,
                "saved_bytes": 0,
            }

            position = str(payload.get("position", "top")).strip().lower()
            if position == "bottom":
                self._rules.append(new_rule)
            elif position.isdigit():
                target_order = max(1, int(position))
                inserted = False
                seen_in_chain = 0
                for idx, existing in enumerate(self._rules):
                    if existing["chain"] == spec["chain"]:
                        seen_in_chain += 1
                        if seen_in_chain == target_order:
                            self._rules.insert(idx, new_rule)
                            inserted = True
                            break
                if not inserted:
                    self._rules.append(new_rule)
            else:
                insert_idx = 0
                for idx, existing in enumerate(self._rules):
                    if existing["chain"] == spec["chain"]:
                        insert_idx = idx
                        break
                else:
                    insert_idx = len(self._rules)
                self._rules.insert(insert_idx, new_rule)

            self._sync_chain_locked(spec["chain"], preserve_counters=True)
            rules = self.list_rules()
            return next(r for r in rules if r["id"] == new_rule["id"])

    def update_rule(self, rule_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            target_idx = next(
                (i for i, r in enumerate(self._rules) if r["id"] == rule_id), None
            )
            if target_idx is None:
                raise KeyError(f"Regra '{rule_id}' não encontrada.")

            ifaces = self.get_system_interfaces()
            old_rule = self._rules[target_idx]
            merged_input = {**old_rule, **payload}
            spec = validate_rule_spec(merged_input, allowed_interfaces=ifaces)

            self._snapshot_counters_into_memory_locked()
            old_chain = old_rule["chain"]
            self._rules[target_idx] = {
                "id": rule_id,
                **spec,
                "saved_packets": 0,
                "saved_bytes": 0,
            }

            self._sync_chain_locked(spec["chain"], preserve_counters=True)
            if old_chain != spec["chain"]:
                self._sync_chain_locked(old_chain, preserve_counters=True)

            rules = self.list_rules()
            return next(r for r in rules if r["id"] == rule_id)

    def delete_rule(self, rule_id: str) -> list[dict[str, Any]]:
        with self._lock:
            target = next((r for r in self._rules if r["id"] == rule_id), None)
            if target is None:
                raise KeyError(f"Regra '{rule_id}' não encontrada.")
            self._snapshot_counters_into_memory_locked()
            chain = target["chain"]
            self._rules = [r for r in self._rules if r["id"] != rule_id]
            self._sync_chain_locked(chain, preserve_counters=True)
            return self.list_rules()

    def set_rule_enabled(self, rule_id: str, enabled: bool) -> dict[str, Any]:
        with self._lock:
            target = next((r for r in self._rules if r["id"] == rule_id), None)
            if target is None:
                raise KeyError(f"Regra '{rule_id}' não encontrada.")
            self._snapshot_counters_into_memory_locked()
            target["enabled"] = bool(enabled)
            self._sync_chain_locked(target["chain"], preserve_counters=True)
            rules = self.list_rules()
            return next(r for r in rules if r["id"] == rule_id)

    def move_rule(
        self, rule_id: str, direction: str | None = None, new_order: int | None = None
    ) -> list[dict[str, Any]]:
        with self._lock:
            target = next((r for r in self._rules if r["id"] == rule_id), None)
            if target is None:
                raise KeyError(f"Regra '{rule_id}' não encontrada.")

            chain = target["chain"]
            chain_indices = [i for i, r in enumerate(self._rules) if r["chain"] == chain]
            pos_in_chain = next(
                idx
                for idx, global_i in enumerate(chain_indices)
                if self._rules[global_i]["id"] == rule_id
            )

            if new_order is not None:
                dest_pos = max(0, min(int(new_order) - 1, len(chain_indices) - 1))
            elif direction == "up":
                dest_pos = max(0, pos_in_chain - 1)
            elif direction == "down":
                dest_pos = min(len(chain_indices) - 1, pos_in_chain + 1)
            else:
                raise FirewallValidationError("Informe direction ('up'/'down') ou new_order.")

            if dest_pos == pos_in_chain:
                return self.list_rules()

            self._snapshot_counters_into_memory_locked()

            chain_rules = [self._rules[i] for i in chain_indices]
            moving = chain_rules.pop(pos_in_chain)
            chain_rules.insert(dest_pos, moving)

            for slot, rule_obj in zip(chain_indices, chain_rules):
                self._rules[slot] = rule_obj

            self._sync_chain_locked(chain, preserve_counters=True)
            return self.list_rules()

    def zero_counters(self) -> list[dict[str, Any]]:
        with self._lock:
            for r in self._rules:
                r["saved_packets"] = 0
                r["saved_bytes"] = 0
            if not self.dry_run:
                for ch in VALID_CHAINS:
                    self._run_iptables(["-Z", ch], check=False)
                    self._run_iptables(["-Z", LAB_CHAIN_MAP[ch]], check=False)
            self._history_samples.clear()
            return self.list_rules()

    def get_consolidated_metrics(self) -> dict[str, Any]:
        with self._lock:
            rules = self.list_rules()
            _, fwd_policy = self._read_chain_kernel_counters("FORWARD")

            allowed_packets = 0
            allowed_bytes = 0
            dropped_packets = fwd_policy[0]
            dropped_bytes = fwd_policy[1]
            rejected_packets = 0
            rejected_bytes = 0
            logged_packets = 0

            for r in rules:
                if not r["enabled"]:
                    continue
                act = r["action"]
                pkts = r["packets"]
                bts = r["bytes"]
                if act == "ACCEPT":
                    allowed_packets += pkts
                    allowed_bytes += bts
                elif act == "DROP":
                    dropped_packets += pkts
                    dropped_bytes += bts
                elif act == "REJECT":
                    rejected_packets += pkts
                    rejected_bytes += bts
                elif act == "LOG":
                    logged_packets += pkts

            blocked_packets = dropped_packets + rejected_packets
            blocked_bytes = dropped_bytes + rejected_bytes
            total_packets = allowed_packets + blocked_packets
            total_bytes = allowed_bytes + blocked_bytes

            now_ts = time.time()
            sample = {
                "ts": now_ts,
                "iso": time.strftime("%H:%M:%S", time.localtime(now_ts)),
                "total_packets": total_packets,
                "total_bytes": total_bytes,
                "allowed_packets": allowed_packets,
                "blocked_packets": blocked_packets,
                "dropped_packets": dropped_packets,
                "rejected_packets": rejected_packets,
                "rate_packets_per_sec": 0.0,
                "rate_bytes_per_sec": 0.0,
            }

            if self._history_samples:
                prev = self._history_samples[-1]
                dt = now_ts - prev["ts"]
                if dt >= 0.8:
                    dp = max(0, total_packets - prev["total_packets"])
                    db = max(0, total_bytes - prev["total_bytes"])
                    sample["rate_packets_per_sec"] = round(dp / dt, 2)
                    sample["rate_bytes_per_sec"] = round(db / dt, 2)
                    self._history_samples.append(sample)
                else:
                    sample["rate_packets_per_sec"] = prev["rate_packets_per_sec"]
                    sample["rate_bytes_per_sec"] = prev["rate_bytes_per_sec"]
            else:
                self._history_samples.append(sample)

            if len(self._history_samples) > 60:
                del self._history_samples[: len(self._history_samples) - 60]

            return {
                "rules_total": len(rules),
                "rules_enabled": sum(1 for r in rules if r["enabled"]),
                "allowed_packets": allowed_packets,
                "allowed_bytes": allowed_bytes,
                "dropped_packets": dropped_packets,
                "dropped_bytes": dropped_bytes,
                "rejected_packets": rejected_packets,
                "rejected_bytes": rejected_bytes,
                "blocked_packets": blocked_packets,
                "blocked_bytes": blocked_bytes,
                "logged_packets": logged_packets,
                "forward_policy_dropped_packets": fwd_policy[0],
                "total_packets": total_packets,
                "total_bytes": total_bytes,
                "rate_packets_per_sec": sample["rate_packets_per_sec"],
                "rate_bytes_per_sec": sample["rate_bytes_per_sec"],
                "history": list(self._history_samples),
            }

    def raw_iptables_dump(self) -> str:
        if self.dry_run:
            return "Modo dry-run ativo."
        chunks: list[str] = []
        for ch in ("FORWARD", "CHATLAB_FORWARD", "INPUT", "CHATLAB_INPUT", "OUTPUT", "CHATLAB_OUTPUT"):
            proc = self._run_iptables(["-L", ch, "-v", "-n", "--line-numbers"], check=False)
            if proc.returncode == 0:
                chunks.append(proc.stdout.strip())
        return "\n\n".join(chunks)
