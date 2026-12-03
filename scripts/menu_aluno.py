"""Abre no navegador a interface de um aluno, sem usar Docker local."""
import ipaddress
import urllib.error
import urllib.request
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
            host = input('IP do computador do grupo (ex.: 10.132.3.25): ').strip()
            number = input('Número do cliente informado pelo grupo (1 a 64): ').strip()
            port_text = input('Porta inicial do grupo informada pelo administrador [18080]: ').strip() or '18080'
            try:
                address = ipaddress.ip_address(host)
                if (address.version != 4 or not number.isdigit() or not 1 <= int(number) <= 64
                        or not port_text.isdigit() or not 1024 <= int(port_text) <= 65535 - int(number)):
                    raise ValueError
            except ValueError:
                print('Informe um IPv4, número de cliente e porta inicial válidos.')
                continue
            url = f'http://{address}:{int(port_text) + int(number)}'
            print(f'Endereço da sua sala: {url}')
            try:
                with chat_terminal.OPENER.open(url + '/api/health', timeout=3) as response:
                    if response.status != 200:
                        print('O cliente não respondeu normalmente; confira com o administrador.')
            except (OSError, urllib.error.URLError):
                print('Não foi possível verificar o cliente. Confira o IP, o número e a rede do grupo.')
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
