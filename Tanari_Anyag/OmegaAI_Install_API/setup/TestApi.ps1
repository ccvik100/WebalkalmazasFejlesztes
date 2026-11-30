param(
    [ValidateSet('QWEN','AUDIO','DIARIZE')][string]$Mode='QWEN',
    [string]$AudioFile='',
    [string]$BaseUrl='http://127.0.0.1:8768'
)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding($false)
. (Join-Path $PSScriptRoot 'HttpUtf8.ps1')
$Base=if($env:OFFLINEAI_HOME){$env:OFFLINEAI_HOME}else{'C:\OmegaAI'}
$keyFile=Join-Path $Base 'config\api-key.txt'
if(-not(Test-Path $keyFile)){throw "Nincs API kulcs: $keyFile"}
$key=[IO.File]::ReadAllText($keyFile).Trim()
if($key.Length -lt 40){throw 'Az API kulcs tul rovid; ujratelepites elott javitsd.'}
$headers=@{'X-Api-Key'=$key; 'X-Owner-Id'='diagnosztika'}
if($BaseUrl -notmatch '^http://127\.0\.0\.1:\d+$'){
    throw 'A lokalis teszt csak a sajat gep 127.0.0.1 cimet fogadja el. Kulso HTTP-t ne hasznalj.'
}
$live=Invoke-OfflineAiJson -Uri "$BaseUrl/health/live" -TimeoutSec 15
Write-Host ('[API] A futo verzio: '+$live.version)
if($live.version -ne '1.7.4-rc2'){Write-Host '[FIGYELEM] Nem a v1.7.4-rc2 fut; ellenorizd a frissitest es ujrainditast!' -ForegroundColor Yellow}
$ready=Invoke-OfflineAiJson -Uri "$BaseUrl/v1/health/ready" -Headers $headers -TimeoutSec 20
Write-Host ('[OK] Szolgaltatas: '+$ready.service+' | Qwen='+$ready.qwen_available+' | Whisper='+$ready.whisper_files+' | Pyannote='+$ready.pyannote_files)
if($Mode -eq 'QWEN'){
    $body=@{prompt='Valaszolj magyarul pontosan egy mondatban: milyen feladata van az API-nak?'}|ConvertTo-Json
    # A teljes JSON valaszt sajat UTF-8 dekodolassal olvassuk. Windows PS 5.1
    # Invoke-RestMethod alatt a FastAPI charset nelkuli JSON-ja elromolhat.
    Add-Type -AssemblyName System.Net.Http
    $handler=New-Object System.Net.Http.HttpClientHandler
    $handler.UseProxy=$false
    $client=[System.Net.Http.HttpClient]::new($handler)
    $client.Timeout=[TimeSpan]::FromSeconds(900)
    $payload=[System.Net.Http.ByteArrayContent]::new([Text.Encoding]::UTF8.GetBytes($body))
    $payload.Headers.ContentType=[System.Net.Http.Headers.MediaTypeHeaderValue]::Parse('application/json; charset=utf-8')
    $client.DefaultRequestHeaders.TryAddWithoutValidation('X-Api-Key',$key)|Out-Null
    $client.DefaultRequestHeaders.TryAddWithoutValidation('X-Owner-Id','diagnosztika')|Out-Null
    try {
        $response=$client.PostAsync("$BaseUrl/v1/chat",$payload).GetAwaiter().GetResult()
        try {
            $raw=([Text.UTF8Encoding]::new($false,$true)).GetString($response.Content.ReadAsByteArrayAsync().GetAwaiter().GetResult())
            if(-not $response.IsSuccessStatusCode){throw ('Qwen HTTP '+[int]$response.StatusCode+': '+$raw)}
            $result=ConvertFrom-Json -InputObject $raw
        } finally { $response.Dispose() }
    } finally { $payload.Dispose(); $client.Dispose(); $handler.Dispose() }
    Write-Host ('[QWEN] '+$result.answer)
    exit 0
}
if(-not $AudioFile){throw 'Hianyzo MP3/WAV path. Pelda: 05_TEST_MP3.bat "C:\Hangok\teszt.mp3"'}
$AudioFile=(Resolve-Path -LiteralPath $AudioFile).ProviderPath
Add-Type -AssemblyName System.Net.Http
$client=New-Object System.Net.Http.HttpClient
$client.Timeout=[TimeSpan]::FromMinutes(15)
$client.DefaultRequestHeaders.TryAddWithoutValidation('X-Api-Key',$key)|Out-Null
    $client.DefaultRequestHeaders.TryAddWithoutValidation('X-Owner-Id','diagnosztika')|Out-Null
$stream=$null;$multipart=$null
try {
    $multipart=New-Object System.Net.Http.MultipartFormDataContent
    $stream=[IO.File]::OpenRead($AudioFile)
    $fileContent=[System.Net.Http.StreamContent]::new($stream)
    $fileContent.Headers.ContentType=[System.Net.Http.Headers.MediaTypeHeaderValue]::Parse('application/octet-stream')
    $multipart.Add($fileContent,'audio',[IO.Path]::GetFileName($AudioFile))
    $multipart.Add(([System.Net.Http.StringContent]::new('OfflineAI teszt')),'title')
    $multipart.Add(([System.Net.Http.StringContent]::new([DateTimeOffset]::Now.ToString('o'))),'started_at')
    $multipart.Add(([System.Net.Http.StringContent]::new($(if($Mode -eq 'DIARIZE'){'true'}else{'false'}))),'diarize')
    $multipart.Add(([System.Net.Http.StringContent]::new('true')),'summarize')
    $response=$client.PostAsync("$BaseUrl/v1/audio/jobs",$multipart).GetAwaiter().GetResult()
    $json=$response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
    if(-not $response.IsSuccessStatusCode){throw ('Audio POST sikertelen: '+$response.StatusCode+' '+$json)}
    $job=$json|ConvertFrom-Json
    Write-Host ('[OK] Hangfelvetel feltoltve, job id='+$job.id)
} finally {if($multipart){$multipart.Dispose()};if($stream){$stream.Dispose()};$client.Dispose()}
$deadline=(Get-Date).AddMinutes(240)
while((Get-Date) -lt $deadline){
    Start-Sleep -Seconds 5
    $state=Invoke-OfflineAiJson -Uri "$BaseUrl/v1/jobs/$($job.id)" -Headers $headers -TimeoutSec 15
    if($state.status -eq 'queued'){
        # A jobs_ahead beleszamolja az eppen futo AI-munkat is.
        # Ez az ertek kerul majd a webes es mobilos sorpozicio-kijelzesre.
        $ahead=if($null -ne $state.jobs_ahead){$state.jobs_ahead}else{'ismeretlen'}
        Write-Host ('[SORBAN] '+$ahead+' feldolgozas van elotted | varakozo sorszam: '+$state.queue_position+' | '+$state.queue_message)
    } elseif($state.status -eq 'running'){
        $stepPercent=if($null -ne $state.stage_percent){('{0:N1}%' -f [double]$state.stage_percent)}else{'nem merheto'}
        Write-Host ('[FUT] '+$state.progress+'% sulyozott | '+$state.stage+' '+$stepPercent+' | '+$state.message+' | hangido: '+$state.completed_seconds+'/'+$state.total_seconds+' mp | chunk '+$state.chunks_completed+'/'+$state.chunks_total+' | belso lepes '+$state.stage_units_completed+'/'+$state.stage_units_total+' | CPU/GPU: '+$state.device+' | eltelt '+$state.elapsed_sec+' mp')
    } else {
        Write-Host ('['+$state.status+'] '+$state.progress+'% | '+$state.stage+' | '+$state.message)
    }
    if($state.waiting_for_model){Write-Host '[FIGYELEM] A feldolgozo egy ideje nem kozolt uj elorehaladast; figyeld az idokorlatot.' -ForegroundColor Yellow}
    if($state.status -in @('completed','failed','canceled')){break}
}
if($state.status -ne 'completed'){throw ('Feldolgozas nem keszult el: '+$state.status+' - '+$state.message)}
$out=Join-Path $Base ('data\tests\'+$job.id)
New-Item -ItemType Directory -Path $out -Force|Out-Null
$trans=Invoke-OfflineAiText -Uri "$BaseUrl/v1/jobs/$($job.id)/transcript" -Headers $headers
[IO.File]::WriteAllText((Join-Path $out 'transcript.txt'),$trans,(New-Object Text.UTF8Encoding($false)))
$sum=Invoke-OfflineAiText -Uri "$BaseUrl/v1/jobs/$($job.id)/summary" -Headers $headers
[IO.File]::WriteAllText((Join-Path $out 'summary.txt'),$sum,(New-Object Text.UTF8Encoding($false)))
Write-Host ('[OK] Atirat es osszesito: '+$out)
if($Mode -eq 'DIARIZE'){
    $segments = Invoke-OfflineAiJson -Uri "$BaseUrl/v1/jobs/$($job.id)/segments" -Headers $headers -TimeoutSec 30
    if($null -eq $segments){throw 'Diarizacio: a szakaszok endpoint ures vagy nem erheto el.'}
    $segmentsJson = ConvertTo-Json -InputObject @($segments) -Depth 15
    [IO.File]::WriteAllText((Join-Path $out 'segments.json'),$segmentsJson,(New-Object Text.UTF8Encoding($false)))
    Write-Host ('[OK] Beszeloszakaszok: '+(Join-Path $out 'segments.json'))
    Write-Host '[FIGYELEM] A beszeloazonositoket a felvett hanggal kezzel is ellenorizni kell.'
}

