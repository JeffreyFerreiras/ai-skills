# Run from the target workspace in PowerShell 7 on Windows x64.
[CmdletBinding()]
param([switch]$Detach)

$ErrorActionPreference = 'Stop'
if (-not $IsWindows -or [Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64') {
    throw 'The bundled Herdr Core requires PowerShell 7 on Windows x64.'
}
$hc = (Resolve-Path "$PSScriptRoot/../bin/windows-x64/hc.exe").Path
Get-Command codex -CommandType Application,ExternalScript -ErrorAction Stop | Out-Null
$lead = & $hc run --json --bg --cwd $PWD.Path -- pwsh -NoProfile -Command 'codex --no-daemon' |
    ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$lead.address) {
    throw "Herdr could not start Codex. $($lead.error.message)"
}
if ($Detach) {
    return $lead.address
}
Write-Host "Lead terminal $($lead.address). Reattach with & '$hc' attach $($lead.address)"
& $hc attach $lead.address
if ($LASTEXITCODE -ne 0) { throw "Could not attach to $($lead.address)." }
