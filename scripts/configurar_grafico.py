"""Configuração gráfica do laboratório no computador anfitrião."""
import os
import pathlib
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from gerar_grupo import listar_interfaces, portas_livres
from abrir_navegador import abrir

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = ROOT / 'compose.grupo.json'
os.environ['DOCKER_API_VERSION'] = os.environ.get('CHATLAB_DOCKER_API_VERSION', '1.44')


def main():
    root = tk.Tk()
    root.title('ChatLab — Configurar grupo')
    root.geometry('700x570')
    root.minsize(600, 480)
    frame = ttk.Frame(root, padding=20)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='Configurar laboratório do grupo', font=('Arial', 16, 'bold')).pack(anchor='w')
    ttk.Label(frame, text='Escolha o número de clientes, a rede e as portas para iniciar o laboratório.').pack(anchor='w', pady=(4, 12))

    ttk.Label(frame, text='Número de clientes (1 a 64)').pack(anchor='w')
    count = tk.StringVar(value='3')
    ttk.Spinbox(frame, from_=1, to=64, textvariable=count, width=8).pack(anchor='w', pady=(2, 10))
    ttk.Label(frame, text='Interface de rede do grupo').pack(anchor='w')
    interface = ttk.Combobox(frame, state='readonly')
    interface.pack(fill='x', pady=(2, 10))
    interfaces = listar_interfaces()
    interface['values'] = [f"{x['interface']} — {x['ip']}" + (' (padrão)' if x['gateway'] else '') for x in interfaces]
    if interfaces:
        interface.current(0)
    ttk.Label(frame, text='Faixa de portas disponíveis').pack(anchor='w')
    ranges = ttk.Combobox(frame, state='readonly')
    ranges.pack(fill='x', pady=(2, 6))
    ports = []

    def refresh():
        nonlocal ports
        try:
            total = int(count.get())
            if not 1 <= total <= 64:
                raise ValueError
        except ValueError:
            messagebox.showerror('Quantidade inválida', 'Informe de 1 a 64 clientes.')
            return
        ports = [p for p in range(18080, 40000, 100)
                 if not 19000 <= p <= 19999 and portas_livres(p, total)][:3]
        ranges['values'] = [f'{p} a {p + total}' + (' (recomendada)' if i == 0 else '') for i, p in enumerate(ports)]
        if ports:
            ranges.current(0)
        else:
            ranges.set('Nenhuma faixa encontrada')

    ttk.Button(frame, text='Verificar portas novamente', command=refresh).pack(anchor='w')
    output = tk.Text(frame, height=12, wrap='word', state='disabled')
    output.pack(fill='both', expand=True, pady=12)

    def show(text):
        output.config(state='normal')
        output.insert('end', text + '\n')
        output.see('end')
        output.config(state='disabled')

    def worker(total, address, base):
        try:
            commands = [
                [sys.executable, str(ROOT / 'scripts' / 'gerar_grupo.py'), str(total), '--endereco', address, '--porta-base', str(base)],
                ['docker', 'compose', '-f', str(CONFIG), 'up', '-d', '--build', '--wait', '--wait-timeout', '120'],
            ]
            for command in commands:
                process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                           text=True, encoding='utf-8', errors='replace', bufsize=1)
                for line in process.stdout:
                    root.after(0, show, line.rstrip())
                if process.wait() != 0:
                    root.after(0, show, 'Não foi possível iniciar. Verifique a mensagem acima.')
                    return
            root.after(0, show, f'Laboratório disponível. Firewall: http://127.0.0.1:{base}')
            for i in range(1, total + 1):
                root.after(0, show, f'Cliente {i:02d}: http://{address}:{base+i}')
            root.after(0, lambda: abrir(f'http://127.0.0.1:{base}'))
        except OSError as exc:
            root.after(0, show, f'Erro ao iniciar: {exc}')
        finally:
            root.after(0, lambda: start.config(state='normal'))

    def start_group():
        try:
            total = int(count.get())
            index = interface.current()
            selected = ranges.current()
            if not 1 <= total <= 64 or index < 0 or selected < 0:
                raise ValueError
            base = ports[selected]
            if not portas_livres(base, total):
                messagebox.showerror('Portas ocupadas', 'A faixa foi ocupada. Verifique as portas novamente.')
                return
            address = interfaces[index]['ip']
        except (ValueError, IndexError):
            messagebox.showerror('Configuração incompleta', 'Informe a quantidade e selecione a interface e a faixa de portas.')
            return
        start.config(state='disabled')
        show('Gerando configuração e iniciando containers...')
        threading.Thread(target=worker, args=(total, address, base), daemon=True).start()

    start = ttk.Button(frame, text='Iniciar laboratório', command=start_group)
    start.pack(anchor='e')
    if not interfaces:
        show('Nenhuma interface IPv4 detectada. Verifique a rede do computador.')
    refresh()
    root.mainloop()


if __name__ == '__main__':
    main()
