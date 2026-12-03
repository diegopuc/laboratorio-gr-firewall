"""Abre no navegador a interface de um aluno, sem usar Docker local."""
import ipaddress
import urllib.error
import urllib.request
import webbrowser


def main():
    while True:
        print('\nCHATLAB — MENU DO ALUNO\n1 - Abrir minha sala\n0 - Sair')
        try:
            choice = input('Escolha: ').strip()
            if choice == '0':
                return
            if choice != '1':
                print('Opção inválida.')
                continue
            host = input('IP do computador do grupo (ex.: 10.132.3.25): ').strip()
            number = input('Número do cliente informado pelo grupo (1 a 64): ').strip()
            try:
                address = ipaddress.ip_address(host)
                if address.version != 4 or not number.isdigit() or not 1 <= int(number) <= 64:
                    raise ValueError
            except ValueError:
                print('Informe um IPv4 e um número de cliente entre 1 e 64.')
                continue
            url = f'http://{address}:{18080 + int(number)}'
            print(f'Endereço da sua sala: {url}')
            try:
                with urllib.request.urlopen(url + '/api/health', timeout=3) as response:
                    if response.status != 200:
                        print('O cliente não respondeu normalmente; confira com o administrador.')
            except (OSError, urllib.error.URLError):
                print('Não foi possível verificar o cliente. Confira o IP, o número e a rede do grupo.')
            if not webbrowser.open(url):
                print('Abra o endereço acima manualmente no navegador.')
        except (EOFError, KeyboardInterrupt):
            print()
            return


if __name__ == '__main__':
    main()
