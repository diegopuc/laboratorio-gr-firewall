"""Aplicação Web + WebSocket intermediária do container cliente do ChatLab."""

from __future__ import annotations

import json
import logging
import os
import threading
import ssl
import urllib.request
import urllib.error
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from flask import Flask, jsonify, render_template, request
from flask_sock import Sock

try:
    from .diagnostics import diag_ping, diag_tcp, diag_udp, get_network_details
    from .socket_client import TCPChatClient
except ImportError:
    from diagnostics import diag_ping, diag_tcp, diag_udp, get_network_details
    from socket_client import TCPChatClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("chatlab.cliente.app")


class WebSocketHub:
    """Mantém conexões WebSocket locais (navegador <-> container cliente) sincronizadas."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._clients: set[Any] = set()

    def register(self, ws: Any) -> None:
        with self._lock:
            self._clients.add(ws)

    def unregister(self, ws: Any) -> None:
        with self._lock:
            self._clients.discard(ws)

    def broadcast(self, event: dict[str, Any]) -> None:
        raw = json.dumps(event, ensure_ascii=False)
        with self._lock:
            targets = list(self._clients)
        dead: list[Any] = []
        for ws in targets:
            try:
                ws.send(raw)
            except Exception:
                dead.append(ws)
        if dead:
            with self._lock:
                for ws in dead:
                    self._clients.discard(ws)


def start_internal_diag_server(
    host: str,
    port: int,
    token: str,
    chat_client: TCPChatClient,
) -> ThreadingHTTPServer:
    """Inicia servidor HTTP interno restrito na porta de diagnóstico (8090)."""

    class DiagHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _authorized(self) -> bool:
            req_token = self.headers.get("X-ChatLab-Token", "")
            return bool(token) and req_token == token

        def _reply(self, status: int, body: dict[str, Any]) -> None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path == "/health":
                self._reply(HTTPStatus.OK, {"status": "ok", "container": chat_client.container_name})
                return
            if not self._authorized():
                self._reply(HTTPStatus.FORBIDDEN, {"error": "Acesso restrito."})
                return
            if self.path == "/info":
                net = get_network_details()
                net["chat_client"] = chat_client.get_technical_info()
                self._reply(HTTPStatus.OK, net)
                return
            self._reply(HTTPStatus.NOT_FOUND, {"error": "Endpoint não encontrado."})

        def do_POST(self) -> None:
            if not self._authorized():
                self._reply(HTTPStatus.FORBIDDEN, {"error": "Acesso restrito."})
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length > 4096:
                self._reply(HTTPStatus.BAD_REQUEST, {"error": "Payload excede limite."})
                return
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            except Exception:
                self._reply(HTTPStatus.BAD_REQUEST, {"error": "JSON inválido."})
                return

            try:
                if self.path == "/diag/ping":
                    res = diag_ping(
                        payload.get("target_ip", ""),
                        count=payload.get("count", 2),
                        timeout_sec=payload.get("timeout", 2),
                    )
                    self._reply(HTTPStatus.OK, res)
                elif self.path == "/diag/tcp":
                    res = diag_tcp(
                        payload.get("target_ip", ""),
                        payload.get("port", 5000),
                        timeout_sec=payload.get("timeout", 2.5),
                    )
                    self._reply(HTTPStatus.OK, res)
                elif self.path == "/diag/udp":
                    res = diag_udp(
                        payload.get("target_ip", ""),
                        payload.get("port", 5001),
                        payload=payload.get("payload", "CHATLAB_UDP_PROBE"),
                        timeout_sec=payload.get("timeout", 2.5),
                    )
                    self._reply(HTTPStatus.OK, res)
                else:
                    self._reply(HTTPStatus.NOT_FOUND, {"error": "Ação desconhecida."})
            except ValueError as exc:
                self._reply(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    httpd = ThreadingHTTPServer((host, port), DiagHandler)
    threading.Thread(target=httpd.serve_forever, name="client-diag-http", daemon=True).start()
    logger.info("Agente de diagnóstico do cliente escutando em %s:%d", host, port)
    return httpd


def create_app(chat_client: TCPChatClient | None = None) -> Flask:
    app = Flask(__name__)
    sock = Sock(app)
    ws_hub = WebSocketHub()

    if chat_client is None:
        chat_client = TCPChatClient(
            container_name=os.environ.get("CONTAINER_NAME", "cliente01"),
            client_label=os.environ.get("CLIENT_LABEL", "Cliente 01"),
            client_ip=os.environ.get("CLIENT_IP", "172.28.10.10"),
            server_ip=os.environ.get("SERVIDOR_IP", "172.28.20.10"),
            server_port=int(os.environ.get("CHAT_TCP_PORT", "5000")),
            room_name=os.environ.get("ROOM_NAME", "Sala Bate-Papo — Gerência de Redes"),
            default_nickname=os.environ.get("DEFAULT_NICKNAME", "Aluno01"),
            heartbeat_interval=float(os.environ.get("HEARTBEAT_INTERVAL", "4")),
            heartbeat_timeout=float(os.environ.get("HEARTBEAT_TIMEOUT", "10")),
            on_event=ws_hub.broadcast,
        )
    else:
        chat_client._on_event = ws_hub.broadcast

    app.config["CHAT_CLIENT"] = chat_client

    @app.get("/")
    def index() -> str:
        return render_template("index.html", initial=chat_client.get_snapshot())

    @app.get("/api/health")
    def api_health() -> Any:
        return jsonify(
            {
                "status": "ok",
                "container": chat_client.container_name,
                "client_ip": chat_client.client_ip,
                "connection_state": chat_client.get_technical_info()["state"],
            }
        )

    @app.post("/api/https-test")
    def api_https_test() -> Any:
        # O certificado é próprio do laboratório e não representa confiança pública.
        target = chat_client.server_ip
        try:
            context = ssl._create_unverified_context()
            with urllib.request.urlopen(f"https://{target}:443/", timeout=4, context=context) as response:
                return jsonify(ok=True, status=response.status, content=response.read(1024).decode("utf-8"))
        except (OSError, urllib.error.URLError) as exc:
            return jsonify(ok=False, error=str(exc)), 503

    @app.get("/api/state")
    def api_state() -> Any:
        snap = chat_client.get_snapshot()
        snap["network"] = get_network_details()
        return jsonify(snap)

    @app.post("/api/connect")
    def api_connect() -> Any:
        data = request.get_json(silent=True) or {}
        nickname = data.get("nickname")
        result = chat_client.connect(nickname=nickname, is_reconnect=False)
        status = 200 if result.get("ok") else 400
        return jsonify(result), status

    @app.post("/api/reconnect")
    def api_reconnect() -> Any:
        data = request.get_json(silent=True) or {}
        nickname = data.get("nickname")
        result = chat_client.reconnect(nickname=nickname)
        status = 200 if result.get("ok") else 400
        return jsonify(result), status

    @app.post("/api/disconnect")
    def api_disconnect() -> Any:
        result = chat_client.disconnect()
        return jsonify(result)

    @app.post("/api/message")
    def api_message() -> Any:
        data = request.get_json(silent=True) or {}
        content = data.get("content", "")
        recipient = data.get("recipient", "all")
        result = chat_client.send_chat_message(content=content, recipient=recipient)
        status = 200 if result.get("ok") else 400
        return jsonify(result), status

    @sock.route("/ws")
    def ws_endpoint(ws: Any) -> None:
        ws_hub.register(ws)
        try:
            ws.send(
                json.dumps(
                    {
                        "event": "snapshot",
                        **chat_client.get_snapshot(),
                    },
                    ensure_ascii=False,
                )
            )
            while True:
                raw = ws.receive()
                if raw is None:
                    break
                try:
                    cmd = json.loads(raw)
                except Exception:
                    ws.send(
                        json.dumps(
                            {"event": "action_result", "ok": False, "error": "JSON inválido."},
                            ensure_ascii=False,
                        )
                    )
                    continue

                action = cmd.get("action")
                req_id = cmd.get("req_id")
                if action in {"connect", "reconnect"}:
                    # Executa em thread auxiliar para não bloquear recepção do WebSocket durante timeout TCP
                    def _do_connect(nick: str | None, rid: Any, reconnect_flag: bool) -> None:
                        res = (
                            chat_client.reconnect(nickname=nick)
                            if reconnect_flag
                            else chat_client.connect(nickname=nick)
                        )
                        try:
                            ws.send(
                                json.dumps(
                                    {
                                        "event": "action_result",
                                        "action": "reconnect" if reconnect_flag else "connect",
                                        "req_id": rid,
                                        **res,
                                    },
                                    ensure_ascii=False,
                                )
                            )
                        except Exception:
                            pass

                    threading.Thread(
                        target=_do_connect,
                        args=(cmd.get("nickname"), req_id, action == "reconnect"),
                        daemon=True,
                    ).start()
                elif action == "disconnect":
                    res = chat_client.disconnect()
                    ws.send(
                        json.dumps(
                            {
                                "event": "action_result",
                                "action": "disconnect",
                                "req_id": req_id,
                                **res,
                            },
                            ensure_ascii=False,
                        )
                    )
                elif action == "send_message":
                    res = chat_client.send_chat_message(
                        content=cmd.get("content", ""),
                        recipient=cmd.get("recipient", "all"),
                    )
                    ws.send(
                        json.dumps(
                            {
                                "event": "action_result",
                                "action": "send_message",
                                "req_id": req_id,
                                **res,
                            },
                            ensure_ascii=False,
                        )
                    )
                elif action == "get_snapshot":
                    ws.send(
                        json.dumps(
                            {
                                "event": "snapshot",
                                "req_id": req_id,
                                **chat_client.get_snapshot(),
                            },
                            ensure_ascii=False,
                        )
                    )
        finally:
            ws_hub.unregister(ws)

    return app


def main() -> None:
    web_port = int(os.environ.get("WEB_PORT", "8080"))
    diag_port = int(os.environ.get("DIAG_HTTP_PORT", "8090"))
    token = os.environ.get("CHATLAB_INTERNAL_TOKEN", "chatlab-internal-diag-token")

    app = create_app()
    chat_client: TCPChatClient = app.config["CHAT_CLIENT"]
    start_internal_diag_server("0.0.0.0", diag_port, token, chat_client)

    logger.info(
        "Interface Web do %s disponível na porta interna %d (cliente IP %s -> servidor %s:%d)",
        chat_client.container_name,
        web_port,
        chat_client.client_ip,
        chat_client.server_ip,
        chat_client.server_port,
    )
    app.run(host="0.0.0.0", port=web_port, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
