# Csak alkalmazasforras-frissites a meglevo C:\OmegaAI telepiteshez.
# Modell, venv, jobs, config/settings.json, config/api-key.txt ES tenantadatok erintetlenek.
param([string]$Target='C:\OmegaAI')
$ErrorActionPreference='Stop'
$Source = (Resolve-Path -LiteralPath (Split-Path -Parent $PSScriptRoot)).ProviderPath
$Target = [IO.Path]::GetFullPath($Target).TrimEnd('\')
# Before touching existing installation, check every script with the native PS parser.
# This prevents shipping malformed .ps1 files that can break menu options 4/7/8.
$syntaxErrors = @()
$psFiles = @(Get-ChildItem -LiteralPath (Join-Path $Source 'setup') -Filter '*.ps1' -File -Recurse)
foreach ($file in $psFiles) {
    $tokens = $null
    $errors = $null
    [void][System.Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$tokens, [ref]$errors)
    foreach ($parseError in @($errors)) {
        if ($null -ne $parseError) {
            $syntaxErrors += ($file.Name + ':' + $parseError.Extent.StartLineNumber + ': ' + $parseError.Message)
        }
    }
}
if ($syntaxErrors.Count -gt 0) {
    throw ('PowerShell szintaxis hiba, a frissites MEGSZAKITVA barmilyen masolas elott:' + [Environment]::NewLine + ($syntaxErrors -join [Environment]::NewLine))
}
Write-Host ('[OK] PowerShell szintaxis ellenorzes: ' + $psFiles.Count + ' fajl, 0 hiba.') -ForegroundColor Green
if (-not (Test-Path -LiteralPath (Join-Path $Target 'app\offlineai\core.py'))) {
    throw ('Nem letezik a telepitett OmegaAI: '+$Target)
}
# A futo szervernel nem irogatunk Python file-okat.
$socket = New-Object System.Net.Sockets.TcpClient
$async = $null
$active = $false
try {
    $async = $socket.BeginConnect('127.0.0.1',8768,$null,$null)
    if ($async.AsyncWaitHandle.WaitOne(700)) {
        try { $socket.EndConnect($async); $active=$true } catch { }
    }
} finally {
    if ($null -ne $async) { $async.AsyncWaitHandle.Close() }
    $socket.Close()
}
if ($active) { throw 'Az OmegaAI fut a 8768-as porton. Allitsd le a frissiteshez!' }
$now = Get-Date -Format 'yyyyMMdd_HHmmss'
$backup = Join-Path $Target ('backups\ket_qwen_indito_'+$now)
[IO.Directory]::CreateDirectory($backup) | Out-Null
$files = @()
foreach ($dir in @('app','setup','docs')) {
    $files += Get-ChildItem -LiteralPath (Join-Path $Source $dir) -Recurse -File | ForEach-Object {
        $_.FullName.Substring($Source.Length).TrimStart('\')
    }
}
$files += @('config\settings.example.json','README_HU.md','RENDEZETT_INDOK_HU.md')
$files += @(Get-ChildItem -LiteralPath $Source -Filter '*.bat' -File | ForEach-Object { $_.Name })
foreach ($relative in $files) {
    $from=Join-Path $Source $relative
    if (-not (Test-Path -LiteralPath $from -PathType Leaf)) { throw ('Hianyzik a kiadashoz: '+$relative) }
}
# Az elozo programfajlokat fajlonkent mentjuk, masoljuk, nem torlunk adatot.
foreach ($relative in $files) {
    $from=Join-Path $Source $relative
    $to=Join-Path $Target $relative
    # Ha mar eleve a C:\OmegaAI mappabol inditottak, ne masoljuk onmagara a fajlt.
    if ([IO.Path]::GetFullPath($from) -ieq [IO.Path]::GetFullPath($to)) { continue }
    [IO.Directory]::CreateDirectory((Split-Path -Parent $to)) | Out-Null
    if (Test-Path -LiteralPath $to -PathType Leaf) {
        $old=Join-Path $backup $relative
        [IO.Directory]::CreateDirectory((Split-Path -Parent $old)) | Out-Null
        Copy-Item -LiteralPath $to -Destination $old -Force
    }
    Copy-Item -LiteralPath $from -Destination $to -Force
}
# A prompt-sablonok csak akkor masolodnak, ha meg nincsenek a celban.
# Igy a kesobbi sajat modositasok egy frissiteskor sem irhatok felul.
$promptSource = Join-Path $Source 'prompts'
$promptTarget = Join-Path $Target 'prompts'
[IO.Directory]::CreateDirectory($promptTarget) | Out-Null
foreach ($file in Get-ChildItem -LiteralPath $promptSource -File -Filter '*.txt') {
    $dest = Join-Path $promptTarget $file.Name
    if (-not (Test-Path -LiteralPath $dest -PathType Leaf)) {
        Copy-Item -LiteralPath $file.FullName -Destination $dest
    }
}
Write-Host '[OK] Prompts mappa: megorzes, hianyzo sablonok potlasa.'
# A regi szamozott BAT-okat az aktiv gyokerbol archivba helyezzuk.
$oldbat=Get-ChildItem -LiteralPath $Target -File -Filter '*.bat' | Where-Object { $_.Name -match '^\d{2}_.+\.bat$' }
$legacy=Join-Path $Target ('archiv\regi_inditok_'+$now)
if ($oldbat.Count -gt 0) {
    [IO.Directory]::CreateDirectory($legacy) | Out-Null
    foreach ($item in $oldbat) { Move-Item -LiteralPath $item.FullName -Destination (Join-Path $legacy $item.Name) -Force }
}
Write-Host ('[OK] Frissitett fajlok: ' + $files.Count) -ForegroundColor Green
Write-Host '[VERZIO] OmegaAI v1.7.4-rc2 kod masolva (a futo verziot inditas utan ellenorizd!).'
Write-Host ('[OK] Korabbi fajlok mentesi helye: ' + $backup)
Write-Host ('[OK] Regi BAT-ok archiv: ' + $legacy)
Write-Host '[INFO] Konfig, SQLite, modellek, allomanyok es kulcsok valtozatlanok.'
Write-Host '[KOVETKEZO] INDITAS_QWEN_4B.bat vagy INDITAS_QWEN_8B.bat'
