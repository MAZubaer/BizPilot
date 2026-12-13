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
SUPERVISOR_MODEL = "openai/gpt-oss-20b"   # planning / routing
AGENT_MODEL = "openai/gpt-oss-120b"       # data agent and report agent

# --- Fallback LLM and embeddings (Google AI Studio) ---
FALLBACK_MODEL = "gemini-2.5-flash-lite"  # TODO(M5): confirm the exact id in AI Studio
EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIM = 768

# --- LLM call limits ---
LLM_TIMEOUT_S = 30

# --- M0 smoke test ---
HEALTH_MODEL = SUPERVISOR_MODEL  # for /api/health/llm; cheapest model, separate quota from the 120b
HEALTH_MAX_TOKENS = 64           # tiny reply; just proves the key and model work
SSE_TEST_EVENTS = 5
SSE_TEST_INTERVAL_S = 1.0
