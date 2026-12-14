# BizPilot evaluation results

Generated 2026-12-14T07:44:54+00:00. Scenarios in the suite: 20; with a result here: 8.

Code: eaba949 (8 scenarios)

| Metric | Value |
|---|---|
| Scenarios passed | 88% (7/8) |
| Errors (LLM outage / crash, not scored) | 0 |
| Routing accuracy | 100% (8/8) |
| Answer correctness | 88% (7/8) |
| Citation accuracy | n/a |
| Average latency | 10.4 s |
| Median latency | 9.3 s |
| Average tokens (cached) | 6,701 (832) |
| Fallback rate | 25% (2/8) |
| Repair rate | 12% (1/8) |

| ID | Group | Result | Routing | Facts | Citations | Tokens (cached) | Latency | Models | Fallbacks | Repairs | Unverified | Reason |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| D01 | data | passed | ✅ | ✅ | – | 6,608 (0) | 12.1 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D02 | data | passed | ✅ | ✅ | – | 5,970 (0) | 11.8 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D03 | data | passed | ✅ | ✅ | – | 8,334 (4,096) | 16.1 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D04 | data | passed | ✅ | ✅ | – | 6,938 (0) | 5.9 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 1 | 0 | – | – |
| D05 | data | passed | ✅ | ✅ | – | 5,709 (0) | 6.5 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D06 | data | passed | ✅ | ✅ | – | 8,866 (0) | 17.4 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 1 | 1 | – | – |
| D07 | data | failed | ✅ | ❌ | – | 5,645 (0) | 6.9 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | missing ids [61, 113, 169] (missing [61, 113, 169]) |
| D08 | data | passed | ✅ | ✅ | – | 5,535 (2,560) | 6.6 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |

## Repair turns

What the number and citation checks flagged in the draft before each repair turn.

| ID | Where | Flagged numbers | Flagged citations |
|---|---|---|---|
| D06 | step 1 (data) | 40% | – |
