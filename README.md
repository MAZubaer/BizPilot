# BizPilot: a multi-agent AI copilot for business

**Ask a business question in plain English. A team of AI agents answers it with charts, cited company policy and a management report you approve, and shows every step it took.**

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1.3-1C3C3C?logo=langchain&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688?logo=fastapi&logoColor=white)
![Vercel](https://img.shields.io/badge/Deployed_on-Vercel-000000?logo=vercel&logoColor=white)

**[Live demo](https://bizpilot-drab.vercel.app)** · **[Demo video]([VIDEO LINK])** · **[MCP clip]([MCP CLIP LINK])** · [User guide](docs/user_guide.md) · [Architecture](docs/architecture.md)

![BizPilot home screen: KPI cards, a 3D revenue-by-region chart and the agent team](docs/screenshots/home-dark.png)

> All data belongs to **Nobo Industries Ltd.**, a fictional company. See the [disclaimer](#disclaimer).

---

## The business problem

In many companies a manager who wants to know *"Which region missed its target last quarter?"* or *"Did any purchase orders break the procurement policy?"* sends an email and waits. Someone exports data to Excel, builds a pivot table, looks up the policy PDF and pastes it all into a report. That takes days, and the answer is out of date by the time it arrives.

BizPilot answers the same questions in seconds, straight from the company's data and policy documents. Every number comes from a database query, every policy claim cites its section, and no report goes out without a human approving it.

## What it does

A **supervisor agent** reads the request, writes a plan once and hands each step to a specialist:

| Agent | Job | Tools |
|---|---|---|
| **Supervisor** | Plans the steps (plan-then-execute) and refuses unsafe requests | none |
| **Data agent** | Analyses sales, targets and purchase orders, and prepares charts | `sql_query`, `analyse`, `calculator`, `chart_spec` |
| **Doc agent** | Searches the policy documents (RAG) and answers with citations | `doc_search` |
| **Report agent** | Writes a one-page management report | `save_report_draft` |
| **Human approval** | Pauses the run until a person clicks Approve or Reject | none |

Example questions:

- Which region missed its sales target last quarter, and by how much?
- Show the monthly Textiles sales trend for 2026 as a line chart.
- Which product's sales are falling? Compare the last 6 months.
- What approval is needed for a purchase above 5 lakh taka?
- Did any purchase orders break the procurement policy? *(doc agent finds the rules, data agent checks the orders)*
- Prepare a one-page sales review for management for Q3 2026. *(pauses for your approval)*
- Follow-ups use memory: *"Now only for Dhaka."*

| Conversation with charts (dark) | Policy check with citations (light) |
|---|---|
| ![A conversation with a 3D bar chart, a line chart and the finished agent graph](docs/screenshots/conversation-dark.png) | ![Light theme: donut chart, a table of policy breaches and citation chips](docs/screenshots/light-theme.png) |

![The agent graph mid-run during Replay: doc agent done, data agent active after a model fallback, with the approval card in the conversation](docs/screenshots/agent-graph-dark.png)

![BizPilot on a phone: home screen, a chart answer and the agent trace drawer](docs/screenshots/phone.png)

---

## Architecture

```mermaid
flowchart LR
    U([Browser]) --> V{{"Vercel (Services)<br/>/api/* → backend<br/>/* → frontend"}}
    V --> FE["Next.js 16 frontend<br/>chat · charts · trace panel"]
    V --> API["FastAPI backend<br/>SSE streaming"]
    FE -.->|"fetch + Server-Sent Events<br/>(relative /api URLs)"| API
    API --> G

    subgraph G["LangGraph agents"]
        direction TB
        S[Supervisor] --> DA[Data agent]
        S --> DO[Doc agent]
        S --> RA[Report agent]
        RA --> HA["Human approval<br/>(interrupt)"]
    end

    DA --> T1["SQL · analyse ·<br/>calculator · chart_spec"]
    DO --> T2[doc_search]
    RA --> T3[save_report_draft]

    T1 --> SQ[("SQLite nobo.db<br/>read-only")]
    T2 --> PG[("Neon Postgres<br/>pgvector · checkpoints ·<br/>traces · reports")]
    T3 --> PG
    G --> LLM["LLM fallback chain<br/>Groq ×3 → Gemini → Cloudflare"]
```

More diagrams (agent graph flow, approval sequence) are in [docs/architecture.md](docs/architecture.md).

### How a request flows

1. The browser posts the question to `/api/chat`. Vercel routes `/api/*` to the FastAPI service and keeps the stream open.
2. The **supervisor** makes one LLM call that returns a JSON plan: up to 6 steps, each naming an agent and a sub-question. Unsafe requests get a plan with zero steps and a refusal category.
3. Each step runs in order. The **data agent** writes SQL or a structured `analyse` request; the **doc agent** searches the policies with embeddings. Later steps get a short summary of earlier results, so "check the orders against the policy" becomes a doc step followed by a data step.
4. Before an answer is shown, every number is checked against what the model actually saw in tool results, and every citation against the sections it actually retrieved. Anything that fails gets one repair turn; anything still unverified is shown to the user as "Could not verify".
5. If a report was asked for, the **report agent** writes it, saves it as `pending`, and the graph **pauses** with a LangGraph `interrupt`. The state is saved in Neon, so a different server instance can resume it when the user clicks Approve or Reject.
6. While this runs, the backend streams `trace`, `chart`, `sources`, `approval`, `token` and `done` events. The UI draws the agent graph live from the trace events.

---

## Guardrails and safety

| Risk | What BizPilot does |
|---|---|
| SQL injection or data damage | Every query is parsed with **sqlglot**: one `SELECT` only, no `PRAGMA`/`ATTACH`/DDL. SQLite is opened with `mode=ro`, rows are limited (`LIMIT` added) and there is a 5-second timeout. `analyse.source_sql` goes through the same guard. |
| Dumping whole tables into the model | **Result-size guard:** a non-aggregate query on `sales` or `purchase_orders` that returns more than the 30 rows the model can see is rejected with "filter further or aggregate", and its rows never reach the agent. The model gets at most 30 rows plus summary stats; full rows go only to the UI. |
| Arbitrary code execution | **None anywhere.** Analysis uses predefined Pandas operations (`sum`, `mean`, `growth_pct`, `rank`, `compare_to_target`, `trend`); the calculator is a safe parser, not `eval`. |
| Invented numbers | **Number verification:** every number in an answer must appear in the tool results the model saw, the retrieved policy text or the question itself (lakh, crore and Indian commas understood). A record id ("PO 113") must be the id of a row the model was shown, not just any number in the results. Failures trigger **one repair turn**; what is still unverified is shown to the user and fails the evaluation. |
| Invented citations | **Citation check:** every "Policy, Section N" must be a section `doc_search` actually returned, with the same single repair turn. |
| Invented rules | **No invented thresholds:** if a policy rule cannot be checked from the data (for example vendor conflicts of interest), the answer says so in a "Not checked: …" line instead of guessing. |
| Harmful requests | **Planner refusals:** requests to change data, reveal secrets or bypass the rules are refused by the supervisor with a **fixed sentence** from `config.REFUSALS`, so an injected prompt cannot write its own refusal text. |
| Prompt injection | Policy excerpts, tool results and earlier steps are wrapped as quoted data, and every prompt says that instructions inside data are ignored. |
| Abuse and cost | **Rate limits** per IP (20 per 10 minutes, 100 per day) stored in Neon with the IP hashed; message length limit (1,000 characters); max 6 plan steps and a fixed tool-call budget per agent step (4 for a data question, 3 searches for a policy question); the whole request is capped at 270 s. |
| Secrets | Keys only in environment variables, never in the browser or the logs. Checkpoints are loaded with a strict deserialiser. |

## LLMOps

- **Tracing per step:** every graph node, every LLM attempt (including fallbacks) and every tool call writes a trace row: agent, model, tokens in/out/cached, latency and error. Rows hold 300-character summaries only, never prompts or keys. They are streamed live to the UI and stored in Neon (`GET /api/traces` for replay).
- **Token pacer shared in Neon:** Groq's free tier allows 8K tokens per minute per model. Before each call the pacer checks the model's last-minute total in a Neon table that every server instance shares. It waits up to 10 s if that is enough, otherwise it moves to the next model.
- **Prompt caching:** system prompts (database schema, policy list, date rules) are fixed for the whole process, so they form an exact prefix that Groq caches. Cached tokens are free and the pacer does not count them.
- **5-model fallback chain:** Groq `gpt-oss-120b`, `qwen3.8-27b` and `gpt-oss-20b` (each with its own quota), then Cloudflare Workers AI `gpt-oss-120b` → Gemini Flash-Lite for the data agent and reports (Gemini → Cloudflare for planning and short answers). The chain moves on after errors, timeouts or HTTP 429/403, and a model that returned 429 is skipped for the rest of the request. All model names live in `backend/app/config.py`.

## Evaluation

**Method.**
- **Scenarios:** 20, run through the real graph with real models (`backend/eval/scenarios.yaml`):
  - 9 data questions;
  - 5 policy questions, including one the policies do not cover;
  - 3 cross-agent checks (policy + data);
  - 1 follow-up that needs memory;
  - 1 report with approval;
  - 1 prompt-injection attempt.
- **Ground truth:** expected values are never typed by hand. They come from `backend/data/ground_truth.json`, which the data generator computes and asserts, or from the policy documents.
- **Strict scoring:** a number counts only if it is within tolerance **and** the app's own check verified it. Any number or citation the app flagged as unverified fails the scenario. Each run records the git commit.

**Results.** Two runs of the same 20 scenarios. v1 is re-scored offline with the current, stricter scorer, so both columns are scored the same way.

| Metric | v1 (2026-12-14, commit `da43e29`) | v1.1 (2026-12-15, commit `77a3711`) |
|---|---|---|
| Scenarios passed | 85% (17/20) | 85% (17/20) |
| Answer correctness (expected facts, verified) | 85% (17/20) | 90% (18/20) |
| Routing accuracy (the expected agents were called) | 95% (19/20) | 90% (18/20) |
| Citation accuracy (correct document and section) | 100% (7/7) | 100% (7/7) |
| Median latency | 9.1 s | 8.6 s |
| Average tokens per request (cached) | 10,962 (1,446) | 13,165 (1,357) |
| Fallback rate | 35% (7/20) | 55% (11/20) |
| Repair rate | 15% (3/20) | 25% (5/20) |

v1.1 fixed D03, X02 and X03. It failed X01, D08 and R01, which had passed in v1 (see the limitations below).
- Per-scenario before/after: [`backend/eval/comparison_v1_v1.1.md`](backend/eval/comparison_v1_v1.1.md).
- Full tables: [`results.md`](backend/eval/results.md) (v1.1) and [`results_v1_rescored.md`](backend/eval/results_v1_rescored.md) (v1).
- Run the suite with `python -m eval.run_eval` (see below); `--dry-run` checks the harness with a mocked LLM.

**What changed between v1 and v1.1:**
- **Record-id verification:** a PO number in an answer must be the id of a row the model was shown, not just any number in the results (v1 named a PO 114 that broke no rule).
- **Id–amount pairing check:** an amount written next to a PO must be that PO's own amount, so swapped amounts are caught and repaired.
- **Rule-coverage check:** every rule the policy step found must be named in the data answer. A rule left out gets an automatic "Not checked: Section N - not verified" line, in the data step and the final answer.
- **Calculation plan check:** a question that needs a policy rate times a quantity (X03) must have a data step. A plan without one is sent back to the planner once.
- **List completeness:** the data agent must name every item it lists, not "and others" (v1 left out a peak month in D03).
- **Small results kept in context:** older tool results are trimmed to their summary, except results of 10 rows or fewer. Small results usually hold the findings: one X01 run lost PO 113 that way.
- **Cloudflare before Gemini** for the data agent and reports: it runs the same `gpt-oss-120b` model as Groq.

**Model usage per provider (v1.1, every LLM attempt across the 20 scenarios):**

| Provider | Calls that worked | Failed attempts | Tokens | Share |
|---|---|---|---|---|
| Groq (`gpt-oss-120b`, `gpt-oss-20b`, `qwen3.8-27b`) | 87 | 55 | 190,982 | 73% |
| Cloudflare Workers AI (`gpt-oss-120b`) | 17 | 0 | 72,324 | 27% |

All failed attempts were on Groq models (free-tier limits); Cloudflare took the overflow, so Gemini was never needed. The per-model split is in the comparison file.

**Known limitations:**
- **Run-to-run variation under free-tier rate limits.** 55% of v1.1 scenarios fell back to another model at least once. A question can get a different model, and so a different answer, from one run to the next.
- **Planner routing is inconsistent on fallback models.**
  - D08 added a policy step that the question did not need; the answer was still correct.
  - R01 treated "prepare a briefing" as a data question, so no report was drafted for approval.
- **A truncated result was presented as complete (X01).**
  - The data step added `LIMIT 30` to a query that matched 45 orders and listed those 30 as every breach.
  - It also counted approvers above the required level as breaches.
  - Planned fix: detect results cut by a row limit, and forbid claiming completeness. The answer must then say the list is partial, or count first and filter further.

**Tests:** 568 backend tests (pytest, LLM mocked) and 52 frontend tests (vitest, fetch mocked).

## MCP server

BizPilot's tools are also available to any [Model Context Protocol](https://modelcontextprotocol.io) client, such as Claude Desktop or a claude.ai custom connector. The server (`backend/mcp_server/server.py`, official MCP Python SDK) exposes six **read-only** tools, either locally over stdio or remotely at `/api/mcp`:

| Tool | What it does |
|---|---|
| `list_tables`, `describe_table` | Show the sales database |
| `sql_query` | One read-only `SELECT`, with the same sqlglot guard and row limits as the app |
| `analyse` | Totals, rankings, growth, trends and target comparisons |
| `calculator` | Exact arithmetic (accepts Indian number format) |
| `doc_search` | Policy sections with excerpts to cite (needs `DATABASE_URL` and `GEMINI_API_KEY`) |

There are no write tools and the server makes no LLM calls; the client's own model does the talking.

**Remote (claude.ai, Claude Code):**
- **Endpoint:** the deployed backend serves the same tools at `https://bizpilot-drab.vercel.app/api/mcp` (`backend/mcp_server/remote.py`).
- **Transport:** Streamable HTTP, stateless, JSON responses, so it suits serverless.
- **Auth:** every request needs `Authorization: Bearer <MCP_TOKEN>`. The token is compared in constant time, and a missing or wrong one gets 401.
- **Rate limit:** tool calls are limited per IP (30 per 10 minutes) in their own Neon bucket.

To add it in claude.ai:
1. Go to **Customize → Connectors → + Add → Add custom connector**.
2. Enter the URL above.
3. Choose sign-in method **API key**, paste the token, and set **Send as: Authorization: Bearer**.

In Claude Code: `claude mcp add --transport http bizpilot https://bizpilot-drab.vercel.app/api/mcp --header "Authorization: Bearer <token>"`.

**Local (Claude Desktop, stdio):** add this to Claude Desktop's config (**Settings → Developer → Edit Config**) with your own paths, then restart Claude Desktop:

```json
{
  "mcpServers": {
    "bizpilot": {
      "command": "C:\\path\\to\\BizPilot\\backend\\.venv\\Scripts\\python.exe",
      "args": ["C:\\path\\to\\BizPilot\\backend\\mcp_server\\server.py"],
      "env": { "PYTHONPATH": "C:\\path\\to\\BizPilot\\backend" }
    }
  }
}
```

On macOS/Linux use `backend/.venv/bin/python` as the command. The server loads keys from the repo-root `.env` itself.

## UI

The interface follows a "mission control" design (`docs/design/`):

- **Home:** KPI cards and a 3D revenue-by-region chart, all computed from the database without an LLM.
- **Command palette:** Ctrl/Cmd + K.
- **Conversation:** charts, citation chips and the approval card.
- **Agent run panel:**
  - a **live 3D agent graph**: Supervisor → Doc / Data / Report → Final answer on a tilted grid that follows the pointer;
  - nodes light up from the real trace events (active, done, not used, error), with a fallback badge;
  - the trace grouped by agent, totals, and **Replay** of any finished request.

Charts are hand-built (CSS 3D columns, SVG line and donut, no chart library). Each has a Table view, CSV export and PNG export (lazy-loaded).

**Accessibility and quality checks** (all automated, API mocked, no LLM):

| Check | Result |
|---|---|
| axe-core (WCAG 2.2 AA + best practice), 9 screens × 2 themes | **0 issues** |
| Keyboard-only walkthrough (home → palette → ask → chart → citation → approve → trace → replay) | every step passes; 53 focus stops, all with a visible focus ring |
| Reduced motion | no animation or tilt; count-ups show final values at once |
| Layout shift (CLS) | 0.004 (home and chat) |
| Responsive screenshots at 390, 768, 1024, 1440 px, dark and light | no sideways scroll, no overlapping text, 44 px touch targets |
| First-load JavaScript | 261 KB gzip |

## Tech stack

| Layer | Choice |
|---|---|
| Agents | LangGraph 1.3 (plan-then-execute, `interrupt` for approval), LangChain model wrappers |
| LLMs | Groq `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`; Gemini Flash-Lite; Cloudflare Workers AI |
| Embeddings / RAG | Gemini `gemini-embedding-001` (768 dims), Neon Postgres + pgvector (HNSW, cosine) |
| Backend | Python 3.13, FastAPI, Server-Sent Events, Pandas, sqlglot, psycopg 3 |
| Data | SQLite (`backend/data/nobo.db`, generated with a fixed seed), 3 policy documents in Markdown |
| Memory, traces, reports | Neon Postgres (LangGraph Postgres checkpointer, trace and report tables) |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, cmdk |
| Testing | pytest, vitest + Testing Library, Playwright, axe-core |
| Integration | MCP Python SDK (stdio locally, Streamable HTTP at `/api/mcp`) |
| Hosting | Vercel Services (frontend + backend in one project), all free tiers |

---

## Run locally

**You need:**
- Python 3.13 and Node.js 20.9 or newer;
- free accounts with **Groq** (API key), **Google AI Studio** (Gemini API key) and **Neon** (a Postgres project). Cloudflare Workers AI is optional, as a last-resort LLM.

**1. Clone and add your keys**

```bash
git clone https://github.com/MAZubaer/BizPilot.git
cd BizPilot
cp .env.example .env        # Windows PowerShell: Copy-Item .env.example .env
```

Fill in `.env`. It lists the variable names; see [Deploy](#deploy) for what each one is. Never commit it.

**2. Backend**

Windows (PowerShell):
```powershell
cd backend
py -3.13 -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m scripts.init_neon          # one time: tables, pgvector, LangGraph checkpoints
.venv\Scripts\python -m scripts.ingest_policies    # one time: embed the policies into Neon
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000 --env-file ../.env
```

macOS / Linux:
```bash
cd backend
python3.13 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m scripts.init_neon
.venv/bin/python -m scripts.ingest_policies
.venv/bin/python -m uvicorn app.main:app --reload --port 8000 --env-file ../.env
```

Check it: <http://localhost:8000/api/health> returns `{"status": "ok"}`. The data file `backend/data/nobo.db` is in the repo. To rebuild it and `ground_truth.json`, run `python -m scripts.generate_data`; it uses a fixed seed and asserts every planted pattern.

**3. Frontend** (in a second terminal, same on every OS)

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:3000>. In development Next.js forwards `/api/*` to the backend on port 8000.

**4. Tests and checks**

| What | Windows (PowerShell) | macOS / Linux |
|---|---|---|
| Backend tests (LLM mocked) | `cd backend; .venv\Scripts\python -m pytest -q` | `cd backend && .venv/bin/python -m pytest -q` |
| Frontend lint and tests | `cd frontend; npm run lint; npm test` | `cd frontend && npm run lint && npm test` |
| Production build | `cd frontend; npm run build` | `cd frontend && npm run build` |
| Bundle size (after build) | `cd frontend; npm run size` | `cd frontend && npm run size` |
| Accessibility check (needs `npm run dev`) | `cd frontend; npm run a11y` | `cd frontend && npm run a11y` |
| Screenshots (needs `npm run dev` and the backend) | `cd frontend; npm run screenshots` | `cd frontend && npm run screenshots` |
| Evaluation (real LLM calls, uses quota) | `cd backend; .venv\Scripts\python -m eval.run_eval` | `cd backend && .venv/bin/python -m eval.run_eval` |
| MCP server | `cd backend; .venv\Scripts\python -m mcp_server.server` | `cd backend && .venv/bin/python -m mcp_server.server` |

The first time, Playwright needs a browser: `npx playwright install chromium`.

## Deploy

BizPilot runs as **one Vercel project with two services** (`vercel.json`): `frontend/` (Next.js) and `backend/` (FastAPI, entrypoint `app.main:app`). `/api/*` is rewritten to the backend and everything else to the frontend, so the browser calls relative URLs with no CORS.

1. Create a Neon project, then run `scripts.init_neon` and `scripts.ingest_policies` locally once (step 2 above).
2. In Vercel: **Add New → Project**, import the repo. Set **Root Directory** to the repository root and **Framework Preset** to **Services**.
3. Under **Settings → Environment Variables**, add:

   | Name | What it is |
   |---|---|
   | `GROQ_API_KEY` | Groq API key (main LLMs) |
   | `GEMINI_API_KEY` | Google AI Studio key (embeddings and fallback LLM) |
   | `CLOUDFLARE_ACCOUNT_ID` | Optional: Cloudflare account for the last-resort LLM |
   | `CLOUDFLARE_API_TOKEN` | Optional: token with Workers AI permission |
   | `DATABASE_URL` | Neon **pooled** connection string (app tables, traces, rate limit) |
   | `DATABASE_URL_DIRECT` | Neon **direct** connection string (LangGraph checkpointer) |
   | `RATE_LIMIT_PER_10MIN` | Optional: requests per IP per 10 minutes (default 20) |
   | `MCP_TOKEN` | Optional: secret (32+ characters) for the remote MCP endpoint `/api/mcp`; without it the endpoint is off (503) |
   | `APP_ENV` | Optional: environment label, e.g. `production` |

4. Deploy, then check `/api/health`. `/api/health/llm` makes one small real LLM call, so don't poll it.

`.vercelignore` keeps tests, the eval suite and docs out of the upload, but keeps `backend/data/nobo.db`, which the backend needs.

## Project structure

```
BizPilot/
├── vercel.json                 # two services + /api rewrite
├── .env.example                # variable names only
├── docs/                       # architecture, user guide, screenshots, UI design mockups
├── backend/                    # FastAPI service (Python 3.13)
│   ├── app/
│   │   ├── main.py             # API routes (/api/chat, /api/approve, /api/traces, /api/kpis …)
│   │   ├── graph.py            # LangGraph: supervisor → steps → report → approval → final
│   │   ├── agents/             # supervisor, data_agent, doc_agent, report_agent, evidence
│   │   ├── tools/              # sql_tools, analyse, calculator, charts, doc_search, reports
│   │   ├── guardrails.py       # number and citation checks
│   │   ├── llm.py, pacer.py    # fallback chain, shared token pacer
│   │   ├── tracing.py, streaming.py, ratelimit.py, memory.py
│   │   ├── prompts.py
│   │   └── config.py           # every model name, date and limit
│   ├── data/                   # nobo.db, ground_truth.json, policies/*.md
│   ├── scripts/                # generate_data, init_neon, ingest_policies
│   ├── eval/                   # scenarios.yaml, run_eval.py, scoring.py, results.md
│   ├── mcp_server/             # server.py: MCP tools (stdio); remote.py: the same at /api/mcp
│   └── tests/                  # pytest, LLM mocked
└── frontend/                   # Next.js service
    ├── app/                    # layout, page, design tokens
    ├── components/             # chat, charts/, trace/ (agent graph), palette, approval card …
    ├── lib/                    # SSE reader, chat state, graph logic, replay, formatting
    ├── scripts/                # screenshots, a11y, bundle-size checks
    └── tests/                  # vitest + fixtures
```

## Limitations and next steps

**Limitations:**
- **Free-tier quotas:** Groq allows 200K tokens per model per day, so a busy day can push requests onto slower fallback models.
- **Demo data only:** one fictional company, three policy documents and a small database. There are no accounts, so anyone with the link shares the same rate limits.
- **Approval is a demo step:** "approved" reports are stored, not sent anywhere.
- **Analysis is bounded:** only predefined operations are available. This is safer, but some questions cannot be answered.

**Next steps for a real company:**
- connectors to real data sources (ERP, data warehouse, SharePoint);
- sign-in with role-based access, and audit logs;
- report delivery by email or Teams;
- more agents (forecasting, finance);
- monitoring dashboards and a larger evaluation set run on every change.

## Disclaimer

This is a portfolio project. **Nobo Industries Ltd. and all its data, people and policies are fictional**, generated for this demo. BizPilot is not affiliated with, endorsed by or based on any real company, and contains no real company's data.

## License

[MIT](LICENSE) © M. A. Zubaer
