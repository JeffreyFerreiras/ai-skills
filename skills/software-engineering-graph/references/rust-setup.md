# Software Engineering Graph setup

Use the complete `software-engineering-graph` skill directory. The package includes
the Rust source, locked dependencies and Unicode data for existing ledger identities.
Install Cargo and Rust 1.85 or newer, a C compiler for bundled SQLite, Git and
Python 3.12 for the launchers. The initial build needs access to the locked crates
unless Cargo has cached them.

## One build per command sequence

Run the locked release build once from the selected skill directory.

```sh
python scripts/native.py
```

Require exit zero and both named executable paths. In all examples, replace
`graphctl` and `helper-register` with the respective absolute paths from that
build. Quote paths containing spaces and use PowerShell's call operator, e.g.
`& $graphctl --help`. Preserve the caller's working directory, arguments and
runtime home. Keep the binaries in their original cache location outside the skill.

Reuse only within this uninterrupted run while the skill location, source,
embedded data, manifests, lockfile, build configuration, toolchain, environment
and binaries are known unchanged. Discard both paths and rebuild on any change,
uncertainty, interruption or new run. Stop on a build failure, incomplete output
or missing executable. Never search the cache or PATH for a replacement.
Rebuilding grants no authority to change plans, approvals or helper registers.

For a single command, `python scripts/graphctl.py` and
`python scripts/helper-register.py` remain supported. Each wrapper checks the
locked build before launching.
