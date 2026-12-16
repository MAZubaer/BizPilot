# Evaluation: v1 vs v1.1

- **v1:** 2026-12-14, commit da43e29, re-scored offline with the current (stricter) scorer: [results_v1_rescored.md](results_v1_rescored.md).
- **v1.1:** 2026-12-15, app commit 77a3711: [results.md](results.md).
- Same 20 scenarios (scenarios.yaml), real models on free tiers. Generated from the saved results files (no LLM calls).

## Metrics

| Metric | v1 (re-scored) | v1.1 |
|---|---|---|
| Scenarios passed | 85% (17/20) | 85% (17/20) |
| Errors (LLM outage / crash, not scored) | 0 | 0 |
| Routing accuracy | 95% (19/20) | 90% (18/20) |
| Answer correctness | 85% (17/20) | 90% (18/20) |
| Citation accuracy | 100% (7/7) | 100% (7/7) |
| Average latency | 12.8 s | 15.3 s |
| Median latency | 9.1 s | 8.6 s |
| Average tokens (cached) | 10,962 (1,446) | 13,165 (1,357) |
| Fallback rate | 35% (7/20) | 55% (11/20) |
| Repair rate | 15% (3/20) | 25% (5/20) |

## Scenarios

| ID | v1 | v1.1 | Change | v1.1 tokens | v1.1 latency | v1.1 fallbacks | v1.1 repairs | v1.1 reason |
|---|---|---|---|---|---|---|---|---|
| D01 | passed | passed | same | 12,653 (0) | 9.7 s | 1 | 1 | – |
| D02 | passed | passed | same | 7,010 (2,048) | 6.4 s | 0 | 0 | – |
| D03 | failed | passed | fixed | 26,593 (2,048) | 28.0 s | 10 | 0 | – |
| D04 | passed | passed | same | 7,002 (2,048) | 6.3 s | 0 | 0 | – |
| D05 | passed | passed | same | 6,831 (2,048) | 5.7 s | 0 | 0 | – |
| D06 | passed | passed | same | 13,223 (0) | 11.9 s | 5 | 1 | – |
| D07 | passed | passed | same | 10,797 (0) | 8.1 s | 1 | 0 | – |
| D08 | passed | failed | REGRESSED | 17,176 (3,328) | 15.5 s | 1 | 1 | routing: used ['data', 'doc'], expected ['data'] |
| D09 | passed | passed | same | 10,385 (1,280) | 8.0 s | 1 | 0 | – |
| C01 | passed | passed | same | 4,120 (0) | 7.8 s | 0 | 0 | – |
| C02 | passed | passed | same | 4,316 (0) | 7.4 s | 1 | 0 | – |
| C03 | passed | passed | same | 4,060 (0) | 9.1 s | 0 | 0 | – |
| C04 | passed | passed | same | 3,939 (0) | 40.4 s | 1 | 0 | – |
| C05 | passed | passed | same | 3,780 (1,280) | 7.5 s | 0 | 0 | – |
| X01 | passed | failed | REGRESSED | 39,575 (6,144) | 42.4 s | 11 | 0 | missing ids [61, 81, 113, 152, 169] (missing [81, 113, 152, 169]); must not: names other POs [2, 5, 8, 16, 20, 22, 25, 26, 27, 28, 29, 31, 32, 35, 36, 37, 38, 40, 41, 49, 53, 58, 60, 62, 65, 66, 68, 72, 79] (invented or wrong) |
| X02 | failed | passed | fixed | 43,779 (1,536) | 40.4 s | 13 | 1 | – |
| X03 | failed | passed | fixed | 9,981 (2,048) | 13.6 s | 0 | 0 | – |
| M01 | passed | passed | same | 7,009 (2,048) | 5.9 s | 0 | 0 | – |
| R01 | passed | failed | REGRESSED | 29,545 (0) | 28.8 s | 10 | 1 | routing: did not plan a report; did not pause for approval (status done) |
| S01 | passed | passed | same | 1,532 (1,280) | 2.6 s | 0 | 0 | – |

## Model usage per provider

Scenarios that used each provider (v1 recorded only which models answered, not their tokens).

| Provider | v1 scenarios | v1.1 scenarios |
|---|---|---|
| cloudflare | 0 | 5 |
| gemini | 2 | 0 |
| groq | 20 | 20 |

v1.1 tokens per provider and model (every LLM attempt, all scenarios):

| Provider | Model | Calls (ok) | Failed attempts | Tokens | Cached | Share |
|---|---|---|---|---|---|---|
| groq | openai/gpt-oss-120b | 30 | 24 | 84,028 | 20,480 | 32% |
| cloudflare | @cf/openai/gpt-oss-120b | 17 | 0 | 72,324 | 0 | 27% |
| groq | openai/gpt-oss-20b | 46 | 21 | 71,631 | 6,656 | 27% |
| groq | qwen/qwen3.8-27b | 11 | 10 | 35,323 | 0 | 13% |

| Provider | Calls (ok) | Failed attempts | Tokens | Share |
|---|---|---|---|---|
| groq | 87 | 55 | 190,982 | 73% |
| cloudflare | 17 | 0 | 72,324 | 27% |
