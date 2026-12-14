# BizPilot evaluation results

Generated 2026-12-14T07:55:59+00:00. Scenarios in the suite: 20; with a result here: 7.

Code: commit 28f86c6, app 29350d4d778a (7 scenarios)

| Metric | Value |
|---|---|
| Scenarios passed | 86% (6/7) |
| Errors (LLM outage / crash, not scored) | 0 |
| Routing accuracy | 100% (7/7) |
| Answer correctness | 86% (6/7) |
| Citation accuracy | n/a |
| Average latency | 9.0 s |
| Median latency | 8.8 s |
| Average tokens (cached) | 7,903 (1,280) |
| Fallback rate | 29% (2/7) |
| Repair rate | 14% (1/7) |

| ID | Group | Result | Routing | Facts | Citations | Tokens (cached) | Latency | Models | Fallbacks | Repairs | Unverified | Reason |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| D01 | data | passed | ✅ | ✅ | – | 6,656 (1,536) | 9.8 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D02 | data | passed | ✅ | ✅ | – | 6,886 (0) | 9.6 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 1 | 0 | – | – |
| D03 | data | passed | ✅ | ✅ | – | 8,400 (768) | 8.2 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D04 | data | passed | ✅ | ✅ | – | 5,910 (2,560) | 8.1 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D05 | data | passed | ✅ | ✅ | – | 5,656 (768) | 6.3 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D06 | data | passed | ✅ | ✅ | – | 13,241 (0) | 11.9 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 4 | 1 | 20,42,13,2077, 10,27,17,5425 | – |
| D07 | data | failed | ✅ | ❌ | – | 8,570 (3,328) | 8.8 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | missing ids [61, 113, 169] (missing [61, 113, 169]) |

## Repair turns

What the number and citation checks flagged in the draft before each repair turn.

| ID | Where | Flagged numbers | Flagged citations |
|---|---|---|---|
| D06 | step 1 (data) | 20,42,13,2077, 10,27,17,5425, 40% | – |
