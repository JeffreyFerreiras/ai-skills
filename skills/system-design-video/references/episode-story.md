# Tell one story across the episode

Keep the [teaching opening](teaching-opening.md). Explain the concept and what
the viewer will learn first. Then give the viewer a concrete reason to follow
the mechanism, and answer the same promise in the last teaching beat.

Before outlining the components, write a few sentences in the existing
production document about the starting situation, what matters or is uncertain,
what changes or is decided, and what the outcome means within its limits. The
thread can follow a request, record, system state, or design choice. An ordinary
read, a comparison under a shared constraint, or a choice between two supported
designs can carry the story.

In the storyboard, show what the viewer carries into each important beat and
what they leave knowing. Introduce components when they explain the next change.
Make that change or its result visible, and use it to motivate what comes next.
Across a cut or change of view, keep the relevant item, state, or decision
recognizable. Pay off the opening by showing what someone using or operating
the system sees change, or what a design achieves under the original constraint.
Connect any cost or limit to that outcome. Keep the chain short enough for the
approved runtime and teaching pace.

For a design lesson, the viewer might follow where one service can run when it
must keep serving through the loss of one zone. Show what colocating the copies
leaves exposed, what spreading them changes, and which dependencies still need
protection. The same constraint connects the views and motivates the decision.
The lesson can compare designs without depicting an outage.

## Test a decision with one changed condition

Show a crawler fetching a page to refresh a search index. On its next request,
`news.test` returns HTTP 429 with `Retry-After: 30`. In this simulation the
crawler pauses that host for 30 seconds. The header gives the delay. Applying
it to every path on the host is the scheduler's policy. A 429 alone specifies
neither the delay nor the scope.

While a headline on `news.test` waits, fetch a score from `sports.test` and a
recipe from `food.test`. Replay the same interval with the score moved to
`news.test/score`. Which page can the crawler still fetch? Keep the hosts
visible long enough to choose. Fetch the recipe and show why both news paths
wait. When the timer expires, pick the most urgent eligible page. This shows
why the crawler checks eligibility before priority.

## Cache-aside worked comparison

**Component tour.** “The app checks the cache. The cache stores copies. The
database holds product prices. The app writes to the cache and returns the
record. A cached copy can go stale.” Each sentence can match the diagram. The
viewer still has to infer which price a shopper sees and why.

**Connected lesson.** “With cache-aside, the app keeps a copy of data it reads so
it can reuse it. Follow two reads of the same product to see when the app can
skip a database lookup and which price the shopper sees.” A shopper opens
`product:42`. The cache is empty for that key, so the app fetches the $18 price,
saves a copy, and shows $18 on the page. Then the shop corrects the price to $16
in the database only. Another shopper opens the same product while the old copy
is still in the cache. Keep the same key visible across the two requests. Show
the app reuse the old copy on the second request and the page display $18.
“The shop corrected the price to sixteen dollars. The page still shows eighteen
because this read reused the old copy. Reusing the copy saved a lookup, and the
shop needs a way to keep it fresh enough for its prices.” The product, prices
and timing are illustrative.
Ground the mechanism and caveat in the
[cache-aside example](../assets/cache-miss-example.json).

## STORY-01 episode narrative review

In the existing narrative verdict at script/storyboard, rough full timeline,
and encoded final, use the material the viewer receives to reconstruct what
matters at the start, what changes or is decided and why, and how the ending
answers the opening promise. Cite script lines and storyboard scene IDs at the
plan stage, and media timestamps and actual inspection coverage at the media stages.
Use the intended audience's language and record the reconstruction before
checking it against the production outline. For silent videos use the visible
sequence and text.

Before consulting the brief, the narrative reviewer should be able to identify
who does the work, its purpose and the takeaway. Could a newcomer solve the
changed case before the reveal?

In the existing technical review, have the Senior Engineer trace the same
cases against the sources and stated simulation rules. Check which objects
share a restriction, when timers start and expire, and when work is complete.
Compare equal intervals. Label compressed time and replays. Check the visible
state on both sides of each boundary against any narration. Cite the final
result as well as the setup.

Request a focused repair when the reconstruction is a list of parts or adjacent
events, when the next step needs knowledge the viewer was never given, or when
the ending restates the topic without showing or explaining the promised result.
Point to the missing link or payoff and its audience impact. A successful hook,
individual scene, or off-diagram bridge cannot establish the full sequence.
Record any uninspected coverage in the existing gate. This criterion uses the
current narrative reviewer and shared stage budget.
