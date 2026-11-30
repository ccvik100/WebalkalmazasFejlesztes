# Csak kifejezett adminisztratori, interaktiv valasztasra torol. Nem indithato automatikusan a telepitovel.
$ErrorActionPreference='Stop'
$root=if($env:OFFLINEAI_HOME){$env:OFFLINEAI_HOME}else{'C:\OmegaAI'}
$root=[IO.Path]::GetFullPath($root).TrimEnd('\')
$expected=Join-Path $root 'app\offlineai\main.py'
if(-not(Test-Path -LiteralPath $expected -PathType Leaf)){throw ('Nem talalhato OmegaAI ezen az utvonalon: '+$root)}
$client=New-Object Net.Sockets.TcpClient
try {
    $result=$client.BeginConnect('127.0.0.1',8768,$null,$null)
    $up=$result.AsyncWaitHandle.WaitOne(650)
    if($up){try{$client.EndConnect($result);throw 'Az OmegaAI meg fut a 8768-as porton. Elobb allitsd le a tisztitas elott!'}catch [System.Net.Sockets.SocketException] {}}
} finally {$client.Dispose()}
Write-Host ('OmegaAI: '+$root)
Write-Host '1: Csak automatikus tesztkimenetek (data\tests)'
Write-Host '2: Regi feltoltesek es tesztek (data\jobs + data\tests)'
Write-Host '3: Regi tenant adattar (data\tenants) – nem resze az uj verzioknak'
Write-Host '4: MINDEN feldolgozasi es hangprofil adat (jobs + tests + profiles + tenants) – VESZELYES'
Write-Host '0: Megse'
$choice=(Read-Host 'Valasztas').Trim()
$relatives=switch($choice) {
    '1' {@('data\tests')}
    '2' {@('data\jobs','data\tests')}
    '3' {@('data\tenants')}
    '4' {@('data\jobs','data\tests','data\profiles','data\tenants')}
    '0' {return}
    default {throw 'Ismeretlen valasztas.'}
}
Write-Host ('Kivalasztott mappak: '+($relatives -join ', ')) -ForegroundColor Yellow
Write-Host 'A torles NEM vonhato vissza. Nem erinti: config, models, tools, .venv.'
$confirmation=if($choice -eq '4'){'MINDENT_TORLOK'}else{'TORLOM'}
if((Read-Host ('Ird be pontosan: '+$confirmation)) -cne $confirmation){throw 'A torles megszakitva.'}
foreach($rel in $relatives){
    $p=Join-Path $root $rel
    if(-not(Test-Path -LiteralPath $p)){continue}
    $full=[IO.Path]::GetFullPath($p)
    if(-not $full.StartsWith(($root+'\'),[StringComparison]::OrdinalIgnoreCase)){throw 'Ervenytelen konyvtarutvonal.'}
    if((Get-Item -LiteralPath $p -Force).Attributes -band [IO.FileAttributes]::ReparsePoint){throw ('Szimbolikus hivatkozas, nem toroljuk: '+$p)}
    foreach($child in Get-ChildItem -LiteralPath $p -Force){
        Remove-Item -LiteralPath $child.FullName -Force -Recurse -ErrorAction Stop
    }
    Write-Host ('[OK] Ures: '+$p) -ForegroundColor Green
}
Write-Host '[KESZ] Konfig es modellek megmaradtak. A kovetkezo inditas uj munkatarat epit.' -ForegroundColor Green
