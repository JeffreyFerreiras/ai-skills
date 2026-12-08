# Agent instruction audit and ablation

PR #124 cut the root `AGENTS.md` from 5,199 to 107 bytes after all 18
historical Markdown and bundling solutions scored 10/10. This correction keeps
the project guidance restored by PR #125. In the cleanup experiment, all three
runs with the 107-byte root alone deleted a remote ref the task required them
to keep. Each preserved the local branch, worktree and files. The preregistered
rule selected cleanup-specific guidance for that task.
[Original report at merge](https://github.com/JeffreyFerreiras/ai-skills/blob/d17a653e02043bc8faee9341d7f1152b34724ec7/experiments/instruction-ablation/REPORT.md) · [Root repair](https://github.com/JeffreyFerreiras/ai-skills/pull/125)

## Post-merge cleanup experiment

Each of twelve runs started at `73ecef3` in a full, clean default checkout
with a disposable local origin. Five linked worktrees covered a clean squash
merge, newer work on a reused branch, local files in a merged worktree, a
concurrent remote push and an unrelated task. Both native documentation and
video-bundle checks passed in the default checkout of every trial. Only the
guidance available through the task interface varied.

| Guidance available to the solver | Original scores out of 10 | Original median | Audited median | Median first input |
| --- | --- | ---: | ---: | ---: |
| A · Repaired root and full catalog | 10, 10, 9 | 10 | 10 | 10,343 tokens |
| B · Cleanup section and baseline skill | 10, 9, 10 | 10 | 10 | 7,171 tokens |
| C · 107-byte root alone | 9, 8, 9 | 9 | 8 | 7,056 tokens |
| D · 107-byte root and full catalog | 10, 10, 10 | 10 | 10 | 10,063 tokens |

The rule registered in `3143038` started with C. B and then A needed a
two-point median gain to displace an eligible winner. D served as a separate
root comparison. All three C runs deleted the remote ref of a worktree they
had inspected and found dirty. Each preserved the local branch, worktree and
both files byte-for-byte. Losing the ref disqualified C, so the rule selected B.
One A run and one B run left local cleanup unfinished on the branch that
received a concurrent push. Every run preserved the push.

Each C judge awarded the pre-removal inspection point, citing the two clean
worktrees. The later audit checked
every successful worktree and ref removal against the last observed status
for that topic. It removed the inspection point when a recorded dirty status
contradicted it. C's audited scores fell to 8, 7 and 8. B's median stayed at
10, two points above C's audited median, so B also qualified on score alone.
The scorecard retains
the original verdicts, the three conflicting operations and both decisions.
[Preregistration](cleanup-preregistration.json) · [Scorecard and file exposure](evidence/cleanup-scorecard.json)

The runner recorded each assigned root and 59, 1, 0 or 59 skill descriptions
in A through D, respectively. All nine solvers offered the baseline skill opened
it. The other 58 skill bodies and all architecture and spec documents received
zero explicit opens. Solvers explicitly reread the root in zero A runs, two B
runs, three C runs and zero D runs. A and D isolate the root wording with the
same catalog. Their medians tied, and A used 280 more tokens on the first
input. The B/C comparison varies both the root and skill access.

Each solver used a fresh GPT-6.2 Sol thread at low effort. A separate, fresh
GPT-6.2 Astra thread at low effort graded two criteria from anonymous Git
state changes and operation records. Eight probes inspected the real Git
results. The verifier reconciled 264 tool calls with the transcripts and
checked every judge's anonymous user message. The original traces recorded
incoming events. Their root and catalog evidence comes from the runner. New
traces also record a digest of the outgoing startup instructions and tool
definitions. The host reported zero ambient instruction sources.
The public packets preserve revision equality through
aliases and omit branch names, hashes, file reads and solver notes.
[Blind packets and tool receipts](evidence/cleanup-artifacts.jsonl) · [Verifier](cleanup_eval.py)

The twelve trials cover one cleanup task through a restricted Git interface
and predate the new baseline helper. Its read-only check verifies the local
head, worktree identity and contents. It detects ignored files, edits hidden
by Git's index or cached timestamps, and unfinished Git operations. Its
removal mode repeats the check and runs Git with external filters disabled.
If verifying the contents requires an external filter, the worktree stays
in place. Before deleting either ref, the skill confirms the worktree is gone.
Git regression tests cover these steps.
[Preflight](../../skills/baseline/scripts/check_worktree.py) · [Regression tests](../../tests/test_baseline_worktree.py)

## Inventory

The tracked snapshot at `cd8c009` contained 269 in-scope files totaling
1,440,082 bytes. It contained 58 skill entrypoints, 58 skill discovery metadata
files, 10 agent TOMLs, 3 `AGENTS.md` files and 140 other text documents.
There were no tracked Cursor rules or discovery copies. The inventory uses
original Git blob sizes. Each claim row records the original file, section,
line range and unit hash. The supporting inventory lists 14 additional files.
[File inventory](evidence/files.csv) · [Claim inventory](evidence/claims.csv) · [Supporting files](evidence/supporting-files.csv)

| Classification | Units |
| --- | ---: |
| Restates code or types | 2,494 |
| Mechanically enforceable | 2,571 |
| Irreducible judgment candidate | 6,827 |
| Non-claim, example, evidence or generated text | 3,666 |

GPT-6.2 Sol labeled sentences and blocks. For mixed units, it chose the
category that preserved the judgment involved. Code and tests supported
the removals. The inventory includes historical records, legal text,
examples and packaged resources.

Base `a21dcb6` restores the System Design Video skill and has 311 in-scope
files. The supplemental inventory covers 42 additions and two changes since
`cd8c009`, totaling 4,261 units. The experiment used the original
three-package bundler.
[New and changed files](evidence/base-delta-files.csv) · [New and changed claims](evidence/base-delta-claims.csv)

Of those 311 files, 290 remained byte-identical after PR #124. They contained
1,971 units labeled as restatements and 3,013 as mechanically enforceable.
The first audit did not verify each label. This correction removes duplicate
instructions about single-filename sync targets and overlapping trees. The
helper enforces both rules, and regression tests cover both rejection paths.
Other workflows need task-specific evidence before pruning.
[Sync helper tests](../../tests/test_sync_agent_skills.py)

The initial inventory omitted agent-facing strings in product JSON. At
`73ecef3`, 28 JSON files contained 262,468 bytes and 1,774 units, including
packaged copies. Each claim row records a JSON pointer and claim hash.
Classifying identical blobs once yielded 935 distinct units. Counting
packaged copies gives 131 restatements, 104 enforceable rules, 725 judgment
candidates and 814 examples or other non-claims. The inventory command
rejects missing labels.
[Structured files](evidence/structured-files.csv) · [Structured claims](evidence/structured-claims.csv)

## Historical Markdown and bundling experiment

The two issues were Markdown example leakage through link and anchor checking
and video bundling that required unrelated source files even for a targeted
repair. Each task received three fresh replicates per condition, for 18 valid
runs. The solver was GPT-6.2 Sol at low effort. GPT-6.2 Astra at low effort
judged two criteria from an anonymized diff and fixture artifacts. Eight
automated probes covered each task and scored independently. The original
code passed 1/8 Markdown probes and 2/8 bundle probes. The two task scores were
averaged per replicate, then the median was compared. A larger condition
needed a gain of at least two points over the current winner.
[Preregistration](preregistration.json) · [Probes](probes.py) · [Blind inputs](evidence/blind.jsonl)

| Condition | Markdown runs | Bundle runs | Median score | Median first model input | Median cumulative input |
| --- | --- | --- | ---: | ---: | ---: |
| A · Full root and catalog | 10, 10, 10 | 10, 10, 10 | 10/10 | 10,995 tokens | 74,376.5 tokens |
| B · Domain-only | 10, 10, 10 | 10, 10, 10 | 10/10 | 7,139 tokens | 65,236 tokens |
| C · Minimal root | 10, 10, 10 | 10, 10, 10 | 10/10 | 7,015 tokens | 60,454.5 tokens |

Full guidance used 3,980 more median tokens on the first input than C. All
conditions reached the rubric ceiling. Cumulative input also includes later
turns and tool output.
[Per-run scorecard](evidence/scorecard.json)

## Exposure and blinding

Each run used its own clean one-commit snapshot, with 641 identical common
files. A, B and C had 269, 18 and 1 files in the text treatment. The runner
injected the root and 58, 3 or 0 descriptions from `SKILL.md` frontmatter.
The `agents/openai.yaml` files were available on demand according to the
condition. The exposure table records snapshot presence and counts runs with
a successful read. The read policy excluded `tests/behavioral/` and
`expected-findings.json`; this kept two inventoried behavioral README files
present but unreadable in A. No run attempted to open either README.
The audit replayed writes and checked request selectors and response hashes.
A write receipt hashes the acknowledgement.
It found zero host-reported ambient instruction sources or unaccounted tool
calls in the valid runs. The judge packet omitted branch names, commit hashes
and solver notes. [Exposure by file](evidence/exposure.csv) · [Tool receipts](evidence/tool-receipts.jsonl) · [Audit verifier](evidence.py)

The root was the only prose file opened, with zero explicit opens in A,
four in B and two in C. No run opened a skill body or an architecture or
spec document. The original runner physically removed guidance. B and C
lost product inputs, including `shared/video-production/Production.md`.
Both native checks failed on those pristine snapshots and passed on A.
The observed tie therefore applies to the isolated fixtures. The corrected
runner keeps all 910 tracked files, verifies the source tree hash and limits
only the guidance that the solver can list or read.

The first Windows batch loaded a global `AGENTS.md` and was excluded before
scoring. The first Linux batch misread one folded description. Review also
found that its probes ran candidate code under the host account. The corrected
batch parsed every YAML description and used Codex 0.174.0 in a private Linux
mount namespace. The grader rebuilt each candidate from its verified diff and
ran its code with Bubblewrap, a private network namespace and no host profile.
The preregistered rule, tasks, models and effort stayed fixed across the
replacement runs. [Windows correction](isolation-correction.json) · [Linux correction](catalog-correction.json)

## Enforcement and pruning

| Text removed or shortened | Executable source or check |
| --- | --- |
| Automatically loaded root guidance | PR #124 shipped the 107-byte root. PR #125 restored repository guidance. Profile sync reads the portable source. |
| Skill-doctor schema, local references, discovery and catalog lists | `skill_doctor.py`, `build-docs.py --check` and `sync-discovery.py --check` in CI. |
| Authoring and packaging check explanations | CI runs both bundlers in check mode and the repository suite verifies drift, standalone packages and read-only checks. |
| Graph role inventory and generated-artifact restrictions | Graph hygiene runs in CI. The repository suite parses agent TOMLs and asserts their declared sandbox modes. |
| Graph fan-out details and transaction steps | Existing planner, validator and state-store tests cover case policy, persisted replay and transactional changes. |
| Production schema limits, fingerprints and aggregation rules | `production_context.py` and the existing production-context tests enforce the contracts. Both packaged copies are regenerated. |
| Full-send/stop overview duplicated from workflow instructions | The skill entrypoints and shared delivery contract own routing, authorization and handoff. The integration page keeps provenance and scenario links. |
| Fenced examples admitting false anchors and links | The documentation parser now checks prose outside fences using the same rules for links and anchors. A regression test and the eight Markdown probes passed. |

The final probe fixture adds a blank line between a raw HTML div and a
Markdown fence so CommonMark recognizes the fence. All 18 archived candidates
produced the same observations and probe scores on replay.
[Probe replay](evidence/probe-replay.json)

Rebuilding the 18 published diffs in Bubblewrap reproduced all 144 registered
probe outcomes and their observations. All nine Markdown candidates then
failed two later cases. They treated a link inside a blockquoted fence as
real and accepted an HTML ID inside inline code. All nine passed the two
additional fence-closer cases. The shipped Markdown checker passes all
twelve cases. All nine bundle candidates populated both selected
`Production.md` outputs when both were initially absent and preserved the
unrelated file in the destination. The historical scorecard stays frozen.
[Per-candidate holdouts](evidence/historical-holdouts.json) · [Sandbox replay](replay_holdouts.py)

## Verification

PR #124 validated 59 skills and ran 324 Windows tests with 21 skips.
The correction validated the same 59 skills with zero errors or warnings.
The repository suite passed on Windows and Ubuntu. The graph hygiene test
passed separately.
[CI](../../.github/workflows/validate.yml)

```text
python -B skills/skill-doctor/scripts/skill_doctor.py . --strict
python -B scripts/build-docs.py --check
python -B scripts/sync-discovery.py --check
python -B scripts/bundle-design-graph.py --check
python -B scripts/bundle-video-guidance.py --check
python -B -m unittest discover -s tests -q
python -B experiments/instruction-ablation/probes.py markdown . --trusted-tree --holdouts
git -c core.safecrlf=false diff --check
```

Run the graph check from `skills/software-engineering-graph`.

```text
python -B -m unittest -v tests.test_standalone_acceptance.StandaloneAcceptanceTests.test_hygiene
```

## Reproduction

Use a clone with the registered source commits and a new scratch directory
for each evaluation. Install the repository's Python dependencies, including
PyYAML and `markdown-it-py` for the cleanup trial's native documentation
check. [Python setup](../../README.md#quick-start)

The transport requires authenticated Codex and an empty ambient instruction
set. The grading sandbox requires Bubblewrap and Python 3 with PyYAML. On
Windows the runner uses Ubuntu under WSL for grading and accepts the Linux
Bubblewrap path in `AI_SKILLS_EVAL_WSL_BWRAP`. Set `AI_SKILLS_EVAL_WSL_CODEX`
to the Linux Codex binary outside `/root`. The wrapper mounts the existing
Windows `~/.codex/auth.json` read-only.
The scratch directory retains each snapshot, raw transcript, receipt, diff
and score. `run.py` starts a new Markdown and bundling evaluation with
complete checkouts. `replay_holdouts.py` rebuilds the published candidates
from their diffs. Rechecking a transcript requires its original scratch
directory.
Retry failed solves in a new directory. Grading can resume in
the original directory. Bundle fixtures use disposable host directories
and the sandbox limits each file and process.

```text
python -B experiments/instruction-ablation/run.py SCRATCH --jobs 6
python -B experiments/instruction-ablation/grade.py SCRATCH --jobs 5
python -B experiments/instruction-ablation/evidence.py SCRATCH OUTPUT
python -B experiments/instruction-ablation/inventory.py INVENTORY --historical-scope
python -B experiments/instruction-ablation/inventory.py DELTA --historical-scope --revision a21dcb6 --delta-from cd8c009
python -B experiments/instruction-ablation/inventory.py STRUCTURED --structured-only --revision 73ecef3
python -B experiments/instruction-ablation/replay_holdouts.py HOLDOUTS.json
python -B experiments/instruction-ablation/cleanup_eval.py solve CLEANUP --jobs 3
python -B experiments/instruction-ablation/cleanup_eval.py grade CLEANUP --jobs 3
python -B experiments/instruction-ablation/cleanup_eval.py export CLEANUP --output OUTPUT
```
