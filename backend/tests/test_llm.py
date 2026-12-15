"""Tests for app.llm: fallback chain per role, missing keys, 429/403/timeout fallback, usage. No real API calls."""

import groq
import httpx
import openai
import pytest
from google.genai import errors as genai_errors
from langchain_core.messages import AIMessage, HumanMessage

from app import config, llm, pacer

REQUEST = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")


def rate_limit_429():
    return groq.RateLimitError("Rate limit reached for model (tokens per minute)",
                               response=httpx.Response(429, request=REQUEST), body=None)


def timeout():
    return groq.APITimeoutError(request=REQUEST)


def forbidden_403():
    return openai.PermissionDeniedError("Forbidden: model requires a paid plan",
                                        response=httpx.Response(403, request=REQUEST), body=None)


def server_error_503():
    return groq.InternalServerError("Service unavailable", response=httpx.Response(503, request=REQUEST), body=None)


class FakeModel:
    """Stands in for ChatGroq / ChatGoogleGenerativeAI. `script` items are AIMessages or exceptions."""

    def __init__(self, name, script):
        self.name, self.script, self.invocations, self.bound = name, list(script), 0, None

    def bind_tools(self, tools, tool_choice=None):
        self.bound = (tools, tool_choice)
        return self

    def invoke(self, messages):
        self.invocations += 1
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def ok(text="hi", tokens_in=100, tokens_out=20):
    return AIMessage(text, usage_metadata={"input_tokens": tokens_in, "output_tokens": tokens_out,
                                           "total_tokens": tokens_in + tokens_out})


class Clock:
    """Fake time for the token pacer: sleep() moves it forward and is recorded."""

    def __init__(self):
        self.t, self.slept = 1000.0, []

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.t += seconds


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(pacer, "_window", {})
    monkeypatch.setattr(pacer, "_cache_shares", {})
    monkeypatch.setattr(pacer, "_now", fake.now)
    monkeypatch.setattr(pacer, "_sleep", fake.sleep)
    return fake


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "test-account")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test")
    monkeypatch.setattr(config, "LLM_RETRY_DELAY_S", 0)


@pytest.fixture
def fakes(monkeypatch, keys):
    """Install fake models; returns a dict model_name -> FakeModel to script."""
    models = {}

    def build(provider, model, role):
        return models[model]

    monkeypatch.setattr(llm, "build_model", build)
    return models


SMALL = [("groq", "openai/gpt-oss-20b"), ("groq", "qwen/qwen3.8-27b"), ("groq", "openai/gpt-oss-120b"),
         ("gemini", "gemini-3.5-flash-lite"), ("cloudflare", "@cf/openai/gpt-oss-120b")]
# data/report: Cloudflare (same gpt-oss-120b as Groq) before Gemini Flash-Lite
LARGE = [("groq", "openai/gpt-oss-120b"), ("groq", "qwen/qwen3.8-27b"), ("groq", "openai/gpt-oss-20b"),
         ("cloudflare", "@cf/openai/gpt-oss-120b"), ("gemini", "gemini-3.5-flash-lite")]


def test_model_chain_per_role(keys):
    for role in ("routing", "doc", "final"):
        assert llm.model_chain(role) == SMALL
    for role in ("data", "report"):
        assert llm.model_chain(role) == LARGE


def test_providers_without_keys_are_skipped_and_logged_once(monkeypatch, keys, caplog):
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN")          # Cloudflare needs both of its variables
    monkeypatch.setattr(llm, "_logged_missing", set())
    with caplog.at_level("WARNING", logger="app.llm"):
        assert [p for p, _m in llm.model_chain("data")] == ["groq", "groq", "groq"]
        llm.model_chain("routing")
    warnings = [r.getMessage() for r in caplog.records]
    assert warnings == ["LLM provider cloudflare skipped: CLOUDFLARE_API_TOKEN not set",   # data: Cloudflare first
                        "LLM provider gemini skipped: GEMINI_API_KEY not set"]   # once each, not again for routing
    monkeypatch.delenv("GROQ_API_KEY")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    assert llm.model_chain("data") == [("gemini", "gemini-3.5-flash-lite")]


def test_no_keys_at_all(monkeypatch):
    for name in llm._SECRET_VARS:
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(llm.LLMUnavailableError, match="No LLM is available"):
        llm.invoke_llm("data", [HumanMessage("hi")])


def test_success_records_model_tokens_and_latency(fakes):
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [ok(tokens_in=321, tokens_out=45)])
    before = len(llm.CALL_LOG)
    response = llm.invoke_llm("data", [HumanMessage("hi")], tools=[{"x": 1}])
    assert response.message.text == "hi" and response.model == "openai/gpt-oss-120b"
    [call] = response.calls
    assert (call.ok, call.tokens_in, call.tokens_out, call.role) == (True, 321, 45, "data")
    assert call.latency_ms >= 0 and len(llm.CALL_LOG) == before + 1
    assert fakes["openai/gpt-oss-120b"].bound == ([{"x": 1}], None)


def test_cached_prompt_tokens_are_recorded(fakes):
    """LangChain puts Groq's usage.prompt_tokens_details.cached_tokens into input_token_details.cache_read."""
    message = ok(tokens_in=2000)
    message.usage_metadata["input_token_details"] = {"cache_read": 1536}
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [message])
    [call] = llm.invoke_llm("data", [HumanMessage("hi")]).calls
    assert (call.tokens_in, call.tokens_cached) == (2000, 1536)


def test_groq_response_cached_tokens_reach_usage_metadata():
    """The real langchain-groq conversion of a raw Groq usage block (no network)."""
    from langchain_groq.chat_models import _create_usage_metadata
    usage = _create_usage_metadata({"prompt_tokens": 2000, "completion_tokens": 50, "total_tokens": 2050,
                                    "prompt_tokens_details": {"cached_tokens": 1536}})
    assert usage["input_token_details"]["cache_read"] == 1536


def test_fallback_on_simulated_429_without_retrying(fakes):
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [rate_limit_429()])
    fakes["qwen/qwen3.8-27b"] = FakeModel("qwen", [ok("from qwen")])
    response = llm.invoke_llm("data", [HumanMessage("hi")])
    assert response.message.text == "from qwen" and response.model == "qwen/qwen3.8-27b"
    assert fakes["openai/gpt-oss-120b"].invocations == 1  # no retry on 429
    first, second = response.calls
    assert not first.ok and "RateLimitError" in first.error and second.ok


def test_fallback_goes_through_the_whole_chain_to_cloudflare(fakes):
    for _p, model in SMALL[:-1]:
        fakes[model] = FakeModel(model, [rate_limit_429()])
    fakes["@cf/openai/gpt-oss-120b"] = FakeModel("cf", [ok("from cloudflare", 900, 60)])
    response = llm.invoke_llm("final", [HumanMessage("hi")])
    assert response.message.text == "from cloudflare" and response.calls[-1].provider == "cloudflare"
    assert [c.model for c in response.calls] == [m for _p, m in SMALL]
    assert llm.is_rate_limit(genai_errors.ClientError(429, {"error": {"code": 429}}))


def test_report_and_data_try_cloudflare_before_gemini(fakes):
    for _p, model in LARGE[:-1]:
        fakes[model] = FakeModel(model, [rate_limit_429()])
    fakes["gemini-3.5-flash-lite"] = FakeModel("gemini", [ok("from gemini", 900, 60)])
    response = llm.invoke_llm("report", [HumanMessage("hi")])
    assert response.message.text == "from gemini" and response.calls[-1].provider == "gemini"
    assert [c.model for c in response.calls] == [m for _p, m in LARGE]   # 3 Groq, Cloudflare, then Gemini


def test_403_falls_back_without_retry(fakes):
    """Cloudflare answers 403 for paid-only models on the free plan."""
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [forbidden_403()])
    fakes["qwen/qwen3.8-27b"] = FakeModel("qwen", [ok("from qwen")])
    response = llm.invoke_llm("data", [HumanMessage("hi")])
    assert response.model == "qwen/qwen3.8-27b" and fakes["openai/gpt-oss-120b"].invocations == 1
    assert "PermissionDeniedError" in response.calls[0].error


def test_timeout_falls_back_without_retry(fakes):
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [timeout()])
    fakes["qwen/qwen3.8-27b"] = FakeModel("qwen", [httpx.ReadTimeout("read timed out")])
    fakes["openai/gpt-oss-20b"] = FakeModel("20b", [ok("20b")])
    response = llm.invoke_llm("data", [HumanMessage("hi")])
    assert response.model == "openai/gpt-oss-20b" and [c.attempt for c in response.calls] == [1, 1, 1]


def test_server_error_is_retried_once_on_the_same_model(fakes):
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [server_error_503(), ok("second try")])
    response = llm.invoke_llm("data", [HumanMessage("hi")])
    assert response.message.text == "second try" and [c.attempt for c in response.calls] == [1, 2]


def test_a_model_that_hit_429_is_skipped_for_the_rest_of_the_request(fakes, clock):
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [rate_limit_429(), ok("120b again")])
    fakes["openai/gpt-oss-20b"] = FakeModel("20b", [ok("20b plans"), ok("20b answers")])
    fakes["qwen/qwen3.8-27b"] = FakeModel("qwen", [ok("qwen 1"), ok("qwen 2")])
    with llm.request_scope():
        assert llm.invoke_llm("data", [HumanMessage("1")]).model == "qwen/qwen3.8-27b"
        assert llm.invoke_llm("routing", [HumanMessage("2")]).model == "openai/gpt-oss-20b"
        with llm.request_scope():                                       # nested: same request
            second = llm.invoke_llm("data", [HumanMessage("3")])
    assert second.model == "qwen/qwen3.8-27b" and len(second.calls) == 1   # 120b not tried again
    assert fakes["openai/gpt-oss-120b"].invocations == 1
    clock.t += 61                                    # a minute later the pacer lets 120b try again
    assert llm.invoke_llm("data", [HumanMessage("4")]).message.text == "120b again"   # new request


def test_every_model_rate_limited_in_this_request(fakes):
    for _p, model in LARGE:
        fakes[model] = FakeModel(model, [rate_limit_429()])
    with llm.request_scope():
        with pytest.raises(llm.LLMUnavailableError, match="All models failed") as info:
            llm.invoke_llm("data", [HumanMessage("hi")])
        assert len(info.value.calls) == 5
        with pytest.raises(llm.LLMUnavailableError, match="every model\nhit its rate limit|rate limit"):
            llm.invoke_llm("report", [HumanMessage("hi")])


def test_usage_is_recorded_per_provider(fakes, clock):
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [rate_limit_429()])
    fakes["qwen/qwen3.8-27b"] = FakeModel("qwen", [rate_limit_429()])
    fakes["openai/gpt-oss-20b"] = FakeModel("20b", [rate_limit_429()])
    fakes["@cf/openai/gpt-oss-120b"] = FakeModel("cf", [ok("cf", 700, 30)])
    calls = llm.records_as_dicts(llm.invoke_llm("data", [HumanMessage("hi")]).calls)
    groq_reply = ok("groq", 1200, 80)
    groq_reply.usage_metadata["input_token_details"] = {"cache_read": 512}
    fakes["openai/gpt-oss-120b"].script.append(groq_reply)  # 120b answers the next request,
    clock.t += 61                                            # a minute later
    calls += llm.records_as_dicts(llm.invoke_llm("data", [HumanMessage("hi")]).calls)
    summary = llm.usage_summary(calls)
    assert summary["providers"] == ["cloudflare", "groq"] and summary["failed_llm_attempts"] == 3
    assert (summary["tokens_in"], summary["tokens_out"], summary["tokens_cached"]) == (1900, 110, 512)
    assert [(c["provider"], c["ok"]) for c in calls][-2:] == [("cloudflare", True), ("groq", True)]


def test_errors_are_scrubbed_of_urls_and_secrets(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acct1234567890")
    exc = RuntimeError("POST https://api.cloudflare.com/client/v4/accounts/acct1234567890/ai/v1 failed "
                       "for account acct1234567890")
    assert llm._short_error(exc) == "RuntimeError: POST [url] failed for account [redacted]"


def test_real_model_objects_are_configured_from_config(keys):
    groq_model = llm.build_model("groq", "openai/gpt-oss-120b", "data")
    assert groq_model.model_name == "openai/gpt-oss-120b" and groq_model.max_retries == 0
    assert groq_model.request_timeout == config.LLM_TIMEOUT_S and groq_model.reasoning_effort == "low"
    assert groq_model.reasoning_format is None                       # gpt-oss: Groq's default
    qwen = llm.build_model("groq", "qwen/qwen3.8-27b", "data")
    assert qwen.reasoning_format == "parsed" and qwen.reasoning_effort == "low"   # "raw" + tools is a 400
    gemini = llm.build_model("gemini", config.FALLBACK_MODEL, "report")
    assert gemini.temperature == config.ROLE_TEMPERATURE["report"]
    cf = llm.build_model("cloudflare", "@cf/openai/gpt-oss-120b", "doc")
    assert cf.model_name == "@cf/openai/gpt-oss-120b" and cf.max_retries == 0
    assert cf.openai_api_base.endswith("/accounts/test-account/ai/v1") and cf.use_responses_api is False
    assert cf.reasoning_effort == "low" and cf.max_tokens == config.ROLE_MAX_TOKENS["doc"]
    payload = cf._get_request_payload([HumanMessage("hi")])
    assert "input" not in payload and payload["messages"][0]["content"] == "hi"   # chat completions format


def test_pacer_waits_when_the_wait_is_short(fakes, clock):
    pacer.record("groq", "openai/gpt-oss-120b", 7800)        # at t=1000
    clock.t += 52                                                 # it leaves the window in 8 s
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [ok("120b after a wait")])
    response = llm.invoke_llm("data", [HumanMessage("hi")])
    assert clock.slept == [pytest.approx(8.0)] and response.model == "openai/gpt-oss-120b"
    assert len(response.calls) == 1


def test_pacer_falls_back_when_the_wait_is_longer_than_10_seconds(fakes, clock):
    pacer.record("groq", "openai/gpt-oss-120b", 7800)
    clock.t += 10                                                 # 50 s to go: too long
    fakes["qwen/qwen3.8-27b"] = FakeModel("qwen", [ok("from qwen")])
    response = llm.invoke_llm("data", [HumanMessage("hi")])
    assert clock.slept == [] and response.model == "qwen/qwen3.8-27b"
    paced = response.calls[0]
    assert (paced.model, paced.ok, paced.latency_ms) == ("openai/gpt-oss-120b", False, 0)
    assert paced.error.startswith("Paced: ~400 tokens, would wait 50s")


def test_pacer_skips_groq_for_a_call_bigger_than_the_limit(fakes, clock):
    fakes["@cf/openai/gpt-oss-120b"] = FakeModel("cf", [ok("from cloudflare")])
    response = llm.invoke_llm("data", [HumanMessage("x" * 40_000)])   # ~10,400 tokens > 8,000
    assert response.calls[-1].provider == "cloudflare" and clock.slept == []
    assert [c.error.endswith("too large for its limit") for c in response.calls[:-1]] == [True] * 3


def test_pacer_counts_tokens_per_model_and_cached_tokens_are_free(fakes, clock):
    reply = ok(tokens_in=2000, tokens_out=50)
    reply.usage_metadata["input_token_details"] = {"cache_read": 1536}
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [reply])
    llm.invoke_llm("data", [HumanMessage("hi")])
    assert [t for _w, t in pacer._window[("groq", "openai/gpt-oss-120b")]] == [514]
    assert ("groq", "openai/gpt-oss-20b") not in pacer._window
    assert pacer.wait_seconds("gemini", "gemini-3.5-flash-lite", 99_999) == 0.0    # not paced
    assert pacer.wait_seconds("cloudflare", "@cf/openai/gpt-oss-120b", 99_999) == 0.0


def test_a_429_fills_the_window_for_a_minute(fakes, clock):
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [rate_limit_429()])
    fakes["qwen/qwen3.8-27b"] = FakeModel("qwen", [ok("q1"), ok("q2")])
    llm.invoke_llm("data", [HumanMessage("1")])                 # no request scope
    second = llm.invoke_llm("data", [HumanMessage("2")])        # 120b is still full: paced, not called
    assert fakes["openai/gpt-oss-120b"].invocations == 1 and second.calls[0].error.startswith("Paced")


def test_request_scope_reaches_langgraph_nodes():
    """The graph's request scope must be visible (and shared) inside nodes, which run the agents."""
    from typing import TypedDict
    from langgraph.graph import END, START, StateGraph

    class S(TypedDict):
        n: int

    def node(state):
        llm._rate_limited.get().add(("groq", "seen-in-node"))
        return {"n": state["n"] + 1}

    g = StateGraph(S)
    g.add_node("a", node)
    g.add_edge(START, "a")
    g.add_edge("a", END)
    with llm.request_scope():
        g.compile().invoke({"n": 0})
        assert ("groq", "seen-in-node") in llm._rate_limited.get()


def test_api_error_details_are_kept_and_scrubbed(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "secret-token-123")
    exc = openai.BadRequestError("Error code: 400", response=httpx.Response(400, request=REQUEST),
                                 body={"errors": [{"message": "assistant content must be a string",
                                                   "token": "secret-token-123"}]})
    error = llm._short_error(exc)
    assert error.startswith("BadRequestError: Error code: 400 | ") and "must be a string" in error
    assert "secret-token-123" not in error and "[redacted]" in error


def test_cloudflare_sends_empty_string_content_for_tool_call_messages(keys):
    from langchain_core.messages import SystemMessage, ToolMessage
    cf = llm.build_model("cloudflare", "@cf/openai/gpt-oss-120b", "data")
    call = AIMessage("", tool_calls=[{"name": "analyse", "args": {"operation": "rank"}, "id": "t1", "type": "tool_call"}])
    payload = cf._get_request_payload([SystemMessage("s"), HumanMessage("q"), call,
                                       ToolMessage('{"r":1}', tool_call_id="t1", name="analyse")])
    assistant = payload["messages"][2]
    assert assistant["role"] == "assistant" and assistant["content"] == "" and assistant["tool_calls"]
    assert payload["messages"][3] == {"content": '{"r":1}', "role": "tool", "tool_call_id": "t1"}


def test_every_llm_attempt_is_traced_when_a_tracer_is_active(fakes):
    from app import tracing
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [rate_limit_429()])
    fakes["qwen/qwen3.8-27b"] = FakeModel("qwen", [ok("from qwen", tokens_in=300, tokens_out=40)])
    tracer = tracing.Tracer("session-0001", "a" * 32)
    with tracing.active(tracer):
        llm.invoke_llm("data", [HumanMessage("secret prompt text")])
    failed, worked = tracer.rows
    assert failed["kind"] == worked["kind"] == "llm" and failed["agent"] == "data"
    assert failed["model"] == "openai/gpt-oss-120b" and "RateLimitError" in failed["error"]
    assert worked["model"] == "qwen/qwen3.8-27b" and (worked["tokens_in"], worked["tokens_out"]) == (300, 40)
    assert worked["error"] is None and tracer.total_tokens == 340
    assert "secret prompt" not in str(tracer.rows)            # prompts are never stored


def test_pacer_expects_the_lowest_recent_cache_share_capped(clock):
    model = ("groq", "openai/gpt-oss-120b")
    assert pacer.expected_cache_share(*model, "data") == 0.0                      # nothing seen: no discount
    for cached in (1800, 1200, 1500):                                           # 90%, 60%, 75% cached
        pacer.note_cache(*model, "data", 2000, cached)
    assert pacer.expected_cache_share(*model, "data") == 0.6                    # the lowest: conservative
    assert pacer.uncached_estimate(*model, "data", 1000) == 400 + config.PACER_OUTPUT_ESTIMATE
    assert pacer.expected_cache_share(*model, "final") == 0.0                   # per role
    assert pacer.expected_cache_share("groq", "openai/gpt-oss-20b", "data") == 0.0   # per model
    for _ in range(3):
        pacer.note_cache(*model, "data", 2000, 2000)                            # 100% cached...
    assert pacer.expected_cache_share(*model, "data") == 0.8                    # ...capped at 80%
    clock.t += config.PACER_CACHE_MAX_AGE_S + 1
    assert pacer.expected_cache_share(*model, "data") == 0.0                    # too old: forgotten
    pacer.note_cache("gemini", "gemini-3.5-flash-lite", "data", 2000, 2000)    # not paced: not tracked
    assert pacer.uncached_estimate("gemini", "gemini-3.5-flash-lite", "data", 1000) == 1000 + config.PACER_OUTPUT_ESTIMATE


def test_pacer_counts_only_uncached_tokens_before_a_groq_call(fakes, clock):
    """A call that fits only because most of its prompt is cached is not sent to the next model."""
    first = ok(tokens_in=2000, tokens_out=50)
    first.usage_metadata["input_token_details"] = {"cache_read": 1800}         # 90% cached
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [first, ok("second")])
    fakes["qwen/qwen3.8-27b"] = FakeModel("qwen", [ok("from qwen")])
    llm.invoke_llm("data", [HumanMessage("x" * 8000)])                         # ~2,000 prompt tokens
    assert [t for _w, t in pacer._window[("groq", "openai/gpt-oss-120b")]] == [250]   # recorded uncached only
    pacer.record("groq", "openai/gpt-oss-120b", 6900)                          # minute used: 7,150 of 8,000
    response = llm.invoke_llm("data", [HumanMessage("x" * 8000)])
    # Expected: 2,000 x (1 - 0.8 cap) + 400 output = 800 <= 850 left, so no wait and no fallback.
    assert response.model == "openai/gpt-oss-120b" and clock.slept == []
    assert fakes["qwen/qwen3.8-27b"].invocations == 0


def test_without_cache_history_the_full_prompt_counts(fakes, clock):
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [])
    fakes["qwen/qwen3.8-27b"] = FakeModel("qwen", [ok("from qwen")])
    pacer.record("groq", "openai/gpt-oss-120b", 7150)
    response = llm.invoke_llm("data", [HumanMessage("x" * 8000)])              # 2,400 > 850 left
    assert response.model == "qwen/qwen3.8-27b"
    assert "Paced: ~2400 tokens" in response.calls[0].error
