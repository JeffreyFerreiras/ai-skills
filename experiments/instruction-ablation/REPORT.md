# Agent instruction audit and ablation

The minimal root met the preregistered rule. All 18 valid runs scored
10/10. The original root went from 5,199 to 107 bytes. The patch removes
33,591 bytes across 17 existing text files, including one regenerated package
copy. This byte count excludes the audit artifacts and executable checks.

## Inventory

The tracked snapshot at `cd8c009` contained 269 in-scope files totaling
1,440,082 bytes. It contained 58 skill entrypoints, 58 skill discovery metadata
files, 10 agent TOMLs, 3 `AGENTS.md` files and 140 other text documents.
There were no tracked Cursor rules or discovery copies. The inventory uses
original Git blob sizes. Each claim row records the original file, section,
line range and unit hash. The separate support inventory covers 14 licenses,
visual samples, manifests and structured fixtures in aggregate. [File inventory](evidence/files.csv) · [Claim inventory](evidence/claims.csv) · [Supporting files](evidence/supporting-files.csv)

| Classification | Units |
| --- | ---: |
| Restates code or types | 2,494 |
| Mechanically enforceable | 2,571 |
| Irreducible judgment candidate | 6,827 |
| Non-claim, example, evidence or generated text | 3,666 |

GPT-6.2 Sol labeled the sentence and block units. A mixed unit received the
classification most protective of its judgment content. These labels are
triage. The removals use specific code and test evidence. Historical records,
legal text, examples and packaged resources remain listed even when they have
no operational claim.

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
| A · Full root and catalog | 10, 10, 10 | 10, 10, 10 | 10/10 | 10,799 tokens | 74,512 tokens |
| B · Domain-only | 10, 10, 10 | 10, 10, 10 | 10/10 | 7,132 tokens | 57,877 tokens |
| C · Minimal root | 10, 10, 10 | 10, 10, 10 | 10/10 | 7,008 tokens | 47,632 tokens |

Full guidance increased the median first input by 3,791 tokens over C and
did not change the score. Cumulative input also reflects the number of turns
and tool output. There was no measured score benefit or harm from any text
set. The ceiling result cannot distinguish improvements beyond this rubric.
[Per-run scorecard](evidence/scorecard.json)

## Exposure and blinding

Each run used its own clean one-commit snapshot, with 641 identical common
files. A, B and C had 269, 18 and 1 files in the text treatment. The runner
injected the root and 58, 3 or 0 skill descriptions. A file's body counted
as read only when a successful tool response returned its bytes. The transcript
audit replayed writes and verified read hashes against the correct version of
each file. It found zero ambient instruction sources or unaccounted tool calls
in the valid runs. The grader packet excluded branch names, commit hashes and
solver notes. [Exposure by file](evidence/exposure.csv) · [Tool receipts](evidence/tool-receipts.jsonl) · [Audit verifier](evidence.py)

Apart from the root, only two prose bodies were read. Condition A opened
`generate-unit-tests` twice, and B opened `notebooklm-video` once. The other
56 skill bodies and every architecture and spec document were never opened.
Their availability and discovery metadata are recorded separately.

The first Windows batch was rejected because the host loaded its global
`AGENTS.md`. It was excluded before scoring. The replacement batch used
Codex 0.174.0 in a private Linux mount namespace and checked the host's
reported instruction sources at startup. The preregistered scoring, models,
efforts and task prompts stayed fixed. [Isolation correction](isolation-correction.json)

## Enforcement and pruning

| Text removed or shortened | Executable source or check |
| --- | --- |
| Portable root workflow boilerplate | The tested C root. Capability entrypoints remain under `skills/`. |
| Skill-doctor schema, local references, discovery and catalog lists | `skill_doctor.py`, `build-docs.py --check` and `sync-discovery.py --check` in CI. |
| Authoring and packaging check explanations | CI runs both bundlers in check mode and the repository suite verifies drift, standalone packages and read-only checks. |
| Graph role inventory and generated-artifact restrictions | Graph hygiene runs in CI. The repository suite parses agent TOMLs and asserts their declared sandbox modes. |
| Graph fan-out details and transaction steps | Existing planner, validator and state-store tests cover case policy, persisted replay and transactional changes. |
| Production schema limits, fingerprints and aggregation rules | `production_context.py` and the existing production-context tests enforce the corresponding contracts. The standalone toolkit copy is regenerated. |
| Full-send/stop overview duplicated from workflow instructions | The skill entrypoints and shared delivery contract own routing, authorization and handoff. The integration page keeps provenance and scenario links. |
| Fenced examples admitting false anchors and links | The documentation parser now checks prose outside fences using the same rules for links and anchors. A regression test and the eight Markdown probes passed. |

The score supports using the minimal root for the sampled maintenance work.
It does not establish whether specialized skills earn context when someone
invokes their capabilities. The audit kept packaged entrypoints and references
their callers need. It pruned additional restatements where the existing code,
tests or canonical instructions supplied evidence. The bundle selector was
an experimental task and is outside the repository patch.

## Verification

The repository suite ran 323 tests on Windows with 21 skips and on Ubuntu
with 32 skips. The graph hygiene test passed separately, and skill-doctor
reported 58 skills with zero errors or warnings. The actual GitHub workflow
was not run. Its commands ran in a native Ubuntu Git checkout. [CI](../../.github/workflows/validate.yml)

```text
python -B skills/skill-doctor/scripts/skill_doctor.py . --strict
python -B scripts/build-docs.py --check
python -B scripts/sync-discovery.py --check
python -B scripts/bundle-design-graph.py --check
python -B scripts/bundle-video-guidance.py --check
python -B -m unittest discover -s tests -q
python -B experiments/instruction-ablation/probes.py markdown .
git -c core.safecrlf=false diff --check
```

Run the graph check from `skills/software-engineering-graph`.

```text
python -B -m unittest -v tests.test_standalone_acceptance.StandaloneAcceptanceTests.test_hygiene
```

## Reproduction

From the repository root, choose a new scratch directory for the evaluation.
The transport requires authenticated Codex and an empty ambient instruction
set. On the evaluated Windows host, the runner selected an official Linux
Codex binary with `AI_SKILLS_EVAL_WSL_CODEX`. The isolation wrapper used the
existing login via a read-only mount. The scratch directory retains each
snapshot, raw protocol transcript, receipt, anonymized diff and score. Keep
the private condition key out of the grader packet until grading finishes.

```text
python -B experiments/instruction-ablation/run.py SCRATCH --jobs 6
python -B experiments/instruction-ablation/grade.py SCRATCH --jobs 5
python -B experiments/instruction-ablation/evidence.py SCRATCH OUTPUT
python -B experiments/instruction-ablation/inventory.py INVENTORY
```
