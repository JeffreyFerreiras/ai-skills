# Repository contributor constraints

- The ai-skills repository is authoritative for maintained skill code. Installed profile code remains untouched unless
  separately approved work explicitly changes it. Normal graph runs may create or update policy,
  ledger state, lessons, and artifacts under the selected sibling `<profile>.local/software-engineering-graph/`
  runtime home or its explicit absolute override.
- Profile additions require explicit scope approval. Preserve existing role responsibilities.
- Retain optional specialist protocol identifiers and current executable behavior.
- Keep graph behavior in the Rust crate. The Python entry points only build and launch it.
- Keep historical installed-skill `policies/` and `state/` out of source commits and sync.
- Use `python scripts/test.py --test <target>` for affected Cargo tests. Use
  `python scripts/test.py` for broad changes.
- Do not mutate a profile, consumer repository, or remote system without separately approved scope,
  except writes within the selected runtime home required by an authorized graph run.
