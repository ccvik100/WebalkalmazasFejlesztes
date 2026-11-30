# OmegaAI modositott Python fajlok + uj TXT promptok; nem teljes ujratelepites.
param([string]$Target = 'C:\OmegaAI')
$ErrorActionPreference = 'Stop'
$Source = $PSScriptRoot
if ($env:OFFLINEAI_HOME -and $Target -eq 'C:\OmegaAI') { $Target = $env:OFFLINEAI_HOME }
$Target = [IO.Path]::GetFullPath($Target).TrimEnd('\')
if (-not (Test-Path -LiteralPath (Join-Path $Target 'app\offlineai\core.py') -PathType Leaf)) {
    throw ('Nem talalhato az OmegaAI telepites: ' + $Target)
}

$changed = @(
    'app\offlineai\engines.py',
    'app\offlineai\structured_summary.py',
    'app\offlineai\summary_resume.py',
    'app\offlineai\people_summary.py',
    'app\offlineai\prompt_files.py',
    'setup\QuickUpgrade.ps1',
    'setup\Install.ps1',
    'README_HU.md',
    'docs\PROMPTOK_HASZNALATA_HU.md'
)
$prompts = @(Get-ChildItem -LiteralPath (Join-Path $Source 'prompts') -Filter '*.txt' -File)
if ($prompts.Count -lt 20) { throw 'A ZIP hianyos: a prompts mappa nem teljes.' }
foreach ($relative in $changed) {
    if (-not (Test-Path -LiteralPath (Join-Path $Source $relative) -PathType Leaf)) {
        throw ('A ZIP hianyos: ' + $relative)
    }
}
# Futtatas elott ellenorizzuk az uj PowerShell skriptek szintaxisat.
foreach ($relative in @('PROMPT_JAVITAS_TELEPITES.ps1','setup\QuickUpgrade.ps1','setup\Install.ps1')) {
    $tokens = $null
    $errors = $null
    [void][System.Management.Automation.Language.Parser]::ParseFile((Join-Path $Source $relative),[ref]$tokens,[ref]$errors)
    if (@($errors).Count -gt 0) { throw ('PowerShell szintaxis hiba: ' + $relative) }
}
# A futtatas alatt a 8768-as API ne tartsa nyitva a modositando modulokat.
$client = New-Object System.Net.Sockets.TcpClient
$async = $null
$apiRunning = $false
try {
    $async = $client.BeginConnect('127.0.0.1',8768,$null,$null)
    if ($async.AsyncWaitHandle.WaitOne(700)) {
        try { $client.EndConnect($async); $apiRunning = $true } catch { }
    }
} finally {
    if ($null -ne $async) { $async.AsyncWaitHandle.Close() }
    $client.Close()
}
if ($apiRunning) { throw 'Elobb allitsd le az OmegaAI API-t (8768), es csak utana frissits!' }

$backup = Join-Path $Target ('backups\prompt_javitas_' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
[IO.Directory]::CreateDirectory($backup) | Out-Null
foreach ($relative in $changed) {
    $from = Join-Path $Source $relative
    $to = Join-Path $Target $relative
    [IO.Directory]::CreateDirectory((Split-Path -Parent $to)) | Out-Null
    if (Test-Path -LiteralPath $to -PathType Leaf) {
        $copy = Join-Path $backup $relative
        [IO.Directory]::CreateDirectory((Split-Path -Parent $copy)) | Out-Null
        Copy-Item -LiteralPath $to -Destination $copy -Force
    }
    Copy-Item -LiteralPath $from -Destination $to -Force
}
$targetPrompts = Join-Path $Target 'prompts'
[IO.Directory]::CreateDirectory($targetPrompts) | Out-Null
$added = 0
foreach ($file in $prompts) {
    $destination = Join-Path $targetPrompts $file.Name
    # A korabban modositott prompt semmilyen frissiteskor nem irhato felul.
    if (-not (Test-Path -LiteralPath $destination -PathType Leaf)) {
        Copy-Item -LiteralPath $file.FullName -Destination $destination
        $added++
    }
}
Write-Host ('[OK] Frissitett programfajlok: ' + $changed.Count) -ForegroundColor Green
Write-Host ('[OK] Uj prompt fajlok: ' + $added + '. Meglevo TXT fajlok megorizve.') -ForegroundColor Green
Write-Host ('[OK] Biztonsagi mentes: ' + $backup)
Write-Host '[FONTOS] Inditsd ujra az OmegaAI-t (INDITAS_QWEN_8B.bat vagy INDITAS_QWEN_4B.bat).'
Write-Host ('[PROMPT] ' + $targetPrompts)
