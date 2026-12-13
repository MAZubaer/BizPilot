"""One LLM entry point for every agent: invoke_llm(role, messages, tools).

Each role has a fallback chain of (provider, model) pairs in config.ROLE_CHAINS (PLAN.md 4.1):
Groq models (each with its own free quota) -> Gemini Flash-Lite -> Cloudflare Workers AI.
  - A provider whose key is not set is skipped (logged once per process).
  - HTTP 429 (rate limit): next model, and that model is skipped for the rest of the request
    (see request_scope); retrying would hit the same per-minute limit.
  - HTTP 403 (e.g. a paid-only model on a free plan) and timeouts: next model.
  - Connection and server (5xx) errors: retry once after a short delay, then the next model.
  - Any other error: the next model.
  - Token pacer (Groq 8K tokens/minute per model): if a call would pass the limit, wait when that
    takes <= PACER_MAX_WAIT_S, else go to the next model. Best effort, per process.
Every attempt (provider, model, tokens in/out/cached, latency, error) is recorded in memory;
tracing to Neon comes in M6. Error texts are scrubbed of keys, account ids and URLs.
"""

import json
import logging
import os
import re
import threading
import time
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from typing import Literal, Sequence

import groq
import httpx
import openai
from google.genai import errors as genai_errors
from langchain_core.messages import AIMessage, BaseMessage
from langchain_openai import ChatOpenAI

from app import config

Role = Literal["routing", "data", "doc", "report", "final"]
log = logging.getLogger(__name__)

# Environment variables each provider needs (names only; values are never logged or printed).
PROVIDER_KEYS = {"groq": ("GROQ_API_KEY",), "gemini": ("GEMINI_API_KEY",),
                 "cloudflare": ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN")}
_SECRET_VARS = ("GROQ_API_KEY", "GEMINI_API_KEY", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN")
_logged_missing: set[str] = set()

# Models that returned 429 during the current request (None = no request scope open).
_rate_limited: ContextVar[set | None] = ContextVar("llm_rate_limited", default=None)

# Token pacer: (provider, model) -> deque of (time, tokens) for calls in the last 60 s.
_window: dict[tuple[str, str], deque] = {}
_window_lock = threading.Lock()
_now, _sleep = time.monotonic, time.sleep   # replaced in tests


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


@contextmanager
def request_scope():
    """One user request (a graph turn or one agent question): a model that returns 429 inside
    it is skipped for the rest of it. Nested scopes share the outer one."""
    if _rate_limited.get() is not None:
        yield
        return
    token = _rate_limited.set(set())
    try:
        yield
    finally:
        _rate_limited.reset(token)


def provider_ready(provider: str) -> bool:
    missing = [name for name in PROVIDER_KEYS[provider] if not os.environ.get(name)]
    if missing and provider not in _logged_missing:
        _logged_missing.add(provider)
        log.warning("LLM provider %s skipped: %s not set", provider, ", ".join(missing))
    return not missing


def model_chain(role: Role) -> list[tuple[str, str]]:
    """(provider, model) pairs to try in order: providers without keys and models that hit a
    429 earlier in this request are left out."""
    skip = _rate_limited.get() or set()
    return [(p, m) for p, m in config.ROLE_CHAINS[role] if provider_ready(p) and (p, m) not in skip]


class CloudflareChat(ChatOpenAI):
    """ChatOpenAI for Workers AI. LangChain sends an assistant message that only holds tool calls
    with "content": null (valid for OpenAI); Workers AI answered such requests with HTTP 400, so
    send "" instead."""

    def _get_request_payload(self, input_, *, stop=None, **kwargs) -> dict:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        for message in payload.get("messages", []):
            if message.get("role") == "assistant" and message.get("content") is None:
                message["content"] = ""
        return payload


def build_model(provider: str, model: str, role: Role):
    """Create the LangChain chat model. Retries are off here: invoke_llm handles them."""
    common = {"temperature": config.ROLE_TEMPERATURE[role], "max_tokens": config.ROLE_MAX_TOKENS[role],
              "timeout": config.LLM_TIMEOUT_S, "max_retries": 0}
    effort = config.REASONING_EFFORT.get(model)
    if provider == "groq":
        from langchain_groq import ChatGroq
        return ChatGroq(model=model, reasoning_effort=effort,
                        reasoning_format=config.GROQ_REASONING_FORMAT.get(model), **common)
    if provider == "cloudflare":
        base_url = config.CLOUDFLARE_BASE_URL.format(account_id=os.environ["CLOUDFLARE_ACCOUNT_ID"])
        return CloudflareChat(model=model, api_key=os.environ["CLOUDFLARE_API_TOKEN"], base_url=base_url,
                          reasoning_effort=effort, use_responses_api=False, **common)
    from langchain_google_genai import ChatGoogleGenerativeAI
    return ChatGoogleGenerativeAI(model=model, api_key=os.environ["GEMINI_API_KEY"], **common)


def estimate_tokens(messages: Sequence[BaseMessage], tools: list | None) -> int:
    """Rough size of a call: message and tool-schema characters / 4, plus the expected output."""
    chars = sum(len(str(m.content)) + len(str(getattr(m, "tool_calls", None) or "")) for m in messages)
    if tools:
        chars += len(json.dumps(tools, default=str))
    return chars // config.PACER_CHARS_PER_TOKEN + config.PACER_OUTPUT_ESTIMATE


def pacer_wait(provider: str, model: str, estimate: int) -> float | None:
    """Seconds to wait before this call fits the model's tokens/minute (0 = now), or None if it never fits."""
    limit = config.PACER_TOKENS_PER_MINUTE.get(provider)
    if not limit:
        return 0.0
    if estimate > limit:
        return None
    with _window_lock:
        window = _window.setdefault((provider, model), deque())
        now = _now()
        while window and now - window[0][0] >= 60:
            window.popleft()
        used = sum(tokens for _t, tokens in window)
        wait = 0.0
        for when, tokens in window:   # oldest first: the call fits once enough of them are 60 s old
            if used + estimate <= limit:
                break
            used -= tokens
            wait = when + 60 - now
        return max(0.0, wait)


def record_tokens(provider: str, model: str, tokens: int) -> None:
    if provider in config.PACER_TOKENS_PER_MINUTE:
        with _window_lock:
            _window.setdefault((provider, model), deque()).append((_now(), tokens))


def _status(exc: Exception) -> int | None:
    code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    return code if isinstance(code, int) else None


def is_rate_limit(exc: Exception) -> bool:
    return isinstance(exc, (groq.RateLimitError, openai.RateLimitError)) or _status(exc) == 429


def is_timeout(exc: Exception) -> bool:
    return isinstance(exc, (groq.APITimeoutError, openai.APITimeoutError, httpx.TimeoutException, TimeoutError))


def is_transient(exc: Exception) -> bool:
    """Worth one retry on the same model: dropped connections and 5xx (not timeouts, 429 or 403)."""
    if is_timeout(exc) or is_rate_limit(exc):
        return False
    if isinstance(exc, (groq.APIConnectionError, openai.APIConnectionError, genai_errors.ServerError,
                        ConnectionError)):
        return True
    status = _status(exc)
    return status is not None and status >= 500


def _scrub(text: str) -> str:
    """Remove URLs and any key or account id value from an error text."""
    text = re.sub(r"https?://\S+", "[url]", text)
    for name in _SECRET_VARS:
        value = os.environ.get(name)
        if value and len(value) >= 6:
            text = text.replace(value, "[redacted]")
    return text


def _short_error(exc: Exception) -> str:
    message = str(exc).splitlines()[0][:200] if str(exc) else ""
    body = getattr(exc, "body", None)   # API errors: the provider's error details
    if body and str(body)[:40] not in message:
        message += f" | {str(body)[:200]}"
    return f"{type(exc).__name__}: {_scrub(message)}" if message else type(exc).__name__


def invoke_llm(role: Role, messages: Sequence[BaseMessage], tools: list | None = None,
               tool_choice: str | None = None) -> LLMResponse:
    """Call the best available model for this role. Returns the AIMessage and all call records."""
    chain = model_chain(role)
    if not chain:
        raise LLMUnavailableError("No LLM is available: no provider key is set, or every model "
                                  "hit its rate limit in this request.")
    calls: list[CallRecord] = []
    errors: list[str] = []
    estimate = estimate_tokens(messages, tools)
    for provider, model_name in chain:
        wait = pacer_wait(provider, model_name, estimate)
        if wait is None or wait > config.PACER_MAX_WAIT_S:   # would pass tokens/minute: next model
            reason = "too large for its limit" if wait is None else f"would wait {wait:.0f}s"
            record = CallRecord(role, provider, model_name, ok=False, latency_ms=0,
                                error=f"Paced: ~{estimate} tokens, {reason}")
            calls.append(record)
            CALL_LOG.append(record)
            errors.append(f"{model_name}: {record.error}")
            continue
        if wait:
            _sleep(wait)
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
                if is_rate_limit(exc):
                    # Treat the model as full for a minute, and skip it for the rest of this request.
                    record_tokens(provider, model_name, config.PACER_TOKENS_PER_MINUTE.get(provider, 0))
                    if (skip := _rate_limited.get()) is not None:
                        skip.add((provider, model_name))
                if is_transient(exc) and attempt <= config.LLM_RETRIES:
                    time.sleep(config.LLM_RETRY_DELAY_S)
                    continue
                errors.append(f"{model_name}: {record.error}")
                break  # next model in the chain
            usage = message.usage_metadata or {}
            # Groq / OpenAI-compatible: usage.prompt_tokens_details.cached_tokens; Gemini:
            # cached_content_token_count. LangChain maps both to input_token_details.cache_read.
            cached = (usage.get("input_token_details") or {}).get("cache_read") or 0
            record = CallRecord(role, provider, model_name, ok=True, attempt=attempt,
                                latency_ms=round((time.perf_counter() - start) * 1000),
                                tokens_in=usage.get("input_tokens", 0),
                                tokens_out=usage.get("output_tokens", 0), tokens_cached=cached)
            calls.append(record)
            CALL_LOG.append(record)
            record_tokens(provider, model_name, record.tokens_in - cached + record.tokens_out)  # cached: free
            return LLMResponse(message, calls)
    raise LLMUnavailableError("All models failed: " + " | ".join(errors), calls)


def records_as_dicts(calls: list[CallRecord]) -> list[dict]:
    return [asdict(c) for c in calls]


def usage_summary(calls: list[dict]) -> dict:
    """Totals over call records (as dicts) for an agent's `usage` output."""
    return {
        "llm_calls": calls,
        "providers": sorted({c["provider"] for c in calls if c["ok"]}),
        "models": sorted({c["model"] for c in calls if c["ok"]}),
        "failed_llm_attempts": sum(1 for c in calls if not c["ok"]),
        "tokens_in": sum(c["tokens_in"] for c in calls),
        "tokens_out": sum(c["tokens_out"] for c in calls),
        "tokens_cached": sum(c["tokens_cached"] for c in calls),  # included in tokens_in
        "total_tokens": sum(c["tokens_in"] + c["tokens_out"] for c in calls),
    }
