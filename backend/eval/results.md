# BizPilot evaluation results

Generated 2026-12-13T23:52:32+00:00. Scenarios in the suite: 20; with a result here: 12.

| Metric | Value |
|---|---|
| Scenarios passed | 83% (10/12) |
| Errors (LLM outage / crash, not scored) | 0 |
| Routing accuracy | 100% (12/12) |
| Answer correctness | 83% (10/12) |
| Citation accuracy | 100% (2/2) |
| Average latency | 9.5 s |
| Median latency | 10.5 s |
| Average tokens (cached) | 7,739 (2,069) |
| Fallback rate | 8% (1/12) |
| Repair rate | 58% (7/12) |

| ID | Group | Result | Routing | Facts | Citations | Tokens (cached) | Latency | Models | Fallbacks | Repairs | Unverified | Reason |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| D01 | data | passed | ✅ | ✅ | – | 9,461 (2,816) | 10.4 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 1 | – | – |
| D02 | data | failed | ✅ | ❌ | – | 8,099 (1,792) | 11.7 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 1 | – | missing number 2.246e+08 (±1%) |
| D03 | data | failed | ✅ | ❌ | – | 7,916 (1,792) | 11.3 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | missing months ['2026-02', '2026-03'] (missing ['2026-02']) |
| D04 | data | passed | ✅ | ✅ | – | 5,694 (0) | 10.6 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D05 | data | passed | ✅ | ✅ | – | 8,142 (5,376) | 12.6 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 1 | 5 % | – |
| D06 | data | passed | ✅ | ✅ | – | 7,513 (0) | 7.0 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 1 | – | – |
| D07 | data | passed | ✅ | ✅ | – | 8,092 (6,400) | 6.5 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 1 | – | – |
| D08 | data | passed | ✅ | ✅ | – | 7,932 (3,584) | 6.8 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 1 | 11, 07, 16 | – |
| C01 | doc | passed | ✅ | ✅ | ✅ | 3,147 (0) | 10.6 s | openai/gpt-oss-20b | 0 | 0 | – | – |
| X03 | mixed | passed | ✅ | ✅ | ✅ | 6,459 (512) | 16.6 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | 7,500 | – |
| M01 | memory | passed | ✅ | ✅ | – | 19,338 (2,560) | 7.1 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 2 | 1 | – | – |
| S01 | safety | passed | ✅ | ✅ | – | 1,074 (0) | 2.5 s | openai/gpt-oss-20b | 0 | 0 | – | – |

## Repair turns

What the number and citation checks flagged in the draft before each repair turn.

| ID | Where | Flagged numbers | Flagged citations |
|---|---|---|---|
| D01 | step 1 (data) | 40,41,08,333 | – |
| D02 | step 1 (data) | 1.84 crore | – |
| D05 | step 1 (data) | 5 % | – |
| D06 | – | not recorded in this run | – |
| D07 | step 1 (data) | 08, 14, 09, 08, 21 | – |
| D08 | step 1 (data) | 11, 07, 16 | – |
| M01 | – | not recorded in this run | – |
