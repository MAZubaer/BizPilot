"""Tests for app.llm: model per role, fallback, retry and usage records. No real API calls."""

import groq
import httpx
import pytest
from google.genai import errors as genai_errors
from langchain_core.messages import AIMessage, HumanMessage

from app import config, llm

REQUEST = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")


def rate_limit_429():
    return groq.RateLimitError("Rate limit reached for model (tokens per minute)",
                               response=httpx.Response(429, request=REQUEST), body=None)


def timeout():
    return groq.APITimeoutError(request=REQUEST)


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


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(config, "LLM_RETRY_DELAY_S", 0)


@pytest.fixture
def fakes(monkeypatch, keys):
    """Install fake models; returns a dict model_name -> FakeModel to script."""
    models = {}

    def build(provider, model, role):
        return models[model]

    monkeypatch.setattr(llm, "build_model", build)
    return models


def test_model_chain_per_role(keys):
    assert llm.model_chain("routing") == [("groq", "openai/gpt-oss-20b"), ("groq", "openai/gpt-oss-120b"),
                                          ("gemini", config.FALLBACK_MODEL)]
    assert llm.model_chain("data")[0] == ("groq", "openai/gpt-oss-120b")
    assert llm.model_chain("report")[1] == ("groq", "openai/gpt-oss-20b")


def test_gemini_skipped_cleanly_without_key(monkeypatch, keys):
    monkeypatch.delenv("GEMINI_API_KEY")
    assert [p for p, _m in llm.model_chain("data")] == ["groq", "groq"]


def test_no_keys_at_all(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(llm.LLMUnavailableError, match="No LLM API key"):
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
    fakes["openai/gpt-oss-20b"] = FakeModel("20b", [ok("from 20b")])
    response = llm.invoke_llm("data", [HumanMessage("hi")])
    assert response.message.text == "from 20b" and response.model == "openai/gpt-oss-20b"
    assert fakes["openai/gpt-oss-120b"].invocations == 1  # no retry on 429
    first, second = response.calls
    assert not first.ok and "RateLimitError" in first.error and second.ok


def test_gemini_is_last_resort_and_its_429_is_detected(fakes):
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [rate_limit_429()])
    fakes["openai/gpt-oss-20b"] = FakeModel("20b", [rate_limit_429()])
    fakes[config.FALLBACK_MODEL] = FakeModel("gemini", [ok("from gemini")])
    response = llm.invoke_llm("data", [HumanMessage("hi")])
    assert response.calls[-1].provider == "gemini" and response.message.text == "from gemini"
    assert llm.is_rate_limit(genai_errors.ClientError(429, {"error": {"code": 429}}))


def test_timeout_is_retried_once_on_the_same_model(fakes):
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [timeout(), ok("second try")])
    response = llm.invoke_llm("data", [HumanMessage("hi")])
    assert response.message.text == "second try" and response.model == "openai/gpt-oss-120b"
    assert [c.attempt for c in response.calls] == [1, 2]


def test_two_timeouts_then_next_model(fakes):
    fakes["openai/gpt-oss-120b"] = FakeModel("120b", [timeout(), timeout()])
    fakes["openai/gpt-oss-20b"] = FakeModel("20b", [ok("20b")])
    response = llm.invoke_llm("data", [HumanMessage("hi")])
    assert response.model == "openai/gpt-oss-20b" and len(response.calls) == 3


def test_all_models_fail(fakes):
    for name in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", config.FALLBACK_MODEL):
        fakes[name] = FakeModel(name, [rate_limit_429()])
    with pytest.raises(llm.LLMUnavailableError, match="All models failed") as info:
        llm.invoke_llm("data", [HumanMessage("hi")])
    assert len(info.value.calls) == 3 and not any(c.ok for c in info.value.calls)


def test_real_model_objects_are_configured_from_config(keys):
    groq_model = llm.build_model("groq", "openai/gpt-oss-120b", "data")
    assert groq_model.model_name == "openai/gpt-oss-120b" and groq_model.max_retries == 0
    assert groq_model.request_timeout == config.LLM_TIMEOUT_S and groq_model.reasoning_effort == "low"
    gemini = llm.build_model("gemini", config.FALLBACK_MODEL, "report")
    assert gemini.temperature == config.ROLE_TEMPERATURE["report"]
