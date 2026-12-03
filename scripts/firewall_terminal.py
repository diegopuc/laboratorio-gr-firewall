"""Administração do firewall pelo terminal usando a API local do laboratório."""
import json
import os
import pathlib
import subprocess
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def executar(config):
    port = config['services']['firewall']['ports'][0]['published']
    base = f'http://127.0.0.1:{port}'

    def api(path, method='GET', body=None):
        data = None if body is None else json.dumps(body).encode('utf-8')
        req = urllib.request.Request(base + path, data=data, method=method,
                                     headers={'Content-Type': 'application/json'})
        try:
            with OPENER.open(req, timeout=8) as response:
                return json.load(response)
        except (OSError, urllib.error.URLError, ValueError) as exc:
            print(f'Erro ao consultar o firewall: {exc}')
            return None

    def listar():
        response = api('/api/rules')
        if response is None:
            return []
        rules = response.get('rules', [])
        for i, rule in enumerate(rules, 1):
            print(f"\n{i}. {rule.get('description') or 'Regra sem descrição'}")
            print(f"   {rule['chain']} {rule['src']} -> {rule['dst']} {rule['protocol']} "
                  f"porta {rule['port_display']} {rule['action']} | "
                  f"{rule['packets']} pacotes, {rule['bytes']} bytes | {'ativa' if rule['enabled'] else 'inativa'}")
            print(f"   {rule['iptables_command']}")
        return rules

    while True:
        print('\nFIREWALL — TERMINAL\n1 - Listar regras e contadores\n2 - Bloquear chat\n'
              '3 - Bloquear HTTPS\n4 - Remover regra\n5 - Restaurar regras iniciais\n'
              '6 - Ativar SNAT\n7 - Desativar SNAT\n8 - Ver NAT e conexões\n'
              '10 - Observar pacotes do chat (20 segundos)\n'
              '11 - Acompanhar encaminhamento de mensagens\n12 - Limpar tela\n0 - Voltar')
        try:
            option = input('Escolha: ').strip()
            if option == '0':
                return
            if option == '12':
                subprocess.run(['cmd', '/c', 'cls'] if os.name == 'nt' else ['clear'], check=False)
            elif option == '1':
                listar()
            elif option in ('2', '3'):
                clients = [(name, service['environment']['CLIENT_IP'])
                           for name, service in sorted(config['services'].items()) if name.startswith('cliente')]
                print('0 - Todos os clientes')
                for i, (name, ip) in enumerate(clients, 1):
                    print(f'{i} - {name} ({ip})')
                choice = input('Cliente: ').strip()
                if not choice.isdigit() or int(choice) > len(clients):
                    print('Cliente inválido.')
                    continue
                action = input('Ação DROP ou REJECT [DROP]: ').strip().upper() or 'DROP'
                if action not in ('DROP', 'REJECT'):
                    print('Ação inválida.')
                    continue
                chat_port = config['services']['firewall']['environment'].get('CHAT_TCP_PORT', '5000')
                target_name = clients[int(choice) - 1][0] if int(choice) else 'Todos os clientes'
                service_name = 'chat' if option == '2' else 'HTTPS'
                description = f'Bloqueio de {service_name} — {target_name} ({action})'
                payload = {'chain': 'FORWARD', 'src': clients[int(choice) - 1][1] if int(choice) else '',
                           'protocol': 'tcp', 'dport': str(chat_port if option == '2' else 443),
                           'action': action, 'position': 'top', 'description': description}
                preview = api('/api/rules/preview', 'POST', payload)
                if preview and preview.get('ok'):
                    print('Nome:', description)
                    print('Comando:', preview['iptables_command'])
                    if input('Aplicar regra? [s/N]: ').strip().lower() == 's':
                        result = api('/api/rules', 'POST', payload)
                        if result:
                            print(result.get('message', result))
            elif option == '4':
                rules = listar()
                index = input('Número da regra a remover: ').strip()
                if index.isdigit() and 1 <= int(index) <= len(rules):
                    if input('Confirmar remoção? [s/N]: ').strip().lower() == 's':
                        result = api('/api/rules/' + rules[int(index)-1]['id'], 'DELETE')
                        if result:
                            print(result.get('message', result))
                else:
                    print('Número inválido.')
            elif option == '5':
                if input('Restaurar regras iniciais? [s/N]: ').strip().lower() == 's':
                    print(api('/api/rules/reset', 'POST', {}) or 'Falha na restauração.')
            elif option in ('6', '7'):
                print(api('/api/nat', 'POST', {'enabled': option == '6'}) or 'Falha ao alterar SNAT.')
            elif option == '8':
                result = api('/api/nat')
                if result:
                    print('SNAT:', 'ativo' if result['enabled'] else 'inativo')
                    print(result.get('command', ''), result.get('rules', ''), result.get('connections', ''), result.get('error', ''), sep='\n')
            elif option == '10':
                chat_port = str(config['services']['firewall']['environment'].get('CHAT_TCP_PORT', '5000'))
                print('Observando cabeçalhos TCP por até 20 segundos. Enviem mensagens agora. Ctrl+C interrompe.')
                print('Pacotes observados na entrada não indicam necessariamente que foram encaminhados.')
                cmd = ['docker', 'compose', '-f', str(ROOT / 'compose.grupo.json'), 'exec', '-T',
                       'firewall', 'timeout', '20', 'tcpdump', '-i', 'any', '-nn', '-l', '-s', '96',
                       'tcp', 'port', chat_port]
                process = None
                try:
                    process = subprocess.Popen(cmd)
                    code = process.wait()
                    if code not in (0, 124, 130, -2):
                        print(f'A captura terminou com erro ({code}).')
                except KeyboardInterrupt:
                    print('\nInterrompendo a visualização da captura...')
                    if process and process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()
                    print('Retornando ao menu. O limite de 20 segundos continua ativo no container.')
                except OSError as exc:
                    print(f'Não foi possível iniciar a captura: {exc}')
            elif option == '11':
                print('Aguardando encaminhamentos do servidor, sem conteúdo. Ctrl+C para voltar.')
                print('O estado recebida_cliente significa confirmação pela aplicação cliente, não leitura pelo aluno.')
                cmd = ['docker', 'compose', '-f', str(ROOT / 'compose.grupo.json'), 'logs',
                       '--follow', '--no-color', '--tail', '0', 'servidor']
                process = None
                try:
                    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                               text=True, encoding='utf-8', errors='replace', bufsize=1)
                    for line in process.stdout:
                        if 'CHAT_EVENT' in line:
                            print(line.rstrip(), flush=True)
                        elif 'error' in line.lower():
                            print(line.rstrip(), flush=True)
                    if process.wait() != 0:
                        print('Não foi possível acompanhar os logs do servidor.')
                except (OSError, KeyboardInterrupt) as exc:
                    print(f'\nMonitor encerrado: {exc}')
                finally:
                    if process and process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()
            else:
                print('Opção inválida.')
        except (KeyboardInterrupt, EOFError):
            print()
            return
