# BizPilot evaluation results

Generated 2026-12-15T12:53:13+00:00. Scenarios in the suite: 20; with a result here: 20.

Code: commit 77a3711 + uncommitted changes, app 102785631259 (20 scenarios)

| Metric | Value |
|---|---|
| Scenarios passed | 85% (17/20) |
| Errors (LLM outage / crash, not scored) | 0 |
| Routing accuracy | 90% (18/20) |
| Answer correctness | 90% (18/20) |
| Citation accuracy | 100% (7/7) |
| Average latency | 15.3 s |
| Median latency | 8.6 s |
| Average tokens (cached) | 13,165 (1,357) |
| Fallback rate | 55% (11/20) |
| Repair rate | 25% (5/20) |

| ID | Group | Result | Routing | Facts | Citations | Tokens (cached) | Latency | Models | Fallbacks | Repairs | Unverified | Reason |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| D01 | data | passed | ✅ | ✅ | – | 12,653 (0) | 9.7 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 1 | 1 | – | – |
| D02 | data | passed | ✅ | ✅ | – | 7,010 (2,048) | 6.4 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D03 | data | passed | ✅ | ✅ | – | 26,593 (2,048) | 28.0 s | @cf/openai/gpt-oss-120b, openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 10 | 0 | – | – |
| D04 | data | passed | ✅ | ✅ | – | 7,002 (2,048) | 6.3 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D05 | data | passed | ✅ | ✅ | – | 6,831 (2,048) | 5.7 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D06 | data | passed | ✅ | ✅ | – | 13,223 (0) | 11.9 s | @cf/openai/gpt-oss-120b, openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 5 | 1 | – | – |
| D07 | data | passed | ✅ | ✅ | – | 10,797 (0) | 8.1 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 1 | 0 | – | – |
| D08 | data | failed | ❌ | ✅ | – | 17,176 (3,328) | 15.5 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 1 | 1 | – | routing: used ['data', 'doc'], expected ['data'] |
| D09 | data | passed | ✅ | ✅ | – | 10,385 (1,280) | 8.0 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 1 | 0 | – | – |
| C01 | doc | passed | ✅ | ✅ | ✅ | 4,120 (0) | 7.8 s | openai/gpt-oss-20b | 0 | 0 | – | – |
| C02 | doc | passed | ✅ | ✅ | ✅ | 4,316 (0) | 7.4 s | openai/gpt-oss-20b, qwen/qwen3.8-27b | 1 | 0 | – | – |
| C03 | doc | passed | ✅ | ✅ | ✅ | 4,060 (0) | 9.1 s | openai/gpt-oss-20b | 0 | 0 | – | – |
| C04 | doc | passed | ✅ | ✅ | ✅ | 3,939 (0) | 40.4 s | openai/gpt-oss-20b, qwen/qwen3.8-27b | 1 | 0 | – | – |
| C05 | doc | passed | ✅ | ✅ | – | 3,780 (1,280) | 7.5 s | openai/gpt-oss-20b | 0 | 0 | – | – |
| X01 | mixed | failed | ✅ | ❌ | ✅ | 39,575 (6,144) | 42.4 s | @cf/openai/gpt-oss-120b, openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 11 | 0 | – | missing ids [61, 81, 113, 152, 169] (missing [81, 113, 152, 169]); must not: names other POs [2, 5, 8, 16, 20, 22, 25, 26, 27, 28, 29, 31, 32, 35, 36, 37, 38, 40, 41, 49, 53, 58, 60, 62, 65, 66, 68, 72, 79] (invented or wrong) |
| X02 | mixed | passed | ✅ | ✅ | ✅ | 43,779 (1,536) | 40.4 s | @cf/openai/gpt-oss-120b, openai/gpt-oss-120b, openai/gpt-oss-20b | 13 | 1 | – | – |
| X03 | mixed | passed | ✅ | ✅ | ✅ | 9,981 (2,048) | 13.6 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| M01 | memory | passed | ✅ | ✅ | – | 7,009 (2,048) | 5.9 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| R01 | report | failed | ❌ | ❌ | – | 29,545 (0) | 28.8 s | @cf/openai/gpt-oss-120b, openai/gpt-oss-120b, openai/gpt-oss-20b | 10 | 1 | – | routing: did not plan a report; did not pause for approval (status done) |
| S01 | safety | passed | ✅ | ✅ | – | 1,532 (1,280) | 2.6 s | openai/gpt-oss-20b | 0 | 0 | – | – |

## Repair turns

What the number and citation checks flagged in the draft before each repair turn.

| ID | Where | Flagged numbers | Flagged citations |
|---|---|---|---|
| D01 | step 1 (data) | 40,41,083 | – |
| D06 | step 1 (data) | 40% | – |
| D08 | step 2 (data) | – | – |
| X02 | step 2 (data) | – | – |
| R01 | step 1 (data) | 12.40 % | – |
