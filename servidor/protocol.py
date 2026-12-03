"""Protocolo de aplicação do ChatLab (JSON delimitado por quebra de linha sobre TCP)."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

VALID_MESSAGE_TYPES = frozenset(
    {
        "join",
        "leave",
        "message",
        "private_message",
        "users",
        "heartbeat",
        "heartbeat_ack",
        "message_ack",
        "delivery_ack",
        "error",
    }
)

MAX_FRAME_BYTES = 8192
MAX_CONTENT_LENGTH = 1000
MAX_NICKNAME_LENGTH = 24
NICKNAME_PATTERN = re.compile(r"^[A-Za-z0-9À-ÿ_\-]{2,24}$")


class ProtocolError(ValueError):
    """Erro de validação ou formatação de mensagem do protocolo ChatLab."""


def now_iso() -> str:
    """Retorna horário atual em formato ISO-8601 sem microssegundos."""
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def validate_nickname(nickname: Any) -> str:
    """Valida o apelido do participante na sala."""
    if not isinstance(nickname, str):
        raise ProtocolError("Apelido inválido: deve ser texto.")
    cleaned = nickname.strip()
    if not cleaned:
        raise ProtocolError("Apelido não pode ser vazio.")
    if len(cleaned) > MAX_NICKNAME_LENGTH or len(cleaned) < 2:
        raise ProtocolError(
            f"Apelido deve ter entre 2 e {MAX_NICKNAME_LENGTH} caracteres."
        )
    if not NICKNAME_PATTERN.match(cleaned):
        raise ProtocolError(
            "Apelido deve conter apenas letras, números, hífen ou sublinhado (sem espaços)."
        )
    if cleaned.lower() in {"all", "todos", "servidor", "system", "sistema"}:
        raise ProtocolError("Apelido reservado pelo sistema.")
    return cleaned


def validate_content(content: Any, allow_empty: bool = False) -> str:
    """Valida o conteúdo textual de uma mensagem."""
    if content is None and allow_empty:
        return ""
    if not isinstance(content, str):
        raise ProtocolError("Conteúdo da mensagem deve ser texto.")
    # Remove caracteres de controle exceto tabulação
    sanitized = "".join(ch for ch in content if ch >= " " or ch == "\t").strip()
    if not allow_empty and not sanitized:
        raise ProtocolError("Conteúdo da mensagem não pode ser vazio.")
    if len(sanitized) > MAX_CONTENT_LENGTH:
        raise ProtocolError(
            f"Mensagem excede o limite máximo de {MAX_CONTENT_LENGTH} caracteres."
        )
    return sanitized


def build_message(
    msg_type: str,
    sender: str = "servidor",
    recipient: str = "all",
    content: str = "",
    timestamp: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """Constrói um dicionário de mensagem válido para o protocolo ChatLab."""
    if msg_type not in VALID_MESSAGE_TYPES:
        raise ProtocolError(f"Tipo de mensagem desconhecido: {msg_type}")
    payload: dict[str, Any] = {
        "type": msg_type,
        "sender": sender,
        "recipient": recipient,
        "content": content,
        "timestamp": timestamp or now_iso(),
    }
    for key, value in extra.items():
        if value is not None:
            payload[key] = value
    return payload


def encode_message(message: dict[str, Any]) -> bytes:
    """Serializa uma mensagem em JSON compacto delimitado por '\\n' (UTF-8)."""
    msg_type = message.get("type")
    if msg_type not in VALID_MESSAGE_TYPES:
        raise ProtocolError(f"Tipo de mensagem inválido na serialização: {msg_type}")
    if "timestamp" not in message:
        message = {**message, "timestamp": now_iso()}
    serialized = json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n"
    raw = serialized.encode("utf-8")
    if len(raw) > MAX_FRAME_BYTES:
        raise ProtocolError(" Quadro serializado excede o tamanho máximo permitido.")
    return raw


def decode_message(line: str | bytes) -> dict[str, Any]:
    """Desserializa uma linha JSON e valida campos básicos do protocolo."""
    if isinstance(line, bytes):
        if len(line) > MAX_FRAME_BYTES:
            raise ProtocolError("Quadro recebido excede o limite máximo de bytes.")
        try:
            text = line.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ProtocolError("Codificação UTF-8 inválida no fluxo TCP.") from exc
    else:
        text = line
        if len(text.encode("utf-8")) > MAX_FRAME_BYTES:
            raise ProtocolError("Quadro recebido excede o limite máximo de bytes.")

    text = text.strip()
    if not text:
        raise ProtocolError("Quadro vazio recebido.")

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProtocolError("JSON malformado recebido no socket TCP.") from exc

    if not isinstance(data, dict):
        raise ProtocolError("Mensagem JSON deve ser um objeto.")

    msg_type = data.get("type")
    if msg_type not in VALID_MESSAGE_TYPES:
        raise ProtocolError(f"Tipo de mensagem inválido: {msg_type!r}")

    if "timestamp" not in data or not isinstance(data.get("timestamp"), str):
        data["timestamp"] = now_iso()

    return data


class LineFrameBuffer:
    """Buffer de fluxo de bytes TCP para extração segura de mensagens delimitadas por '\\n'.

    Trata corretamente leituras parciais (fragmentação TCP) e múltiplos quadros
    concatenados na mesma chamada recv().
    """

    def __init__(self, max_frame_bytes: int = MAX_FRAME_BYTES) -> None:
        self._buffer = bytearray()
        self._max_frame_bytes = max_frame_bytes

    def feed(self, chunk: bytes) -> list[bytes]:
        """Adiciona bytes recebidos do socket e retorna linhas completas (sem '\\n')."""
        if not chunk:
            return []
        self._buffer.extend(chunk)

        frames: list[bytes] = []
        while True:
            newline_idx = self._buffer.find(b"\n")
            if newline_idx == -1:
                if len(self._buffer) > self._max_frame_bytes:
                    self._buffer.clear()
                    raise ProtocolError(
                        "Fluxo TCP excedeu o limite máximo sem delimitador de linha."
                    )
                break

            raw_line = bytes(self._buffer[:newline_idx]).rstrip(b"\r")
            del self._buffer[: newline_idx + 1]

            if len(raw_line) > self._max_frame_bytes:
                raise ProtocolError("Linha TCP recebida excede o limite permitido.")
            if raw_line:
                frames.append(raw_line)

        return frames

    @property
    def pending_bytes(self) -> int:
        """Quantidade de bytes parciais aguardando próximo '\\n'."""
        return len(self._buffer)
