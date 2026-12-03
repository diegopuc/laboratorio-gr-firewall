"""Testes unitários do protocolo TCP, serialização, delimitação e servidor do ChatLab."""

from __future__ import annotations

import socket
import sys
import time
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[2]
SERVIDOR_DIR = ROOT_DIR / "servidor"
if str(SERVIDOR_DIR) not in sys.path:
    sys.path.insert(0, str(SERVIDOR_DIR))

from protocol import (  # noqa: E402
    LineFrameBuffer,
    ProtocolError,
    build_message,
    decode_message,
    encode_message,
    validate_content,
    validate_nickname,
)
from server import ChatTCPServer  # noqa: E402


def test_serialize_and_deserialize_message() -> None:
    msg = build_message(
        "message",
        sender="Aluno01",
        recipient="all",
        content="Boa noite, pessoal!",
        timestamp="2026-12-02T20:00:00",
        msg_id="m-001",
    )
    raw = encode_message(msg)
    assert raw.endswith(b"\n")
    decoded = decode_message(raw)
    assert decoded["type"] == "message"
    assert decoded["sender"] == "Aluno01"
    assert decoded["recipient"] == "all"
    assert decoded["content"] == "Boa noite, pessoal!"
    assert decoded["timestamp"] == "2026-12-02T20:00:00"
    assert decoded["msg_id"] == "m-001"


def test_tcp_stream_fragmentation_and_coalescing() -> None:
    buf = LineFrameBuffer()
    m1 = encode_message(build_message("heartbeat", sender="Aluno01", msg_id="hb-1"))
    m2 = encode_message(build_message("message", sender="Aluno01", content="Olá 1"))
    m3 = encode_message(build_message("message", sender="Aluno02", content="Olá 2"))

    # Parte 1 de m1 (sem quebra de linha ainda)
    split_pos = len(m1) // 2
    assert buf.feed(m1[:split_pos]) == []
    assert buf.pending_bytes == split_pos

    # Resto de m1 + m2 inteiro + metade de m3 na mesma leitura recv()
    combined = m1[split_pos:] + m2 + m3[:10]
    frames = buf.feed(combined)
    assert len(frames) == 2
    assert decode_message(frames[0])["type"] == "heartbeat"
    assert decode_message(frames[1])["content"] == "Olá 1"
    assert buf.pending_bytes == 10

    # Final de m3
    frames_end = buf.feed(m3[10:])
    assert len(frames_end) == 1
    assert decode_message(frames_end[0])["content"] == "Olá 2"
    assert buf.pending_bytes == 0


def test_frame_buffer_overflow_protection() -> None:
    buf = LineFrameBuffer(max_frame_bytes=64)
    with pytest.raises(ProtocolError):
        buf.feed(b"A" * 100)


def test_nickname_and_content_validation() -> None:
    assert validate_nickname("Aluno_01") == "Aluno_01"
    assert validate_nickname("João-Silva") == "João-Silva"

    with pytest.raises(ProtocolError):
        validate_nickname("")
    with pytest.raises(ProtocolError):
        validate_nickname("a")
    with pytest.raises(ProtocolError):
        validate_nickname("nome com espaco")
    with pytest.raises(ProtocolError):
        validate_nickname("servidor")
    with pytest.raises(ProtocolError):
        validate_nickname("all")

    assert validate_content("  Olá turma!  ") == "Olá turma!"
    with pytest.raises(ProtocolError):
        validate_content("   ")
    with pytest.raises(ProtocolError):
        validate_content("x" * 1001)


class _RawTCPHelper:
    def __init__(self, port: int) -> None:
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=2.0)
        self.sock.settimeout(2.0)
        self.buf = LineFrameBuffer()

    def send(self, msg: dict) -> None:
        self.sock.sendall(encode_message(msg))

    def recv_until(self, expected_type: str, timeout: float = 2.0) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            chunk = self.sock.recv(4096)
            for raw in self.buf.feed(chunk):
                parsed = decode_message(raw)
                if parsed["type"] == expected_type:
                    return parsed
        raise TimeoutError(f"Não recebeu {expected_type}")

    def drain_any(self, wait_sec: float = 0.25) -> list[dict]:
        self.sock.settimeout(wait_sec)
        items: list[dict] = []
        try:
            while True:
                chunk = self.sock.recv(4096)
                if not chunk:
                    break
                for raw in self.buf.feed(chunk):
                    items.append(decode_message(raw))
        except socket.timeout:
            pass
        finally:
            self.sock.settimeout(2.0)
        return items

    def close(self) -> None:
        self.sock.close()


def test_server_users_duplicate_nick_private_msg_heartbeat_and_ack() -> None:
    srv = ChatTCPServer(host="127.0.0.1", port=0, room_name="Sala Teste")
    # Usa porta livre atribuída pelo SO
    sock_probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock_probe.bind(("127.0.0.1", 0))
    free_port = sock_probe.getsockname()[1]
    sock_probe.close()

    srv.port = free_port
    srv.start()
    try:
        c1 = _RawTCPHelper(free_port)
        c2 = _RawTCPHelper(free_port)
        c3 = _RawTCPHelper(free_port)

        # Entrada de Aluno01, Aluno02 e Aluno03
        c1.send(build_message("join", sender="Aluno01", msg_id="j1"))
        ack1 = c1.recv_until("message_ack")
        assert ack1["msg_id"] == "j1"

        c2.send(build_message("join", sender="Aluno02", msg_id="j2"))
        c2.recv_until("message_ack")

        c3.send(build_message("join", sender="Aluno03", msg_id="j3"))
        c3.recv_until("message_ack")
        users_msg = c3.recv_until("users")
        assert set(users_msg["users"]) == {"Aluno01", "Aluno02", "Aluno03"}

        # Impede apelido duplicado
        dup = _RawTCPHelper(free_port)
        dup.send(build_message("join", sender="aluno01", msg_id="jdup"))
        err = dup.recv_until("error")
        assert err["code"] == "NICKNAME_IN_USE"
        dup.close()

        # Limpa notificações pendentes de entrada
        c1.drain_any()
        c2.drain_any()
        c3.drain_any()

        # Heartbeat e confirmação
        c1.send(build_message("heartbeat", sender="Aluno01", msg_id="hb-99"))
        hb_ack = c1.recv_until("heartbeat_ack")
        assert hb_ack["msg_id"] == "hb-99"

        # Mensagem privada entre Aluno01 -> Aluno02 (Aluno03 NÃO pode receber!)
        c1.send(
            build_message(
                "private_message",
                sender="Aluno01",
                recipient="Aluno02",
                content="Segredo de rede",
                msg_id="pm-1",
            )
        )
        pm_ack = c1.recv_until("message_ack")
        assert pm_ack["msg_id"] == "pm-1"
        pm_rx = c2.recv_until("private_message")
        assert pm_rx["content"] == "Segredo de rede"
        assert pm_rx["sender"] == "Aluno01"
        assert pm_rx["recipient"] == "Aluno02"

        c3_received = c3.drain_any(0.3)
        assert not any(m["type"] == "private_message" for m in c3_received)

        c1.close()
        c2.close()
        c3.close()
    finally:
        srv.stop()
