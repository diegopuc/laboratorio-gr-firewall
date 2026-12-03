"""Tela local de configuração do aluno, servida apenas em localhost."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from abrir_navegador import abrir

PAGE = (Path(__file__).resolve().parent / 'entrada_aluno.html').read_bytes()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/':
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, format, *args):
        pass


def main():
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    url = f'http://127.0.0.1:{server.server_port}/'
    print(f'Tela de entrada: {url}\nMantenha este terminal aberto. Ctrl+C para encerrar.')
    Thread(target=server.serve_forever, daemon=True).start()
    abrir(url)
    try:
        while True:
            input()
    except (EOFError, KeyboardInterrupt):
        print('\nTela de entrada encerrada.')
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
