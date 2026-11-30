# Gyors, modelltelepítés nélküli frissítés OmegaAI v1.6 -> 1.7.
# A config/settings.json, config/api-key.txt, models és data mappa érintetlen.
param([string]$Target = 'C:\OmegaAI')
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$Source = Split-Path -Parent $PSScriptRoot
$Source = [IO.Path]::GetFullPath($Source)
$Target = [IO.Path]::GetFullPath($Target)
if (-not (Test-Path -LiteralPath (Join-Path $Target 'app\offlineai\main.py'))) {
    throw ('Nem talalhato a meglevo OmegaAI telepites: ' + $Target)
}
if ($Source.TrimEnd('\') -ieq $Target.TrimEnd('\')) {
    Write-Host '[OK] A javitott forras mar a C:\OmegaAI mappaban van, nincs szukseg masolasra.'
    exit 0
}
# A feladatok sértetlensége miatt csak leállított szolgáltatásnál frissíts.
$live = $false
try {
    $null = Invoke-RestMethod -Uri 'http://127.0.0.1:8768/health/live' -TimeoutSec 2
    $live = $true
} catch { }
if ($live) {
    throw 'Az OmegaAI meg fut a 8768-as porton. Allitsd le a 03_INDITAS.bat ablakaban Ctrl+C-vel, majd probald ujra.'
}
$timestamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$backup = Join-Path $Target ('backups\qwen_resume_' + $timestamp)
[IO.Directory]::CreateDirectory($backup) | Out-Null
$files = @(
    'app\offlineai\__init__.py',
    'app\offlineai\core.py',
    'app\offlineai\main.py',
    'app\offlineai\worker.py',
    'app\offlineai\summary_resume.py',
    'setup\ResumeSummary.ps1',
    'setup\UpgradeQwen.ps1',
    '17_QWEN_FOLYTATAS.bat',
    '18_GYORS_QWEN_FRISSITES.bat',
    'docs\QWEN_OSSZESITO_FOLYTATAS_HU.md',
    'CHANGELOG_V1_7_HU.md',
    'OmegaAI_v1_7_TELJES_Kezikonyv_OSSZESITO_FOLYTATAS.docx'
)
foreach ($rel in $files) {
    $a = Join-Path $Source $rel
    $b = Join-Path $Target $rel
    if (-not (Test-Path -LiteralPath $a)) { throw ('Hianyzik a csomagbol: ' + $rel) }
    if (Test-Path -LiteralPath $b) {
        $backupFile = Join-Path $backup $rel
        [IO.Directory]::CreateDirectory((Split-Path -Parent $backupFile)) | Out-Null
        Copy-Item -LiteralPath $b -Destination $backupFile -Force
    }
    [IO.Directory]::CreateDirectory((Split-Path -Parent $b)) | Out-Null
    Copy-Item -LiteralPath $a -Destination $b -Force
    Write-Host ('[OK] ' + $rel)
}
Write-Host ('[OK] Eredeti modositott fajlok mentese: ' + $backup)
Write-Host '[OK] A Python modellek, Qwen, SQLite, beallitasok es API-kulcsok nem valtoztak.'
Write-Host 'Most inditsd ujra: C:\OmegaAI\03_INDITAS.bat'
