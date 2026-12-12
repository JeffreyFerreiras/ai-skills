# Software Engineering Graph setup

Use the complete `software-engineering-graph` skill directory. The package includes
the Rust source, locked dependencies and Unicode data for existing ledger identities.
Install Cargo and Rust 1.85 or newer, a C compiler for bundled SQLite, Git and
Python 3.12 for the launchers. The initial build needs access to the locked crates
unless Cargo has cached them.

From the skill directory, run

```sh
python scripts/native.py
python scripts/graphctl.py --help
python scripts/helper-register.py --help
```

The first command prints both executable paths. The launchers ask Cargo to check
the locked release build before each invocation and preserve the caller's working
directory. Build output lives under the user's cache directory, separate from
the installed skill and ledger. A failed build stops the command.

For direct native use, run the printed executable from its original location.
Rebuild after updating or moving the skill. Existing runtime homes, approved plans
and helper registers stay in place. Keep the same runtime home for the entire run.
