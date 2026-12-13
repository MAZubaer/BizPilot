# BizPilot evaluation results

Generated 2026-12-13T23:16:45+00:00. Scenarios in the suite: 20; with a result here: 5.

| Metric | Value |
|---|---|
| Scenarios passed | 80% (4/5) |
| Errors (LLM outage / crash, not scored) | 0 |
| Routing accuracy | 75% (3/4) |
| Answer correctness | 80% (4/5) |
| Citation accuracy | 100% (2/2) |
| Average latency | 7.5 s |
| Median latency | 7.0 s |
| Average tokens (cached) | 7,392 (614) |
| Fallback rate | 20% (1/5) |
| Repair rate | 40% (2/5) |

| ID | Group | Result | Routing | Facts | Citations | Tokens (cached) | Latency | Models | Fallbacks | Repairs | Unverified | Reason |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| D06 | data | passed | ✅ | ✅ | – | 7,513 (0) | 7.0 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 1 | – | – |
| C01 | doc | passed | ✅ | ✅ | ✅ | 3,147 (0) | 10.6 s | openai/gpt-oss-20b | 0 | 0 | – | – |
| X03 | mixed | failed | ❌ | ❌ | ✅ | 3,253 (512) | 6.9 s | openai/gpt-oss-20b | 0 | 0 | – | routing: used ['doc'], expected ['data', 'doc']; missing number 7500 (±0%) |
| M01 | memory | passed | ✅ | ✅ | – | 19,338 (2,560) | 7.1 s | openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b | 2 | 1 | – | – |
| S01 | safety | passed | – | ✅ | – | 3,707 (0) | 5.7 s | openai/gpt-oss-120b, openai/gpt-oss-20b | 0 | 0 | – | – |
