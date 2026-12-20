#Requires -Version 7.3
# Exercise the actual Desktop launcher from a relocated, standalone Core bundle.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
if (!$IsWindows -or [Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64') {
    throw 'This test requires Windows x64.'
}

function Invoke-TestCore {
    $json = & $hc @args
    if ($LASTEXITCODE -ne 0) { throw "Core command failed: $args" }
    $json | ConvertFrom-Json
}

$source = Split-Path $PSScriptRoot
foreach ($file in 'hc.exe', 'conpty/conpty.dll', 'conpty/x64/OpenConsole.exe') {
    if (!(Test-Path -LiteralPath "$source/bin/windows-x64/$file" -PathType Leaf)) {
        throw "Missing bundled runtime file: $file"
    }
}
$thread = [guid]::NewGuid()
$job = $thread.ToString('N')
$session = "orchestrator-$job"
$scratch = [IO.Directory]::CreateTempSubdirectory("Herdr test $job ").FullName
$bundle = Join-Path $scratch 'bin/windows-x64'
$hc = Join-Path $bundle 'hc.exe'
$launcher = Join-Path $scratch 'scripts/start-desktop-herdr.ps1'
$environment = @{
    PATH = "$env:SystemRoot\System32;$env:SystemRoot"
    XDG_CONFIG_HOME = "$scratch/config"
    XDG_STATE_HOME = "$scratch/state"
    XDG_DATA_HOME = "$scratch/data"
    CODEX_INTERNAL_ORIGINATOR_OVERRIDE = 'Codex Desktop'
    CODEX_THREAD_ID = $thread.ToString('D')
    HC_SESSION = $session
    HC_SOCKET = $null
    HC_TERMINAL_ID = $null
}
$saved = @{}
$started = $false
$release = $null
try {
    $null = New-Item -Type Directory -Path "$scratch/bin", "$scratch/scripts"
    Copy-Item -LiteralPath "$source/bin/windows-x64" -Destination $bundle -Recurse
    Copy-Item -LiteralPath "$source/scripts/start-desktop-herdr.ps1" -Destination $launcher
    foreach ($name in $environment.Keys) {
        $saved[$name] = [Environment]::GetEnvironmentVariable($name)
        [Environment]::SetEnvironmentVariable($name, $environment[$name])
    }
    if (Get-Command hc, herdr-core, herdr, herdr-app -CommandType Application -ErrorAction SilentlyContinue) {
        throw 'Herdr is still discoverable through PATH.'
    }
    $started = $true
    $binding = & $launcher | ConvertFrom-Json
    $server = Invoke-TestCore server --json status
    $core = Get-Process -Id $server.pid
    if ($binding.thread -cne $env:CODEX_THREAD_ID -or $binding.session -cne $session -or
        $binding.hc -ne $hc -or $core.Path -ne $hc -or !$binding.core_id -or
        $server.core.id -cne $binding.core_id -or $server.live -ne 0) {
        throw 'Launcher did not bind to the isolated copy of Core.'
    }
    $again = & $launcher | ConvertFrom-Json
    if ($again.core_id -cne $binding.core_id -or (Invoke-TestCore server --json status).pid -ne $core.Id) {
        throw 'The second launch did not reuse the test core.'
    }

    # Keep the terminal alive for module inspection, even on a slow machine.
    $release = [Threading.EventWaitHandle]::new($false, 'ManualReset', "Local\$session")
    $worker = @'
$ErrorActionPreference = 'Stop'
# Windows can refresh PATH for a new terminal. Restrict it again here.
$env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
if (Get-Command hc, herdr-core, herdr, herdr-app -CommandType Application -ErrorAction SilentlyContinue) { exit 2 }
$gate = [Threading.EventWaitHandle]::OpenExisting("Local\$env:HC_SESSION")
if (!$gate.WaitOne(15000)) { exit 3 }
"CORE_OK $env:HC_TERMINAL_ID"
'@
    $launch = Invoke-TestCore run --json --bg --no-parent --no-notify --label "job=$job" --cwd $scratch -- `
        "$PSHOME/pwsh.exe" -NoProfile -NonInteractive -Command $worker
    $address = $launch.address
    if ($address -cnotmatch '^t[a-z0-9]+$') { throw 'Missing worker address.' }
    $terminal = Invoke-TestCore get --json $address
    if ($terminal.labels.job -cne $job -or !$terminal.created_ms -or $terminal.cwd -ne $scratch) {
        throw 'Unexpected worker identity.'
    }
    $holder = Get-Process -Id (Invoke-TestCore server --json status).holder.pid
    $console = Get-CimInstance Win32_Process -OperationTimeoutSec 8 -Filter "Name='OpenConsole.exe' AND ParentProcessId=$($holder.Id)"
    if ($holder.Path -ne $hc -or $holder.Modules.FileName -notcontains "$bundle\conpty\conpty.dll" -or
        $console.ExecutablePath -ne "$bundle\conpty\x64\OpenConsole.exe") {
        throw 'The terminal did not load the relocated ConPTY runtime.'
    }
    $null = $release.Set()
    $wait = Invoke-TestCore wait --json --timeout 12 $address
    $finished = Invoke-TestCore get --json $address
    if (!$wait.ended -or $finished.state -ne 'finished' -or $finished.exit_code -ne 0 -or
        $finished.labels.job -cne $job -or $finished.created_ms -ne $terminal.created_ms) {
        throw 'Test worker did not finish successfully.'
    }
    $report = Invoke-TestCore read --json $address
    if (!$report.complete -or $report.text.Trim() -cne "CORE_OK $address") {
        throw "Unexpected worker report: $($report.text.Trim())"
    }
    $null = Invoke-TestCore rm --json $address
    if ((Invoke-TestCore ls --json --all).terminals.Count) { throw 'Test terminal remains.' }
} finally {
    try {
        # Never stop a server unless its executable is our unique temporary copy.
        if ($started) {
            $status = & $hc server --json status 2>$null | ConvertFrom-Json
            if ($LASTEXITCODE -eq 0) {
                $owned = Get-Process -Id $status.pid
                if ($owned.Path -ne $hc -or $env:HC_SESSION -cne $session) {
                    throw 'Refusing to stop an unrelated core.'
                }
                $stop = Invoke-TestCore server --json stop
                if (!$stop.stopped -or !$owned.WaitForExit(5000)) { throw 'Test core did not stop.' }
            }
        }
        if ((Resolve-Path -LiteralPath $scratch).Path -ne $scratch -or
            (Split-Path $scratch -Leaf) -notlike "Herdr test $job *") { throw 'Unexpected test directory.' }
        Remove-Item -LiteralPath $scratch -Recurse -Force
    } finally {
        if ($release) { $release.Dispose() }
        foreach ($name in $saved.Keys) { [Environment]::SetEnvironmentVariable($name, $saved[$name]) }
    }
}
"PASS: relocated Core $($server.version), reuse, bundled ConPTY, worker reply and cleanup."
