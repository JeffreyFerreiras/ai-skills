---
name: notebooklm-video
description: Prepare an activation prompt, verify notebook source ingestion, or generate a NotebookLM video from an episode brief. Supports short lessons and longer cinematic case studies.
---

# NotebookLM video

Identify the episode, notebook, format and requested endpoint. Reuse the episode's `Production.md` as its editable brief. Use the [production document](assets/Production.md), inspected sources and the user's creative choices for a new brief. When resuming an older job, match its original submitted source and prompt before adapting the brief.

## Check prior cinematic productions before drafting

This section applies only to cinematic case studies. For packet-only requests, use local records only and leave the provider untouched. Otherwise, for System Design, inspect the existing System Design notebook on the intended account, including its sources and outputs, before considering a new notebook. A new episode or account switch alone does not justify a new notebook.

Follow the [cinematic guide](references/cinematic.md) before choosing a style or writing the script. Read comparable production documents in full, including their source instructions. Check saved activation prompts when available. Record the titles and conventions carried forward under Handoff. Sampled videos can inform pacing. A runtime correction does not change the style. Use the [production template](assets/Production.md) for structure and match the detail of prior productions. If prior documents are missing, identify and locate them before generating.

## Prepare the packet

Export the complete teaching text before the `## Handoff` heading to `<episode title> - source.txt`. Exclude the heading and everything after it, including paths, job history and QA notes. If you cannot save the export, give the exact import text in a separate copyable block. Keep the editable brief local.

Write a separate `Activation.txt` for the [short lesson](references/short.md) or [cinematic case study](references/cinematic.md). Name the production source, factual and style references, format, target duration and essential visual action. Use the intended import title until the notebook supplies its display title. Reuse the saved prompt for an unchanged request. Keep a submitted version when revising the source or prompt. For packet-only delivery, identify the import text, the prompt to paste, and the editable brief. Stop before upload.

## Upload or prepare for manual generation

1. Confirm the connected account and notebook. Read existing sources and outputs. Ask for a destination only when its identity is ambiguous.
2. Compare the export with the readable provider source, allowing for import formatting. Reuse matching content. Import missing material and distinguish revised sources from older ones. Wait until each intended source can be read and use its exact display title in the activation prompt. If ingestion fails, return the prepared packet and name the failed source.
3. For upload-only, set the intended production, factual and style sources and available generation settings. Reopen or independently read back the effective selection and settings for the user's manual Generate action. Return the packet and verified titles and IDs without submitting. If a control cannot be persisted or verified, say which one, give the exact sources to select and deselect and the settings to apply, and identify what the user must check before Generate. Keep other notebook content and sharing intact.

## Verify before every submission

Before Generate, including retries and account changes, compare the intended inputs with the effective selection. Resolve any mismatch and check again before spending quota.

1. Confirm the account, notebook ID and requested format. Read back the current production text and each intended reference. Match the revision by content, allowing import formatting. Record the role, exact display title, ID and revision or digest of each under Handoff.
2. For System Design cinematics use the current production document and the existing **Neon Chalk Systems** source unless the user explicitly chooses another style. Name both in the activation prompt. Add only factual sources the brief needs. A self-contained production document can supply all facts and still requires the style source.
3. Compare the exact set of expected IDs with the final Generate controls or explicit CLI/API source arguments. For the CLI pass one `-s` per intended ID. Check the effective prompt and settings too. Notebook membership, a source count or a style name in the prompt alone cannot prove selection. Exclude previous episodes, older revisions and unrelated sources.
4. Record the verified selection and settings before submission. If any required source is missing, unreadable, ambiguous or cannot be isolated, or the effective selection cannot be verified, withhold generation and report the specific gap with the packet. Never silently use all sources, omit the style sheet or substitute Explainer for Cinematic.

## Generate or resume

1. Match live jobs and the saved handoff by notebook, teaching content, selected source revisions, effective prompt and generation settings. Changes confined to Handoff leave those inputs intact. Preserve the exact submitted source and prompt for earlier jobs. Follow a matching running job and reconcile any ambiguous submission before starting another.
2. For authorized generation, follow "Verify before every submission" immediately before generating. Submit once per intended job and add the job ID and exact submitted prompt or digest to the verified Handoff record.
3. Check a completed match against the brief before reusing it. Use a recorded playback check for the same cut or inspect it now. Verify the visible payoff, required narration, actual duration and requested format against the user's limits and the selected format guide. Record the observed evidence, playback coverage, output location and whether the cut meets the brief. If playback is unavailable, give the job ID, last observed status and outstanding check.
4. Reuse a cut that meets the brief. For an incomplete or rejected cut, preserve the original output and inputs. If generation is authorized and a specific change can address the defect, record the change, make the corrected attempt and check it against the same brief. Skip corrections already tried for the same defect. If no viable correction is available or it fails, report the incomplete result, evidence and remaining limitation. When the user asks to see the original, return it with its recorded status.
5. Deliver the checked video or accessible link with the requested packet. For a full TikTok, include the checked MP4, a verified phone-accessible link to that MP4 in the owner's authorized private location, a 1080x1920 cover and a paste-ready caption. Record their current locations under `## Handoff`. If download or transfer is unavailable, give the accessible result and identify the pending delivery. Posting or expanding access requires separate authorization.
