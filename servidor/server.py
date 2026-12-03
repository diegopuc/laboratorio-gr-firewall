"""Servidor de bate-papo TCP real do ChatLab utilizando biblioteca socket do Python."""

from __future__ import annotations

import logging
import os
import signal
import socket
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

try:
    from .diagnostics import DiagnosticsHTTPServer
    from .protocol import (
        LineFrameBuffer,
        ProtocolError,
        build_message,
        decode_message,
        encode_message,
        now_iso,
        validate_content,
        validate_nickname,
    )
    from .udp_server import UDPTestServer
except ImportError:
    from diagnostics import DiagnosticsHTTPServer
    from protocol import (
        LineFrameBuffer,
        ProtocolError,
        build_message,
        decode_message,
        encode_message,
        now_iso,
        validate_content,
        validate_nickname,
    )
    from udp_server import UDPTestServer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("chatlab.servidor")


@dataclass(eq=False)
class ClientSession:
    """Representa uma conexão TCP ativa de um participante no servidor."""

    sock: socket.socket
    addr: tuple[str, int]
    nickname: str | None = None
    connected_at: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)
    send_lock: threading.Lock = field(default_factory=threading.Lock)
    closed: bool = False


class ChatTCPServer:
    """Servidor TCP multi-cliente em memória para o laboratório ChatLab."""

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 5000,
        room_name: str = "Sala Bate-Papo — Gerência de Redes",
        stale_timeout: float = 90.0,
        heartbeat_timeout: float = 10.0,
    ) -> None:
        self.host = host
        self.port = port
        self.room_name = room_name
        self.stale_timeout = stale_timeout
        self.heartbeat_timeout = heartbeat_timeout

        self._server_sock: socket.socket | None = None
        self._running = threading.Event()
        self._accept_thread: threading.Thread | None = None
        self._reaper_thread: threading.Thread | None = None

        self._lock = threading.RLock()
        self._sessions: set[ClientSession] = set()
        self._users_by_lower: dict[str, ClientSession] = {}
        self._chat_events = deque(maxlen=200)
        self._chat_events_lock = threading.Lock()

        self.total_connections = 0
        self.total_messages = 0
        self.total_private_messages = 0
        self.total_heartbeats = 0

    @property
    def actual_port(self) -> int:
        if self._server_sock is not None:
            return int(self._server_sock.getsockname()[1])
        return self.port

    def start(self) -> None:
        if self._running.is_set():
            return
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(32)
        srv.settimeout(1.0)
        self._server_sock = srv
        self._running.set()

        self._accept_thread = threading.Thread(
            target=self._accept_loop, name="tcp-accept-loop", daemon=True
        )
        self._accept_thread.start()

        self._reaper_thread = threading.Thread(
            target=self._reaper_loop, name="tcp-session-reaper", daemon=True
        )
        self._reaper_thread.start()
        logger.info("Servidor TCP do bate-papo escutando em %s:%d", self.host, self.actual_port)

    def stop(self) -> None:
        self._running.clear()
        if self._server_sock is not None:
            try:
                self._server_sock.close()
            except OSError:
                pass
            self._server_sock = None

        with self._lock:
            sessions = list(self._sessions)
        for sess in sessions:
            self._close_session(sess, notify_room=False)

        if self._accept_thread is not None:
            self._accept_thread.join(timeout=2.0)
        if self._reaper_thread is not None:
            self._reaper_thread.join(timeout=2.0)

    def status_snapshot(self) -> dict[str, Any]:
        with self._lock:
            users = [
                {
                    "nickname": s.nickname,
                    "ip": s.addr[0],
                    "port": s.addr[1],
                    "last_seen_ago_sec": round(time.time() - s.last_seen, 2),
                }
                for s in self._users_by_lower.values()
                if s.nickname
            ]
            return {
                "room_name": self.room_name,
                "tcp_port": self.actual_port,
                "running": self._running.is_set(),
                "active_tcp_sockets": len(self._sessions),
                "connected_users_count": len(users),
                "connected_users": users,
                "total_connections": self.total_connections,
                "total_messages": self.total_messages,
                "total_private_messages": self.total_private_messages,
                "total_heartbeats": self.total_heartbeats,
            }

    def get_user_list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    "nickname": sess.nickname,
                    "ip": sess.addr[0],
                    "available": True,
                }
                for sess in sorted(
                    self._users_by_lower.values(),
                    key=lambda item: (item.nickname or "").lower(),
                )
                if sess.nickname
            ]

    def _accept_loop(self) -> None:
        assert self._server_sock is not None
        while self._running.is_set():
            try:
                client_sock, addr = self._server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            try:
                client_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                client_sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                client_sock.settimeout(1.0)
            except OSError:
                pass

            session = ClientSession(sock=client_sock, addr=addr)
            with self._lock:
                self._sessions.add(session)
                self.total_connections += 1

            logger.info("Nova conexão TCP aceita de %s:%d", addr[0], addr[1])
            worker = threading.Thread(
                target=self._client_loop,
                args=(session,),
                name=f"client-{addr[0]}:{addr[1]}",
                daemon=True,
            )
            worker.start()

    def _reaper_loop(self) -> None:
        while self._running.is_set():
            time.sleep(2.0)
            now = time.time()
            with self._lock:
                stale = [
                    s
                    for s in self._sessions
                    if (now - s.last_seen) > self.stale_timeout
                ]
            for sess in stale:
                logger.info(
                    "Encerrando sessão inativa de %s (%s:%d)",
                    sess.nickname or "sem-apelido",
                    sess.addr[0],
                    sess.addr[1],
                )
                self._close_session(sess, notify_room=True)

    def chat_events(self) -> list[dict[str, Any]]:
        with self._chat_events_lock:
            return list(self._chat_events)

    def _send_to_session(self, session: ClientSession, message: dict[str, Any]) -> bool:
        if session.closed:
            return False
        raw = encode_message(message)
        event = None
        if message.get('type') in ('message', 'private_message'):
            event = {'timestamp': now_iso(), 'sender': message.get('sender'),
                     'recipient': session.nickname, 'type': message.get('type'),
                     'msg_id': message.get('msg_id'), 'status': 'aguardando_confirmacao'}
            with self._chat_events_lock:
                self._chat_events.append(event)
        with session.send_lock:
            if session.closed:
                if event is not None:
                    with self._chat_events_lock:
                        event['status'] = 'falha_envio'
                return False
            try:
                session.sock.sendall(raw)
                if message.get('type') in ('message', 'private_message'):
                    logger.info('CHAT_EVENT remetente=%s destinatario=%s tipo=%s id=%s estado=aguardando_confirmacao',
                                message.get('sender'), session.nickname, message.get('type'), message.get('msg_id'))
                return True
            except OSError as exc:
                if message.get('type') in ('message', 'private_message'):
                    with self._chat_events_lock:
                        event['status'] = 'falha_envio'
                    logger.info('CHAT_EVENT remetente=%s destinatario=%s tipo=%s id=%s estado=falha_envio',
                                message.get('sender'), session.nickname, message.get('type'), message.get('msg_id'))
                logger.debug("Erro ao enviar para %s: %s", session.addr, exc)
                return False

    def _broadcast(
        self, message: dict[str, Any], exclude: ClientSession | None = None
    ) -> None:
        with self._lock:
            targets = [
                s
                for s in self._users_by_lower.values()
                if s is not exclude and not s.closed
            ]
        for sess in targets:
            self._send_to_session(sess, message)

    def _broadcast_users(self) -> None:
        users = self.get_user_list()
        nicknames = [u["nickname"] for u in users]
        msg = build_message(
            "users",
            sender="servidor",
            recipient="all",
            content=f"{len(users)} participante(s) conectado(s).",
            users=nicknames,
            participants=users,
            count=len(users),
        )
        self._broadcast(msg)

    def _client_loop(self, session: ClientSession) -> None:
        frame_buffer = LineFrameBuffer()
        try:
            while self._running.is_set() and not session.closed:
                try:
                    chunk = session.sock.recv(4096)
                except socket.timeout:
                    continue
                except OSError:
                    break

                if not chunk:
                    break

                session.last_seen = time.time()
                try:
                    frames = frame_buffer.feed(chunk)
                except ProtocolError as exc:
                    self._send_error(session, str(exc), code="FRAME_ERROR")
                    break

                for raw_frame in frames:
                    try:
                        msg = decode_message(raw_frame)
                        self._handle_message(session, msg)
                    except ProtocolError as exc:
                        self._send_error(
                            session,
                            str(exc),
                            code="PROTOCOL_ERROR",
                        )
        finally:
            self._close_session(session, notify_room=True)

    def _send_error(
        self,
        session: ClientSession,
        detail: str,
        code: str = "ERROR",
        msg_id: str | None = None,
    ) -> None:
        err_msg = build_message(
            "error",
            sender="servidor",
            recipient=session.nickname or "client",
            content=detail,
            code=code,
            msg_id=msg_id,
        )
        self._send_to_session(session, err_msg)

    def _handle_message(self, session: ClientSession, msg: dict[str, Any]) -> None:
        msg_type = msg["type"]
        msg_id = msg.get("msg_id")

        if msg_type == "heartbeat":
            with self._lock:
                self.total_heartbeats += 1
            ack = build_message(
                "heartbeat_ack",
                sender="servidor",
                recipient=session.nickname or "client",
                content="ok",
                msg_id=msg_id,
                client_ts=msg.get("client_ts"),
            )
            self._send_to_session(session, ack)
            return

        if msg_type == "join":
            self._handle_join(session, msg)
            return

        if session.nickname is None:
            self._send_error(
                session,
                "É necessário entrar na sala (join) antes de enviar mensagens.",
                code="NOT_JOINED",
                msg_id=msg_id,
            )
            return

        if msg_type == 'delivery_ack':
            if isinstance(msg_id, str):
                with self._chat_events_lock:
                    for event in reversed(self._chat_events):
                        if event.get('msg_id') == msg_id and event.get('recipient') == session.nickname:
                            event['status'] = 'recebida_cliente'
                            logger.info('CHAT_EVENT remetente=%s destinatario=%s id=%s estado=recebida_cliente',
                                        event['sender'], session.nickname, msg_id)
                            break
            return

        if msg_type == "leave":
            ack = build_message(
                "message_ack",
                sender="servidor",
                recipient=session.nickname,
                content="Saída confirmada.",
                msg_id=msg_id,
                ack_for="leave",
            )
            self._send_to_session(session, ack)
            self._close_session(session, notify_room=True)
            return

        if msg_type == "users":
            users = self.get_user_list()
            resp = build_message(
                "users",
                sender="servidor",
                recipient=session.nickname,
                content=f"{len(users)} participante(s) conectado(s).",
                users=[u["nickname"] for u in users],
                participants=users,
                count=len(users),
                msg_id=msg_id,
            )
            self._send_to_session(session, resp)
            return

        if msg_type == "message":
            content = validate_content(msg.get("content"))
            ts = now_iso()
            with self._lock:
                self.total_messages += 1

            ack = build_message(
                "message_ack",
                sender="servidor",
                recipient=session.nickname,
                content="Mensagem recebida pelo servidor.",
                timestamp=ts,
                msg_id=msg_id,
                ack_for="message",
            )
            self._send_to_session(session, ack)

            pub_msg = build_message(
                "message",
                sender=session.nickname,
                recipient="all",
                content=content,
                timestamp=ts,
                msg_id=msg_id,
                sender_ip=session.addr[0],
            )
            self._broadcast(pub_msg, exclude=session)
            return

        if msg_type == "private_message":
            content = validate_content(msg.get("content"))
            raw_recipient = msg.get("recipient", "")
            target_nick = validate_nickname(raw_recipient)

            if target_nick.lower() == session.nickname.lower():
                self._send_error(
                    session,
                    "Selecione outro participante para mensagem privada.",
                    code="SELF_MESSAGE",
                    msg_id=msg_id,
                )
                return

            with self._lock:
                target_session = self._users_by_lower.get(target_nick.lower())
                if target_session is None or target_session.closed:
                    self._send_error(
                        session,
                        f"Participante '{target_nick}' não está disponível na sala.",
                        code="USER_NOT_FOUND",
                        msg_id=msg_id,
                    )
                    return
                self.total_private_messages += 1
                canonical_target = target_session.nickname or target_nick

            ts = now_iso()
            priv_msg = build_message(
                "private_message",
                sender=session.nickname,
                recipient=canonical_target,
                content=content,
                timestamp=ts,
                msg_id=msg_id,
                sender_ip=session.addr[0],
            )
            delivered = self._send_to_session(target_session, priv_msg)
            if not delivered:
                self._send_error(
                    session,
                    f"Não foi possível entregar mensagem privada para '{canonical_target}'.",
                    code="DELIVERY_FAILED",
                    msg_id=msg_id,
                )
                return

            ack = build_message(
                "message_ack",
                sender="servidor",
                recipient=session.nickname,
                content=f"Mensagem privada encaminhada para {canonical_target}.",
                timestamp=ts,
                msg_id=msg_id,
                ack_for="private_message",
                delivered_to=canonical_target,
            )
            self._send_to_session(session, ack)
            return

        self._send_error(
            session,
            f"Operação '{msg_type}' não suportada pelo servidor.",
            code="UNSUPPORTED_TYPE",
            msg_id=msg_id,
        )

    def _handle_join(self, session: ClientSession, msg: dict[str, Any]) -> None:
        msg_id = msg.get("msg_id")
        nickname = validate_nickname(msg.get("sender"))
        lower = nickname.lower()

        stale_to_close: ClientSession | None = None
        with self._lock:
            existing = self._users_by_lower.get(lower)
            if existing is not None and existing is not session and not existing.closed:
                idle_sec = time.time() - existing.last_seen
                if existing.addr[0] == session.addr[0] and idle_sec >= self.heartbeat_timeout:
                    stale_to_close = existing
                else:
                    self._send_error(
                        session,
                        f"O apelido '{nickname}' já está em uso nesta sala.",
                        code="NICKNAME_IN_USE",
                        msg_id=msg_id,
                    )
                    return

            if stale_to_close is not None:
                self._users_by_lower.pop(lower, None)

            if session.nickname and session.nickname.lower() != lower:
                self._users_by_lower.pop(session.nickname.lower(), None)

            session.nickname = nickname
            self._users_by_lower[lower] = session

        if stale_to_close is not None:
            logger.info(
                "Substituindo sessão anterior inativa de '%s' (%s:%d)",
                nickname,
                stale_to_close.addr[0],
                stale_to_close.addr[1],
            )
            self._close_session(stale_to_close, notify_room=False)

        logger.info("Participante '%s' entrou na sala (%s:%d)", nickname, session.addr[0], session.addr[1])
        ack = build_message(
            "message_ack",
            sender="servidor",
            recipient=nickname,
            content=f"Bem-vindo(a) à sala {self.room_name}, {nickname}!",
            msg_id=msg_id,
            ack_for="join",
            room_name=self.room_name,
            nickname=nickname,
            client_ip=session.addr[0],
            client_port=session.addr[1],
        )
        self._send_to_session(session, ack)

        join_notice = build_message(
            "join",
            sender=nickname,
            recipient="all",
            content=f"{nickname} entrou na sala.",
            sender_ip=session.addr[0],
        )
        self._broadcast(join_notice)
        self._broadcast_users()

    def _close_session(self, session: ClientSession, notify_room: bool = True) -> None:
        departed_nick: str | None = None
        with self._lock:
            if session.closed:
                return
            session.closed = True
            self._sessions.discard(session)
            if session.nickname:
                lower = session.nickname.lower()
                if self._users_by_lower.get(lower) is session:
                    del self._users_by_lower[lower]
                    departed_nick = session.nickname

        try:
            session.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            session.sock.close()
        except OSError:
            pass

        if departed_nick and notify_room and self._running.is_set():
            logger.info("Participante '%s' saiu da sala", departed_nick)
            leave_msg = build_message(
                "leave",
                sender=departed_nick,
                recipient="all",
                content=f"{departed_nick} saiu da sala.",
            )
            self._broadcast(leave_msg)
            self._broadcast_users()


def main() -> None:
    from https_test import start_https_test
    tcp_port = int(os.environ.get("CHAT_TCP_PORT", "5000"))
    udp_port = int(os.environ.get("DIAG_UDP_PORT", "5001"))
    diag_port = int(os.environ.get("DIAG_HTTP_PORT", "8090"))
    room_name = os.environ.get("ROOM_NAME", "Sala Bate-Papo — Gerência de Redes")
    token = os.environ.get("CHATLAB_INTERNAL_TOKEN", "chatlab-internal-diag-token")
    hb_timeout = float(os.environ.get("HEARTBEAT_TIMEOUT", "10"))

    chat_server = ChatTCPServer(
        host="0.0.0.0",
        port=tcp_port,
        room_name=room_name,
        stale_timeout=max(25.0, hb_timeout * 2.5),
        heartbeat_timeout=hb_timeout,
    )
    udp_server = UDPTestServer(host="0.0.0.0", port=udp_port)

    def combined_status() -> dict[str, Any]:
        return {
            "chat": chat_server.status_snapshot(),
            "udp": udp_server.stats(),
        }

    diag_server = DiagnosticsHTTPServer(
        host="0.0.0.0",
        port=diag_port,
        token=token,
        status_provider=combined_status,
        events_provider=chat_server.chat_events,
    )

    stop_event = threading.Event()

    def handle_signal(signum: int, _frame: Any) -> None:
        logger.info("Sinal %d recebido, encerrando servidor...", signum)
        stop_event.set()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    chat_server.start()
    https_server = start_https_test()
    udp_server.start()
    diag_server.start()

    try:
        while not stop_event.is_set():
            time.sleep(0.5)
    finally:
        https_server.shutdown()
        diag_server.stop()
        udp_server.stop()
        chat_server.stop()


if __name__ == "__main__":
    main()
