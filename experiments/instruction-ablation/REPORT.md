# Agent instruction audit and ablation

The minimal root met the preregistered rule. All 18 corrected runs scored
10/10. The local root shrank from 5,199 to 107 bytes. Profile sync uses the
original guidance at its new path. [Portable guidance](../../shared/agent-instructions/portable.md)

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

## Preregistered experiment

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

The root was the only prose file opened. No run opened a skill body or any
architecture or spec document.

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
| Automatically loaded root guidance | The tested C root. Profile sync has a separate source for the original guidance. |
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

The result supports the minimal root for the two sampled maintenance tasks.
Evaluate specialized skills on their own tasks. The bundle probes exercised
the CLI. The repeated-selection fixture starts with one package already
repaired, and the judge reviewed candidate tests as source.
The branch ships the Markdown fix.

## Verification

The earlier audit base had 58 skills. On the rebased branch, skill-doctor
validated 59 skills with zero errors or warnings. The Windows repository
suite ran 324 tests with 21 skips. The graph hygiene test passed separately.
[CI](../../.github/workflows/validate.yml)

```text
python -B skills/skill-doctor/scripts/skill_doctor.py . --strict
python -B scripts/build-docs.py --check
python -B scripts/sync-discovery.py --check
python -B scripts/bundle-design-graph.py --check
python -B scripts/bundle-video-guidance.py --check
python -B -m unittest discover -s tests -q
python -B experiments/instruction-ablation/probes.py markdown . --trusted-tree
git -c core.safecrlf=false diff --check
```

Run the graph check from `skills/software-engineering-graph`.

```text
python -B -m unittest -v tests.test_standalone_acceptance.StandaloneAcceptanceTests.test_hygiene
```

## Reproduction

From the repository root, choose a new scratch directory for the evaluation.
The transport requires authenticated Codex and an empty ambient instruction
set. Use Bubblewrap and Python 3 with PyYAML for the grading sandbox. On
Windows the runner uses Ubuntu under WSL for grading and accepts the Linux
Bubblewrap path in `AI_SKILLS_EVAL_WSL_BWRAP`. Set `AI_SKILLS_EVAL_WSL_CODEX`
to the Linux Codex binary outside `/root`. The wrapper mounts the existing
Windows `~/.codex/auth.json` read-only.
The scratch directory retains each snapshot, raw transcript, receipt, diff
and score. Retry failed solves in a new directory. Grading can resume in
the original directory. Bundle fixtures use disposable host directories
and the sandbox limits each file and process.

```text
python -B experiments/instruction-ablation/run.py SCRATCH --jobs 6
python -B experiments/instruction-ablation/grade.py SCRATCH --jobs 5
python -B experiments/instruction-ablation/evidence.py SCRATCH OUTPUT
python -B experiments/instruction-ablation/inventory.py INVENTORY
python -B experiments/instruction-ablation/inventory.py DELTA --revision a21dcb6 --delta-from cd8c009
```
