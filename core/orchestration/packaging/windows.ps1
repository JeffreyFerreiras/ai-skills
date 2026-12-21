#Requires -Version 7.3
param([switch] $VerifyOnly)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-StrictMode -Version Latest

function Get-Digest([byte[]] $Bytes) {
    [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($Bytes))
}

function Get-Notices($Packages) {
    "Windows Cargo dependencies including build and test tools. License texts follow each entry."
    foreach ($crate in $Packages | Sort-Object name,version) {
        $dir = Split-Path $crate.manifest_path
        $texts = Get-ChildItem -LiteralPath $dir -File |
            Where-Object Name -Match '^(LICEN[SC]E|NOTICE|COPYING|UNLICENSE)' | Sort-Object Name
        if (!$texts -or !$crate.license) { throw "Missing license for $($crate.name)" }
        "`n=== $($crate.name) $($crate.version) ($($crate.license)) ==="
        foreach ($file in $texts) {
            "--- $($file.Name) ---"
            [IO.File]::ReadAllText($file.FullName)
        }
    }
    $sqlite = $Packages | Where-Object name -eq 'libsqlite3-sys'
    $header = Join-Path (Split-Path $sqlite.manifest_path) 'sqlite3/sqlite3.h'
    $version = Select-String -LiteralPath $header -Pattern '^#define SQLITE_VERSION\s+"(.+)"'
    "`n=== SQLite $($version.Matches[0].Groups[1].Value) (public domain) ==="
    'https://sqlite.org/copyright.html'
    Get-Content -LiteralPath $header -TotalCount 10
}

function Get-WindowsImports($Exe) {
    $locator = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    $dumpbin = & $locator -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -find 'VC\Tools\MSVC\*\bin\Hostx64\x64\dumpbin.exe' |
        Select-Object -Last 1
    if (!$dumpbin) { throw 'Visual Studio x64 dumpbin.exe is required' }
    $headers = & $dumpbin /nologo /headers /dependents $Exe
    if (!($headers -match '^\s*8664 .+\(x64\)')) { throw 'Expected a Windows x64 executable' }
    $imports = ($headers -match '^\s*\S+\.dll\s*$').Trim()
    # The dialog transport uses BCryptGenRandom for its ephemeral secret
    # and Winsock for authenticated loopback requests.
    $allowed = 'api-ms-win-core-synch-l1-2-0.dll','bcryptprimitives.dll','crypt32.dll','kernel32.dll','ntdll.dll','bcrypt.dll','ws2_32.dll'
    if (!$imports -or ($imports | Where-Object { $_ -notin $allowed })) {
        throw "Review executable dependencies: $imports"
    }
    $imports
}

Push-Location -LiteralPath "$PSScriptRoot/.."
try {
    $platform = 'x86_64-pc-windows-msvc'
    $exe = Get-Item target/release/orchestrator.exe
    $inputs = @(Get-Item Cargo.toml,Cargo.lock,.cargo/config.toml) + @(Get-ChildItem src -Recurse -File)
    if ($inputs | Where-Object LastWriteTimeUtc -gt $exe.LastWriteTimeUtc) {
        throw 'Release executable predates package inputs. Run the locked release build first.'
    }
    $metadata = cargo metadata --offline --locked --format-version 1 --filter-platform $platform | ConvertFrom-Json
    $project = $metadata.packages | Where-Object id -eq $metadata.resolve.root
    $dependencies = $metadata.packages | Where-Object id -ne $project.id
    $name = "orchestrator-$($project.version)-windows-x64"
    $root = Join-Path $PWD 'target/package'
    $dir = "$root/$name"
    $zip = "$dir.zip"
    $rust = "$(rustc --print sysroot)/share/doc/rust"
    $provenance = @(
        "$name ($platform)"
        rustc --version
        cargo --version
        "Imports: $(Get-WindowsImports $exe.FullName)"
        'Packaging inputs (SHA-256)'
        foreach ($file in $inputs + (Get-Item $PSCommandPath)) {
            "$((Get-FileHash -LiteralPath $file.FullName).Hash)  $([IO.Path]::GetRelativePath($PWD, $file.FullName))"
        }
    )
    $payload = [ordered]@{
        'orchestrator.exe' = [IO.File]::ReadAllBytes($exe.FullName)
        'PROVENANCE.txt' = [Text.Encoding]::UTF8.GetBytes($provenance -join "`n")
        'THIRD-PARTY-NOTICES.txt' = [Text.Encoding]::UTF8.GetBytes((Get-Notices $dependencies) -join "`n")
        'COPYRIGHT-library.html' = [IO.File]::ReadAllBytes("$rust/COPYRIGHT-library.html")
    }
    foreach ($license in 'MIT','Apache-2.0','Unicode-3.0','BSD-2-Clause') {
        $payload["rust-$license.txt"] = [IO.File]::ReadAllBytes("$rust/licenses/$license.txt")
    }
    $checksums = foreach ($key in $payload.Keys) { "$(Get-Digest $payload[$key])  $key" }
    $payload['SHA256SUMS'] = [Text.Encoding]::UTF8.GetBytes($checksums -join "`n")

    if (!$VerifyOnly) {
        [void][IO.Directory]::CreateDirectory($root)
        $stream = [IO.File]::Create($zip)
        $archive = [IO.Compression.ZipArchive]::new($stream, 'Create')
        try {
            foreach ($key in $payload.Keys) {
                $entry = $archive.CreateEntry($key)
                $entry.LastWriteTime = [DateTimeOffset]'2000-01-01T00:00:00Z'
                $out = $entry.Open()
                try { $out.Write($payload[$key]) } finally { $out.Dispose() }
            }
        } finally { $archive.Dispose() }
    }
    $archive = [IO.Compression.ZipFile]::OpenRead($zip)
    try {
        if ($archive.Entries.Count -ne $payload.Count) { throw 'Unexpected package contents' }
        foreach ($key in $payload.Keys) {
            $entry = $archive.GetEntry($key)
            $in = $entry.Open()
            try { $hash = (Get-FileHash -InputStream $in).Hash } finally { $in.Dispose() }
            if ($hash -cne (Get-Digest $payload[$key])) { throw "Package mismatch: $key" }
        }
        if (!$VerifyOnly) { [IO.Compression.ZipFileExtensions]::ExtractToDirectory($archive, $dir, $true) }
    } finally { $archive.Dispose() }
    if (@(Get-ChildItem -LiteralPath $dir -Force).Count -ne $payload.Count) { throw 'Unexpected unpacked files' }
    foreach ($key in $payload.Keys) {
        if ((Get-FileHash -LiteralPath "$dir/$key").Hash -cne (Get-Digest $payload[$key])) {
            throw "Unpacked file mismatch: $key"
        }
    }
    $digest = "$((Get-FileHash -LiteralPath $zip).Hash)  $name.zip"
    if (!$VerifyOnly) { Set-Content -LiteralPath "$zip.sha256" -Value $digest -NoNewline }
    if ((Get-Content -LiteralPath "$zip.sha256" -Raw) -cne $digest) { throw 'ZIP digest mismatch' }
    $provenance[3]
    $checksums[0]
    $digest
} finally { Pop-Location }
