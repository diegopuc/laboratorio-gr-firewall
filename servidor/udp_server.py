"""Serviço UDP auxiliar de diagnóstico do ChatLab (porta 5001 por padrão)."""

from __future__ import annotations

import json
import logging
import socket
import threading
from datetime import datetime
from typing import Any

logger = logging.getLogger("chatlab.udp")


class UDPTestServer:
    """Servidor UDP simples para experimentos comparativos entre TCP e UDP."""

    def __init__(self, host: str = "0.0.0.0", port: int = 5001) -> None:
        self.host = host
        self.port = port
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._running = threading.Event()
        self._lock = threading.Lock()
        self.packets_received = 0
        self.packets_replied = 0
        self.bytes_received = 0

    def start(self) -> None:
        if self._running.is_set():
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.settimeout(1.0)
        self._sock = sock
        self._running.set()
        self._thread = threading.Thread(
            target=self._serve_loop, name="udp-test-server", daemon=True
        )
        self._thread.start()
        logger.info("Serviço UDP de diagnóstico escutando em %s:%d", self.host, self.port)

    def stop(self) -> None:
        self._running.clear()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "port": self.port,
                "running": self._running.is_set(),
                "packets_received": self.packets_received,
                "packets_replied": self.packets_replied,
                "bytes_received": self.bytes_received,
            }

    def _serve_loop(self) -> None:
        assert self._sock is not None
        while self._running.is_set():
            try:
                data, addr = self._sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break

            with self._lock:
                self.packets_received += 1
                self.bytes_received += len(data)

            text_payload = data.decode("utf-8", errors="replace").strip()
            reply_obj = {
                "service": "chatlab-udp-test",
                "protocol": "UDP",
                "server_port": self.port,
                "client_ip": addr[0],
                "client_port": addr[1],
                "echo": text_payload[:256],
                "timestamp": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            }
            reply_bytes = json.dumps(reply_obj, ensure_ascii=False).encode("utf-8")
            try:
                self._sock.sendto(reply_bytes, addr)
                with self._lock:
                    self.packets_replied += 1
            except OSError as exc:
                logger.warning("Falha ao responder pacote UDP para %s: %s", addr, exc)
