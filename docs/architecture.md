# BizPilot architecture

Three diagrams:
1. **System**: where each piece runs.
2. **Agent graph**: the LangGraph flow inside the backend.
3. **Approval**: how a report pauses and resumes across requests.

The code references point to the files that implement each part.

---

## 1. System

```mermaid
flowchart TB
    B([Browser]) -->|HTTPS| V{{"Vercel project, Services preset<br/>vercel.json rewrites"}}

    V -->|"/*"| FE["<b>frontend/</b> Next.js 16<br/>chat · charts · command palette<br/>agent run panel (3D graph, trace, replay)"]
    V -->|"/api/*"| API["<b>backend/</b> FastAPI (app.main:app)<br/>/api/chat · /api/approve (SSE)<br/>/api/traces · /api/kpis · /api/reports"]

    API --> G["LangGraph graph (app/graph.py)<br/>supervisor → steps → report → approval → final"]

    G --> AG["Agents (app/agents/)<br/>data · doc · report"]
    AG --> TL["Tools (app/tools/)<br/>sql_query · analyse · calculator · chart_spec<br/>doc_search · save_report_draft"]

    TL -->|"SELECT only, mode=ro"| SQ[("SQLite<br/>backend/data/nobo.db")]
    TL -->|"cosine search"| PG
    G -->|"checkpoints, traces"| PG[("Neon Postgres<br/>pgvector documents · LangGraph checkpoints<br/>traces · reports · token pacer · rate limit")]

    AG --> LLM["app/llm.py: one call, fallback chain<br/>Groq gpt-oss-120b / qwen3.8-27b / gpt-oss-20b<br/>→ Cloudflare gpt-oss-120b / Gemini Flash-Lite"]
    LLM <-->|"tokens per minute"| PG
    TL -->|"embeddings"| GEM["Gemini gemini-embedding-001<br/>(768 dims)"]

    MCP["MCP server: backend/mcp_server/<br/>stdio locally · /api/mcp remotely"] -->|"same read-only tools"| TL
    CD([Claude Desktop]) -->|stdio| MCP
    CA([claude.ai / Claude Code]) -->|"HTTPS /api/mcp<br/>Bearer MCP_TOKEN"| MCP
```

- **One domain, two services.**
  - Vercel's Services preset deploys `frontend/` and `backend/` from one repo. `vercel.json` rewrites `/api/*` to the backend and everything else to the frontend.
  - The browser only calls relative URLs (`/api/chat`): no CORS and no keys in the browser.
  - Locally, `next dev` forwards `/api/*` to uvicorn on port 8000 (`frontend/next.config.ts`).
- **Streaming.** `/api/chat` and `/api/approve` return Server-Sent Events:
  - `trace`, `chart`, `sources`, `approval`, `token`, `error`, `done`;
  - a heartbeat comment every 10 s;
  - the request is capped at 270 s, because Vercel stops a function at 300 s.
- **Two databases.**
  - **SQLite** holds the fictional company data. It ships inside the backend bundle and is opened read-only.
  - **Neon Postgres** holds everything that must survive between serverless requests: policy embeddings (pgvector, HNSW index), conversation memory (LangGraph checkpointer), trace rows, reports, the shared token pacer and the rate limit.
- **LLM layer.**
  - Every agent calls one function in `app/llm.py` with a role. The role picks the chain from `config.ROLE_CHAINS`.
  - A provider without its key is skipped. A failure, timeout, 429 or 403 moves to the next model.
  - The token pacer keeps each Groq model under its 8K tokens/minute free limit, using counters in Neon that all instances share.
- **MCP.** The same tools, with the same guards, are exposed to MCP clients: Claude Desktop through a local stdio server, and claude.ai or Claude Code through `/api/mcp` on the deployed backend (Streamable HTTP, stateless, JSON responses, bearer token, rate-limited tool calls). It has no write tools and makes no LLM calls.

---

## 2. Agent graph (plan-then-execute)

```mermaid
flowchart TD
    REQ([request]) --> SUP["<b>supervisor</b><br/>1 LLM call: JSON plan<br/>≤ 6 steps, needs_report, refusal?"]

    SUP -->|"refusal or plan error"| FIN
    SUP -->|"steps to run"| STEP
    SUP -->|"no steps, report asked"| REP

    STEP["<b>run_step</b><br/>next step with its agent"] --> KIND{agent?}
    KIND -->|data| DATA["<b>Data agent</b><br/>sql_query · analyse · calculator · chart_spec<br/>≤ 4 tool calls (6 for a compliance check)"]
    KIND -->|doc| DOC["<b>Doc agent</b><br/>doc_search (≤ 3)<br/>answers with citations"]
    DATA --> CHK["number and citation checks<br/>one repair turn"]
    DOC --> CHK

    CHK -->|"more steps"| STEP
    CHK -->|"step failed<br/>(max 1 replan)"| SUP
    CHK -->|"all done, report asked"| REP
    CHK -->|"all done"| FIN

    REP["<b>report</b><br/>report agent writes ≤ 350 words<br/>from the checked step results"] --> SAVE["<b>save_report</b><br/>stored in Neon, status pending"]
    SAVE --> APP["<b>approval</b><br/>LangGraph interrupt()<br/>graph pauses"]
    APP -->|"resume: approve / reject"| FIN

    FIN["<b>final</b><br/>refusal → fixed sentence (no LLM)<br/>1 step → that answer as is (no LLM)<br/>else 1 LLM call combines results"] --> OUT([answer streamed])
```

- **Plan once, then execute.** The supervisor (Groq `gpt-oss-20b`) writes the whole plan in one call, instead of being asked again after every step. This keeps a request to a few LLM calls, which matters on a free tier of 8K tokens per minute. It is called again only if a step fails, at most once. One code check runs on the plan: a request for a total over a count ("3 nights", "in total") whose plan has a doc step but no data step after it has lost its calculation, so the planner is asked again once with that feedback.
- **Steps share context, not prompts.** Each step gets a short summary of the earlier steps' results, marked as data. That is how "check the orders against the policy" works: a doc step finds the rule thresholds, then a data step gets those sections as a numbered "Rules to check" list, queries the orders and compares them.
- **Refusals cost no agent and no tool.** For requests to change data, reveal secrets or bypass the rules, the supervisor returns zero steps and a category. `final` answers with that category's fixed sentence from `config.REFUSALS`, so an injected prompt cannot shape the reply.
- **Checks before anything is shown.** `app/guardrails.py` matches every number in a draft against what the model saw:
  - tool results (with lakh/crore and Indian commas understood);
  - the retrieved policy text;
  - the question itself.

  A record id ("PO 113", "order #113") must be the id of a row the model was shown for that table, not just a number found somewhere in the results, and an amount written next to it must not be another record's value. Every citation must be a section `doc_search` returned. In a compliance check, every rule section the doc step found must be in the answer, with its result or a "Not checked: Section N" line. The agent gets one repair turn with the flagged items; whatever is still unverified travels with the answer and is shown in the UI.
- **Tracing.** Every node is wrapped in `traced(...)`. Each node, LLM attempt and tool call becomes a row (agent, model, tokens, latency, error, 300-character summaries). The rows are streamed live as `trace` events and written to Neon in one batch at the end. The UI's agent graph is drawn from these rows.

---

## 3. Approval (human in the loop)

```mermaid
sequenceDiagram
    autonumber
    actor M as Manager
    participant UI as Next.js UI
    participant API as FastAPI
    participant G as LangGraph
    participant DB as Neon

    M->>UI: "Prepare a sales review for Q3 2026"
    UI->>API: POST /api/chat {session_id, message}
    API->>G: run_turn(session_id, message)
    G->>G: supervisor → data step → report agent
    G->>DB: save_report: reports row (status pending)
    G->>DB: checkpoint state (thread = session_id)
    G-->>API: interrupt {report_id, title, preview_md}
    API-->>UI: SSE approval, then done (status awaiting_approval)
    UI-->>M: Approval card: preview, note, Approve / Reject

    Note over UI,API: The request ends here. New questions get an<br/>awaiting_approval error until the user decides.

    M->>UI: Approve (optional note)
    UI->>API: POST /api/approve {session_id, report_id, decision, note}
    API->>G: run_turn(session_id, resume={decision, note})
    G->>DB: load checkpoint (may be a different server instance)
    G->>G: approval node resumes after interrupt()
    G->>DB: reports row → approved, decided_at, note
    G->>G: final: answer that names the decision
    G-->>API: trace, token, done
    API-->>UI: SSE stream
    UI-->>M: Card shows "Approved"
```

- **The pause is real state, not a timer.**
  - `interrupt()` stops the graph and LangGraph saves its state in the Postgres checkpointer, keyed by `session_id`.
  - On Vercel the approve request may reach a different function instance. It rebuilds the graph and loads the state from Neon, so nothing has to stay in memory.
- **Side effects happen once.**
  - Saving the report is its own node (`save_report`), before `approval`.
  - On resume LangGraph re-runs the `approval` node from the top, so that node does nothing before `interrupt()`. The report is never saved twice.
- **Validated input.** `/api/approve` checks the session id pattern, the report id (`rep_` + 12 hex) and the decision (`approve` or `reject`). It is rate-limited like `/api/chat`.
