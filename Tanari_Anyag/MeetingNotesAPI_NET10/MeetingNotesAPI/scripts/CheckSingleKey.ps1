$ErrorActionPreference = 'Stop'
$ApiRoot = Split-Path -Parent $PSScriptRoot
$OmegaRoot = if ($env:OFFLINEAI_HOME) { $env:OFFLINEAI_HOME } else { 'C:\OmegaAI' }
$OmegaKeyFile = Join-Path $OmegaRoot 'config\api-key.txt'
$ApiSecretsFile = Join-Path $ApiRoot 'private\meetingnotes.secrets.json'
$hasError = $false
Write-Host '=== GDE MeetingNotes / OmegaAI egykulcsos ellenorzes ===' -ForegroundColor Cyan
Write-Host ('OmegaAI kulcs: ' + $OmegaKeyFile)
Write-Host ('MeetingNotes kulcs: ' + $ApiSecretsFile)
if (-not (Test-Path -LiteralPath $OmegaKeyFile)) {
  Write-Host '[HIBA] OmegaAI kulcsfajl nem talalhato.' -ForegroundColor Red
  $hasError = $true
}
if (-not (Test-Path -LiteralPath $ApiSecretsFile)) {
  Write-Host '[HIBA] MeetingNotes private JSON nincs meg.' -ForegroundColor Red
  $hasError = $true
}
if (-not $hasError) {
  try {
    $omegaKey = ([IO.File]::ReadAllText($OmegaKeyFile)).Trim()
    $cfg = (Get-Content -LiteralPath $ApiSecretsFile -Raw | ConvertFrom-Json).MeetingNotes
    $apiKey = [string]$cfg.OmegaAi.ApiKey
    $base = if ($cfg.OmegaAi.BaseUrl) { [string]$cfg.OmegaAi.BaseUrl } else { 'http://127.0.0.1:8768' }
    if ($omegaKey.Length -lt 40) {
      Write-Host '[HIBA] A fokolcs ures vagy tul rovid.' -ForegroundColor Red; $hasError = $true
    } elseif ($omegaKey -cne $apiKey) {
      Write-Host '[HIBA] A ket kulcs NEM azonos. KULCS_BEALLITAS.bat, 2-es menupont.' -ForegroundColor Red
      $hasError = $true
    } else { Write-Host '[OK] A ket X-Api-Key megegyezik.' -ForegroundColor Green }
    $healthUrl = $base.TrimEnd('/') + '/health/live'
    try {
      $live = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 8
      Write-Host ('[OK] OmegaAI elerheto: ' + $healthUrl) -ForegroundColor Green
      if (-not $hasError) {
        try {
          $models = Invoke-RestMethod -Uri ($base.TrimEnd('/') + '/v1/models') -Headers @{'X-Api-Key' = $apiKey} -TimeoutSec 12
          Write-Host '[OK] Az X-Api-Key tenylegesen elfogadva.' -ForegroundColor Green
        } catch {
          Write-Host ('[HIBA] Kulcsos models vegpont: ' + $_.Exception.Message) -ForegroundColor Red
          $hasError = $true
        }
      }
    } catch {
      Write-Host ('[FIGYELEM] Az OmegaAI meg nem fut vagy nem elerheto: ' + $healthUrl) -ForegroundColor Yellow
    }
  } catch {
    Write-Host ('[HIBA] A konfiguracio nem olvashato: ' + $_.Exception.Message) -ForegroundColor Red
    $hasError = $true
  }
}
try {
  $r = Invoke-RestMethod -Uri 'http://127.0.0.1:5200/api/health/live' -TimeoutSec 5
  Write-Host '[OK] A helyi .NET API elerheto.' -ForegroundColor Green
} catch {
  Write-Host '[INFO] A helyi .NET API nem fut a 5200-as porton (IIS alatt mas port lehet).' -ForegroundColor Yellow
}
if ($hasError) { Write-Host '[TEENDO] KULCS_BEALLITAS.bat 2-es menupont, majd API ujrainditas.'; exit 1 }
Write-Host '[OK] A beallitott fo kulcs egyezik; a teljes MP3 teszt kulon szukseges.' -ForegroundColor Green
exit 0
