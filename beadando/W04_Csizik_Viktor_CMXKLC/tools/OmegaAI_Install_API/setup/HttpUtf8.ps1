# Windows PowerShell 5.1 alatt az Invoke-RestMethod gyakran Latin-1-kent
# ertelmezi a FastAPI application/json valaszat, ha nincs charset.
# Az atvitt valasz BAJTJAIT mindig UTF-8-kent dekodoljuk.
function Invoke-OfflineAiText {
    param(
        [Parameter(Mandatory=$true)][string]$Uri,
        [hashtable]$Headers=@{},
        [ValidateSet('GET','POST','PUT','DELETE')][string]$Method='GET',
        [int]$TimeoutSec=30
    )
    $url=[Uri]$Uri
    if ($url.Scheme -ne 'http' -or $url.Host -notin @('127.0.0.1','localhost')) {
        throw 'Biztonsagi hiba: az OmegaAI teszt csak a helyi gephez kapcsolodhat.'
    }
    Add-Type -AssemblyName System.Net.Http
    $handler=New-Object System.Net.Http.HttpClientHandler
    $handler.UseProxy=$false
    $client=[System.Net.Http.HttpClient]::new($handler)
    $client.Timeout=[TimeSpan]::FromSeconds($TimeoutSec)
    $request=[System.Net.Http.HttpRequestMessage]::new([System.Net.Http.HttpMethod]::new($Method),$url)
    try {
        foreach ($name in $Headers.Keys) {
            [void]$request.Headers.TryAddWithoutValidation([string]$name,[string]$Headers[$name])
        }
        if ($Method -eq 'POST' -or $Method -eq 'PUT') {
            $request.Content=[System.Net.Http.ByteArrayContent]::new([byte[]]@())
        }
        $response=$client.SendAsync($request).GetAwaiter().GetResult()
        try {
            $bytes=$response.Content.ReadAsByteArrayAsync().GetAwaiter().GetResult()
            $body=([Text.UTF8Encoding]::new($false,$true)).GetString($bytes)
            if (-not $response.IsSuccessStatusCode) {
                $errorText=$body
                try {
                    $parsed=ConvertFrom-Json -InputObject $body -ErrorAction Stop
                    if ($parsed.detail) { $errorText=[string]$parsed.detail }
                } catch { }
                throw ('[HTTP '+[int]$response.StatusCode+'] '+$Method+' '+$url.AbsolutePath+' : '+$errorText)
            }
            return $body
        } finally { $response.Dispose() }
    } finally {
        $request.Dispose(); $client.Dispose(); $handler.Dispose()
    }
}
function Invoke-OfflineAiJson {
    param(
        [Parameter(Mandatory=$true)][string]$Uri,
        [hashtable]$Headers=@{},
        [ValidateSet('GET','POST','PUT','DELETE')][string]$Method='GET',
        [int]$TimeoutSec=30
    )
    $body=Invoke-OfflineAiText -Uri $Uri -Headers $Headers -Method $Method -TimeoutSec $TimeoutSec
    if (-not $body) { return $null }
    return ConvertFrom-Json -InputObject $body
}
function Assert-OfflineAiResumeEndpoint {
    param([string]$BaseUrl,[hashtable]$Headers)
    $live=Invoke-OfflineAiJson -Uri ($BaseUrl+'/health/live') -TimeoutSec 15
    Write-Host ('[API] A valoban futo OmegaAI verzio: '+$live.version)
    if ($live.version -ne '1.7.4-rc2') {
        $msg = 'NEM a v1.7.4-rc2 fut a 8768-as porton (futo: ' + $live.version + '). '
        $msg += 'Allitsd le a szervert Ctrl+C-vel, futtasd a GYORS_FRISSITES.bat fajlt, '
        $msg += 'majd az uj C:\OmegaAI\INDITAS_QWEN_8B.bat vagy _4B.bat inditot!'
        throw $msg
    }
    $schema=Invoke-OfflineAiJson -Uri ($BaseUrl+'/openapi.json') -TimeoutSec 20
    $routes=@($schema.paths.PSObject.Properties.Name)
    if ($routes -notcontains '/v1/jobs/{job_id}/resume-summary') {
        throw 'A tenylegesen futo API-ban hianyzik a resume-summary endpoint. Ellenorizd a telepitest es az inditast.'
    }
    Write-Host '[OK] Az eredeti munkat folytato API-vegpont elerheto.' -ForegroundColor Green
}
