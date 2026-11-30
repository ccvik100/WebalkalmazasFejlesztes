param([ValidateSet('8b','4b')][string]$Profile='')
$ErrorActionPreference='Stop'
if ($Profile) { $env:OMEGAAI_QWEN_PROFILE = $Profile }
if (-not $env:OMEGAAI_QWEN_PROFILE) { throw 'Valassz inditot: INDITAS_QWEN_8B.bat vagy INDITAS_QWEN_4B.bat' }
$Base = if ($env:OFFLINEAI_HOME) { $env:OFFLINEAI_HOME } else { 'C:\OmegaAI' }
$py = Join-Path $Base '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $py)) { throw 'A Python kornyezet hianyzik. Futtasd: 01_TELEPITES.bat INSTALL' }
# A 8768-as portot egyszerre egy OmegaAI hasznalhatja.
$tcp = New-Object System.Net.Sockets.TcpClient
$async = $null
$busy = $false
try {
    $async = $tcp.BeginConnect('127.0.0.1',8768,$null,$null)
    if ($async.AsyncWaitHandle.WaitOne(750)) {
        try { $tcp.EndConnect($async); $busy = $true } catch { }
    }
} finally {
    if ($null -ne $async) { $async.AsyncWaitHandle.Close() }
    $tcp.Close()
}
if ($busy) { throw 'A 8768-as porton mar fut egy OmegaAI. Allitsd le a regit Ctrl+C-vel a modellvaltas elott.' }
& (Join-Path $PSScriptRoot 'StartLocalOllama.ps1') -Base $Base
$env:PYTHONPATH = Join-Path $Base 'app'
$env:OFFLINEAI_HOME = $Base
# Szabványos UTF-8 a Python REST-folyamat és a gyermek-workerek számára.
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8:backslashreplace'
$env:PYTHONUNBUFFERED = '1'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:HF_DATASETS_OFFLINE = '1'
Write-Host ('OmegaAI profil: ' + $env:OMEGAAI_QWEN_PROFILE)
Write-Host 'OfflineAI REST: http://127.0.0.1:8768/docs'
& $py -m offlineai
if ($LASTEXITCODE -ne 0) { throw ('OfflineAI folyamat hiba: ' + $LASTEXITCODE) }
