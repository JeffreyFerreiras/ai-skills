---
name: create-formal-verification-skill
description: "Formally verify real code and leave a project-local skill that reruns the check. Use when asked to formally verify, prove, model-check or exhaustively check existing code or a code change, such as \"model-check this race\", \"prove this invariant\", or whether code can double-process, lose updates, mishandle retries, get stuck, or break money or state rules. Not for a design, plan or spec, ordinary code review, writing unit tests, or debugging a failure already seen."
---

# Create a formal verification skill

A test checks the cases that someone thought to write. Formal verification checks every case in a stated scope: every order of steps in a model, every input up to a bound, or every input. This skill finds the part of the repo where that matters most, verifies one property of it, and leaves a project-local skill that lets the next agent check a change against that property. Write that skill for an agent who reads it cold, mid-change, and has never seen your work. The user must be able to trust the result and act on it without learning the verification language.

## List the actions and rules

Before you choose a tool or model anything, list every action and the rules each must keep. If the user named an area or a bug, start there. Otherwise, cover the parts of the repo where a bug costs the most. If a design check, such as `formal-verification-tla`, already produced a list, start from it. Take the rules from requirements, docs, and stated intent, not from what the code happens to do. Mark each rule you had to assume, and ask the user only what you cannot observe.

Then read the code against every rule on the list. Most bugs show up here.

## Choose the target from the list

A good target is a promise the code makes, where a break harms users and tests rarely reach the case that breaks it. Choose the strongest such target on the list, not the one that is easiest to verify.

## Let the question choose the tool

Pick the tool that answers the question at the lowest cost: a model checker, a proof assistant, an SMT-backed verifier, or another tool. Whether events can happen in a bad order usually suits a model checker over a small model of the design, and TLA+ is the default for that in any language. Whether the code itself behaves for every input, as with memory safety, overflow, or a data-structure invariant, usually suits a verifier that runs on the code. If no verifier runs on this language, say so, and test the real code with generated inputs, not a hand model of the function. A property that must hold at every size, where a bound is not enough, can need a proof, for example in Lean. Prefer a tool that the repo's developers can install and run, and tell the user why you chose it.

## What makes it good

- **True to the code.** Every part of the model or proof points to code that a reviewer can open. What the verification treats as one indivisible step is one indivisible step in the code. Names come from this repo.
- **Able to fail.** A check that you have never seen fail proves nothing. Show each property failing on a broken variant of the code it guards, such as a removed check or a reordered step.
- **Findings stay findings.** When the current code seems to break the property or any rule on the list, first confirm it on the real code with a failing test or direct reproduction. Where neither is practical, walk each step through the code and say that no test was run. Then report it with the counterexample in the code's terms. Until it is confirmed, call it suspected. A model result alone does not confirm a bug. Do not weaken the property or the model until it passes, and do not change product code unless the user asks.
- **Honest about scope.** Say what is verified, under which bounds and assumptions, and what is left out. A pass covers the model or the bound, not the whole system. Never rule out a rule, a suspected bug, or a tool finding without testing it. Reading the code alone rules nothing out. Report whatever you did not test as untested.
- **Readable without the tool.** State the property and the harm in one plain sentence each. Tell a counterexample as a short sequence of steps in the code's words.
- **Cheap to rerun.** One command, a reproducible tool version, and a run short enough that the next agent will use it on every relevant change.
- **Kept in step with the code.** Record which files and functions each check covers, and the commit at which you last confirmed that the verification describes them. When the covered code changes after that commit, the next agent can see that the verification needs another look.

## Generate the verify skill

Write a project-local skill with frontmatter that names the area and says when to use it. Without frontmatter, the skill never registers. From the skill alone, the next agent must be able to tell whether a change touches the verified code, run the check, tell a real bug from a modeling error, and update the verification when a change is intended. Put the coverage record and the sync commit in the skill, and tell the next agent to move the sync commit forward only after it confirms that the verification describes the code at the new commit. Use this repo's real commands, paths, and nouns, and leave no placeholders.

Keep the models or proofs, diagrams, and instructions together in that skill's folder. A harness or test that must build elsewhere can stay where it builds, linked from the skill.

If the check is a TLA+ model or a Lean proof, read every result with the `/statechart` skill, and tell the next agent to do the same. For TLA+, it shows each invariant violation the checker finds as its shortest path in plain words, and draws a chart of how the system moves between states. For Lean, it draws the lemmas and proof steps and marks any gaps. It works in a scratch folder outside the repo, so copy the finished model or proof and its charts into the generated skill's folder. If the host cannot invoke `/statechart`, find it by name in the host catalog or beside this skill and follow its `SKILL.md`. If it is missing, say so and continue without the charts. Refer to `/statechart` by name. Its commands, options, and file paths change between releases and machines, so copy none of them into the generated skill or its scripts.

## Prove it before you hand off

Follow the generated skill once, as the next agent would, on a scratch change that breaks the property in the real code. It must catch the break. Then drop the scratch change and confirm that the check is back where it started: passing, or failing only on the findings you will report. A verify skill that was never run is a draft. If the skill misses the break or a step does not run, fix the skill or the verification, not the scratch change.

## Hand off

Tell the user what you verified, which tool you used and why, the bounds, what the reading and the check found in plain words, confirmed or suspected, how to run it, and what it does not cover. Suggest a second target only if you found a close one. Point the user at `/maintain-formal-verification-skill` for bringing the verification back in line after changes that did not recheck it.

Adapted from [Lauren Tan's Pstack create-formal-verification-skill](https://github.com/cursor/plugins/blob/3f7f415a493a0d5d42c8a178469f0146e8e7f6a1/pstack/skills/create-formal-verification-skill/SKILL.md). Modified for this repository: lists actions and rules first, confirms bugs on the real code, reports what was not tested, and keeps models and diagrams with the generated skill. [MIT license](LICENSE.txt).
