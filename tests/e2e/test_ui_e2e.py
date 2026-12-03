"""Testes ponta a ponta (Playwright) contra os containers e firewall reais do ChatLab."""

from __future__ import annotations

from pathlib import Path

import pytest
import requests
from playwright.sync_api import Page, sync_playwright

FW_URL = "http://127.0.0.1:18080"
C1_URL = "http://127.0.0.1:18081"
C2_URL = "http://127.0.0.1:18082"
C3_URL = "http://127.0.0.1:18083"

SCREENSHOT_DIR = Path(__file__).resolve().parents[2] / "docs" / "screenshots"


@pytest.fixture(autouse=True)
def reset_environment() -> None:
    requests.post(f"{FW_URL}/api/rules/reset", timeout=5).raise_for_status()
    for url in (C1_URL, C2_URL, C3_URL):
        requests.post(f"{url}/api/disconnect", timeout=5)
    yield
    requests.post(f"{FW_URL}/api/rules/reset", timeout=5).raise_for_status()
    for url in (C1_URL, C2_URL, C3_URL):
        requests.post(f"{url}/api/disconnect", timeout=5)


def test_e2e_chat_and_firewall_real_blocking_with_screenshots() -> None:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1366, "height": 860})

        p_fw: Page = context.new_page()
        p_c1: Page = context.new_page()
        p_c2: Page = context.new_page()
        p_c3: Page = context.new_page()

        try:
            # 1. Abertura das interfaces
            p_fw.goto(FW_URL, wait_until="networkidle")
            p_c1.goto(C1_URL, wait_until="networkidle")
            p_c2.goto(C2_URL, wait_until="networkidle")
            p_c3.goto(C3_URL, wait_until="networkidle")

            assert "ChatLab — Firewall Manager" in p_fw.title()
            assert "ChatLab — Bate-papo em Rede" in p_c1.title()

            # 2. Entrada dos tres clientes na sala
            p_c1.locator("#btn-connect").click()
            p_c2.locator("#btn-connect").click()
            p_c3.locator("#btn-connect").click()

            p_c1.locator('#header-status-badge[data-state="connected"]').wait_for(timeout=10000)
            p_c2.locator('#header-status-badge[data-state="connected"]').wait_for(timeout=10000)
            p_c3.locator('#header-status-badge[data-state="connected"]').wait_for(timeout=10000)

            assert p_c1.locator("#participants-count").text_content() == "3"

            # 3. Envio e recebimento de mensagem publica
            p_c1.locator("#message-input").fill("Ola turma, teste E2E publico!")
            p_c1.locator("#btn-send").click()

            p_c2.locator("#messages-list").get_by_text("Ola turma, teste E2E publico!").last.wait_for(timeout=8000)
            p_c3.locator("#messages-list").get_by_text("Ola turma, teste E2E publico!").last.wait_for(timeout=8000)
            p_c1.locator("#messages-list .msg-card", has_text="Ola turma, teste E2E publico!").last.get_by_text("Confirmada pelo servidor").wait_for(timeout=8000)

            # 4. Selecao de destinatario na lista lateral e mensagem privada
            p_c1.locator("#participants-list .participant-item", has_text="Aluno02").click()
            assert p_c1.locator("#recipient-select").input_value() == "Aluno02"
            p_c1.locator("#message-input").fill("Mensagem privada E2E para Aluno02")
            p_c1.locator("#message-input").press("Enter")

            p_c2.locator("#messages-list").get_by_text("Mensagem privada E2E para Aluno02").last.wait_for(timeout=8000)
            assert p_c3.locator("#messages-list").get_by_text("Mensagem privada E2E para Aluno02").count() == 0

            # Expande Informacoes da Comunicacao e captura screenshot do cliente
            p_c1.locator("#tech-panel summary").click()
            assert p_c1.locator("#tech-src-ip").text_content() == "172.28.10.10"
            p_c1.screenshot(path=str(SCREENSHOT_DIR / "01_cliente_chat.png"), full_page=True)

            # 5. Firewall Manager: Visao Geral + Topologia + Regras + Bloqueio real
            p_fw.screenshot(path=str(SCREENSHOT_DIR / "02_firewall_overview.png"), full_page=True)

            p_fw.locator('.nav-btn[data-section="topology"]').click()
            p_fw.locator("#btn-verify-topology").click()
            p_fw.locator("#topo-clients-col").get_by_text("Comunicação confirmada").first.wait_for(timeout=15000)
            p_fw.screenshot(path=str(SCREENSHOT_DIR / "03_firewall_topology.png"), full_page=True)

            p_fw.locator('.nav-btn[data-section="rules"]').click()
            p_fw.locator("#rule-src").fill("172.28.10.11")
            p_fw.locator("#rule-dst").fill("172.28.20.10")
            p_fw.locator("#rule-protocol").select_option("tcp")
            p_fw.locator("#rule-dport").fill("5000")
            p_fw.locator("#rule-action").select_option("DROP")
            p_fw.locator("#rule-description").fill("Bloqueio E2E Cliente 02")
            p_fw.locator("#btn-save-rule").click()

            p_fw.locator("#rules-tbody").get_by_text("172.28.10.11").first.wait_for(timeout=8000)
            p_fw.screenshot(path=str(SCREENSHOT_DIR / "04_firewall_rules.png"), full_page=True)

            # 6. Tenta enviar pelo Cliente 02 bloqueado -> estado muda para waiting_response / unavailable
            p_c2.locator("#recipient-select").select_option("all")
            p_c2.locator("#message-input").fill("Mensagem bloqueada E2E")
            p_c2.locator("#btn-send").click()
            p_c2.locator('#header-status-badge[data-state="unavailable"]').wait_for(timeout=16000)
            p_c2.screenshot(path=str(SCREENSHOT_DIR / "05_cliente_bloqueado.png"), full_page=True)

            # Verifica Conexoes e Monitoramento antes de restaurar
            p_fw.locator('.nav-btn[data-section="connections"]').click()
            p_fw.locator("#connections-tbody").get_by_text("172.28.10.10").first.wait_for(timeout=8000)
            p_fw.screenshot(path=str(SCREENSHOT_DIR / "06_firewall_connections.png"), full_page=True)

            p_fw.locator('.nav-btn[data-section="monitoring"]').click()
            p_fw.locator("#btn-refresh-mon").click()
            p_fw.screenshot(path=str(SCREENSHOT_DIR / "07_firewall_monitoring.png"), full_page=True)

            # 7. Alteracao de ordem e exclusao da regra, depois restauracao
            p_fw.locator('.nav-btn[data-section="rules"]').click()
            first_row = p_fw.locator("#rules-tbody tr").first
            first_row.get_by_role("button", name="↓").click()
            p_fw.locator("#toast-area").get_by_text("atualizada").wait_for(timeout=6000)

            target_row = p_fw.locator("#rules-tbody tr", has_text="172.28.10.11")
            target_row.get_by_role("button", name="Excluir").click()
            p_fw.locator("#toast-area").get_by_text("removida").wait_for(timeout=6000)

            p_fw.locator("#btn-restore-rules").click()
            p_fw.locator("#toast-area").get_by_text("restaurada").wait_for(timeout=6000)

            # 8. Reconexao do Cliente 02 apos restauracao
            p_c2.locator("#btn-reconnect").click()
            p_c2.locator('#header-status-badge[data-state="connected"]').wait_for(timeout=10000)
        finally:
            context.close()
            browser.close()
