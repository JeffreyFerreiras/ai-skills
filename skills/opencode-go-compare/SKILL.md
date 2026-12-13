---
name: opencode-go-compare
description: Compare OpenCode Go models on live price, speed, context, and benchmark data. Use when asked to build or check a comparison table for OpenCode Go models, including cost per task and benchmark scores. Do not use to choose a reasoning effort level or to delegate work through the OpenCode CLI.
---
# Compare OpenCode Go models

Query the live `opencode-go` catalog with `query=""`, limit 100. Follow offsets until null. Report fetched and advertised totals and dates. Stop on failure or empty results. Never use snapshots.

Use named models, flagging inactive ones. Otherwise take up to eight newest active paid chat models. Mention free exclusions and displaced models. Collapse variants by model and identify the actual price tier. Contributor terms permit training on requests and responses. Disclose promotions and context thresholds with alternate rates.

Check Artificial Analysis (AA) by normalized slug, then index. Follow deprecation links and record both slugs.

Omit models with inaccessible reports from both tables, even if priced. List failures separately with model, URL and error. Keep partial reports. Dashes mean confirmed omissions, never errors or zero.

Date columns. Use one effort per column, requested or highest reported. Tag AA, catalog (C), independent (I), vendor (V) or derived (D). Prefer independent runs to vendors for AA gaps. Name harnesses. If only the aggregate is current, mark inherited scores with † and name the predecessor.

Main table by model: index/version, rank, decode speed and measurement source, first token and first answer latency, vendor and catalog input/output per million, cache read/write from the same base catalog entry, AA derived task cost, output millions/task, total and active parameters, weights/license, context, exact variants including none and release date. Repeat columns for benchmarks: AA-LCR, Briefcase, GDPval, MRCR, DeepSWE, Terminal-Bench, CyberGym, Vals, HLE, GPQA and identical AA task cost.

In at most four short paragraphs compare tradeoffs for implementation and review. Decode speed differs from answer latency and provider measurements vary. Price a gate using uncached input, reusable prefix reads, and output at applicable catalog rates per million. AA task cost includes other token classes and cannot be inferred from output alone. Explain age and source limits. Refresh after about a month.
