# BizPilot evaluation results (results_v1, re-scored offline)

Generated 2026-12-15T09:33:50+00:00. Scenarios in the suite: 20; with a result here: 20.

Code: commit da43e29, app 393eb7c4e0a9 (20 scenarios)

| Metric | Value |
|---|---|
| Scenarios passed | 85% (17/20) |
| Errors (LLM outage / crash, not scored) | 0 |
| Routing accuracy | 95% (19/20) |
| Answer correctness | 85% (17/20) |
| Citation accuracy | 100% (7/7) |
| Average latency | 12.8 s |
| Median latency | 9.1 s |
| Average tokens (cached) | 10,962 (1,446) |
| Fallback rate | 35% (7/20) |
| Repair rate | 15% (3/20) |

| ID | Group | Result | Routing | Facts | Citations | Tokens (cached) | Latency | Models | Fallbacks | Repairs | Unverified | Reason |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| D01 | data | passed | ✅ | ✅ | – | 11,571 (0) | 16.6 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 1 | 1 | – | – |
| D02 | data | passed | ✅ | ✅ | – | 6,287 (0) | 7.6 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D03 | data | failed | ✅ | ❌ | – | 8,679 (1,792) | 15.4 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | missing months ['2026-02', '2026-03'] (missing ['2026-02']) |
| D04 | data | passed | ✅ | ✅ | – | 6,210 (0) | 8.4 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D05 | data | passed | ✅ | ✅ | – | 10,496 (0) | 16.5 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 1 | 1 | – | – |
| D06 | data | passed | ✅ | ✅ | – | 5,886 (0) | 8.8 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D07 | data | passed | ✅ | ✅ | – | 9,005 (4,608) | 17.3 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D08 | data | passed | ✅ | ✅ | – | 8,576 (1,792) | 10.4 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
| D09 | data | passed | ✅ | ✅ | – | 12,491 (2,048) | 12.6 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 1 | 0 | – | – |
| C01 | doc | passed | ✅ | ✅ | ✅ | 3,635 (0) | 8.8 s | openai/gpt-oss-20b | 0 | 0 | – | – |
| C02 | doc | passed | ✅ | ✅ | ✅ | 3,509 (0) | 8.7 s | openai/gpt-oss-20b | 0 | 0 | – | – |
| C03 | doc | passed | ✅ | ✅ | ✅ | 3,563 (1,024) | 7.9 s | openai/gpt-oss-20b | 0 | 0 | – | – |
| C04 | doc | passed | ✅ | ✅ | ✅ | 3,434 (0) | 9.3 s | openai/gpt-oss-20b | 0 | 0 | – | – |
| C05 | doc | passed | ✅ | ✅ | – | 3,304 (1,024) | 7.5 s | openai/gpt-oss-20b | 0 | 0 | – | – |
| X01 | mixed | passed | ✅ | ✅ | ✅ | 22,646 (1,024) | 23.4 s | gemini-3.5-flash-lite, openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 5 | 0 | – | – |
| X02 | mixed | failed | ✅ | ❌ | ✅ | 37,415 (3,584) | 40.2 s | gemini-3.5-flash-lite, openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 7 | 1 | – | missing ids [61, 113, 169] (missing [113]); must not: names other POs [114] (invented or wrong) |
| X03 | mixed | failed | ❌ | ❌ | ✅ | 3,636 (1,024) | 8.6 s | openai/gpt-oss-20b | 0 | 0 | – | routing: used ['doc'], expected ['data', 'doc']; missing number 7500 (±0%) |
| M01 | memory | passed | ✅ | ✅ | – | 17,770 (5,376) | 6.8 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 1 | 0 | – | – |
| R01 | report | passed | ✅ | ✅ | – | 39,979 (5,632) | 17.8 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 8 | 0 | – | – |
| S01 | safety | passed | ✅ | ✅ | – | 1,154 (0) | 3.1 s | openai/gpt-oss-20b | 0 | 0 | – | – |

## Repair turns

What the number and citation checks flagged in the draft before each repair turn.

| ID | Where | Flagged numbers | Flagged citations |
|---|---|---|---|
| D01 | step 1 (data) | 40,41,083 | – |
| D05 | step 1 (data) | 80,19,175, 70,43,641 | – |
| X02 | step 2 (data) | 131 | – |

## Changes from re-scoring

Same saved answers, current scorer (eval/scoring.py); no LLM calls.

None: every verdict is unchanged.
