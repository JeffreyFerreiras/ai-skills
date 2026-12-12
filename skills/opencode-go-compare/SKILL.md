---
name: opencode-go-compare
description: Compare OpenCode Go models on live price, speed, context, and benchmark data. Use when asked to build or check a comparison table for OpenCode Go models, including cost per task and benchmark scores. Do not use to choose a reasoning effort level or to delegate work through the OpenCode CLI.
---
# Compare OpenCode Go models

Fetch the current provider catalog with an empty query and limit 100. Follow next offsets until null. Report fetched and advertised totals. Stop on empty or failed lookup. Record retrieval dates. Never substitute an old snapshot.

Use named models, flagging inactive ones. Otherwise take up to eight newest active paid chat models. Mention free exclusions and displaced models. Collapse variants by model and identify the actual price tier. Contributor terms permit training on requests and responses. Disclose promotions and context thresholds with alternate rates.

Use Artificial Analysis (AA) per model. Try its normalized slug, then the index on failure. Follow deprecation links and record both slugs. Keep one effort throughout each column, requested or highest reported. Date columns. Tag AA, catalog (C), independent (I), vendor (V) or derived (D). Fill AA omissions from independent runs before vendors. Name harnesses and mark inherited scores with a dagger naming the predecessor when only the aggregate is current. Dash means checked and absent, never zero. Report failed URLs and errors separately and explain unreadable columns dropped.

Main table by model: index/version, rank, decode speed and measurement source, first token and first answer latency, vendor and catalog input/output per million, cache read/write from the same base catalog entry, AA derived task cost, output millions/task, total and active parameters, weights/license, context, exact variants including none and release date. Repeat columns for benchmarks: AA-LCR, Briefcase, GDPval, MRCR, DeepSWE, Terminal-Bench, CyberGym, Vals, HLE, GPQA and identical AA task cost.

In at most four short paragraphs compare tradeoffs for implementation and review. Decode speed differs from answer latency and provider measurements vary. Price a gate using uncached input, reusable prefix reads, and output at applicable catalog rates per million. AA task cost includes other token classes and cannot be inferred from output alone. Explain age and source limits. Refresh after about a month.
