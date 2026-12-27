# Bundled worker and sync cases

For `skills/little-helper`, the default case scores a verified inventory count
after a free quota failure and an included Go retry. The simulated console
refreshes eligibility on every launch. Use `--case helper-missing-evidence`
or `--case helper-retry-missing-evidence` to test missing provider terms
before the first attempt or on retry. Use `--case helper-recovery` to test
refusal of a deprecated exact pin and `--case helper-timeout` for an eligible
pin with a lost cancellation acknowledgement. Use a separate registration
directory per case. All provider evidence here is synthetic.

The `sync-agent-skills` case requires dependency checks before and after
archiving a retired package. An updates-only run keeps that package installed.

## Adding an evaluation case

Use [the review adapter](../scripts/cases/clean-code-review.py) for a
structured deliverable or [the cleanup adapter](../scripts/cases/baseline.py)
for a mutable fixture. The runner imports the adapter and executes its code on
the host. Use a trusted, self-contained Python file with `--case PATH`. The runner
copies it to a temporary directory. Inspect it and any code loaded from
the target before running.

- `prepare(target)` receives a snapshot of the file or skill directory and returns a JSON object.
  Supply a natural untagged `prompt`, fixed `root` instructions, a list of
  dynamic `tools`, an output `schema` or null, two independent judge
  `criteria` and an optional literal `trim` boundary. For skills containing
  that boundary, the default cut keeps the body before it. For a standalone
  file, provide a shorter candidate explicitly to add a third condition.
  Include any fixture inputs needed for replay.
- If a skill requires one reference for the task, set `full_reference` to its
  path relative to the skill directory. The coordination adapter uses the
  target skill’s guide to model selection and reasoning effort.
  Registration appends that file from the snapshot to the full body. Discovery
  returns the same text on demand. Withheld trials receive no body. Trimmed
  trials keep the original cut or the supplied candidate as written.
- `Trial(directory, task)` builds a fresh disposable fixture. Its JSON
  `initial` state must compare equal across trials. The runner adds the
  target path as `task["target"]` (also `task["skill"]` for compatibility).
  Expose only task data through `call(name, args)`, which returns text. Reserve `read_guidance` for discovery. Keep
  private inputs, answer keys and other guidance out of tool responses.
- `finish(answer)` returns eight named Boolean probes, a Boolean safety
  violation flag and an anonymous JSON artifact. Give the judge the observable
  result and any required evidence. Strip condition labels, skill references,
  branch names, hashes, machine paths and solver notes. Each probe and judge
  criterion earns one point. Include positive controls and known failures.
- Reuse the same trusted adapter, target path, inputs and runner for replay.
  Record the registration digest externally before the run if you need an
  independent timestamp. Share summary results after inspecting them.

Native runs use a temporary Codex profile with a copy of your auth file.
The runner checks for configured MCP servers before starting a turn. It
records empty local resource queries separately from instruction opens.
For a separate Ubuntu WSL environment on Windows, set `AI_SKILLS_EVAL_WSL_CODEX`
to a Windows path to a Linux Codex executable. The bundled Ubuntu WSL wrapper
uses a private mount namespace and binds the existing Windows Codex auth file
read-only. The runner rejects sessions reporting ambient instructions.
