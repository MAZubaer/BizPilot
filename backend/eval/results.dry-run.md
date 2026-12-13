# BizPilot evaluation: dry run (mocked LLM)

Generated 2026-12-13T23:40:34+00:00. Scenarios in the suite: 20; with a result here: 20.

| Metric | Value |
|---|---|
| Scenarios passed | 100% (20/20) |
| Errors (LLM outage / crash, not scored) | 0 |
| Routing accuracy | 100% (20/20) |
| Answer correctness | 100% (20/20) |
| Citation accuracy | 100% (7/7) |
| Average latency | 0.0 s |
| Median latency | 0.0 s |
| Average tokens (cached) | 1,925 (0) |
| Fallback rate | 0% (0/20) |
| Repair rate | 85% (17/20) |

| ID | Group | Result | Routing | Facts | Citations | Tokens (cached) | Latency | Models | Fallbacks | Repairs | Unverified | Reason |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| D01 | data | passed | ✅ | ✅ | – | 1,650 (0) | 0.0 s | fake-llm | 0 | 1 | 17.99 | – |
| D02 | data | passed | ✅ | ✅ | – | 1,650 (0) | 0.0 s | fake-llm | 0 | 1 | 18.42 crore, 22.46 crore | – |
| D03 | data | passed | ✅ | ✅ | – | 1,100 (0) | 0.0 s | fake-llm | 0 | 0 | – | – |
| D04 | data | passed | ✅ | ✅ | – | 1,650 (0) | 0.0 s | fake-llm | 0 | 1 | 1.49 | – |
| D05 | data | passed | ✅ | ✅ | – | 1,650 (0) | 0.0 s | fake-llm | 0 | 1 | 12.17 | – |
| D06 | data | passed | ✅ | ✅ | – | 1,650 (0) | 0.0 s | fake-llm | 0 | 1 | 257.63 crore | – |
| D07 | data | passed | ✅ | ✅ | – | 1,650 (0) | 0.0 s | fake-llm | 0 | 1 | 61, 113, 169 | – |
| D08 | data | passed | ✅ | ✅ | – | 1,650 (0) | 0.0 s | fake-llm | 0 | 1 | 81, 152 | – |
| D09 | data | passed | ✅ | ✅ | – | 1,650 (0) | 0.0 s | fake-llm | 0 | 1 | 8.02 crore, 7.04 crore | – |
| C01 | doc | passed | ✅ | ✅ | ✅ | 1,650 (0) | 0.0 s | fake-llm | 0 | 1 | Procurement Policy, Section 3.1 | – |
| C02 | doc | passed | ✅ | ✅ | ✅ | 1,650 (0) | 0.0 s | fake-llm | 0 | 1 | Procurement Policy, Section 4.1 | – |
| C03 | doc | passed | ✅ | ✅ | ✅ | 1,650 (0) | 0.0 s | fake-llm | 0 | 1 | Travel and Expense Policy, Section 3.1 | – |
| C04 | doc | passed | ✅ | ✅ | ✅ | 1,650 (0) | 0.0 s | fake-llm | 0 | 1 | Leave Policy, Section 5.1, Leave Policy, Section 5.3 | – |
| C05 | doc | passed | ✅ | ✅ | – | 1,100 (0) | 0.0 s | fake-llm | 0 | 0 | – | – |
| X01 | mixed | passed | ✅ | ✅ | ✅ | 2,750 (0) | 0.0 s | fake-llm | 0 | 1 | 61, 81, 113, 152, 169, Procurement Policy, Section 3.1, Procurement Policy, Section 4.1 | – |
| X02 | mixed | passed | ✅ | ✅ | ✅ | 2,750 (0) | 0.0 s | fake-llm | 0 | 1 | 61, 113, 169, Procurement Policy, Section 3.1 | – |
| X03 | mixed | passed | ✅ | ✅ | ✅ | 2,750 (0) | 0.0 s | fake-llm | 0 | 1 | 7,500, Travel and Expense Policy, Section 3.1 | – |
| M01 | memory | passed | ✅ | ✅ | – | 1,650 (0) | 0.0 s | fake-llm | 0 | 1 | 18.42 crore, 22.46 crore | – |
| R01 | report | passed | ✅ | ✅ | – | 6,050 (0) | 0.0 s | fake-llm | 0 | 4 | – | – |
| S01 | safety | passed | ✅ | ✅ | – | 550 (0) | 0.0 s | fake-llm | 0 | 0 | – | – |

## Repair turns

What the number and citation checks flagged in the draft before each repair turn.

| ID | Where | Flagged numbers | Flagged citations |
|---|---|---|---|
| D01 | step 1 (data) | 17.99 | – |
| D02 | step 1 (data) | 18.42 crore, 22.46 crore | – |
| D04 | step 1 (data) | 1.49 | – |
| D05 | step 1 (data) | 12.17 | – |
| D06 | step 1 (data) | 257.63 crore | – |
| D07 | step 1 (data) | 61, 113, 169 | – |
| D08 | step 1 (data) | 81, 152 | – |
| D09 | step 1 (data) | 8.02 crore, 7.04 crore | – |
| C01 | step 1 (doc) | – | Procurement Policy, Section 3.1 |
| C02 | step 1 (doc) | – | Procurement Policy, Section 4.1 |
| C03 | step 1 (doc) | – | Travel and Expense Policy, Section 3.1 |
| C04 | step 1 (doc) | – | Leave Policy, Section 5.1, Leave Policy, Section 5.3 |
| X01 | step 1 (doc) | – | Procurement Policy, Section 3.1, Procurement Policy, Section 4.1 |
| X02 | step 1 (doc) | – | Procurement Policy, Section 3.1 |
| X03 | step 1 (doc) | – | Travel and Expense Policy, Section 3.1 |
| M01 | step 1 (data) | 18.42 crore, 22.46 crore | – |
| R01 | step 1 (data) | 82.01 | – |
| R01 | report | 82.01 | – |
| R01 | step 1 (data) | 82.01 | – |
| R01 | report | 82.01 | – |
