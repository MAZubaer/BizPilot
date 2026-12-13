"""One LLM entry point for every agent: invoke_llm(role, messages, tools).

Fallback order (PLAN.md 6.3): the Groq model for the role -> the other Groq model -> Gemini Flash-Lite.
  - HTTP 429 (rate limit): go straight to the next model; retrying would hit the same limit.
  - Timeouts, connection and server errors: retry once after a short delay, then the next model.
  - Any other error: the next model.
A provider whose API key is not set is skipped. Every attempt (model, tokens in/out,
latency, error) is recorded in memory; tracing to Neon comes in M6.
"""

import os
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Literal, Sequence

import groq
from google.genai import errors as genai_errors
from langchain_core.messages import AIMessage, BaseMessage

from app import config

Role = Literal["routing", "data", "doc", "report", "final"]


class LLMUnavailableError(RuntimeError):
    """Every model in the fallback chain failed (or no API key is set)."""

    def __init__(self, message: str, calls: list["CallRecord"] | None = None):
        super().__init__(message)
        self.calls = calls or []


@dataclass
class CallRecord:
    role: str
    provider: str
    model: str
    ok: bool
    latency_ms: int
    tokens_in: int = 0
    tokens_out: int = 0
    tokens_cached: int = 0   # part of tokens_in served from the provider's prompt cache
    attempt: int = 1
    error: str | None = None


@dataclass
class LLMResponse:
    message: AIMessage
    calls: list[CallRecord] = field(default_factory=list)  # every attempt, failed ones included

    @property
    def model(self) -> str:
        return self.calls[-1].model


CALL_LOG: deque[CallRecord] = deque(maxlen=config.LLM_CALL_LOG_SIZE)


def model_chain(role: Role) -> list[tuple[str, str]]:
    """(provider, model) pairs to try in order, skipping providers without an API key."""
    primary = config.ROLE_MODELS[role]
    other = config.AGENT_MODEL if primary == config.SUPERVISOR_MODEL else config.SUPERVISOR_MODEL
    chain = []
    if os.environ.get("GROQ_API_KEY"):
        chain += [("groq", primary), ("groq", other)]
    if os.environ.get("GEMINI_API_KEY"):
        chain.append(("gemini", config.FALLBACK_MODEL))
    return chain


def build_model(provider: str, model: str, role: Role):
    """Create the LangChain chat model. Retries are off here: invoke_llm handles them."""
    common = {"temperature": config.ROLE_TEMPERATURE[role], "max_tokens": config.ROLE_MAX_TOKENS[role],
              "timeout": config.LLM_TIMEOUT_S, "max_retries": 0}
    if provider == "groq":
        from langchain_groq import ChatGroq
        return ChatGroq(model=model, reasoning_effort=config.GROQ_REASONING_EFFORT, **common)
    from langchain_google_genai import ChatGoogleGenerativeAI
    return ChatGoogleGenerativeAI(model=model, api_key=os.environ["GEMINI_API_KEY"], **common)


def _status(exc: Exception) -> int | None:
    code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    return code if isinstance(code, int) else None


def is_rate_limit(exc: Exception) -> bool:
    return isinstance(exc, groq.RateLimitError) or _status(exc) == 429


def is_transient(exc: Exception) -> bool:
    """Worth one retry on the same model: timeouts, dropped connections, 5xx."""
    if isinstance(exc, (groq.APITimeoutError, groq.APIConnectionError, genai_errors.ServerError,
                        TimeoutError, ConnectionError)):
        return True
    status = _status(exc)
    return status is not None and status >= 500


def _short_error(exc: Exception) -> str:
    return f"{type(exc).__name__}: {str(exc).splitlines()[0][:200]}" if str(exc) else type(exc).__name__


def invoke_llm(role: Role, messages: Sequence[BaseMessage], tools: list | None = None,
               tool_choice: str | None = None) -> LLMResponse:
    """Call the best available model for this role. Returns the AIMessage and all call records."""
    chain = model_chain(role)
    if not chain:
        raise LLMUnavailableError("No LLM API key is set (GROQ_API_KEY or GEMINI_API_KEY).")

    calls: list[CallRecord] = []
    errors: list[str] = []
    for provider, model_name in chain:
        model = build_model(provider, model_name, role)
        if tools:
            model = model.bind_tools(tools, tool_choice=tool_choice)
        for attempt in range(1, config.LLM_RETRIES + 2):
            start = time.perf_counter()
            try:
                message = model.invoke(list(messages))
            except Exception as exc:  # decide: retry, fall back, or give up
                record = CallRecord(role, provider, model_name, ok=False, attempt=attempt,
                                    latency_ms=round((time.perf_counter() - start) * 1000),
                                    error=_short_error(exc))
                calls.append(record)
                CALL_LOG.append(record)
                if is_transient(exc) and not is_rate_limit(exc) and attempt <= config.LLM_RETRIES:
                    time.sleep(config.LLM_RETRY_DELAY_S)
                    continue
                errors.append(f"{model_name}: {record.error}")
                break  # next model in the chain
            usage = message.usage_metadata or {}
            # Groq: usage.prompt_tokens_details.cached_tokens; Gemini: cached_content_token_count.
            # LangChain maps both to input_token_details.cache_read.
            cached = (usage.get("input_token_details") or {}).get("cache_read") or 0
            record = CallRecord(role, provider, model_name, ok=True, attempt=attempt,
                                latency_ms=round((time.perf_counter() - start) * 1000),
                                tokens_in=usage.get("input_tokens", 0),
                                tokens_out=usage.get("output_tokens", 0), tokens_cached=cached)
            calls.append(record)
            CALL_LOG.append(record)
            return LLMResponse(message, calls)
    raise LLMUnavailableError("All models failed: " + " | ".join(errors), calls)


def records_as_dicts(calls: list[CallRecord]) -> list[dict]:
    return [asdict(c) for c in calls]


def usage_summary(calls: list[dict]) -> dict:
    """Totals over call records (as dicts) for an agent's `usage` output."""
    return {
        "llm_calls": calls,
        "models": sorted({c["model"] for c in calls if c["ok"]}),
        "failed_llm_attempts": sum(1 for c in calls if not c["ok"]),
        "tokens_in": sum(c["tokens_in"] for c in calls),
        "tokens_out": sum(c["tokens_out"] for c in calls),
        "tokens_cached": sum(c["tokens_cached"] for c in calls),  # included in tokens_in
        "total_tokens": sum(c["tokens_in"] + c["tokens_out"] for c in calls),
    }
