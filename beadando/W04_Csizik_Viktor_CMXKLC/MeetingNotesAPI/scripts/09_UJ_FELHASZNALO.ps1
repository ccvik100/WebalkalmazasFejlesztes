# MeetingNotes API - biztonsagos helyi SQLite felhasznalo letrehozas.
# Nem kuld jelszot HTTP-n; a Microsoft Identity jelszo-hash-t hasznal.
param([string]$ApiDirectory = "")
$ErrorActionPreference = 'Stop'
if (-not $ApiDirectory) { $ApiDirectory = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path }
$ApiDirectory = (Resolve-Path $ApiDirectory).Path
Write-Host '[GDE MeetingNotes] SQLite felhasznalo letrehozasa' -ForegroundColor Cyan
$email = (Read-Host 'E-mail cim').Trim()
try { $parsedEmail = [System.Net.Mail.MailAddress]::new($email) }
catch { throw 'Ervenytelen e-mail cim.' }
if ($parsedEmail.Address -cne $email -or $email.Length -gt 254 -or $email.Contains("`r") -or $email.Contains("`n")) {
    throw 'Ervenytelen e-mail cim.'
}
$secure = Read-Host 'Jelszo (min. 10 karakter, kis- es nagybetu, szam es specialis jel)' -AsSecureString
$confirm = Read-Host 'Jelszo ismet' -AsSecureString
$bstr1 = [IntPtr]::Zero
$bstr2 = [IntPtr]::Zero
$password = $null
$repeated = $null
try {
    $bstr1 = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    $bstr2 = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($confirm)
    $password = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr1)
    $repeated = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr2)
    if (-not $password -or $password -cne $repeated) { throw 'Hianyzik a jelszo, vagy a ket jelszo nem egyezik.' }

    # Titok nem jelenik meg a parancssori argumentumok kozott.
    $env:MEETINGNOTES_NEW_USER_EMAIL = $email
    $env:MEETINGNOTES_NEW_USER_PASSWORD = $password
    Push-Location $ApiDirectory
    try {
        # Publikalt API: kozvetlen DLL inditas, nincs fordítás es nincs EXE feluliras.
        # Forrasprojekt: teljesen elkulonitett, ideiglenes .NET 10 publish.
        # A munkakonyvtar mindket esetben az API valodi gyokere marad, igy a
        # private/meetingnotes-auth.sqlite es a konfiguracio ugyanott marad.
        $tempRoot = $null
        try {
            if (Test-Path -LiteralPath '.\MeetingNotesAPI.dll' -PathType Leaf) {
                Write-Host '[INFO] Publikalt DLL futtatasa ujraforditas nelkul.' -ForegroundColor Cyan
                & dotnet '.\MeetingNotesAPI.dll' --create-user
            } elseif (Test-Path -LiteralPath '.\MeetingNotesAPI.exe' -PathType Leaf) {
                Write-Host '[INFO] Publikalt EXE futtatasa ujraforditas nelkul.' -ForegroundColor Cyan
                & '.\MeetingNotesAPI.exe' --create-user
            } elseif (Test-Path -LiteralPath '.\MeetingNotesAPI.csproj' -PathType Leaf) {
                if (-not (Get-Command dotnet -ErrorAction SilentlyContinue)) {
                    throw 'A forrasbol torteno futtatashoz .NET 10 SDK szukseges.'
                }
                # A forrasprojektben meglevo obj/*.cs generalt assembly fajlok a
                # masik BaseIntermediateOutputPath mellett duplan fordultak, ami
                # CS0579 (Duplicate AssemblyAttribute) hibat okozott.
                # A teljes projektet tiszta, ideiglenes forraskonyvtarba masoljuk.
                # Nem masolunk private/, bin/, obj/, publish/ mappakat.
                # Ezzel az uj felhasznalo futó API mellett is letrehozhato.
                $tempRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("MeetingNotes_CreateUser_" + [Guid]::NewGuid().ToString('N'))
                $tempSource = Join-Path $tempRoot 'source'
                $tempPublished = Join-Path $tempRoot 'publish'
                [void](New-Item -ItemType Directory -Path $tempSource -Force)
                Write-Host '[INFO] Tiszta ideiglenes projektmasolat (a futo API nem lesz leallitva).' -ForegroundColor Cyan

                # Robocopy: 0..7 = siker, 8 vagy nagyobb = masolasi hiba.
                & robocopy.exe $ApiDirectory $tempSource /E /XJ /R:1 /W:1 /NP /NFL /NDL /NJH /NJS `
                    /XD 'bin' 'obj' 'publish' 'private' '.git' '.vs' 'TestResults'
                $copyExit = $LASTEXITCODE
                if ($copyExit -ge 8) {
                    throw "Nem sikerult az ideiglenes projektmasolat (robocopy hibakod: $copyExit)."
                }
                $tempProject = Join-Path $tempSource 'MeetingNotesAPI.csproj'
                if (-not (Test-Path -LiteralPath $tempProject -PathType Leaf)) {
                    throw 'Az ideiglenes projektmasolatbol hianyzik a MeetingNotesAPI.csproj.'
                }
                Write-Host '[INFO] Elkulonitett .NET 10 publish.' -ForegroundColor Cyan
                & dotnet publish $tempProject --configuration Release --output $tempPublished --no-self-contained --nologo `
                    '-p:UseAppHost=false'
                $buildExit = $LASTEXITCODE
                if ($buildExit -ne 0) {
                    throw "Az elkulonitett .NET publish sikertelen (hibakod: $buildExit). A fiok nem jott letre."
                }
                $cliDll = Join-Path $tempPublished 'MeetingNotesAPI.dll'
                if (-not (Test-Path -LiteralPath $cliDll -PathType Leaf)) {
                    throw 'A build lefutott, de a MeetingNotesAPI.dll nem talalhato az ideiglenes publish mappaban.'
                }
                # Az eredeti API-gyokeret explicit content root-kent adjuk at:
                # igy az eredeti private/ SQLite adatbazist es kulcsokat hasznalja.
                & dotnet $cliDll --create-user --contentRoot $ApiDirectory
            } else {
                throw 'MeetingNotesAPI.dll, .exe vagy .csproj nem talalhato az API gyokerben.'
            }
            $retCode = $LASTEXITCODE
            if ($retCode -ne 0) { throw "Felhasznalo letrehozasa sikertelen (hibakod: $retCode)." }
        } finally {
            if ($tempRoot -and (Test-Path -LiteralPath $tempRoot)) {
                Remove-Item -LiteralPath $tempRoot -Recurse -Force -ErrorAction SilentlyContinue
            }
        }
    } finally { Pop-Location }
} finally {
    Remove-Item Env:MEETINGNOTES_NEW_USER_EMAIL -ErrorAction SilentlyContinue
    Remove-Item Env:MEETINGNOTES_NEW_USER_PASSWORD -ErrorAction SilentlyContinue
    if ($bstr1 -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr1) }
    if ($bstr2 -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr2) }
    $password = $null
    $repeated = $null
    $secure = $null
    $confirm = $null
}
Write-Host '[OK] A fiok letrejott, HTML5 belepes lehetseges.' -ForegroundColor Green
