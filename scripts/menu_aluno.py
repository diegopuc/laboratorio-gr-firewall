"""Abre no navegador a interface de um aluno, sem usar Docker local."""
import urllib.error
import urllib.request
import ipaddress
import os
from urllib.parse import urlsplit
from abrir_navegador import abrir
import chat_terminal


def main():
    while True:
        print('\nCHATLAB — MENU DO ALUNO\n1 - Conversar no terminal\n2 - Abrir no navegador\n0 - Sair')
        try:
            choice = input('Escolha: ').strip()
            if choice == '0':
                return
            if choice not in ('1', '2'):
                print('Opção inválida.')
                continue
            prefix = os.environ.get('CHATLAB_REDE_ALUNO', '10.132.3')
            final = input(f'Último número do IP do grupo ({prefix}.?): ').strip()
            port = input('Porta do seu cliente: ').strip()
            try:
                address = ipaddress.IPv4Address(f'{prefix}.{final}' if final.isdigit() else final)
                if not port.isdigit() or not 1 <= int(port) <= 65535:
                    raise ValueError
            except ValueError:
                print('Informe o último número do IPv4 (0 a 255) e uma porta válida.')
                continue
            url = f'http://{address}:{int(port)}'
            if '://' not in url:
                url = 'http://' + url
            try:
                parts = urlsplit(url)
                if parts.scheme != 'http' or not parts.hostname or not parts.port or parts.path or parts.query or parts.fragment:
                    raise ValueError
            except ValueError:
                print('Informe IP e porta mostrados pelo anfitrião, por exemplo 10.132.3.3:18181.')
                continue
            print(f'Endereço da sua sala: {url}')
            try:
                with chat_terminal.OPENER.open(url + '/api/health', timeout=3) as response:
                    if response.status != 200:
                        print('O cliente não respondeu normalmente; confira com o administrador.')
                        continue
            except (OSError, urllib.error.URLError) as exc:
                print(f'Não foi possível acessar {url}: {exc}')
                print('Confira o endereço completo, os containers e a porta TCP no anfitrião.')
                continue
            if choice == '1':
                nickname = input('Seu apelido: ').strip()
                if nickname:
                    chat_terminal.main([url, nickname])
                else:
                    print('Informe um apelido.')
            else:
                abrir(url)
        except (EOFError, KeyboardInterrupt):
            print()
            return


if __name__ == '__main__':
    main()
