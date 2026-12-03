# ChatLab — Menu interativo de operacao do laboratorio (Windows / PowerShell)
param(
    [string]$Action = ""
)

$ErrorActionPreference = "Stop"
$RootDir = $PSScriptRoot
Set-Location $RootDir

function Get-EnvPorts {
    $envPath = Join-Path $RootDir ".env"
    if (-not (Test-Path $envPath)) { $envPath = Join-Path $RootDir ".env.example" }
    $ports = @{
        FIREWALL_WEB_PORT = "18080"
        CLIENTE01_WEB_PORT = "18081"
        CLIENTE02_WEB_PORT = "18082"
        CLIENTE03_WEB_PORT = "18083"
    }
    if (Test-Path $envPath) {
        foreach ($line in Get-Content $envPath) {
            $t = $line.Trim()
            if (-not $t -or $t.StartsWith("#") -or -not $t.Contains("=")) { continue }
            $kv = $t.Split("=", 2)
            $k = $kv[0].Trim()
            if ($ports.ContainsKey($k)) { $ports[$k] = $kv[1].Trim() }
        }
    }
    return $ports
}

function Show-AccessUrls {
    $p = Get-EnvPorts
    Write-Host ""
    Write-Host "Firewall Manager:" -ForegroundColor Cyan
    Write-Host "http://127.0.0.1:$($p.FIREWALL_WEB_PORT)"
    Write-Host ""
    Write-Host "Cliente 01:" -ForegroundColor Cyan
    Write-Host "http://127.0.0.1:$($p.CLIENTE01_WEB_PORT)"
    Write-Host ""
    Write-Host "Cliente 02:" -ForegroundColor Cyan
    Write-Host "http://127.0.0.1:$($p.CLIENTE02_WEB_PORT)"
    Write-Host ""
    Write-Host "Cliente 03:" -ForegroundColor Cyan
    Write-Host "http://127.0.0.1:$($p.CLIENTE03_WEB_PORT)"
    Write-Host ""
}

function Wait-LabReady {
    param([int]$TimeoutSec = 90)
    $p = Get-EnvPorts
    $urls = @(
        "http://127.0.0.1:$($p.FIREWALL_WEB_PORT)/api/health",
        "http://127.0.0.1:$($p.CLIENTE01_WEB_PORT)/api/health",
        "http://127.0.0.1:$($p.CLIENTE02_WEB_PORT)/api/health",
        "http://127.0.0.1:$($p.CLIENTE03_WEB_PORT)/api/health"
    )
    Write-Host "[ChatLab] Aguardando disponibilidade efetiva dos 5 containers e healthchecks..." -ForegroundColor Yellow
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        $psJson = docker compose ps --format json 2>$null
        $healthyCount = 0
        if ($psJson) {
            foreach ($line in $psJson) {
                try {
                    $obj = $line | ConvertFrom-Json
                    if ($obj.Health -eq "healthy") { $healthyCount++ }
                } catch {}
            }
        }
        if ($healthyCount -ge 5) {
            $allHttpOk = $true
            foreach ($u in $urls) {
                try {
                    $resp = Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 2
                    if ($resp.StatusCode -ne 200) { $allHttpOk = $false }
                } catch {
                    $allHttpOk = $false
                }
            }
            if ($allHttpOk) {
                Write-Host "[ChatLab] Todos os servicos estao saudaveis e respondendo!" -ForegroundColor Green
                Show-AccessUrls
                return
            }
        }
        Start-Sleep -Seconds 2
    }
    Write-Host "[AVISO] Tempo limite ao aguardar todos os healthchecks. Verifique 'docker compose ps'." -ForegroundColor Yellow
}

function Start-Lab {
    & (Join-Path $RootDir "scripts\setup.ps1")
    Write-Host "[ChatLab] Construindo e iniciando os containers..." -ForegroundColor Cyan
    docker compose up -d --build
    Wait-LabReady
}

function Stop-Lab {
    Write-Host "[ChatLab] Parando containers..." -ForegroundColor Cyan
    docker compose stop
}

function Restart-Lab {
    Write-Host "[ChatLab] Reiniciando laboratorio..." -ForegroundColor Cyan
    docker compose restart
    Wait-LabReady
}

function Check-Containers {
    docker compose ps
    Write-Host ""
    docker exec firewall ip -br addr show 2>$null
}

function Open-Browsers {
    $p = Get-EnvPorts
    Start-Process "http://127.0.0.1:$($p.FIREWALL_WEB_PORT)"
    Start-Process "http://127.0.0.1:$($p.CLIENTE01_WEB_PORT)"
    Start-Process "http://127.0.0.1:$($p.CLIENTE02_WEB_PORT)"
    Start-Process "http://127.0.0.1:$($p.CLIENTE03_WEB_PORT)"
    Show-AccessUrls
}

function View-Logs {
    Write-Host "Pressione Ctrl+C para sair da visualizacao de logs." -ForegroundColor Yellow
    docker compose logs --tail=80 -f
}

function Restore-InitialRules {
    $p = Get-EnvPorts
    $url = "http://127.0.0.1:$($p.FIREWALL_WEB_PORT)/api/rules/reset"
    try {
        $resp = Invoke-RestMethod -Uri $url -Method POST -TimeoutSec 5
        Write-Host "[ChatLab] $($resp.message)" -ForegroundColor Green
    } catch {
        Write-Host "[ERRO] Nao foi possivel restaurar regras: $_" -ForegroundColor Red
    }
}

function Run-ConnectivityTests {
    $p = Get-EnvPorts
    $fwUrl = "http://127.0.0.1:$($p.FIREWALL_WEB_PORT)"
    Write-Host "[ChatLab] Executando verificacao real de topologia (TCP) e testes ICMP/UDP..." -ForegroundColor Cyan
    try {
        $topo = Invoke-RestMethod -Uri "$fwUrl/api/topology/verify" -Method POST -TimeoutSec 15
        foreach ($l in $topo.links) {
            Write-Host " - $($l.client_name) ($($l.client_ip)) -> $($l.server_ip):$($l.port): $($l.status_label)"
        }
        $pingBody = @{ tool = "ping"; source = "cliente01"; target = "servidor" } | ConvertTo-Json
        $pingRes = Invoke-RestMethod -Uri "$fwUrl/api/diagnostics/run" -Method POST -ContentType "application/json" -Body $pingBody -TimeoutSec 10
        Write-Host " - Ping ICMP (cliente01 -> servidor): acessivel=$($pingRes.result.reachable)"
        $udpBody = @{ tool = "udp"; source = "cliente01"; target = "servidor"; port = 5001 } | ConvertTo-Json
        $udpRes = Invoke-RestMethod -Uri "$fwUrl/api/diagnostics/run" -Method POST -ContentType "application/json" -Body $udpBody -TimeoutSec 10
        Write-Host " - UDP 5001 (cliente01 -> servidor): $($udpRes.result.detail)"
    } catch {
        Write-Host "[ERRO] Falha ao executar testes de conectividade: $_" -ForegroundColor Red
    }
}

function Remove-Environment {
    $confirm = Read-Host "Deseja remover containers, redes e imagens locais do ChatLab? (s/N)"
    if ($confirm -match "^[sS]") {
        docker compose down --rmi local --volumes --remove-orphans
        Write-Host "[ChatLab] Ambiente removido." -ForegroundColor Green
    } else {
        Write-Host "Operacao cancelada."
    }
}

function Invoke-Option {
    param([string]$Choice)
    switch ($Choice) {
        "1" { Start-Lab }
        "2" { Stop-Lab }
        "3" { Restart-Lab }
        "4" { Check-Containers }
        "5" { Open-Browsers }
        "6" { View-Logs }
        "7" { Restore-InitialRules }
        "8" { Run-ConnectivityTests }
        "9" { Remove-Environment }
        "0" { return $false }
        default { Write-Host "Opcao invalida." -ForegroundColor Yellow }
    }
    return $true
}

if (-not [string]::IsNullOrWhiteSpace($Action)) {
    [void](Invoke-Option -Choice $Action)
    exit 0
}

while ($true) {
    Write-Host ""
    Write-Host "========================================" -ForegroundColor Cyan
    Write-Host " CHATLAB - LABORATORIO DE REDES" -ForegroundColor Cyan
    Write-Host "========================================" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "1 - Iniciar laboratorio"
    Write-Host "2 - Parar laboratorio"
    Write-Host "3 - Reiniciar laboratorio"
    Write-Host "4 - Verificar containers"
    Write-Host "5 - Abrir interfaces no navegador"
    Write-Host "6 - Visualizar logs"
    Write-Host "7 - Restaurar configuracao inicial"
    Write-Host "8 - Executar testes de conectividade"
    Write-Host "9 - Remover ambiente"
    Write-Host "0 - Sair"
    Write-Host ""

    $opt = Read-Host "Escolha uma opcao"
    $keep = Invoke-Option -Choice $opt
    if (-not $keep) { break }
}
