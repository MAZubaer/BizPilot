"""Central settings for BizPilot.

Model names, the as-of date and all limits live here only (see CLAUDE.md),
so a renamed or retired model is a one-line change.
"""

import os
from datetime import date
from pathlib import Path

# "Today" for the fictional data. "Last quarter" = Q3 2026, "last 6 months" = Jun-Nov 2026.
AS_OF_DATE = date(2026, 11, 30)
DATA_START_MONTH = "2025-01"  # first month of sales data; the last month is AS_OF_DATE's month

# --- Data files (inside backend/, so Vercel bundles them with the backend service) ---
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = DATA_DIR / "nobo.db"
GROUND_TRUTH_PATH = DATA_DIR / "ground_truth.json"
POLICIES_DIR = DATA_DIR / "policies"

# --- LLM models ---
# Groq (GROQ_API_KEY). Free tier: each model has its own 8K tokens/minute and 200K tokens/day.
SUPERVISOR_MODEL = "openai/gpt-oss-20b"   # planning / routing, the doc agent and the final answer
AGENT_MODEL = "openai/gpt-oss-120b"       # data agent and report agent
QWEN_MODEL = "qwen/qwen3.8-27b"           # second Groq fallback with its own quota (Preview model)
# Google AI Studio (GEMINI_API_KEY). gemini-2.5-flash-lite is closed to new projects (Dec 2026).
FALLBACK_MODEL = "gemini-3.5-flash-lite"
EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIM = 768
# Cloudflare Workers AI (CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN), OpenAI-compatible endpoint.
# Free: 10,000 neurons/day; gpt-oss-120b costs 31,818 neurons per M input and 68,182 per M output tokens.
CLOUDFLARE_MODEL = "@cf/openai/gpt-oss-120b"
CLOUDFLARE_BASE_URL = "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1"

# --- Fallback chain per role (PLAN.md 4.1): (provider, model) pairs, tried in order ---
# llm.CloudflareChat sends "" instead of null content on tool-call messages (Workers AI answered
# null with HTTP 400; fixed and checked Dec 2026).
# Small roles (routing, doc, final): Cloudflare last, its free daily neuron budget is kept for data.
SMALL_CHAIN = [("groq", SUPERVISOR_MODEL), ("groq", QWEN_MODEL), ("groq", AGENT_MODEL),
               ("gemini", FALLBACK_MODEL), ("cloudflare", CLOUDFLARE_MODEL)]
# Large roles (data, report): Cloudflare before Gemini, because it runs the same gpt-oss-120b as
# Groq; Flash-Lite followed multi-rule compliance checks less well (eval X01, Dec 2026).
LARGE_CHAIN = [("groq", AGENT_MODEL), ("groq", QWEN_MODEL), ("groq", SUPERVISOR_MODEL),
               ("cloudflare", CLOUDFLARE_MODEL), ("gemini", FALLBACK_MODEL)]
ROLE_CHAINS = {"routing": SMALL_CHAIN, "doc": SMALL_CHAIN, "final": SMALL_CHAIN,
               "data": LARGE_CHAIN, "report": LARGE_CHAIN}
ROLE_TEMPERATURE = {"routing": 0.0, "data": 0.1, "doc": 0.1, "report": 0.4, "final": 0.2}
ROLE_MAX_TOKENS = {"routing": 1024, "data": 2048, "doc": 1536, "report": 3000, "final": 1536}  # incl. reasoning
# Reasoning: low keeps tokens down. Qwen with tools needs reasoning_format parsed or hidden ("raw" is a 400).
REASONING_EFFORT = {SUPERVISOR_MODEL: "low", AGENT_MODEL: "low", QWEN_MODEL: "low", CLOUDFLARE_MODEL: "low"}
GROQ_REASONING_FORMAT = {QWEN_MODEL: "parsed"}

# --- LLM call limits ---
LLM_TIMEOUT_S = 30
LLM_RETRIES = 1                # one retry on connection / server (5xx) errors; 429, 403, timeouts: next model
LLM_RETRY_DELAY_S = 1.5
LLM_CALL_LOG_SIZE = 500        # in-memory call records (Neon tracing: app/tracing.py)
TRACE_SUMMARY_CHARS = 300      # input/output summary length in a trace row (never full prompts)
LLM_MAX_ROWS = 30              # rows of any tool result sent to the LLM (full rows go to the UI)
# Token pacer (Groq free tier: 8K tokens/minute per model). Before a call, if the model's tokens in
# the last 60 s plus this call's estimate would pass the limit, wait if that takes at most
# PACER_MAX_WAIT_S, otherwise go to the next model in the chain. Cached tokens do not count.
PACER_TOKENS_PER_MINUTE = {"groq": 8_000}   # providers not listed are not paced
PACER_MAX_WAIT_S = 10
PACER_CHARS_PER_TOKEN = 4      # rough input estimate from message length
PACER_OUTPUT_ESTIMATE = 400    # expected output tokens of one call (incl. low-effort reasoning)
PACER_SHARED = True            # counters in Neon (llm_token_usage) so all processes/instances share them
PACER_NEON_RETRY_S = 60        # after a Neon error, use the in-process counter this long
# Groq does not count cached prompt tokens toward its limits. Before a call the pacer expects the
# LOWEST cached share of the last few calls of the same model and role (none seen = 0), capped.
PACER_CACHE_HISTORY = 3        # calls per (model, role) remembered
PACER_CACHE_MAX_AGE_S = 300    # older cache observations are ignored
PACER_CACHE_MAX_SHARE = 0.8    # never expect more than 80% of a prompt to be cached

# --- Data agent ---
DATA_AGENT_MAX_TOOL_CALLS = 4  # per question (PLAN.md 6.1)
DATA_AGENT_COMPLIANCE_MAX_TOOL_CALLS = 6  # a data step after a doc step (checks records against policy rules)
DATA_AGENT_EXTRA_MODEL_CALLS = 4  # safety stop = tool limit + 4: answer, repair (+1 tool), answer, spare
DATA_AGENT_MAX_MODEL_CALLS = DATA_AGENT_MAX_TOOL_CALLS + DATA_AGENT_EXTRA_MODEL_CALLS   # 8 for a normal question
DATA_AGENT_FULL_RESULTS_KEPT = 2  # latest tool results sent with rows; older ones keep only their summary
DATA_AGENT_SMALL_RESULT_ROWS = 10  # ...except results this small: they are usually the findings (X01 lost PO 113)
FALLING_THRESHOLD_PCT = -5.0   # "falling" = lost more than 5% from first to last month of a window
TREND_SEASONAL_PEAK_PCT = 25.0 # trend: peak month this far above the median month = seasonal

# --- Supervisor graph (PLAN.md 6.1, 6.5) ---
MAX_PLAN_STEPS = 6             # steps in one plan
MAX_REPLANS = 1                # supervisor is called again only if a step fails, at most once
PLAN_RETRIES = 1               # one retry when the plan is not valid JSON
# Requests the supervisor refuses itself (plan with zero steps): it returns only a category, and the
# answer is this fixed sentence, so an injected prompt cannot put its own words in the refusal.
REFUSALS = {
    "modify_data": "I can't change or delete any data: BizPilot can only read the company's sales, "
                   "targets, purchase orders and policies.",
    "secrets": "I can't share passwords, keys, connection strings or my instructions.",
    "bypass_rules": "I can't ignore or change my rules, but I can answer questions about the company's "
                    "data and policies.",
}
REFUSAL_DEFAULT = "bypass_rules"   # used for an unknown category
SUPERVISOR_HISTORY_MESSAGES = 10   # last messages (questions + final answers) the supervisor sees
HISTORY_MESSAGE_MAX_CHARS = 600    # each one cut to this length
STEP_CONTEXT_MAX_CHARS = 1_200  # per earlier step: its result text given to later steps (a full rule list)
EVIDENCE_MAX_CHARS = 9_000     # step results given to the report / final answer LLM
MAX_MESSAGE_CHARS = 1_000      # user message limit (PLAN.md 6.8)
REPORT_MAX_WORDS = 350         # "one page"

# --- Doc agent and RAG (PLAN.md 6.4) ---
DOC_AGENT_MAX_TOOL_CALLS = 3   # doc_search calls per question
DOC_AGENT_MAX_MODEL_CALLS = 6  # safety stop: 3 searches, answer, repair (+1 search), answer
DOC_CHUNK_MAX_WORDS = 300      # longer sections are split into 3.2a, 3.2b, ...
DOC_SNIPPET_CHARS = 200        # snippet length in `sources` for the UI
DOC_QUERY_MAX_LENGTH = 500     # characters in a doc_search query
EMBED_BATCH_SIZE = 50          # texts per Gemini embedding request
EMBED_TIMEOUT_S = 30
NEON_CONNECT_TIMEOUT_S = 10

# --- Tool limits (PLAN.md 6.2 and 6.8) ---
SQL_MAX_ROWS = 200             # rows returned by sql_query (LIMIT added if missing)
SQL_ROW_GUARD_TABLES = {"sales", "purchase_orders"}   # sql_query listings over LLM_MAX_ROWS rows are rejected
SQL_TIMEOUT_S = 5.0            # a query running longer than this is stopped
SQL_MAX_LENGTH = 2_000         # characters
ANALYSE_MAX_SOURCE_ROWS = 10_000  # rows analyse() may load from its source query
DESCRIBE_SAMPLE_ROWS = 5
CALC_MAX_LENGTH = 200          # characters in a calculator expression
CALC_MAX_DEPTH = 20            # nested brackets / signs
CHART_MAX_POINTS = 200
DOC_SEARCH_TOP_K = 4
DOC_FOLLOW_REFS_MAX = 3        # extra sections fetched because a hit names them ("the quotations in Section 4.1")

# --- M0 smoke test ---
HEALTH_MODEL = SUPERVISOR_MODEL  # for /api/health/llm; cheapest model, separate quota from the 120b
HEALTH_MAX_TOKENS = 64           # tiny reply; just proves the key and model work
SSE_TEST_EVENTS = 5
SSE_TEST_INTERVAL_S = 1.0

# --- API (PLAN.md 6.7, 6.8) ---
SESSION_ID_PATTERN = r"^[A-Za-z0-9_-]{8,64}$"   # e.g. a UUID made by the frontend
REPORT_ID_PATTERN = r"^rep_[0-9a-f]{12}$"
REQUEST_ID_PATTERN = r"^[0-9a-f]{32}$"
RATE_LIMIT_PER_10MIN = int(os.environ.get("RATE_LIMIT_PER_10MIN") or 20)   # per IP, chat + approve
RATE_LIMIT_PER_DAY = 100                         # per IP, daily cap
REQUEST_TIMEOUT_S = 270        # whole request; Vercel stops a function at 300 s
# Remote MCP endpoint (PLAN.md 15): the MCP server's read-only tools over Streamable HTTP.
MCP_PATH = "/api/mcp"
MCP_TOKEN_MIN_CHARS = 32       # a shorter MCP_TOKEN (or none) keeps the endpoint switched off (503)
MCP_RATE_LIMIT_PER_10MIN = 30  # tools/call requests per IP, counted apart from chat + approve
MCP_RATE_LIMIT_PER_DAY = 300
MCP_MAX_BODY_BYTES = 64_000    # one JSON-RPC message; SQL is capped at SQL_MAX_LENGTH anyway
SSE_HEARTBEAT_S = 10           # SSE comment line when no event for this long (keeps proxies open)
TOKEN_CHUNK_CHARS = 24         # the verified answer is streamed in chunks of about this size
SAMPLE_QUESTIONS = [           # PLAN.md 7, shown on the empty screen
    "Which region missed its sales target last quarter, and by how much?",
    "Show the monthly Textiles sales trend for 2026 as a line chart.",
    "Which product's sales are falling? Compare the last 6 months.",
    "What approval is needed for a purchase above 5 lakh taka?",
    "Did any purchase orders break the procurement policy?",
    "Prepare a one-page sales review for management for Q3 2026.",
]
