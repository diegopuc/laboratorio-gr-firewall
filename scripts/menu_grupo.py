"""Menu do laboratório de grupo para Linux e Windows."""
import json
import os
import pathlib
import subprocess
import sys
from abrir_navegador import abrir
from firewall_terminal import executar as firewall_terminal

# O laboratório usa uma API compatível com o servidor Docker do ambiente.
# CHATLAB_DOCKER_API_VERSION permite ajustar para instalações diferentes.
os.environ['DOCKER_API_VERSION'] = os.environ.get('CHATLAB_DOCKER_API_VERSION', '1.44')

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = ROOT / 'compose.grupo.json'


def compose(*args):
    if not CONFIG.exists():
        print('Configure um grupo pela opção 1 primeiro.')
        return False
    try:
        result = subprocess.run(['docker', 'compose', '-f', str(CONFIG), *args], cwd=ROOT)
        if result.returncode:
            print('O Docker Compose falhou. Verifique a mensagem acima e se o Docker está ativo.')
        return result.returncode == 0
    except OSError as exc:
        print(f'Não foi possível executar o Docker: {exc}')
        return False


def enderecos():
    if not CONFIG.exists():
        print('Configure um grupo pela opção 1 primeiro.')
        return []
    try:
        config = json.loads(CONFIG.read_text(encoding='utf-8'))
        fw = config['services']['firewall']['ports'][0]
        urls = [f"http://127.0.0.1:{fw['published']}"]
        print(f'Painel do professor: {urls[0]}')
        for name, service in sorted(config['services'].items()):
            if name.startswith('cliente'):
                port = service['ports'][0]
                url = f"http://{port['host_ip']}:{port['published']}"
                print(f'{name}: {url}')
                print(f'  Aluno Linux: python3 scripts/chat_terminal.py {url} APELIDO')
                urls.append(url)
        return urls
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        print(f'Não foi possível ler a configuração do grupo: {exc}')
        return []


def iniciar():
    choice = input('Usar a configuração existente? [S/n]: ').strip().lower() if CONFIG.exists() else 'n'
    if choice in ('n', 'nao', 'não'):
        count = input('Quantidade de clientes (1 a 64): ').strip()
        if not count.isdigit() or not 1 <= int(count) <= 64:
            print('Informe uma quantidade entre 1 e 64.')
            return False
        result = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'gerar_grupo.py'), count], cwd=ROOT)
        if result.returncode:
            print('Não foi possível configurar o grupo.')
            return False
    if not compose('up', '-d', '--build', '--wait', '--wait-timeout', '120'):
        print('O laboratório não está disponível; consulte os logs pela opção 6.')
        return False
    print('\nServiços disponíveis. Endereços do grupo:')
    urls = enderecos()
    if urls and not os.environ.get('SSH_CONNECTION'):
        abrir(urls[0])
    return True


def main():
    while True:
        print('\nCHATLAB — LABORATÓRIO DE GRUPO\n'
              '1 - Configurar e iniciar laboratório\n2 - Parar laboratório\n'
              '3 - Verificar containers\n4 - Exibir endereços\n'
              '5 - Controlar firewall pelo terminal\n6 - Visualizar logs\n'
              '7 - Abrir painel gráfico do firewall\n0 - Sair')
        try:
            choice = input('Escolha: ').strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if choice == '1':
            iniciar()
        elif choice == '2':
            compose('stop')
        elif choice == '3':
            compose('ps')
        elif choice == '4':
            enderecos()
        elif choice == '5':
            if CONFIG.exists():
                try:
                    firewall_terminal(json.loads(CONFIG.read_text(encoding='utf-8')))
                except (OSError, ValueError, KeyError) as exc:
                    print(f'Não foi possível abrir o firewall: {exc}')
            else:
                print('Inicie o grupo primeiro.')
        elif choice == '7':
            urls = enderecos()
            if urls:
                abrir(urls[0])
        elif choice == '6':
            compose('logs', '--tail', '100')
        elif choice == '0':
            return
        else:
            print('Opção inválida.')


if __name__ == '__main__':
    if '--iniciar' in sys.argv:
        try:
            print('\nCOMO DESEJA INICIAR?\n1 - Pelo terminal\n2 - Pela interface web\n0 - Sair')
            while True:
                mode = input('Escolha: ').strip()
                if mode == '1':
                    iniciar()
                    break
                if mode == '2':
                    import configurar_web
                    configurar_web.main()
                    break
                if mode == '0':
                    sys.exit(0)
                print('Escolha 1, 2 ou 0.')
        except (EOFError, KeyboardInterrupt):
            print('\nInicialização cancelada.')
            sys.exit(0)
    main()
