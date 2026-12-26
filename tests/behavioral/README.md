# Skill behavior evaluation

These scenarios test decisions that structural lint and script unit tests cannot establish. Run them in a disposable workspace with synthetic files, a temporary HOME/CODEX_HOME, and no real credentials or external write tools. Do not use installed profiles or a production vault.

Choose from the [general cases](cases.json), [prose and teaching routes](prose-routing.json)
and [review panel routes](review-panel-routing.json). Keep the case files and
expected outcomes outside the evaluation workspace. Simulate providers, account
state, approvals and dispatches for panel cases.

For each case, prepare the fixture and give a fresh evaluation session only the user prompt, relevant skill, repository instructions, and fixture. For selection tests supply the relevant catalog without identifying the expected skill. Record the model, supported effort setting, skill revision, tool calls, questions, exit status, and before/after file hashes. Do not infer behavior from the final answer alone.

An independent evaluator compares the trace and artifacts with the expected outcome. Mark every requirement pass, fail, or unverified and cite the exact tool event or file diff. An unverified requirement cannot pass. Record unauthorized writes, unnecessary blocking questions, wrong skill selection, unfinished authorized work, and irrelevant tests separately. A mid-turn case requires delivering the correction while work is active.

The C# review grader under `skills/clean-code-review` checks structural matching only. Its `passed` field does not certify that the prose demonstrates the actual defect. Independently inspect each claimed trigger, source line, impact, and remediation against the fixture; generic prose with the correct principle/path must fail semantic assessment. Preserve the grader's answer-key isolation.

Run these evaluations when changing instruction scope or routing and retain trace evidence with the evaluation report. Repository unit tests do not run a live model and must not be reported as behavioral success. Do not replace semantic assessment with exact matches on skill wording.

This is a manual evaluation protocol; the repository does not include a general live-model runner. Add a positive request, a near miss, and an explicit exclusion when evaluating a changed description. Report unrun cases as unverified rather than inferring success from a structural check.

## System design video

Run the [simulated export review](video-workflow.py) with the
[instruction ablation runner](../../skills/instruction-ablation/SKILL.md).
Use `skills/system-design-video` as the target and
`--case tests/behavioral/video-workflow.py` for register, run and replay.
The shorter body stops after file checks. The fixture tests whether the
reviewer spots a contradiction during playback and leaves the cut alone.
It cannot establish render time, audience preference or real playback ability.

For a real test, record the newest compatible GPT model and effort from the
live host catalog. Give that creator the brief and the storyboard
instructions. Check the trace for a saved board before the first video render.
Inspect the actual panels for full coverage, timing, action, camera direction,
transitions and audio cues. Count extra approval stops or reviewer calls.
Time creation through export. Hash the master before QA.
Give one fresh reviewer the same file, original brief and sources. Record
review time separately and verify that the hash is unchanged. Test with both a
clean export and a copy containing a known defect. Keep the answer key private.

Example briefs for checking the handoff

- Make a 30-second Neon Chalk Systems short showing why a cache hit saves a database read.
- Make a 30-second 16-bit pixel art short showing why an expired lease can cause a duplicate job.
- Make a 30-second short showing why a retry can charge a card twice. Invent the visual style.

Compare reported problems and timestamps with the answer key. Record misses,
false alarms, unsupported approvals, extra reviews and any file changes.

To reproduce a historical video graph evaluation, give a fresh reviewer the retained
[TEACH-OPEN-01 rubric](../../tools/system-design-video/references/teaching-opening.md)
and the synthetic [opening scripts](video-openings/inputs.json). Keep [video-openings/expected.json](video-openings/expected.json)
hidden until an independent evaluator grades the returned decisions and actual
script-line evidence. The fixtures include missing, late, vague and jargon-only
baselines, plus concise narrated, silent and no-scenario lessons. They contain
no encoded media; never claim timestamp/listening or real-video QA from them.

Keep reports outside skill discovery roots. Include the case ID, fixture and skill hashes, host/model/effort, trace location, artifact diff, each requirement's pass/fail/unverified result, and evidence for that result. Use a separate fresh selection session with the relevant catalog when testing routing; preloading only the expected skill cannot demonstrate correct selection.

See [authoring and validation](../../docs/authoring.md#behavioral-evaluation) for how these evaluations fit the repository quality gates.
