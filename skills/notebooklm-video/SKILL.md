---
name: notebooklm-video
description: Prepare an activation prompt, verify notebook source ingestion, or generate a NotebookLM video from an episode brief. Supports short lessons and longer cinematic case studies.
---

# NotebookLM video

Identify the requested endpoint, episode, notebook and format. Reuse its `Episodes/<title>/Production.md`. For a new episode with a topic or an older production packet, save the compact brief using the [production document](assets/Production.md), the inspected factual sources and the user's creative choices.

Choose the [short format](references/short.md) or [cinematic format](references/cinematic.md). Keep `Activation.txt` separate. Name the episode source, selected factual and style sources, format, target duration and essential visual action. Reuse the saved prompt if the request is unchanged. A packet-only request ends with the brief and prompt, using the intended source titles.

## Upload and generation

1. Verify the connected account and notebook. Read existing sources and outputs before importing or submitting. Ask for the destination only if its identity is ambiguous.
2. Use the teaching content before `## Handoff` in `Production.md` as the production source. Keep delivery notes, output links and review history local. Compare the teaching content with the readable provider source, allowing import formatting differences. Reuse matching content. Import missing material in a supported format and distinguish revised source titles from older ones.
3. Verify ingestion by reading each selected source. In `Activation.txt`, use the exact title NotebookLM displays for each selected source. An upload-only request ends with both files and the verified source identities. If a source failed, report it and preserve the packet.
4. Reuse a running or finished output when the notebook, teaching content, selected source revisions, effective prompt and generation settings match. Check the saved handoff and live job details. A playback note alone leaves those inputs intact. A different style, prompt or source revision calls for a new output when generation was requested. If an earlier submission is ambiguous, reconcile its status before resubmitting.
5. For a new job, select the current production source and its named factual and style references. Verify the effective source IDs and generation settings in the controls or submission parameters, excluding superseded and unrelated sources. If the available controls cannot isolate the intended sources, deliver the prepared packet and explain the limitation. Submit once. Record the job ID, notebook, selected source IDs and revisions, settings and submitted prompt or its digest under `## Handoff`. For a matching existing job, go directly to its status and playback. Keep unrelated notebook content and sharing intact.
6. Follow the job to a playable result. If access ends, report its ID, observed status and remaining check. Inspect the visible payoff, actual duration and requested format, and apply the selected format's delivery limits. Record playback coverage, deviations and output location under `## Handoff`. Return the requested video or accessible link, activation prompt and editable brief. Public posting and sharing changes require separate user intent.
