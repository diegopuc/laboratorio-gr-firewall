"""Cliente TCP real do ChatLab (comunicação container cliente <-> servidor via socket)."""

from __future__ import annotations

import errno
import json
import logging
import os
import re
import socket
import threading
import time
import uuid
from collections import deque
from datetime import datetime
from typing import Any, Callable

logger = logging.getLogger("chatlab.cliente.tcp")

STATE_LABELS = {
    "disconnected": "Desconectado",
    "connecting": "Conectando",
    "connected": "Conectado",
    "waiting_response": "Aguardando resposta",
    "unavailable": "Comunicação indisponível",
    "reconnecting": "Reconectando",
}

MAX_FRAME_BYTES = 8192
MAX_CONTENT_LENGTH = 1000
NICKNAME_RE = re.compile(r"^[A-Za-z0-9À-ÿ_\-]{2,24}$")


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


class TCPChatClient:
    """Gerencia o socket TCP real entre o container cliente e o servidor de bate-papo."""

    def __init__(
        self,
        container_name: str,
        client_label: str,
        client_ip: str,
        server_ip: str,
        server_port: int = 5000,
        room_name: str = "Sala Bate-Papo — Gerência de Redes",
        default_nickname: str = "Aluno01",
        heartbeat_interval: float = 4.0,
        heartbeat_timeout: float = 10.0,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.container_name = container_name
        self.client_label = client_label
        self.client_ip = client_ip
        self.server_ip = server_ip
        self.server_port = server_port
        self.room_name = room_name
        self.nickname = default_nickname
        self.heartbeat_interval = heartbeat_interval
        self.heartbeat_timeout = heartbeat_timeout
        self._on_event = on_event

        self._lock = threading.RLock()
        self._send_lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._conn_generation = 0
        self._state = "disconnected"
        self._joined = False
        self._status_reason = "Desconectado da sala."

        # Dados reais da conexão TCP atual
        self._source_ip: str = client_ip
        self._source_port: int | None = None
        self._last_heartbeat_ack_iso: str | None = None
        self._last_server_rx_mono: float | None = None
        self._app_rtt_ms: float | None = None

        # Contadores reais da sessão
        self._messages_sent = 0
        self._messages_confirmed = 0
        self._messages_received = 0

        # Rastreamento de confirmações pendentes (msg_id -> monotonic send time)
        self._pending_acks: dict[str, dict[str, Any]] = {}
        self._pending_heartbeats: dict[str, float] = {}

        # Participantes e histórico local em memória
        self._participants: list[dict[str, Any]] = []
        self._history: deque[dict[str, Any]] = deque(maxlen=300)
        self._history_by_id: dict[str, dict[str, Any]] = {}

    def _emit(self, event_type: str, payload: dict[str, Any] | None = None) -> None:
        if self._on_event is None:
            return
        event = {
            "event": event_type,
            "state": self.get_technical_info(),
            **(payload or {}),
        }
        try:
            self._on_event(event)
        except Exception as exc:
            logger.debug("Erro no callback de evento WebSocket: %s", exc)

    def _append_history(self, item: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if "id" not in item:
                item["id"] = uuid.uuid4().hex[:12]
            if "timestamp" not in item:
                item["timestamp"] = now_iso()
            self._history.append(item)
            self._history_by_id[item["id"]] = item
        self._emit("history_item", {"item": item})
        return item

    def _set_state(self, new_state: str, reason: str | None = None) -> None:
        changed = False
        with self._lock:
            if self._state != new_state:
                self._state = new_state
                changed = True
            if reason is not None and self._status_reason != reason:
                self._status_reason = reason
                changed = True
        if changed:
            self._emit("state_change")

    def get_technical_info(self) -> dict[str, Any]:
        with self._lock:
            return {
                "container_name": self.container_name,
                "client_label": self.client_label,
                "room_name": self.room_name,
                "nickname": self.nickname,
                "joined": self._joined,
                "source_ip": self._source_ip or self.client_ip,
                "source_port": self._source_port,
                "dest_ip": self.server_ip,
                "dest_port": self.server_port,
                "protocol": "TCP",
                "state": self._state,
                "state_label": STATE_LABELS.get(self._state, self._state),
                "status_reason": self._status_reason,
                "last_heartbeat_ack": self._last_heartbeat_ack_iso,
                "app_rtt_ms": self._app_rtt_ms,
                "messages_sent": self._messages_sent,
                "messages_confirmed": self._messages_confirmed,
                "messages_received": self._messages_received,
                "pending_confirmations": len(self._pending_acks),
                "participants_count": len(self._participants),
                "participants": list(self._participants),
            }

    def get_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "info": self.get_technical_info(),
                "history": list(self._history),
                "participants": list(self._participants),
            }

    def connect(
        self,
        nickname: str | None = None,
        is_reconnect: bool = False,
        connect_timeout: float = 4.0,
    ) -> dict[str, Any]:
        """Estabelece conexão TCP real com o servidor e envia mensagem join."""
        with self._lock:
            if nickname is not None:
                cleaned = nickname.strip()
                if not NICKNAME_RE.match(cleaned):
                    return {
                        "ok": False,
                        "error": "Apelido inválido. Use 2 a 24 letras, números, '_' ou '-'.",
                    }
                self.nickname = cleaned

            # Fecha socket anterior caso exista
            self._close_socket_locked()
            self._conn_generation += 1
            gen = self._conn_generation
            target_nick = self.nickname

        initial_state = "reconnecting" if is_reconnect else "connecting"
        self._set_state(
            initial_state,
            f"{'Reconectando' if is_reconnect else 'Conectando'} a {self.server_ip}:{self.server_port} via TCP...",
        )

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(connect_timeout)
        try:
            err = sock.connect_ex((self.server_ip, self.server_port))
            if err != 0:
                sock.close()
                if err == errno.ECONNREFUSED:
                    reason = (
                        "Conexão TCP recusada imediatamente (RST recebido — porta fechada ou pacote rejeitado)."
                    )
                elif err in {errno.ETIMEDOUT, errno.EAGAIN, errno.EWOULDBLOCK, errno.EINPROGRESS}:
                    reason = (
                        f"Tempo limite esgotado ({connect_timeout:.1f}s) ao conectar em "
                        f"{self.server_ip}:{self.server_port}. Comunicação indisponível no momento."
                    )
                else:
                    reason = f"Não foi possível estabelecer conexão TCP (erro OS {err}: {os.strerror(err)})."
                self._set_state("unavailable", reason)
                self._append_history(
                    {
                        "category": "error",
                        "sender": "Sistema",
                        "recipient": "local",
                        "content": reason,
                    }
                )
                return {"ok": False, "error": reason, "state": "unavailable"}
        except socket.timeout:
            sock.close()
            reason = (
                f"Tempo limite esgotado ({connect_timeout:.1f}s) ao conectar em "
                f"{self.server_ip}:{self.server_port}. Comunicação indisponível no momento."
            )
            self._set_state("unavailable", reason)
            self._append_history(
                {
                    "category": "error",
                    "sender": "Sistema",
                    "recipient": "local",
                    "content": reason,
                }
            )
            return {"ok": False, "error": reason, "state": "unavailable"}
        except OSError as exc:
            sock.close()
            reason = f"Falha de rede ao abrir socket TCP: {exc}"
            self._set_state("unavailable", reason)
            self._append_history(
                {
                    "category": "error",
                    "sender": "Sistema",
                    "recipient": "local",
                    "content": reason,
                }
            )
            return {"ok": False, "error": reason, "state": "unavailable"}

        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            sock.settimeout(1.0)
            local_ip, local_port = sock.getsockname()
        except OSError as exc:
            sock.close()
            reason = f"Falha ao configurar socket TCP: {exc}"
            self._set_state("unavailable", reason)
            return {"ok": False, "error": reason}

        join_event = threading.Event()
        join_result: dict[str, Any] = {"ok": False, "error": None}

        with self._lock:
            if gen != self._conn_generation:
                sock.close()
                return {"ok": False, "error": "Nova tentativa substituiu esta conexão."}
            self._sock = sock
            self._source_ip = local_ip
            self._source_port = local_port
            self._joined = False
            self._last_server_rx_mono = time.monotonic()
            self._pending_acks.clear()
            self._pending_heartbeats.clear()
            self._join_waiter = (join_event, join_result)

        self._set_state(
            "waiting_response",
            f"Socket TCP aberto ({local_ip}:{local_port} -> {self.server_ip}:{self.server_port}). Aguardando confirmação da sala...",
        )

        threading.Thread(
            target=self._recv_loop,
            args=(sock, gen),
            name=f"recv-{self.container_name}-{gen}",
            daemon=True,
        ).start()

        threading.Thread(
            target=self._heartbeat_loop,
            args=(gen,),
            name=f"hb-{self.container_name}-{gen}",
            daemon=True,
        ).start()

        join_id = uuid.uuid4().hex[:12]
        with self._lock:
            self._pending_acks[join_id] = {
                "sent_mono": time.monotonic(),
                "kind": "join",
            }
        sent = self._send_frame(
            {
                "type": "join",
                "sender": target_nick,
                "recipient": "servidor",
                "content": f"{target_nick} solicitou entrada.",
                "msg_id": join_id,
                "timestamp": now_iso(),
            }
        )
        if not sent:
            self.disconnect(reason="Falha ao enviar solicitação de entrada no socket TCP.")
            return {"ok": False, "error": "Falha no envio do join TCP."}

        if not join_event.wait(timeout=connect_timeout):
            reason = (
                "Conexão TCP estabelecida, mas o servidor não respondeu ao pedido de entrada (timeout em nível de aplicação)."
            )
            self._set_state("unavailable", reason)
            return {"ok": False, "error": reason, "state": "unavailable"}

        if not join_result.get("ok"):
            err_msg = join_result.get("error") or "Entrada recusada pelo servidor."
            return {"ok": False, "error": err_msg, "state": self._state}

        return {"ok": True, "state": "connected", "info": self.get_technical_info()}

    def reconnect(self, nickname: str | None = None) -> dict[str, Any]:
        return self.connect(nickname=nickname, is_reconnect=True)

    def disconnect(self, reason: str = "Desconectado pelo usuário.") -> dict[str, Any]:
        with self._lock:
            sock = self._sock
            was_joined = self._joined
            nick = self.nickname

        if sock is not None and was_joined:
            try:
                self._send_frame(
                    {
                        "type": "leave",
                        "sender": nick,
                        "recipient": "all",
                        "content": f"{nick} desconectou.",
                        "msg_id": uuid.uuid4().hex[:12],
                        "timestamp": now_iso(),
                    }
                )
            except Exception:
                pass

        with self._lock:
            self._conn_generation += 1
            self._close_socket_locked()
            self._participants = []
            self._pending_acks.clear()
            self._pending_heartbeats.clear()

        self._set_state("disconnected", reason)
        self._append_history(
            {
                "category": "system",
                "sender": "Sistema",
                "recipient": "local",
                "content": reason,
            }
        )
        return {"ok": True, "info": self.get_technical_info()}

    def send_chat_message(self, content: str, recipient: str = "all") -> dict[str, Any]:
        cleaned = "".join(ch for ch in (content or "") if ch >= " " or ch == "\t").strip()
        if not cleaned:
            return {"ok": False, "error": "Digite uma mensagem antes de enviar."}
        if len(cleaned) > MAX_CONTENT_LENGTH:
            return {
                "ok": False,
                "error": f"Mensagem excede o limite máximo de {MAX_CONTENT_LENGTH} caracteres.",
            }

        with self._lock:
            if self._sock is None or self._state == "disconnected":
                return {
                    "ok": False,
                    "error": "Cliente desconectado. Clique em Conectar antes de enviar.",
                }
            sender_nick = self.nickname

        is_private = bool(recipient and recipient.lower() not in {"all", "todos"})
        msg_type = "private_message" if is_private else "message"
        target = recipient.strip() if is_private else "all"
        msg_id = uuid.uuid4().hex[:12]
        ts = now_iso()

        history_entry = {
            "id": msg_id,
            "category": "private" if is_private else "public",
            "direction": "outgoing",
            "sender": sender_nick,
            "recipient": target,
            "content": cleaned,
            "timestamp": ts,
            "delivery_status": "pending",
            "delivery_label": "Aguardando confirmação",
        }
        self._append_history(history_entry)

        with self._lock:
            self._messages_sent += 1
            self._pending_acks[msg_id] = {
                "sent_mono": time.monotonic(),
                "kind": msg_type,
            }
            if self._state == "connected":
                self._state = "waiting_response"
                self._status_reason = "Mensagem transmitida ao buffer TCP; aguardando confirmação do servidor..."

        self._emit("state_change")

        ok = self._send_frame(
            {
                "type": msg_type,
                "sender": sender_nick,
                "recipient": target,
                "content": cleaned,
                "msg_id": msg_id,
                "timestamp": ts,
            }
        )
        if not ok:
            with self._lock:
                self._pending_acks.pop(msg_id, None)
                history_entry["delivery_status"] = "failed"
                history_entry["delivery_label"] = "Falha no envio TCP"
            self._emit("message_status", {"id": msg_id, "item": history_entry})
            self._set_state(
                "unavailable",
                "Erro ao escrever no socket TCP. A conexão não está operacional.",
            )
            return {"ok": False, "error": "Falha ao enviar pelo socket TCP."}

        return {"ok": True, "msg_id": msg_id, "item": history_entry}

    def _close_socket_locked(self) -> None:
        sock = self._sock
        self._sock = None
        self._joined = False
        self._source_port = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def _send_frame(self, payload: dict[str, Any]) -> bool:
        raw = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode(
            "utf-8"
        )
        with self._lock:
            sock = self._sock
        if sock is None:
            return False
        with self._send_lock:
            try:
                sock.sendall(raw)
                return True
            except OSError as exc:
                logger.warning("Erro em sendall TCP: %s", exc)
                return False

    def _heartbeat_loop(self, gen: int) -> None:
        while True:
            time.sleep(1.0)
            now_mono = time.monotonic()
            send_hb = False
            hb_id = ""
            nick = ""

            with self._lock:
                if gen != self._conn_generation or self._sock is None:
                    return
                nick = self.nickname
                last_rx = self._last_server_rx_mono or now_mono
                silence = now_mono - last_rx

                # Verifica mensagens com confirmação atrasada
                stale_item_updates: list[dict[str, Any]] = []
                for mid, meta in list(self._pending_acks.items()):
                    age = now_mono - meta["sent_mono"]
                    if age >= self.heartbeat_timeout:
                        item = self._history_by_id.get(mid)
                        if item and item.get("delivery_status") == "pending":
                            item["delivery_status"] = "unconfirmed"
                            item["delivery_label"] = "Sem confirmação (comunicação indisponível)"
                            stale_item_updates.append(item)

                # Avalia estado da comunicação com base em respostas reais de aplicação
                oldest_pending_age = 0.0
                if self._pending_acks:
                    oldest_pending_age = max(
                        now_mono - m["sent_mono"] for m in self._pending_acks.values()
                    )
                if self._pending_heartbeats:
                    oldest_pending_age = max(
                        oldest_pending_age,
                        max(now_mono - t for t in self._pending_heartbeats.values()),
                    )

                if silence >= self.heartbeat_timeout or oldest_pending_age >= self.heartbeat_timeout:
                    new_state = "unavailable"
                    new_reason = (
                        f"Sem resposta do servidor há {int(max(silence, oldest_pending_age))}s "
                        "(socket TCP ainda aberto, mas sem comunicação efetiva em nível de aplicação)."
                    )
                elif oldest_pending_age >= 2.2:
                    new_state = "waiting_response"
                    new_reason = "Aguardando confirmação de recebimento / heartbeat do servidor..."
                else:
                    new_state = None
                    new_reason = None

                # Decide se deve disparar novo heartbeat
                last_hb_sent = (
                    max(self._pending_heartbeats.values())
                    if self._pending_heartbeats
                    else 0.0
                )
                if self._joined and (
                    (now_mono - last_rx) >= self.heartbeat_interval
                    and (last_hb_sent == 0.0 or (now_mono - last_hb_sent) >= self.heartbeat_interval)
                ):
                    hb_id = uuid.uuid4().hex[:10]
                    self._pending_heartbeats[hb_id] = now_mono
                    # Limita tamanho do dicionário caso muitos pacotes sejam descartados
                    if len(self._pending_heartbeats) > 20:
                        oldest_k = min(
                            self._pending_heartbeats, key=self._pending_heartbeats.get
                        )
                        self._pending_heartbeats.pop(oldest_k, None)
                    send_hb = True

            for item in stale_item_updates:
                self._emit("message_status", {"id": item["id"], "item": item})

            if new_state is not None:
                self._set_state(new_state, new_reason)

            if send_hb:
                ok = self._send_frame(
                    {
                        "type": "heartbeat",
                        "sender": nick,
                        "recipient": "servidor",
                        "content": "ping",
                        "msg_id": hb_id,
                        "client_ts": time.time(),
                        "timestamp": now_iso(),
                    }
                )
                if not ok:
                    self._handle_remote_close(
                        gen,
                        "Conexão TCP interrompida ao enviar heartbeat.",
                    )
                    return

    def _recv_loop(self, sock: socket.socket, gen: int) -> None:
        buf = bytearray()
        while True:
            with self._lock:
                if gen != self._conn_generation or self._sock is not sock:
                    return
            try:
                chunk = sock.recv(4096)
            except socket.timeout:
                continue
            except ConnectionResetError:
                self._handle_remote_close(
                    gen,
                    "Conexão TCP reiniciada (TCP RST recebido).",
                )
                return
            except OSError as exc:
                self._handle_remote_close(
                    gen,
                    f"Conexão TCP encerrada pela pilha de rede ({exc}).",
                )
                return

            if not chunk:
                self._handle_remote_close(
                    gen,
                    "O servidor encerrou a conexão TCP (EOF).",
                )
                return

            buf.extend(chunk)
            while True:
                idx = buf.find(b"\n")
                if idx == -1:
                    if len(buf) > MAX_FRAME_BYTES:
                        buf.clear()
                    break
                raw_line = bytes(buf[:idx]).rstrip(b"\r")
                del buf[: idx + 1]
                if not raw_line:
                    continue
                try:
                    msg = json.loads(raw_line.decode("utf-8"))
                except Exception as exc:
                    logger.warning("Quadro inválido do servidor: %s", exc)
                    continue
                if isinstance(msg, dict):
                    self._process_incoming(gen, msg)

    def _handle_remote_close(self, gen: int, reason: str) -> None:
        with self._lock:
            if gen != self._conn_generation:
                return
            self._close_socket_locked()
            self._participants = []
            self._pending_heartbeats.clear()
            waiter = getattr(self, "_join_waiter", None)
            if waiter and not waiter[0].is_set():
                waiter[1]["ok"] = False
                waiter[1]["error"] = reason
                waiter[0].set()

        self._set_state("unavailable", reason)
        self._append_history(
            {
                "category": "error",
                "sender": "Sistema",
                "recipient": "local",
                "content": reason,
            }
        )

    def _process_incoming(self, gen: int, msg: dict[str, Any]) -> None:
        now_mono = time.monotonic()
        msg_type = msg.get("type", "")
        msg_id = msg.get("msg_id")

        with self._lock:
            if gen != self._conn_generation:
                return
            self._last_server_rx_mono = now_mono

        if msg_type == "heartbeat_ack":
            with self._lock:
                sent_t = self._pending_heartbeats.pop(msg_id, None) if msg_id else None
                # Se pacote antigo confirmado ou retomado, limpa heartbeats anteriores a este
                self._pending_heartbeats.clear()
                if sent_t is not None:
                    self._app_rtt_ms = round((now_mono - sent_t) * 1000, 2)
                self._last_heartbeat_ack_iso = now_iso()
                has_pending_msg = bool(self._pending_acks)
            if not has_pending_msg:
                self._set_state("connected", "Conectado e com heartbeat confirmado.")
            else:
                self._emit("state_change")
            return

        if msg_type == "message_ack":
            ack_for = msg.get("ack_for")
            updated_item = None
            with self._lock:
                ack_meta = self._pending_acks.pop(msg_id, None) if msg_id else None
                if ack_meta is not None:
                    self._app_rtt_ms = round((now_mono - ack_meta["sent_mono"]) * 1000, 2)

                if ack_for == "join":
                    self._joined = True
                    self.room_name = msg.get("room_name") or self.room_name
                    self._last_heartbeat_ack_iso = now_iso()
                    waiter = getattr(self, "_join_waiter", None)
                    if waiter and not waiter[0].is_set():
                        waiter[1]["ok"] = True
                        waiter[0].set()
                elif msg_id and msg_id in self._history_by_id:
                    self._messages_confirmed += 1
                    updated_item = self._history_by_id[msg_id]
                    updated_item["delivery_status"] = "confirmed"
                    updated_item["delivery_label"] = "Confirmada pelo servidor"

                still_pending = bool(self._pending_acks)

            if updated_item is not None:
                self._emit("message_status", {"id": msg_id, "item": updated_item})

            if not still_pending:
                self._set_state("connected", "Conectado à sala de bate-papo.")
            else:
                self._emit("state_change")
            return

        if msg_type == "users":
            participants = msg.get("participants")
            if not isinstance(participants, list):
                raw_users = msg.get("users", [])
                participants = [
                    {"nickname": u, "ip": "", "available": True}
                    for u in raw_users
                    if isinstance(u, str)
                ]
            with self._lock:
                self._participants = participants
            self._emit("users_update", {"participants": participants})
            return

        if msg_type in {"join", "leave"}:
            self._append_history(
                {
                    "category": "system",
                    "event_subtype": msg_type,
                    "sender": msg.get("sender", "Sistema"),
                    "recipient": "all",
                    "content": msg.get("content", ""),
                    "timestamp": msg.get("timestamp", now_iso()),
                }
            )
            if self._joined and not self._pending_acks:
                self._set_state("connected", "Conectado à sala de bate-papo.")
            return

        if msg_type in {"message", "private_message"}:
            with self._lock:
                self._messages_received += 1
            is_priv = msg_type == "private_message"
            self._append_history(
                {
                    "id": msg_id or uuid.uuid4().hex[:12],
                    "category": "private" if is_priv else "public",
                    "direction": "incoming",
                    "sender": msg.get("sender", "Desconhecido"),
                    "sender_ip": msg.get("sender_ip", ""),
                    "recipient": msg.get("recipient", "all"),
                    "content": msg.get("content", ""),
                    "timestamp": msg.get("timestamp", now_iso()),
                    "delivery_status": "received",
                    "delivery_label": "Recebida",
                }
            )
            if msg_id:
                self._send_frame({'type': 'delivery_ack', 'msg_id': msg_id})
            if self._joined and not self._pending_acks:
                self._set_state("connected", "Conectado à sala de bate-papo.")
            return

        if msg_type == "error":
            err_text = msg.get("content", "Erro retornado pelo servidor.")
            code = msg.get("code", "ERROR")
            failed_item = None
            with self._lock:
                if msg_id:
                    self._pending_acks.pop(msg_id, None)
                    if msg_id in self._history_by_id:
                        failed_item = self._history_by_id[msg_id]
                        failed_item["delivery_status"] = "failed"
                        failed_item["delivery_label"] = f"Erro: {err_text}"
                if code == "NICKNAME_IN_USE":
                    waiter = getattr(self, "_join_waiter", None)
                    if waiter and not waiter[0].is_set():
                        waiter[1]["ok"] = False
                        waiter[1]["error"] = err_text
                        waiter[0].set()
                    self._close_socket_locked()
                    self._state = "disconnected"
                    self._status_reason = err_text

            if failed_item is not None:
                self._emit("message_status", {"id": msg_id, "item": failed_item})

            self._append_history(
                {
                    "category": "error",
                    "sender": "Servidor",
                    "recipient": self.nickname,
                    "content": err_text,
                    "code": code,
                    "timestamp": msg.get("timestamp", now_iso()),
                }
            )
            self._emit("state_change")
