# Regi 20-as frissitohoz visszafele kompatibilis atiranyitas.
# Az uj kiadasban ne legyen ket kulon frissitesi mechanizmus.
param([string]$Target='C:\OmegaAI')
$ErrorActionPreference='Stop'
Write-Host '[INFO] Az uj rendezett frissitot inditjuk. A regi Qwen profil nem irja felul a settings.json-t.'
& (Join-Path $PSScriptRoot 'QuickUpgrade.ps1') -Target $Target
