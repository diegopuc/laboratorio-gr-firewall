"""Cliente de terminal para uma interface de cliente ChatLab publicada na LAN."""
import argparse
import json
import threading
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from abrir_navegador import abrir

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def request(base, path, data=None):
    payload = None if data is None else json.dumps(data).encode('utf-8')
    req = urllib.request.Request(base + path, data=payload,
                                 headers={'Content-Type': 'application/json'})
    try:
        with OPENER.open(req, timeout=8) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        try:
            detail = json.load(error).get('error', str(error))
        except (ValueError, OSError):
            detail = str(error)
        raise RuntimeError(f'HTTP {error.code}: {detail}') from error
    except (urllib.error.URLError, OSError, TimeoutError) as error:
        raise RuntimeError(f'Não foi possível acessar {base}: {error}') from error


def main(argv=None):
    parser = argparse.ArgumentParser(description='Acessar o chat de um grupo pelo terminal.')
    parser.add_argument('endereco', help='Endereço completo do cliente, por exemplo http://10.132.3.3:18081')
    parser.add_argument('apelido', help='Apelido na sala')
    args = parser.parse_args(argv)
    parts = urlsplit(args.endereco)
    if parts.scheme != 'http' or not parts.hostname or not parts.port or parts.path not in ('', '/') or parts.query or parts.fragment:
        parser.error('Informe o endereço completo do cliente: http://IP:PORTA')
    base = args.endereco.rstrip('/')
    try:
        health = request(base, '/api/health')
        if health.get('status') != 'ok':
            raise RuntimeError('O endereço não respondeu como cliente ChatLab.')
        connected = request(base, '/api/connect', {'nickname': args.apelido})
        if not connected.get('ok'):
            raise RuntimeError(str(connected.get('error', 'Não foi possível entrar na sala.')))
    except RuntimeError as error:
        print(error)
        print('Confirme com o anfitrião o endereço completo, o estado do container e a liberação da porta TCP.')
        return 1
    stop = threading.Event()
    seen = set()

    def receive():
        previous = None
        while not stop.is_set():
            try:
                state = request(base, '/api/state')
                for item in state.get('history', []):
                    ident = item.get('id')
                    if ident and ident not in seen:
                        seen.add(ident)
                        print(f"\n[{item.get('timestamp', '')}] {item.get('sender', 'Sistema')}: {item.get('content', '')}", flush=True)
                current = state.get('info', {}).get('state_label')
                if current and current != previous:
                    print(f'\nEstado: {current}', flush=True)
                    previous = current
            except RuntimeError as error:
                if previous != 'erro':
                    print(f'\n{error}', flush=True)
                    previous = 'erro'
            stop.wait(1)

    thread = threading.Thread(target=receive, daemon=True)
    thread.start()
    print('Conectado. Digite mensagens ou /ajuda para ver os comandos.')
    try:
        while True:
            message = input('> ').strip()
            if message == '/sair':
                break
            if not message:
                continue
            if message == '/ajuda':
                print('/privado APELIDO MENSAGEM | /usuarios | /info | /https | /reconectar | /navegador | /sair')
                continue
            if message == '/reconectar':
                try:
                    print('Reconectando...')
                    result = request(base, '/api/reconnect', {'nickname': args.apelido})
                    print('Reconectado à sala.' if result.get('ok') else result.get('error', 'Não foi possível reconectar.'))
                except RuntimeError as error:
                    print(error)
                continue
            if message == '/navegador':
                abrir(base)
                continue
            if message in ('/usuarios', '/info', '/https'):
                try:
                    if message == '/https':
                        result = request(base, '/api/https-test', {})
                        print(result.get('content') if result.get('ok') else result.get('error', 'Falha no teste HTTPS.'))
                    else:
                        state = request(base, '/api/state')
                        if message == '/usuarios':
                            print('Participantes:', ', '.join(str(p) for p in state.get('participants', [])) or 'nenhum')
                        else:
                            print(json.dumps(state.get('info', {}), ensure_ascii=False, indent=2))
                except RuntimeError as error:
                    print(error)
                continue
            recipient = 'all'
            if message.startswith('/privado '):
                fields = message.split(' ', 2)
                if len(fields) != 3 or not fields[2].strip():
                    print('Use: /privado APELIDO MENSAGEM')
                    continue
                recipient, message = fields[1], fields[2]
            try:
                result = request(base, '/api/message', {'content': message, 'recipient': recipient})
                if not result.get('ok'):
                    print(result.get('error', 'Falha ao enviar.'))
            except RuntimeError as error:
                print(error)
    except (EOFError, KeyboardInterrupt):
        print()
    finally:
        stop.set()
        try:
            request(base, '/api/disconnect', {})
        except RuntimeError:
            pass
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
