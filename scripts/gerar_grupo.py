"""Gera configuração Compose para um grupo, sem alterar o arquivo original."""
import argparse
import copy
import ipaddress
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile

os.environ['DOCKER_API_VERSION'] = os.environ.get('CHATLAB_DOCKER_API_VERSION', '1.44')


def portas_livres(base, quantidade):
    """Verifica temporariamente a disponibilidade das portas IPv4 do anfitrião."""
    sockets = []
    try:
        for port in range(base, base + quantidade + 1):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sockets.append(sock)
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind(('0.0.0.0', port))
        return True
    except OSError:
        return False
    finally:
        for sock in sockets:
            sock.close()


def listar_interfaces():
    command = ("Get-NetIPConfiguration | Where-Object { $_.IPv4Address -and "
               "$_.NetAdapter.Status -eq 'Up' } | ForEach-Object { "
               "$cfg = $_; $_.IPv4Address | ForEach-Object { "
               "[PSCustomObject]@{ interface = $cfg.InterfaceAlias; ip = $_.IPAddress; "
               "gateway = [bool]$cfg.IPv4DefaultGateway } } } | ConvertTo-Json -Compress")
    try:
        if sys.platform.startswith('linux'):
            result = subprocess.run(['ip', '-j', '-4', 'address', 'show', 'up'],
                                    check=True, capture_output=True, text=True, encoding='utf-8')
            route = subprocess.run(['ip', '-j', '-4', 'route', 'show', 'default'],
                                   check=True, capture_output=True, text=True, encoding='utf-8')
            default_devices = {item.get('dev') for item in json.loads(route.stdout)}
            interfaces = [
                {'interface': device['ifname'], 'ip': address['local'],
                 'gateway': device['ifname'] in default_devices}
                for device in json.loads(result.stdout)
                if not device['ifname'].startswith(('docker', 'br-', 'veth'))
                for address in device.get('addr_info', []) if address.get('family') == 'inet'
            ]
        else:
            result = subprocess.run(['powershell', '-NoProfile', '-Command', command],
                                    check=True, capture_output=True, text=True, encoding='utf-8')
            interfaces = json.loads(result.stdout or '[]')
        if isinstance(interfaces, dict):
            interfaces = [interfaces]
        candidates = []
        for item in interfaces:
            address = ipaddress.ip_address(item['ip'])
            if address.version == 4 and not (address.is_loopback or address.is_link_local):
                candidates.append(item)
        candidates.sort(key=lambda item: not item['gateway'])
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError):
        candidates = []
    return candidates


def escolher_endereco():
    candidates = listar_interfaces()
    if not candidates:
        return input('Não foi possível detectar o IPv4. Informe o endereço da rede local: ').strip()
    print('\nInterfaces IPv4 disponíveis:')
    for index, item in enumerate(candidates, 1):
        print(f"{index} - {item['interface']}: {item['ip']}" + (' (gateway padrão)' if item['gateway'] else ''))
    if len(candidates) == 1:
        return candidates[0]['ip']
    while True:
        selection = input('Escolha a interface conectada à rede do grupo [1]: ').strip() or '1'
        if selection.isdigit() and 1 <= int(selection) <= len(candidates):
            return candidates[int(selection) - 1]['ip']
        print('Seleção inválida.')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('quantidade', type=int, choices=range(1, 65))
    parser.add_argument('--endereco', help='IPv4 do computador anfitrião na rede do grupo (opcional)')
    parser.add_argument('--porta-base', type=int, help='Porta do painel; clientes usam as portas seguintes')
    args = parser.parse_args()
    try:
        address = ipaddress.ip_address(args.endereco or escolher_endereco())
    except ValueError:
        parser.error('Endereço IP inválido.')
    if address.version != 4 or address.is_loopback or address.is_unspecified:
        parser.error('Informe um IPv4 da rede local, diferente de 127.0.0.1.')
    if args.porta_base is None:
        faixas = [port for port in range(18080, 40000, 100)
                  if not 19000 <= port <= 19999 and portas_livres(port, args.quantidade)][:3]
        if not faixas:
            parser.error('Não foi encontrada uma faixa de portas disponível. Verifique os serviços em execução.')
        print('\nFaixas disponíveis agora (painel e portas seguintes para os clientes):')
        for index, port in enumerate(faixas, 1):
            print(f'{index} - {port} a {port + args.quantidade}' + (' (recomendada)' if index == 1 else ''))
        while True:
            selection = input('Escolha [1]: ').strip() or '1'
            if selection.isdigit() and 1 <= int(selection) <= len(faixas):
                base = faixas[int(selection) - 1]
                if portas_livres(base, args.quantidade):
                    break
                print('Essa faixa acabou de ser ocupada. Escolha outra opção.')
            else:
                print('Escolha uma das opções apresentadas.')
    else:
        base = args.porta_base
    if not 1024 <= base <= 65535 - args.quantidade:
        parser.error('Porta inicial fora do intervalo permitido para essa quantidade de clientes.')
    if not portas_livres(base, args.quantidade):
        parser.error(f'Alguma porta entre {base} e {base + args.quantidade} está ocupada. Escolha outra faixa.')
    root = pathlib.Path(__file__).resolve().parent.parent
    result = subprocess.run(['docker', 'compose', 'config', '--format', 'json'], cwd=root, check=True, capture_output=True, text=True, encoding='utf-8')
    config = json.loads(result.stdout)
    services = config['services']
    template = copy.deepcopy(services['cliente01'])
    subnet = ipaddress.ip_network(template['environment']['CLIENT_SUBNET'])
    if subnet.version != 4 or subnet.num_addresses < 128:
        parser.error('A rede de clientes deve comportar os endereços do grupo.')
    for name in ('cliente01', 'cliente02', 'cliente03'):
        services.pop(name, None)
    reserved = {services['firewall']['environment']['FIREWALL_CLIENT_IP'], str(subnet.network_address), str(subnet.broadcast_address)}
    gateway = config['networks']['rede_clientes']['ipam']['config'][0].get('gateway')
    reserved.add(gateway)
    services['firewall']['environment']['CHATLAB_CLIENT_COUNT'] = str(args.quantidade)
    services['firewall']['environment']['CHATLAB_CLIENT_FIRST_IP'] = str(subnet.network_address + 10)
    services['firewall']['environment']['CHATLAB_PUBLIC_IP'] = str(address)
    services['firewall']['environment']['CHATLAB_PUBLIC_PORT_BASE'] = str(base)
    services['firewall']['ports'][0]['published'] = str(base)
    for number in range(1, args.quantidade + 1):
        name = f'cliente{number:02d}'
        ip = str(subnet.network_address + 9 + number)
        if ip in reserved or ipaddress.ip_address(ip) not in subnet:
            parser.error(f'Endereço {ip} indisponível; ajuste a rede do laboratório.')
        item = copy.deepcopy(template)
        item['container_name'] = item['hostname'] = name
        item['environment'].update(CONTAINER_NAME=name, CLIENT_LABEL=f'Cliente {number:02d}', DEFAULT_NICKNAME=f'Aluno{number:02d}', CLIENT_IP=ip)
        item['networks']['rede_clientes']['ipv4_address'] = ip
        item['ports'] = [{'host_ip': str(address), 'target': 8080, 'published': str(base + number), 'protocol': 'tcp'}]
        services[name] = item
    output = root / 'compose.grupo.json'
    temp_path = None
    try:
        # Substituir o arquivo em vez de abri-lo para escrita também funciona
        # quando uma execução anterior como root deixou o arquivo pertencente a root.
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=root,
                                         prefix='.compose-grupo-', delete=False) as temp:
            temp_path = pathlib.Path(temp.name)
            json.dump(config, temp, ensure_ascii=False, indent=2)
        os.replace(temp_path, output)
    except PermissionError:
        print(f'Não foi possível gravar a configuração em {root}.', file=sys.stderr)
        print('Verifique se o usuário atual tem permissão de escrita na pasta do projeto e execute o menu sem sudo.', file=sys.stderr)
        return 1
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()
    print(f'Configuração criada: {output}')
    print(f'Painel do professor: http://127.0.0.1:{base}')
    for number in range(1, args.quantidade + 1):
        print(f'Cliente {number:02d}: http://{address}:{base + number}')
    print('Iniciar: docker compose -f compose.grupo.json up -d --build')


if __name__ == '__main__':
    sys.exit(main())
