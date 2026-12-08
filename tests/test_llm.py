"""LIVE client without network: request shape, response conversion, fallback echo, cost and error codes."""

from decimal import Decimal

import anthropic
import httpx2
import pytest
from anthropic.types.beta import BetaMessage
from helpers import FakeClient

from claimpilot.llm import HIGHEST_PRICE, PRICES, LiveLLM, LLMError, cost_usd, echo_content, usage_and_cost
from claimpilot.tools import TOOL_DEFINITIONS

API_URL = "https://api.anthropic.com/v1/messages"


def usage(input_tokens=0, output_tokens=0, cache_read=0, cache_write=0, **extra):
    return {"input_tokens": input_tokens, "output_tokens": output_tokens, "cache_read_input_tokens": cache_read,
            "cache_creation_input_tokens": cache_write, **extra}


def beta_message(content, *, stop_reason="tool_use", model="claude-opus-5-5", message_usage=None):
    return BetaMessage.model_validate({
        "id": "msg_test", "type": "message", "role": "assistant", "model": model, "content": content,
        "stop_reason": stop_reason, "stop_sequence": None, "usage": message_usage or usage(1200, 300)})


THINKING = {"type": "thinking", "thinking": "", "signature": "sig-1"}
READ_D1 = {"type": "tool_use", "id": "toolu_1", "name": "read_documents", "input": {"document_ids": ["D1"]}}


def test_request_uses_the_planned_api_settings():
    client = FakeClient(beta_message([THINKING, READ_D1]))
    llm = LiveLLM("claude-opus-5-5", "medium", 8000, client=client)
    messages = [{"role": "user", "content": "Process claim CLM-2026-001."}]
    llm.create(system="SYSTEM", tools=TOOL_DEFINITIONS, messages=messages)
    params = client.params
    assert params["model"] == "claude-opus-5-5" and params["max_tokens"] == 8000
    assert params["tool_choice"] == {"type": "auto", "disable_parallel_tool_use": True}
    assert params["thinking"] == {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "error"}}
    assert params["output_config"] == {"effort": "medium"}
    assert params["cache_control"] == {"type": "ephemeral"}
    assert params["system"] == [{"type": "text", "text": "SYSTEM", "cache_control": {"type": "ephemeral"}}]
    assert params["fallbacks"] == "default"
    assert params["betas"] == ["server-side-fallback-2026-07-01", "thinking-binding-controls-2026-08-01"]
    assert params["messages"] is messages
    assert all(tool["strict"] and tool["input_schema"]["additionalProperties"] is False for tool in params["tools"])


def test_response_is_converted_to_plain_blocks_with_usage_and_cost():
    message = beta_message([THINKING, {"type": "text", "text": "Reading the documents."}, READ_D1],
                           message_usage=usage(1000, 500, cache_read=2000, cache_write=3000))
    response = LiveLLM("claude-opus-5-5", "medium", 8000, client=FakeClient(message)).create("S", [], [])
    assert [block["type"] for block in response.content] == ["thinking", "text", "tool_use"]
    assert response.content[0] == THINKING  # thinking goes back unchanged (empty text, opaque signature)
    assert response.content[2] == READ_D1
    assert (response.stop_reason, response.model, response.request_id) == ("tool_use", "claude-opus-5-5", "req_test")
    assert response.usage == usage(1000, 500, cache_read=2000, cache_write=3000)
    # 1000 x $4 + 500 x $20 + 2000 x $0.20 + 3000 x $5, per million tokens
    assert response.cost_usd == Decimal("0.0294") and response.price_known
    assert not response.fallback_used


def test_fallback_turn_echoes_only_what_the_api_accepts():
    declined_call = {"type": "tool_use", "id": "toolu_declined", "name": "assess_claim", "input": {}}
    fallback = {"type": "fallback", "from": {"model": "claude-opus-5-5"}, "to": {"model": "claude-opus-5"},
                "trigger": {"type": "refusal", "category": None}}
    iterations = [{"type": "message", **usage(1000, 0)},
                  {"type": "fallback_message", "model": "claude-opus-5", **usage(1000, 100)}]
    message = beta_message([THINKING, declined_call, fallback, THINKING, READ_D1], model="claude-opus-5",
                           message_usage=usage(1000, 100, iterations=iterations))
    response = LiveLLM("claude-opus-5-5", "medium", 8000, client=FakeClient(message)).create("S", [], [])
    assert [block["type"] for block in response.content] == ["fallback", "thinking", "tool_use"]
    assert response.content[0]["from"] == {"model": "claude-opus-5-5"}  # API field name, not from_
    assert response.content[2]["id"] == "toolu_1"  # the declined model's tool call is never executed
    assert response.fallback_used and response.model == "claude-opus-5"
    # declined attempt at Opus 5.5 prices plus the serving attempt at Opus 5 prices
    assert response.cost_usd == Decimal("0.004") + Decimal("0.0075")
    assert response.usage == usage(2000, 100)


def test_echo_without_fallback_changes_nothing():
    blocks = [THINKING, {"type": "text", "text": "x"}, READ_D1]
    assert echo_content(blocks) == blocks


def test_unknown_model_is_priced_high_and_flagged():
    iterations = [{"type": "fallback_message", "model": "claude-unlisted", **usage(1_000_000, 0)}]
    message = beta_message([READ_D1], message_usage=usage(1_000_000, 0, iterations=iterations))
    _, cost, known = usage_and_cost(message, "claude-opus-5-5")
    assert not known and cost == HIGHEST_PRICE.input == max(p.input for p in PRICES.values())


def test_cost_formula():
    assert cost_usd(usage(1_000_000, 1_000_000, 1_000_000, 1_000_000), PRICES["claude-opus-5-5"]) == Decimal("29.2")


def test_live_needs_a_known_price():
    with pytest.raises(ValueError):
        LiveLLM("claude-unlisted", "medium", 8000, client=FakeClient())


REQUEST = httpx2.Request("POST", API_URL)


@pytest.mark.parametrize("error, code", [
    (anthropic.APITimeoutError(request=REQUEST), "TECHNICAL_TIMEOUT"),
    (anthropic.APIConnectionError(request=REQUEST), "TECHNICAL_CONNECTION"),
    (anthropic.InternalServerError("overloaded", response=httpx2.Response(529, request=REQUEST), body=None),
     "TECHNICAL_API_ERROR"),
    (anthropic.RateLimitError("rate limited", response=httpx2.Response(429, request=REQUEST), body=None),
     "TECHNICAL_API_ERROR"),
])
def test_provider_errors_become_technical_codes(error, code):
    llm = LiveLLM("claude-opus-5-5", "medium", 8000, client=FakeClient(error=error))
    with pytest.raises(LLMError) as caught:
        llm.create("S", [], [])
    assert caught.value.code == code
