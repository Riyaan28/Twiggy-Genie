$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot

function Test-PortAvailable {
    param([int] $Port)

    $listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1
    return $null -eq $listener
}

Write-Host "Checking Docker Desktop..." -ForegroundColor Cyan

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker is not installed or not available on PATH."
}

docker info *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Docker Desktop is not running. Start Docker Desktop, then run this file again."
}

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example." -ForegroundColor Yellow
}

$appPort = 8000
while (-not (Test-PortAvailable $appPort)) {
    if ($appPort -ge 8010) {
        throw "Could not find an available application port between 8000 and 8010."
    }
    $appPort++
}

$publicBaseUrl = "http://localhost:$appPort"
$env:APP_PORT = "$appPort"
$env:PUBLIC_BASE_URL = $publicBaseUrl

Write-Host "Starting Twiggy Genie on $publicBaseUrl ..." -ForegroundColor Cyan
docker compose up --build -d
if ($LASTEXITCODE -ne 0) {
    throw "Docker Compose failed. Run 'docker compose logs app db' for details."
}

$healthUrl = "$publicBaseUrl/healthz"
$readyUrl = "$publicBaseUrl/readyz"
$deadline = (Get-Date).AddMinutes(5)

while ((Get-Date) -lt $deadline) {
    try {
        $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 3
        $ready = Invoke-RestMethod -Uri $readyUrl -TimeoutSec 3
        if ($health.status -eq "ok" -and $ready.status -eq "ready") {
            Write-Host "Twiggy Genie is ready: $publicBaseUrl" -ForegroundColor Green
            Start-Process $publicBaseUrl
            exit 0
        }
    }
    catch {
        Start-Sleep -Seconds 2
    }
}

Write-Host "The application did not become ready within 5 minutes." -ForegroundColor Red
docker compose logs app db
exit 1
