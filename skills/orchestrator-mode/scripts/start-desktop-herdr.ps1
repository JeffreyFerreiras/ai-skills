# Start or reuse the current Desktop thread's local core. Output its binding as JSON.
#Requires -Version 7.0
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$thread = [guid]::Empty
if (!$IsWindows -or [Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64' -or
    $env:CODEX_INTERNAL_ORIGINATOR_OVERRIDE -cne 'Codex Desktop' -or $env:HC_TERMINAL_ID -or
    ![guid]::TryParseExact($env:CODEX_THREAD_ID, 'D', [ref]$thread) -or $thread -eq [guid]::Empty) {
    throw 'Expected a local Windows x64 Codex Desktop thread outside Herdr.'
}

$hc = (Resolve-Path -LiteralPath "$PSScriptRoot/../bin/windows-x64/hc.exe").Path
$session = 'orchestrator-' + $thread.ToString('N')

function Invoke-CoreClient {
    $launch = [Diagnostics.ProcessStartInfo]::new($hc)
    $launch.UseShellExecute = $false
    $launch.CreateNoWindow = $true
    $launch.RedirectStandardOutput = $true
    $launch.RedirectStandardError = $true
    $launch.StandardOutputEncoding = [Text.Encoding]::UTF8
    $launch.StandardErrorEncoding = [Text.Encoding]::UTF8
    $launch.Environment['HC_SESSION'] = $session
    $null = $launch.Environment.Remove('HC_SOCKET')
    foreach ($argument in $args) { $launch.ArgumentList.Add($argument) }

    $client = [Diagnostics.Process]::Start($launch)
    try {
        $stdout = $client.StandardOutput.ReadToEndAsync()
        $stderr = $client.StandardError.ReadToEndAsync()
        if (!$client.WaitForExit(10000)) {
            $client.Kill()
            throw 'Herdr startup check timed out. Core state is unknown.'
        }
        if (![Threading.Tasks.Task]::WaitAll(@($stdout, $stderr), 1000)) {
            throw 'Herdr startup check did not close its output streams.'
        }
        if ($client.ExitCode -ne 0) { throw "Herdr startup check failed. $($stderr.Result.Trim())" }
        $stdout.Result | ConvertFrom-Json
    } finally {
        $client.Dispose()
    }
}

# A normal local command wakes a stopped core using its platform defaults.
$null = Invoke-CoreClient ls --json
$status = Invoke-CoreClient server --json status
if (!$status.core.id) { throw 'Herdr did not report a core identity.' }
[pscustomobject]@{ hc = $hc; session = $session; core_id = $status.core.id; thread = $thread.ToString('D') } |
    ConvertTo-Json -Compress
