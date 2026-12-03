# ChatLab — Verificacao e preparacao de ambiente (Windows / PowerShell)
param(
    [switch]$NonInteractive
)

$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

function Read-EnvFile {
    param([string]$Path)
    $map = [ordered]@{}
    if (Test-Path $Path) {
        foreach ($line in Get-Content $Path) {
            $trim = $line.Trim()
            if (-not $trim -or $trim.StartsWith("#") -or -not $trim.Contains("=")) { continue }
            $parts = $trim.Split("=", 2)
            $map[$parts[0].Trim()] = $parts[1].Trim()
        }
    }
    return $map
}

function Write-EnvKey {
    param([string]$Path, [string]$Key, [string]$Value)
    $lines = Get-Content $Path
    $updated = $false
    $out = foreach ($line in $lines) {
        if ($line -match "^$([regex]::Escape($Key))=") {
            $updated = $true
            "$Key=$Value"
        } else {
            $line
        }
    }
    if (-not $updated) { $out += "$Key=$Value" }
    Set-Content -Path $Path -Value $out -Encoding UTF8
}

function Test-PortInUse {
    param([int]$Port)
    try {
        $listeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
        return ($listeners | Where-Object { $_.Port -eq $Port }).Count -gt 0
    } catch {
        return $false
    }
}

function Find-FreePort {
    param([int]$StartPort)
    for ($p = $StartPort + 10; $p -lt 65000; $p++) {
        if (-not (Test-PortInUse -Port $p)) { return $p }
    }
    return $StartPort + 100
}

Write-Host "[ChatLab] Verificando pre-requisitos..." -ForegroundColor Cyan

# 1. Arquivos necessarios
foreach ($reqFile in @("docker-compose.yml", ".env.example")) {
    if (-not (Test-Path (Join-Path $RootDir $reqFile))) {
        throw "Arquivo obrigatorio nao encontrado: $reqFile"
    }
}

# 2. Docker e Docker Compose
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker nao encontrado no PATH. Instale o Docker Desktop antes de continuar."
}
docker compose version *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Docker Compose v2 nao disponivel ('docker compose version' falhou)."
}

# 3. Daemon Docker em execucao
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    throw "O servico Docker nao esta em execucao. Inicie o Docker Desktop e tente novamente."
}

# 4. Garante .env
$EnvPath = Join-Path $RootDir ".env"
$ExamplePath = Join-Path $RootDir ".env.example"
if (-not (Test-Path $EnvPath)) {
    Copy-Item $ExamplePath $EnvPath
    Write-Host "[ChatLab] Arquivo .env criado a partir de .env.example." -ForegroundColor Green
}

$envMap = Read-EnvFile -Path $EnvPath

# Verifica se os containers do chatlab ja estao usando as portas
$runningIds = docker compose ps -q 2>$null
$chatlabActive = [bool]($runningIds -and $runningIds.Count -gt 0)

# 5. Verificacao de conflitos de portas locais (apenas se ambiente nao estiver ativo)
if (-not $chatlabActive) {
    $portKeys = @(
        @{ Key = "FIREWALL_WEB_PORT"; Default = 18080; Label = "Firewall Manager" },
        @{ Key = "CLIENTE01_WEB_PORT"; Default = 18081; Label = "Cliente 01" },
        @{ Key = "CLIENTE02_WEB_PORT"; Default = 18082; Label = "Cliente 02" },
        @{ Key = "CLIENTE03_WEB_PORT"; Default = 18083; Label = "Cliente 03" }
    )
    foreach ($item in $portKeys) {
        $portVal = if ($envMap.Contains($item.Key)) { [int]$envMap[$item.Key] } else { $item.Default }
        if (Test-PortInUse -Port $portVal) {
            $suggested = Find-FreePort -StartPort $portVal
            Write-Host "[AVISO] A porta $portVal ($($item.Label)) ja esta em uso no host." -ForegroundColor Yellow
            if ($NonInteractive) {
                $newPort = $suggested
            } else {
                $ans = Read-Host "Informe outra porta livre para $($item.Label) [Enter para usar $suggested]"
                $newPort = if ([string]::IsNullOrWhiteSpace($ans)) { $suggested } else { [int]$ans }
            }
            Write-EnvKey -Path $EnvPath -Key $item.Key -Value $newPort
            $envMap[$item.Key] = "$newPort"
            Write-Host "[ChatLab] $($item.Key) atualizado para $newPort." -ForegroundColor Green
        }
    }
}

# 6. Verificacao de conflitos de sub-redes Docker (redes fora do projeto chatlab)
$clientSubnet = if ($envMap.Contains("CLIENT_SUBNET")) { $envMap["CLIENT_SUBNET"] } else { "172.28.10.0/24" }
$serverSubnet = if ($envMap.Contains("SERVER_SUBNET")) { $envMap["SERVER_SUBNET"] } else { "172.28.20.0/24" }

$otherNets = docker network ls --format "{{.Name}}" | Where-Object { $_ -notin @("rede_clientes", "rede_servidor", "bridge", "host", "none") }
$usedSubnets = @()
foreach ($net in $otherNets) {
    $sub = docker network inspect $net --format "{{range .IPAM.Config}}{{.Subnet}} {{end}}" 2>$null
    if ($sub) { $usedSubnets += ($sub -split "\s+") }
}

if (($usedSubnets -contains $clientSubnet) -or ($usedSubnets -contains $serverSubnet)) {
    Write-Host "[AVISO] Conflito detectado com sub-redes Docker existentes: $clientSubnet / $serverSubnet." -ForegroundColor Yellow
    if (-not $NonInteractive) {
        Write-Host "Ajuste CLIENT_SUBNET / SERVER_SUBNET no arquivo .env se necessario." -ForegroundColor Yellow
    }
}

Write-Host "[ChatLab] Pre-requisitos verificados com sucesso." -ForegroundColor Green
