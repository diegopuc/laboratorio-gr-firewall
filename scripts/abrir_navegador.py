"""Abre uma página sem iniciar navegadores Linux com privilégios de root."""
import os
import sys
import webbrowser


def abrir(url):
    if sys.platform.startswith('linux') and os.geteuid() == 0:
        print(f'Abra este endereço manualmente em um navegador de usuário normal: {url}')
        print('Para abrir automaticamente, execute o menu sem sudo.')
        return False
    try:
        if webbrowser.open(url):
            return True
    except (OSError, webbrowser.Error):
        pass
    print(f'Não foi possível abrir o navegador. Acesse manualmente: {url}')
    return False
