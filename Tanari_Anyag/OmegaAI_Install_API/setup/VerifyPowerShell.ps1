# Windows PowerShell parser smoke check; never changes installation files.
$ErrorActionPreference = 'Stop'
$folder = $PSScriptRoot
$items = @(Get-ChildItem -LiteralPath $folder -Filter '*.ps1' -Recurse -File)
$bad = @()
foreach ($item in $items) {
    $tokens = $null
    $errors = $null
    [void][System.Management.Automation.Language.Parser]::ParseFile($item.FullName, [ref]$tokens, [ref]$errors)
    foreach ($problem in @($errors)) {
        if ($null -ne $problem) {
            $bad += ($item.Name + ':' + $problem.Extent.StartLineNumber + ' ' + $problem.Message)
        }
    }
}
if ($bad.Count -gt 0) {
    foreach ($problem in $bad) { Write-Host ('[HIBA] ' + $problem) -ForegroundColor Red }
    exit 1
}
Write-Host ('[OK] ' + $items.Count + ' PowerShell-fajl szintaktikailag rendben.') -ForegroundColor Green
exit 0
