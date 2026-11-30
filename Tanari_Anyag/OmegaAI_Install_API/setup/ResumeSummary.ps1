# A lemezen mar elkeszult atirat csak Qwen-osszesitojenek folytatasa.
param(
    [Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9]{32}$')][string]$JobId,
    [string]$Owner = 'diagnosztika'
)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
. (Join-Path $PSScriptRoot 'HttpUtf8.ps1')
$Base=if($env:OFFLINEAI_HOME){$env:OFFLINEAI_HOME}else{'C:\OmegaAI'}
$keyPath=Join-Path $Base 'config\api-key.txt'
if(-not(Test-Path -LiteralPath $keyPath)){throw ('Hianyzik az API-kulcs: '+$keyPath)}
$key=[IO.File]::ReadAllText($keyPath,[Text.Encoding]::UTF8).Trim()
$headers=@{'X-Api-Key'=$key; 'X-Owner-Id'='diagnosztika'}
$headers['X-Owner-Id']=$Owner
$server='http://127.0.0.1:8768'
$url=$server+'/v1/jobs/'+$JobId
Assert-OfflineAiResumeEndpoint -BaseUrl $server -Headers $headers
try {
    $current=Invoke-OfflineAiJson -Uri $url -Headers $headers -TimeoutSec 20
} catch {
    if($_.Exception.Message -match '\[HTTP 404\]') {
        $jobDir=Join-Path $Base ('data\jobs\'+$JobId)
        $msg = 'Az eredeti job nem talalhato a FUTO szerver adatai kozott. '
        $msg += 'Keress ra a masik gepen vagy masik OFFLINEAI_HOME mappaban: ' + $jobDir
        throw $msg
    }
    throw
}
Write-Host ('[JOB] '+$current.status+' | '+$current.progress+'% | '+$current.message)
if(-not $current.has_transcript) {
    throw ('Ehhez a jobhoz nincs teljes transzkriptum a szerveren: '+$JobId)
}
if($current.status -in @('queued','running')) {
    Write-Host '[INFO] A job mar sorban all vagy fut. Nem inditunk parhuzamos masolatot.'
} elseif($current.has_summary) {
    # Ha a vegleges file mar letezik, ne kerjunk uj generálást, akkor sem,
    # ha a statusz egy kesobbi technikai hiba miatt failed maradt.
    $out=Join-Path (Join-Path $Base 'data\tests') $JobId
    [IO.Directory]::CreateDirectory($out)|Out-Null
    $summary=Invoke-OfflineAiText -Uri ($url+'/summary') -Headers $headers -TimeoutSec 30
    [IO.File]::WriteAllText((Join-Path $out 'summary.txt'),$summary,[Text.UTF8Encoding]::new($false))
    Write-Host ('[OK] A kesz UTF-8 osszesito visszanyerve: '+(Join-Path $out 'summary.txt')) -ForegroundColor Green
    if($current.status -ne 'completed') { Write-Host '[INFO] Az eredeti job allapota technikailag hibas maradt, de a vegleges osszesito fajl letezik.' }
    return
} else {
    $result=Invoke-OfflineAiJson -Uri ($url+'/resume-summary') -Headers $headers -Method 'POST' -TimeoutSec 40
    Write-Host ('[OK] A Qwen-only folytatas sorba allitva. Elottem: '+$result.jobs_ahead)
}
while($true) {
    $state=Invoke-OfflineAiJson -Uri $url -Headers $headers -TimeoutSec 20
    $done=if($null -ne $state.summary_steps_completed){$state.summary_steps_completed}else{'?'}
    $total=if($null -ne $state.summary_steps_total){$state.summary_steps_total}else{'?'}
    if($state.status -eq 'queued') {
        Write-Host ('[SORBAN] Elotted: '+$state.jobs_ahead+' | '+$state.queue_message)
    } elseif($state.status -eq 'running') {
        Write-Host (('[QWEN] Teljes: {0}% | resz: {1}% | {2} | {3}/{4} lepes') -f $state.progress, $state.stage_percent, $state.stage_detail, $done, $total)
    } else {
        Write-Host ('['+$state.status+'] '+$state.message)
    }
    if($state.status -in @('completed','failed','canceled')){break}
    Start-Sleep -Seconds 5
}
if($state.status -ne 'completed') {
    $msg = 'A Qwen nem fejezte be. ' + $state.message + ' | Folytathato: ' + $state.summary_resume_available
    $msg += ' | Ugyanazzal a job ID-val probald ujra. Az atiratot nem toroljuk.'
    throw $msg
}
$out=Join-Path (Join-Path $Base 'data\tests') $JobId
[IO.Directory]::CreateDirectory($out)|Out-Null
$summary=Invoke-OfflineAiText -Uri ($url+'/summary') -Headers $headers -TimeoutSec 30
[IO.File]::WriteAllText((Join-Path $out 'summary.txt'),$summary,[Text.UTF8Encoding]::new($false))
Write-Host ('[OK] Magyar UTF-8 osszesito: '+(Join-Path $out 'summary.txt')) -ForegroundColor Green
