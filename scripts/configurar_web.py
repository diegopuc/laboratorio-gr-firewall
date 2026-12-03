"""Configuração inicial web local, executada no anfitrião sem socket Docker no container."""
import json
import pathlib
import secrets
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from abrir_navegador import abrir
from gerar_grupo import listar_interfaces, portas_livres

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGE = (ROOT / 'scripts' / 'configurar_web.html').read_bytes()
TOKEN = secrets.token_urlsafe(32)
STATE = {'running': False, 'done': False, 'output': '', 'success': False}
LOCK = threading.Lock()


def execute(count, address, base):
    try:
        commands = [
            [sys.executable, str(ROOT / 'scripts' / 'gerar_grupo.py'), str(count), '--endereco', address, '--porta-base', str(base)],
            ['docker', 'compose', '-f', str(ROOT / 'compose.grupo.json'), 'up', '-d', '--build', '--wait', '--wait-timeout', '120'],
        ]
        for command in commands:
            process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding='utf-8', errors='replace', bufsize=1)
            for line in process.stdout:
                with LOCK:
                    STATE['output'] = (STATE['output'] + line)[-30000:]
            if process.wait() != 0:
                with LOCK:
                    STATE['output'] += '\nFalha ao iniciar. Confira a mensagem acima.\n'
                return
        with LOCK:
            STATE['success'] = True
            STATE['panel'] = f'http://127.0.0.1:{base}/'
            STATE['clients'] = [{'name': f'Cliente {i:02d}', 'url': f'http://{address}:{base+i}/'} for i in range(1, count+1)]
    except OSError as exc:
        with LOCK:
            STATE['output'] += f'\nErro: {exc}\n'
    finally:
        with LOCK:
            STATE['running'] = False
            STATE['done'] = True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def reply(self, status, obj):
        raw = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def authorized(self):
        return self.headers.get('X-ChatLab-Token') == TOKEN and self.headers.get('Origin') == f'http://127.0.0.1:{self.server.server_port}'

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/' + TOKEN:
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(PAGE)))
            self.end_headers()
            self.wfile.write(PAGE)
        elif path == '/api/status' and self.headers.get('X-ChatLab-Token') == TOKEN:
            with LOCK:
                self.reply(200, dict(STATE))
        elif path.startswith('/api/options/') and self.headers.get('X-ChatLab-Token') == TOKEN:
            try:
                count = int(path.rsplit('/', 1)[1])
                if not 1 <= count <= 64:
                    raise ValueError
            except ValueError:
                self.reply(400, {'error': 'Quantidade deve estar entre 1 e 64.'})
                return
            interfaces = listar_interfaces()
            ports = [p for p in range(18080, 40000, 100) if not 19000 <= p <= 19999 and portas_livres(p, count)][:3]
            self.reply(200, {'interfaces': interfaces, 'ports': ports})
        else:
            self.reply(404, {'error': 'Não encontrado.'})

    def do_POST(self):
        if self.path != '/api/start' or not self.authorized():
            self.reply(403, {'error': 'Acesso não autorizado.'})
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 4096:
                raise ValueError('Dados inválidos.')
            data = json.loads(self.rfile.read(length))
            count, base, address = int(data['count']), int(data['base']), str(data['address'])
            if not 1 <= count <= 64 or not 1024 <= base <= 65535-count:
                raise ValueError('Quantidade ou porta inválida.')
            if address not in [item['ip'] for item in listar_interfaces()]:
                raise ValueError('Selecione uma interface de rede válida.')
            if not portas_livres(base, count):
                raise ValueError('Portas ocupadas. Atualize as opções e escolha outra faixa.')
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            self.reply(400, {'error': str(exc)})
            return
        with LOCK:
            if STATE['running']:
                self.reply(409, {'error': 'Inicialização já está em andamento.'})
                return
            STATE.update(running=True, done=False, output='Iniciando laboratório...\n', success=False, panel='', clients=[])
        threading.Thread(target=execute, args=(count, address, base), daemon=True).start()
        self.reply(202, {'ok': True})


def main():
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    url = f'http://127.0.0.1:{server.server_port}/{TOKEN}'
    print(f'Configuração web: {url}\nMantenha este terminal aberto. Ctrl+C para sair.')
    abrir(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nConfiguração encerrada.')
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
