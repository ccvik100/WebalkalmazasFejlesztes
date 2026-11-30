# GDE_Meeting_Notes - egyszeru kozponti segedeszkoz-menu.
# Az inditas ket kulon BAT-bol tortenik; itt csak tesztek es karbantartas.
$ErrorActionPreference = 'Stop'
$scriptHome = $PSScriptRoot
$base = if ($env:OFFLINEAI_HOME) { $env:OFFLINEAI_HOME } else { 'C:\OmegaAI' }
function Invoke-Tool([string]$name, [hashtable]$parameters = @{}) {
    try { & (Join-Path $scriptHome $name) @parameters }
    catch { Write-Host ('[HIBA] ' + $_.Exception.Message) -ForegroundColor Red }
}
while ($true) {
    Write-Host ''
    Write-Host '==== OmegaAI segedeszkozok / GDE_Meeting_Notes ===='
    Write-Host ' 1. Telepites elofeltetel ellenorzes (CHECK)'
    Write-Host ' 2. Teljes telepites (csak uj telepiteshez!)'
    Write-Host ' 3. API es modellek ellenorzese'
    Write-Host ' 4. Qwen rovid teszt'
    Write-Host ' 5. MP3 atirat + osszesito teszt'
    Write-Host ' 6. MP3 beszeloelkülonites teszt'
    Write-Host ' 7. Qwen osszesito folytatasa (job ID)'
    Write-Host ' 8. Feladat allapota (job ID)'
    Write-Host ' 9. CPU/GPU diagnosztika'
    Write-Host '10. Ollama modelllista / elerhetoseg'
    Write-Host '11. Harom feltoltes sorba allitas teszt'
    Write-Host ' 0. Kilepes'
    $choice = Read-Host 'Valasztas'
    switch ($choice) {
        '1' { Invoke-Tool 'Install.ps1' @{Mode='CHECK'} }
        '2' { Invoke-Tool 'Install.ps1' @{Mode='INSTALL'} }
        '3' { Invoke-Tool 'Check.ps1' @{Deep=$false} }
        '4' { Invoke-Tool 'TestApi.ps1' @{Mode='QWEN'} }
        '5' { $audio=Read-Host 'Hangfajl teljes utvonala'; Invoke-Tool 'TestApi.ps1' @{Mode='AUDIO'; AudioFile=$audio} }
        '6' { $audio=Read-Host 'Hangfajl teljes utvonala'; Invoke-Tool 'TestApi.ps1' @{Mode='DIARIZE'; AudioFile=$audio} }
        '7' { $id=Read-Host '32 karakteres job ID'; Invoke-Tool 'ResumeSummary.ps1' @{JobId=$id} }
        '8' { $id=Read-Host '32 karakteres job ID'; Invoke-Tool 'TestJobStatus.ps1' @{Id=$id} }
        '9' { Invoke-Tool 'TestHardware.ps1' }
        '10' { Invoke-Tool 'CheckOllama.ps1' }
        '11' { $audio=Read-Host 'Hangfajl teljes utvonala'; Invoke-Tool 'TestQueue.ps1' @{AudioFile=$audio} }
        '0' { return }
        default { Write-Host 'Ismeretlen valasztas.' }
    }
}
