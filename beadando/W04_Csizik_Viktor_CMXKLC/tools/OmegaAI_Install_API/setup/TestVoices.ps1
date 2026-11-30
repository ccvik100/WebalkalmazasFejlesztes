param([string]$Owner='diagnosztika', [string]$Api='http://127.0.0.1:8768')
$ErrorActionPreference='Stop'
$root=if($env:OFFLINEAI_HOME){$env:OFFLINEAI_HOME}else{'C:\OmegaAI'}
$keyFile=Join-Path $root 'config\api-key.txt'
if(-not(Test-Path $keyFile)){throw ('Hianyzik: '+$keyFile)}
$key=[IO.File]::ReadAllText($keyFile,[Text.Encoding]::UTF8).Trim()
$headers=@{'X-Api-Key'=$key;'X-Owner-Id'=$Owner}
Write-Host 'Egykulcsos hangprofil API teszt. TenantID / X-Tenant-Key NEM szukseges.' -ForegroundColor Cyan
$list=Invoke-RestMethod -Uri ($Api.TrimEnd('/')+'/v1/persons') -Headers $headers -TimeoutSec 15
Write-Host ('[OK] Hangprofilok lekerdezhetok. Szemelyek: '+@($list).Count) -ForegroundColor Green
Write-Host '[FIGYELEM] A diagnosztika owner ID nem a HTML5 felhasznaloi fiok; a teljes webtesztet bejelentkezes utan vegezd.'
