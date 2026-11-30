$ErrorActionPreference='Stop'
$base = if ($env:OFFLINEAI_HOME) { $env:OFFLINEAI_HOME } else { 'C:\OmegaAI' }
Write-Host ('Modelleket tarolo mappa: ' + (Join-Path $base 'models\ollama'))
foreach ($part in @('blobs','manifests')) {
    $path = Join-Path $base ('models\ollama\' + $part)
    if (Test-Path -LiteralPath $path) { Write-Host ('[OK] Meglevo: ' + $path) }
    else { Write-Host ('[FIGYELEM] Nincs: ' + $path) }
}
$settingsFile = Join-Path $base 'config\settings.json'
$selectedModel = 'qwen3:8b'
if (Test-Path -LiteralPath $settingsFile) {
    $selectedModel = (Get-Content -LiteralPath $settingsFile -Raw -Encoding UTF8 | ConvertFrom-Json).qwen_model
    if (-not $selectedModel) { $selectedModel = 'qwen3:8b' }
}
if ($env:OMEGAAI_QWEN_PROFILE -eq '8b') { $selectedModel = 'qwen3:8b' }
elseif ($env:OMEGAAI_QWEN_PROFILE -eq '4b') { $selectedModel = 'qwen3:4b-instruct' }
else {
    # Ha mar fut az API, a tenylegesen aktiv modellt kerdezzuk le.
    try {
        $secret = Join-Path $base 'config\api-key.txt'
        if (Test-Path -LiteralPath $secret) {
            $headers = @{ 'X-Api-Key' = ([IO.File]::ReadAllText($secret).Trim()) }
            $ready = Invoke-RestMethod -Uri 'http://127.0.0.1:8768/v1/health/ready' -Headers $headers -TimeoutSec 3
            if ($ready.qwen_model) { $selectedModel = [string]$ready.qwen_model }
        }
    } catch { }
}
$reply = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 10
$names = @($reply.models | ForEach-Object { $_.name })
Write-Host ('Ollama modellek (11434): ' + ($names -join ', '))
if ($selectedModel -notin $names) { throw ($selectedModel + ' nem latszik az Ollama API-ban. Ellenorizd az Ollama modelleket.') }
Write-Host ('[OK] ' + $selectedModel + ' regisztralva es elerheto; ez nem inferencia-teszt.')
