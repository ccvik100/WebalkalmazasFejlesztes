# GDE MeetingNotesAPI - SQLite kiadas adatokat nem modosito szerverellenorzese.
param([string]$Root = 'E:\Projects\MeetingNotesAPI')
$ErrorActionPreference = 'Stop'
Write-Host "[INFO] API telepitesi mappa: $Root"
foreach ($name in @('MeetingNotesAPI.dll','web.config','appsettings.json','private\meetingnotes.secrets.json')) {
    $exists = Test-Path -LiteralPath (Join-Path $Root $name)
    if ($exists) { Write-Host ('[OK] ' + $name) }
    else { Write-Host ('[HIANYZIK] ' + $name) }
}
try {
    $settings = Get-Content -LiteralPath (Join-Path $Root 'appsettings.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $dbFile = [string]$settings.MeetingNotes.SqliteDatabaseFile
    $authSettings = Join-Path $Root 'private\meetingnotes.auth.json'
    if (Test-Path $authSettings) {
        $custom = Get-Content -LiteralPath $authSettings -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($custom.MeetingNotes.SqliteDatabaseFile) { $dbFile = [string]$custom.MeetingNotes.SqliteDatabaseFile }
    }
    if (-not $dbFile) { $dbFile = 'private\meetingnotes-auth.sqlite' }
    if (-not [System.IO.Path]::IsPathRooted($dbFile)) { $dbFile = Join-Path $Root $dbFile }
    $dbFile = [System.IO.Path]::GetFullPath($dbFile)
    Write-Host ('[INFO] SQLite fajl: ' + $dbFile)
    if (Test-Path -LiteralPath $dbFile) { Write-Host '[OK] SQLite fajl megtalalhato.' }
    else { Write-Host '[INFO] Meg nincs SQLite fajl. Az elso API inditas vagy felhasznalo-letrehozas letrehozza.' }
} catch {
    Write-Host ('[HIBA] SQLite konfiguracio olvasasa: ' + $_.Exception.Message)
    exit 1
}
$keys = Join-Path $Root 'private\dpkeys-oktatasi-v1'
Write-Host ('[INFO] DataProtection kulcsmappa: ' + $keys)
Write-Host '[INFO] Regi SQL adatbazist nem modositunk.'
Write-Host '[INFO] API teszt: https://meetingnotesapi.omegacode.cloud/api/health/live'
