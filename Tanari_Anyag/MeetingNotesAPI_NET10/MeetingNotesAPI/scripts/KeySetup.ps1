# A szkript a sajat scripts mappajabol hatarozza meg az API gyokeret.
# Nincs -ApiRoot parameter; OneDrive-os, szokozos, ekezetes utvonalon is mukodik.
$ErrorActionPreference='Stop'
if ([string]::IsNullOrWhiteSpace($PSScriptRoot)) { throw 'A szkript helye nem allapithato meg. A KULCS_BEALLITAS.bat fajllal inditsd.' }
$ApiRoot=Split-Path -Path $PSScriptRoot -Parent
if ([string]::IsNullOrWhiteSpace($ApiRoot)) { throw 'A MeetingNotesAPI gyoker nem allapithato meg.' }
$omegaRoot=if($env:OFFLINEAI_HOME){$env:OFFLINEAI_HOME}else{'C:\OmegaAI'}
$keyFile=Join-Path $omegaRoot 'config\api-key.txt'
$secretFile=Join-Path $ApiRoot 'private\meetingnotes.secrets.json'
if(-not(Test-Path (Join-Path $ApiRoot 'appsettings.json'))){throw 'Nem a MeetingNotesAPI telepitesi gyokere.'}
Write-Host 'GDE MeetingNotes – egyetlen X-Api-Key karbantartas' -ForegroundColor Cyan
Write-Host ('OmegaAI kulcsfajl: '+$keyFile)
Write-Host ('MeetingNotesAPI JSON: '+$secretFile)
Write-Host 'JSON mezo: MeetingNotes -> OmegaAi -> ApiKey'
Write-Host '1: Csak kulcs-egyezes ellenorzese'
Write-Host '2: Meglevo OmegaAI kulcs bemasolasa a .NET API titkos JSON-jaba (AJANLOTT)'
Write-Host '3: Elso inditashoz UJ kulcs csak akkor, ha NINCS kulcs az OmegaAI-nal'
Write-Host '4: Meglevo fokolcs FORGATASA (osszes kliens leall, amig ujra nem allitod)'
Write-Host '0: Megse'
$mode=(Read-Host 'Valasztas [1]').Trim();if(-not $mode){$mode='1'}
if($mode -eq '0'){return}
if($mode -notin @('1','2','3','4')){throw 'Ervenytelen valasztas.'}
$key=if(Test-Path $keyFile){[IO.File]::ReadAllText($keyFile).Trim()}else{''}
if(Test-Path $secretFile){
 try{$cfg=[IO.File]::ReadAllText($secretFile,[Text.Encoding]::UTF8)|ConvertFrom-Json -ErrorAction Stop}
 catch{throw 'Hibas vagy nem olvashato JSON. Ellenorizd kezzel; a program NEM irja felul.'}
}else{$cfg=[pscustomobject]@{}}
if(-not $cfg.PSObject.Properties['MeetingNotes']){$cfg|Add-Member -NotePropertyName MeetingNotes -NotePropertyValue ([pscustomobject]@{})}
if(-not $cfg.MeetingNotes.PSObject.Properties['OmegaAi']){$cfg.MeetingNotes|Add-Member -NotePropertyName OmegaAi -NotePropertyValue ([pscustomobject]@{})}
$omega=$cfg.MeetingNotes.OmegaAi
$old=if($omega.PSObject.Properties['ApiKey']){[string]$omega.ApiKey}else{''}
if($mode -eq '1'){
    if($key.Length -lt 40){Write-Host '[HIBA] Az OmegaAI kulcs hianyzik / tul rovid.' -ForegroundColor Red;exit 1}
    if($key -cne $old){Write-Host '[ELTER] Kulcsok nem egyeznek. Futtasd a 2-es menupontot.' -ForegroundColor Yellow;exit 2}
    Write-Host '[OK] A ket kulcs teljesen azonos.' -ForegroundColor Green
    exit 0
}
if($mode -eq '2'){
    if($key.Length -lt 40){throw 'Az OmegaAI kulcsa hianyzik. Uj telepiteshez a 3-as menupontot hasznald.'}
}
if($mode -eq '3'){
    if($key){throw 'Van mar OmegaAI-kulcs; nem generalunk masikat. Valaszd a 2-es menupontot.'}
    if(Test-Path $keyFile){throw 'Letezik, de ures a kulcsfajl. Kezi ellenorzes szukseges.'}
    if((Read-Host 'Uj kulcs letrehozasahoz ird be: UJ') -cne 'UJ'){throw 'Megszakitva.'}
}
if($mode -eq '4'){
    if((Read-Host 'Az osszes csatlakozo API kulcsa ervenytelenne valik. Ird be: FORGATAS') -cne 'FORGATAS'){throw 'Megszakitva.'}
}
if($mode -in @('3','4')){
    $bytes=New-Object byte[] 48
    $rng=[Security.Cryptography.RandomNumberGenerator]::Create()
    try{$rng.GetBytes($bytes)}finally{$rng.Dispose()}
    $key=[Convert]::ToBase64String($bytes)
    [Array]::Clear($bytes,0,$bytes.Length)
}
$stamp=Get-Date -Format 'yyyyMMdd_HHmmss_fff'
if(-not(Test-Path (Split-Path $secretFile -Parent))){[IO.Directory]::CreateDirectory((Split-Path $secretFile -Parent))|Out-Null}
if(Test-Path $secretFile){Copy-Item -LiteralPath $secretFile -Destination ($secretFile+'.bak-'+$stamp) -ErrorAction Stop;Write-Host '[MENTES] .NET JSON mentve.'}
if($mode -in @('3','4')){
    if(-not(Test-Path (Split-Path $keyFile -Parent))){throw 'OmegaAI config konyvtar hianyzik. Elobb telepitsd az OmegaAI-t.'}
    if(Test-Path $keyFile){Copy-Item -LiteralPath $keyFile -Destination ($keyFile+'.bak-'+$stamp) -ErrorAction Stop;Write-Host '[MENTES] OmegaAI kulcs mentve.'}
}
if($omega.PSObject.Properties['ApiKey']){$omega.ApiKey=$key}
else{$omega|Add-Member -NotePropertyName ApiKey -NotePropertyValue $key}
if(-not $omega.PSObject.Properties['BaseUrl']){$omega|Add-Member -NotePropertyName BaseUrl -NotePropertyValue 'http://127.0.0.1:8768'}
# Elobb az OmegaAI kulcsot irjuk, csak utana a .NET JSON-t.
$utf8=New-Object Text.UTF8Encoding($false)
if($mode -in @('3','4')){[IO.File]::WriteAllText($keyFile,$key,$utf8)}
$json=$cfg|ConvertTo-Json -Depth 30
[IO.File]::WriteAllText($secretFile,$json+"`r`n",$utf8)
Write-Host '[OK] A ket program ugyanazt az X-Api-Key kulcsot hasznalja.' -ForegroundColor Green
Write-Host ('[HELY] OmegaAI: '+$keyFile)
Write-Host ('[HELY] .NET API: '+$secretFile)
Write-Host '[KOVETKEZO] Inditsd ujra az OmegaAI-t (3/4 eseten), majd a MeetingNotesAPI-t.'
Write-Host '[TESZT] OmegaAI /v1/models, HTML5 Rendszerallapot / Ujraellenorzes.'
Write-Host '[BIZTONSAG] A kulcsot SOHA ne masold a HTML5 js/config.js fajlba.'
