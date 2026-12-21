# Orchestrator Rust guidance

This file supplements the repository `AGENTS.md` for work in
`core/orchestration/`. Follow current Rust good practice as described by the
language team and community: the [Rust API Guidelines], the [Rust Book],
the [Cargo reference], and the `rustdoc`, `rustfmt`, and `clippy` tools shipped
with the toolchain. The [Rustonomicon] governs `unsafe` code.

[Rust API Guidelines]: https://rust-lang.github.io/api-guidelines/
[Rust Book]: https://doc.rust-lang.org/book/
[Cargo reference]: https://doc.rust-lang.org/cargo/reference/
[Rustonomicon]: https://doc.rust-lang.org/nomicon/

## Code

- Stay on the declared edition and `rust-version` in `Cargo.toml`. Do not use
  newer language or library features than the MSRV allows.
- Prefer `std` and dependencies already in `Cargo.toml`. Add a crate only when
  neither covers the need; enable only the features used, and update
  `Cargo.lock` in the same change. Prefer library or standard parsers,
  formatters, and generators over hand-rolled equivalents, while preserving
  any determinism, persistence, or idempotency contract the values carry.
- Let names, types, and structure carry meaning. Use enums and validated
  types at boundaries where they prevent invalid states, and keep protocol
  identifiers as opaque strings only where external systems own their shape.
- Prefer borrowing and iterators; clone or allocate when ownership or the
  wire format genuinely requires it, not by habit.
- Propagate failures with `?` and context. Do not swallow provider, process,
  or store errors, and keep this engine fail-closed: unverified identity,
  shape, bounds, or state must reject rather than guess.
- Never `unwrap` or `expect` on provider, user, or persisted input. Panics
  are for unreachable invariants and tests. Check lengths and indexes before
  slicing; parse instead of assuming a layout.
- Bound every input, output, queue, and wait. This supervisor handles
  untrusted provider streams and owned child processes, so size limits,
  deadlines, and cleanup of owned processes are part of correctness.
- Keep `unsafe` behind small safe wrappers for Win32 interop. Uphold the
  safety contract of every call (handles, lifetimes, thread affinity) and
  keep the wrapper's invariants in documentation comments where needed.
- Do not add an async runtime, parser, or framework for a job the standard
  library and current dependencies already do. Match the surrounding module
  style before introducing a new pattern.

## Providers

- Treat all provider JSON, argv, environment, and file output as untrusted.
  Validate shape, identity correlation, enumerated states, and credential
  handling before trusting a message, and discard or reject anything else.
- Validate protocol behavior and capabilities, not provider version strings.
  Do not add hardcoded CLI-version acceptance gates; if a version value
  appears in a fixture, it must not be the one production code requires.

## Tests

- Unit tests live with the implementation in `#[cfg(test)] mod tests`, where
  they can reach private items. Name each test for the behavior it proves.
- Binary and process behavior belongs in `tests/` as named `#[test]`
  integration tests. Keep `harness = false` only for a target that must act
  as a multi-call fake binary (for example `wires-peer`), and prefer a
  separate peer binary over a test binary that impersonates providers.
- Share fixtures and scripted peers through `support/` instead of copying
  constants or helpers between suites. A fake that proves version tolerance
  should report a version production never named.
- Synchronize on protocol events and persisted state, not sleeps, wherever
  the peer can signal readiness. Live provider runs are evidence to record;
  the committed suites must pass against scripted peers.
- One scenario per test: independent setup, independent workspace, and a
  failure that names the scenario instead of aborting everything after it.

## Verification

Run from `core/orchestration/`:

- `cargo test --test wires` for dialog wire behavior, or the narrowest suite
  that covers the change; `cargo test` before calling a change done.
- `cargo fmt --check` and `cargo clippy --all-targets -- -D warnings` when
  those components are installed. Fix warnings in touched code instead of
  adding blanket `allow` attributes; report any check that could not run.
