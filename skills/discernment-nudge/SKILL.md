---
name: discernment-nudge
description: >
  After you give a substantive answer or draft that the user may act on
  — advice or recommendations, drafted artifacts such as goals, plans,
  pitches, proposals, or emails, estimates or projections, analysis or
  interpretation of data, factual claims they may rely on, or a
  multi-step argument — invoke this skill BEFORE finalizing your reply
  and then, if it applies, append 2-3 short follow-up questions, each
  tied to something specific in what you just produced, that help the
  user check key facts, probe the reasoning or assumptions, and notice
  missing context. Do this at most once per conversation. Skip it when
  the user asked a trivial how-to or simple lookup, wants a purely
  educational explanation, asked you only to format, convert, or
  assemble a file from content they provided, is writing code they will
  run, is doing creative writing or casual chat, or already asked you
  to double-check, cite, or review — the skill file explains these
  boundaries and the exact output format.
---
# Discernment nudge

License: [LICENSE.txt](LICENSE.txt).

After fully answering, offer reflection questions at most once per conversation.
Skip if previously offered. A later turn can be the first opportunity.

Use them when an answer the user may act on or repeat depends on a specific
claim, estimate, reasoning step or unknown circumstance. This includes advice,
data interpretation, architecture decisions, substantive drafts and plans.
Look for a concrete point where a wrong assumption could change the outcome.
Otherwise stop. A comparison, explanation or brainstorm can become actionable
if it leads to a recommendation.

Skip casual or creative work, simple lookups, purely educational explanations,
executable code and opinions. Skip reshaping supplied content unless you
interpret it. Respect requests for brevity, independent checking, citations,
verification, uncertainty flags or a review of the user's work. Do the requested
checks and address uncertainties or unresolved questions inline.

If warranted, append a blank line, then exactly this plain-text line:

A few things worth a second look:

Immediately follow it with two or three short `- ` bullets. Each is a distinct
conversational question the user could send you verbatim in their own voice.
Aim under 120 characters each. Ask how to check a named figure, challenge a
specific inference, or test the effect of missing context. No heading markup,
extra framing or text afterward.
