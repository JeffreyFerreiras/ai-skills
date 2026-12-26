---
name: suggest-next-actions
description: Recommend the next action for the active task when explicitly invoked. Use the current conversation and supplied context.
---

# Suggest Next Actions

Use the active conversation and supplied context to identify the current goal,
confirmed progress, and what remains. Honor the latest scope, priorities,
authorization, and budgets. Treat plans and attempts as unfinished until the
conversation confirms the outcome. Name any gap that materially affects the advice.

Lead with one concrete recommended next action and a brief reason. Name any
actual blocker or required authorization that affects it. Offer choices only
when a useful decision remains. Give up to three choices labeled A, B, and C,
with the recommendation first and a short description of each outcome. Treat a
later single-letter reply as selecting the matching option in the latest
applicable menu, regardless of case. Handle free text as ordinary steering.
While a decision is unanswered and still relevant, keep the same choices and
letter assignments across side questions. Do not suggest new options until the
user answers or the decision no longer applies.
If the task is complete, say so and stop.

A bare invocation is advice only. Do not use tools, read other conversations,
resume or expand work, spend money or budget, or deploy anything. Handle any
explicit request for action or fresh verification separately under the existing
scope, permissions, and budget.
