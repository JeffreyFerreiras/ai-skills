# Repository contributor constraints

- The ai-skills repository is authoritative for maintained skill code. Installed profile code remains untouched unless
  separately approved work explicitly changes it. Normal graph runs may create or update policy,
  ledger state, lessons, and artifacts under the selected sibling `<profile>.local/software-engineering-graph/`
  runtime home or its explicit absolute override.
- Profile additions require explicit scope approval. Preserve existing role responsibilities.
- Retain optional specialist protocol identifiers and current executable behavior.
- Use Python 3.9 or newer and the standard library only. Add no dependency or packaging system.
- Keep historical installed-skill `policies/` and `state/` out of source commits and sync.
- Select affected methods, classes, or modules from the test modules listed in
  `README.md`, with `PYTHONDONTWRITEBYTECODE=1`. Run the full focused suite only for
  broad changes or when the impact cannot be isolated. Reuse passing results while
  the relevant code, configuration, dependencies, and environment stay unchanged.
  Run hygiene separately and last after final review when its checked constraints change.
  An explicit user pause on testing takes precedence.
- Do not mutate a profile, consumer repository, or remote system without separately approved scope,
  except writes within the selected runtime home required by an authorized graph run.
