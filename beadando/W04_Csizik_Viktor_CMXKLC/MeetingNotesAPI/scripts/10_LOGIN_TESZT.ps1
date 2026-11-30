# Windows PowerShell 5.1 + HTTP API smoke test.
# A bejelentkezes jelszava nem kerul fajlba vagy URL-be.
param([string]$ApiBase = 'http://localhost:5200')
$ErrorActionPreference = 'Stop'
$inputUrl = Read-Host "API alapcim [$ApiBase]"
if ($inputUrl) { $ApiBase = $inputUrl.Trim() }
$ApiBase = $ApiBase.TrimEnd('/')
if ($ApiBase -notmatch '^https?://') { throw 'Csak http vagy https API cim adhato meg.' }
$email = (Read-Host 'E-mail cim').Trim()
$secure = Read-Host 'Jelszo' -AsSecureString
$bstr = [IntPtr]::Zero
$password = $null
try {
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    $password = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    $session = New-Object Microsoft.PowerShell.Commands.WebRequestSession
    $live = Invoke-RestMethod -Uri "$ApiBase/api/health/live" -Method Get -WebSession $session -TimeoutSec 20
    Write-Host '[OK] API eletjel.' -ForegroundColor Green
    $csrf = Invoke-RestMethod -Uri "$ApiBase/api/auth/csrf" -Method Get -WebSession $session -TimeoutSec 20
    if ([string]::IsNullOrEmpty($csrf.csrfToken)) { throw 'Hianyzik a CSRF-token.' }
    $payload = @{ email = $email; password = $password } | ConvertTo-Json -Compress
    $res = Invoke-RestMethod -Uri "$ApiBase/api/auth/login" -Method Post -WebSession $session -Headers @{ 'X-CSRF-TOKEN' = $csrf.csrfToken } -ContentType 'application/json; charset=utf-8' -Body ([System.Text.Encoding]::UTF8.GetBytes($payload)) -TimeoutSec 20
    if (-not $res.authenticated) { throw 'A bejelentkezes nem adott hitelesitett allapotot.' }
    $me = Invoke-RestMethod -Uri "$ApiBase/api/auth/me" -Method Get -WebSession $session -TimeoutSec 20
    if (-not $me.authenticated -or $me.email -ne $email) { throw 'A belepes nem maradt ervenyes a /me vegpontig.' }
    Write-Host "[OK] Belepes sikeres: $($me.email)" -ForegroundColor Green
} catch {
    Write-Host ("[HIBA] " + $_.Exception.Message) -ForegroundColor Red
    exit 1
} finally {
    if ($bstr -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
    $password = $null
    $secure = $null
}
