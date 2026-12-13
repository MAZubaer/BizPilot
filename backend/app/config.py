"""Central settings for BizPilot.

Model names, the as-of date and all limits live here only (see CLAUDE.md),
so a renamed or retired model is a one-line change.
"""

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

# --- LLM models (Groq) ---
SUPERVISOR_MODEL = "openai/gpt-oss-20b"   # planning / routing and the doc agent
AGENT_MODEL = "openai/gpt-oss-120b"       # data agent and report agent

# --- Fallback LLM and embeddings (Google AI Studio) ---
# gemini-2.5-flash-lite is closed to new projects (AI Studio models page, Dec 2026).
FALLBACK_MODEL = "gemini-3.5-flash-lite"
EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIM = 768

# --- Model per role (PLAN.md 6.3). Fallback order: role model -> other Groq model -> Gemini ---
ROLE_MODELS = {"routing": SUPERVISOR_MODEL, "data": AGENT_MODEL, "doc": SUPERVISOR_MODEL,
               "report": AGENT_MODEL}
ROLE_TEMPERATURE = {"routing": 0.0, "data": 0.1, "doc": 0.1, "report": 0.4}
ROLE_MAX_TOKENS = {"routing": 1024, "data": 2048, "doc": 1536, "report": 3000}  # incl. reasoning
GROQ_REASONING_EFFORT = "low"  # gpt-oss: low / medium / high; low keeps tokens down

# --- LLM call limits ---
LLM_TIMEOUT_S = 30
LLM_RETRIES = 1                # one retry on timeouts / server errors (not on 429)
LLM_RETRY_DELAY_S = 1.5
LLM_CALL_LOG_SIZE = 500        # in-memory call records (Neon tracing comes in M6)
LLM_MAX_ROWS = 30              # rows of any tool result sent to the LLM (full rows go to the UI)

# --- Data agent ---
DATA_AGENT_MAX_TOOL_CALLS = 4  # per question (PLAN.md 6.1)
DATA_AGENT_MAX_MODEL_CALLS = 8 # safety stop; normal worst case is 7: 4 tool turns, answer, repair (+1 tool), answer
FALLING_THRESHOLD_PCT = -5.0   # "falling" = lost more than 5% from first to last month of a window
TREND_SEASONAL_PEAK_PCT = 25.0 # trend: peak month this far above the median month = seasonal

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
SQL_TIMEOUT_S = 5.0            # a query running longer than this is stopped
SQL_MAX_LENGTH = 2_000         # characters
ANALYSE_MAX_SOURCE_ROWS = 10_000  # rows analyse() may load from its source query
DESCRIBE_SAMPLE_ROWS = 5
CALC_MAX_LENGTH = 200          # characters in a calculator expression
CALC_MAX_DEPTH = 20            # nested brackets / signs
CHART_MAX_POINTS = 200
DOC_SEARCH_TOP_K = 4

# --- M0 smoke test ---
HEALTH_MODEL = SUPERVISOR_MODEL  # for /api/health/llm; cheapest model, separate quota from the 120b
HEALTH_MAX_TOKENS = 64           # tiny reply; just proves the key and model work
SSE_TEST_EVENTS = 5
SSE_TEST_INTERVAL_S = 1.0
