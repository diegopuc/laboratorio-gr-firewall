"""Abre no navegador a interface de um aluno, sem usar Docker local."""
import urllib.error
import urllib.request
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
            url = input('Cole o endereço completo do seu cliente (ex.: http://10.132.3.3:18283): ').strip().rstrip('/')
            try:
                parts = urlsplit(url)
                if parts.scheme != 'http' or not parts.hostname or not parts.port or parts.path or parts.query or parts.fragment:
                    raise ValueError
            except ValueError:
                print('Informe o endereço completo mostrado pelo anfitrião, por exemplo http://10.132.3.3:18283.')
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
