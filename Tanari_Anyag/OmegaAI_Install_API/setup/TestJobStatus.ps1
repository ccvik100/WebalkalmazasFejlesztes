param([Parameter(Mandatory=$true)][ValidatePattern('^[a-f0-9]{32}$')][string]$Id)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
. (Join-Path $PSScriptRoot 'HttpUtf8.ps1')
$Base=if($env:OFFLINEAI_HOME){$env:OFFLINEAI_HOME}else{'C:\OmegaAI'}
$key=([IO.File]::ReadAllText((Join-Path $Base 'config\api-key.txt'),[Text.Encoding]::UTF8)).Trim()
$h=@{'X-Api-Key'=$key; 'X-Owner-Id'='diagnosztika'}
$server='http://127.0.0.1:8768'
$live=Invoke-OfflineAiJson -Uri ($server+'/health/live') -TimeoutSec 15
Write-Host ('[API] Futo verzio: '+$live.version)
$u=$server+'/v1/jobs/'+$Id
while($true){
    $j=Invoke-OfflineAiJson -Uri $u -Headers $h -TimeoutSec 20
    $done=if($null -ne $j.summary_steps_completed){$j.summary_steps_completed}else{'?'}
    $total=if($null -ne $j.summary_steps_total){$j.summary_steps_total}else{'?'}
    if($j.status -eq 'queued'){
        Write-Host ('[SORBAN] Elotted: '+$j.jobs_ahead+' | '+$j.queue_message)
    } elseif($j.status -eq 'running'){
        Write-Host (('[FUT] Teljes: {0}% | {1} | resz: {2}% | {3} | osszesito: {4}/{5} | eltelt: {6} mp | CPU/GPU: {7}') -f $j.progress, $j.stage, $j.stage_percent, $j.stage_detail, $done, $total, $j.elapsed_sec, $j.device)
    } else {
        Write-Host ('['+$j.status+'] '+$j.progress+'% | '+$j.stage+' | '+$j.message)
    }
    if($j.status -in @('completed','failed','canceled')){
        Write-Host (('[ADATOK] Atirat: {0} | Osszesito: {1} | Qwen folytathato: {2}') -f $j.has_transcript, $j.has_summary, $j.summary_resume_available)
        if($j.summary_resume_available){Write-Host '[KOVETKEZO] Az ESZKOZOK menu 7. pontjaval a Qwen folytathato.'}
        break
    }
    Start-Sleep -Seconds 5
}
