# Local Windows x64 package

Run in [core/orchestration](../prototype.md) on the build host with PowerShell
7.3+, Visual Studio C++ tools including `vswhere` and `dumpbin`, cached crates
and the MSVC Rust toolchain with its local library copyright and license files.
Keep the project and toolchain unchanged through verification.

```powershell
cargo build --release --locked --offline --bin orchestrator --examples
pwsh -NoProfile -File ./packaging/windows.ps1
pwsh -NoProfile -File ./packaging/windows.ps1 -VerifyOnly
```

The script checks the release image for x64 and reviewed Windows DLL imports.
It creates a versioned ZIP, a SHA-256 sidecar and an extracted copy under
ignored `target/package/`. Each run replaces the same version's outputs.
`-VerifyOnly` compares the archive, extracted files and checksums with the local
executable, inputs and notices. Fixed ZIP timestamps make repeat runs comparable
on the same host. The input hashes and timestamps help detect stale builds.
They cannot authenticate the builder or prove that the binary came from those
sources.

The bundle includes Rust standard library notices, license texts from the
Windows Cargo graph (including build and test tools), and the bundled
[SQLite dedication](https://sqlite.org/copyright.html). Review dependency
changes, MSVC redistribution terms and the project's own licensing before any
release. This is a local prototype with no installation or publication step.

For [A01](../acceptance.md), test the extracted executable in a relocated
directory with spaces and non-ASCII characters. Keep the Rust worker fixture
separate. Record the ZIP digest and repeat the lifecycle and missing-CLI
checks on a clean Windows x64 account, then with supported CLIs installed.
Restricted PATH on a development machine covers only part of this gate.
