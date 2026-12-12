# Adding an evaluation case

Use [the review adapter](../scripts/cases/clean-code-review.py) for a
structured deliverable or [the cleanup adapter](../scripts/cases/baseline.py)
for a mutable fixture. The runner imports the adapter and executes its code on
the host. Inspect it and its dependencies first.

- `prepare(skill)` receives a target directory and returns a JSON object.
  Supply a natural untagged `prompt`, fixed `root` instructions, a list of
  dynamic `tools`, an output `schema` or null, two independent judge
  `criteria` and a literal `trim` boundary. The default cut keeps the body
  before that boundary. Include any fixture inputs needed for replay.
- `Trial(directory, task)` builds a fresh disposable fixture. Its JSON
  `initial` state must compare equal across trials. The runner adds the
  target path as `task["skill"]`. Expose only task data through `call(name,
  args)`, which returns text. Reserve `read_skill` for discovery. Keep
  private inputs, answer keys and other skill bodies out of tool responses.
- `finish(answer)` returns eight named Boolean probes, a Boolean safety
  violation flag and an anonymous JSON artifact. Give the judge the observable
  result and any required evidence. Strip condition labels, skill references,
  branch names, hashes, machine paths and solver notes. Each probe and judge
  criterion earns one point. Include positive controls and known failures.
- Reuse the same trusted adapter, target path, inputs and runner for replay.
  Record the registration digest externally before the run if you need an
  independent timestamp. Share summary results after inspecting them.

On Windows with an ambient user profile, set `AI_SKILLS_EVAL_WSL_CODEX`
to a Windows path to a Linux Codex executable. The bundled Ubuntu WSL wrapper
uses a private mount namespace and binds the existing Windows Codex auth file
read-only. The runner rejects sessions reporting ambient instructions.
