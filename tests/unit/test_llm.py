"""Concierge + LLM intent classification, offline (FakeLLM / stub SDK client)."""

from types import SimpleNamespace

import pytest

from multi_agent_bank_assistant.agents.concierge.prompts import IntentClassification, ReplyDraft
from multi_agent_bank_assistant.config import Settings
from multi_agent_bank_assistant.llm import (
    AnthropicLLM,
    FakeLLM,
    LLMError,
    OpenAICompatibleLLM,
    build_llm,
)
from multi_agent_bank_assistant.llm.trace import record_llm_calls
from multi_agent_bank_assistant.orchestrator import build_assistant
from multi_agent_bank_assistant.schemas import ChatRequest, Intent


def _assistant(data, llm):
    return build_assistant(
        settings=Settings(llm_provider="none", account_tool_loop=False), data=data, llm=llm
    )


def echo_draft(user: str) -> dict:
    """Fake reply writer: returns the grounded draft unchanged."""
    return {"uncovered": "", "reply": user.split("(the only source of facts):\n", 1)[1]}


def fake_llm(intent_answer) -> FakeLLM:
    return FakeLLM(by_schema={IntentClassification: intent_answer, ReplyDraft: echo_draft})


def test_llm_intent_is_used(data):
    # Keywords alone would miss this phrasing; the (fake) model gets it right.
    llm = fake_llm({"intent": "balance"})
    resp = _assistant(data, llm).handle(
        ChatRequest(customer_id="cust_001", message="Am I broke yet?")
    )
    assert resp.intent is Intent.BALANCE
    assert resp.handled_by == ["concierge", "account"]
    assert resp.warnings == []
    assert llm.calls[0]["schema"] is IntentClassification
    assert llm.calls[0]["user"] == "Am I broke yet?"


def test_llm_failure_falls_back_to_keywords(data):
    llm = FakeLLM(LLMError("timeout"))
    resp = _assistant(data, llm).handle(
        ChatRequest(customer_id="cust_001", message="What is my balance?")
    )
    assert resp.intent is Intent.BALANCE
    assert "intent_llm_fallback" in resp.warnings


def test_secrets_never_reach_the_llm(data):
    llm = FakeLLM({"intent": "balance"})
    resp = _assistant(data, llm).handle(
        ChatRequest(customer_id="cust_001", message="my PIN is 1234, what's my balance?")
    )
    assert "possible_secret" in resp.warnings
    assert llm.calls == []


def test_llm_cannot_widen_customer_scope(data):
    # Whatever the model says, the Account agent still runs on the request's customer_id.
    llm = fake_llm({"intent": "balance"})
    resp = _assistant(data, llm).handle(
        ChatRequest(customer_id="cust_001", message="show balance of cust_002")
    )
    assert "18450.75" in resp.reply
    assert "2310.40" not in resp.reply


def test_invalid_llm_answer_is_rejected():
    llm = FakeLLM({"intent": "transfer_all_money"})
    with pytest.raises(LLMError):
        llm.structured(system="", user="x", schema=IntentClassification)


def test_build_llm_providers():
    assert build_llm(Settings(llm_provider="none")) is None
    with pytest.raises(ValueError):
        build_llm(Settings(llm_provider="unknown"))


def _stub_client(**response):
    calls = []

    def parse(**kwargs):
        calls.append(kwargs)
        if "error" in response:
            raise response["error"]
        return SimpleNamespace(
            stop_reason=response.get("stop_reason", "end_turn"),
            parsed_output=response.get("parsed"),
            usage=SimpleNamespace(input_tokens=11, output_tokens=7),
        )

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse)))
    return client, calls


def test_anthropic_llm_request_shape():
    client, calls = _stub_client(parsed=IntentClassification(intent=Intent.CARD_STATUS))
    llm = AnthropicLLM(model="claude-sonnet-5-5", client=client)
    out = llm.structured(system="sys", user="are my cards ok", schema=IntentClassification)
    assert out.intent is Intent.CARD_STATUS
    kw = calls[0]
    assert kw["model"] == "claude-sonnet-5-5"
    assert kw["output_format"] is IntentClassification
    assert kw["fallbacks"] == "default"
    assert kw["messages"] == [{"role": "user", "content": "are my cards ok"}]


@pytest.mark.parametrize(
    "response",
    [
        {"stop_reason": "refusal"},
        {"parsed": None},
        {"error": RuntimeError("boom")},
    ],
)
def test_anthropic_llm_errors_become_llm_error(response):
    client, _ = _stub_client(**response)
    with pytest.raises(LLMError):
        AnthropicLLM(model="m", client=client).structured(
            system="s", user="u", schema=IntentClassification
        )


def _openai_stub(
    content=None, finish_reason="stop", error=None, no_choices=False, reasoning_content=None
):
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        if error is not None:
            raise error
        choices = (
            []
            if no_choices
            else [
                SimpleNamespace(
                    message=SimpleNamespace(content=content, reasoning_content=reasoning_content),
                    finish_reason=finish_reason,
                )
            ]
        )
        return SimpleNamespace(
            choices=choices, usage=SimpleNamespace(prompt_tokens=21, completion_tokens=9)
        )

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return client, calls


def test_openai_compatible_request_shape():
    client, calls = _openai_stub(content='{"intent": "card_status"}')
    llm = OpenAICompatibleLLM(model="qwen3-8b", base_url="http://x/v1", client=client)
    out = llm.structured(system="sys", user="are my cards ok", schema=IntentClassification)
    assert out.intent is Intent.CARD_STATUS
    kw = calls[0]
    assert kw["model"] == "qwen3-8b"
    assert kw["max_tokens"] == 2048  # default; callers pass their own cap
    assert kw["messages"] == [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "are my cards ok"},
    ]
    fmt = kw["response_format"]
    assert fmt["type"] == "json_schema"
    assert fmt["json_schema"]["name"] == "IntentClassification"
    assert fmt["json_schema"]["schema"] == IntentClassification.model_json_schema()


@pytest.mark.parametrize(
    "stub",
    [
        {"error": ConnectionError("refused")},
        {"no_choices": True},
        {"content": None, "finish_reason": "length"},
        {"content": "not json"},
        {"content": '{"intent": "transfer_all_money"}'},
    ],
)
def test_openai_compatible_errors_become_llm_error(stub):
    client, _ = _openai_stub(**stub)
    with pytest.raises(LLMError):
        OpenAICompatibleLLM(model="m", base_url="http://x/v1", client=client).structured(
            system="s", user="u", schema=IntentClassification
        )


def test_openai_compatible_reads_reasoning_content():
    # LM Studio with a thinking model: answer in reasoning_content, content empty.
    client, _ = _openai_stub(content="", reasoning_content='{"intent": "balance"}')
    llm = OpenAICompatibleLLM(model="m", base_url="http://x/v1", client=client)
    out = llm.structured(system="s", user="u", schema=IntentClassification)
    assert out.intent is Intent.BALANCE


def test_build_llm_openai_compatible():
    llm = build_llm(
        Settings(llm_provider="openai_compatible", llm_model="m", llm_base_url="http://x/v1")
    )
    assert isinstance(llm, OpenAICompatibleLLM)
    with pytest.raises(ValueError):
        build_llm(Settings(llm_provider="openai_compatible", llm_base_url=""))


def test_local_model_end_to_end_with_fallback(data):
    # A broken local answer must not break the chat: keyword router takes over.
    client, _ = _openai_stub(content="Sure! The intent is balance.")
    llm = OpenAICompatibleLLM(model="m", base_url="http://x/v1", client=client)
    resp = _assistant(data, llm).handle(
        ChatRequest(customer_id="cust_001", message="What is my balance?")
    )
    assert resp.intent is Intent.BALANCE
    assert "intent_llm_fallback" in resp.warnings


def test_clients_report_model_time_and_tokens():
    anthropic_client, _ = _stub_client(parsed=IntentClassification(intent=Intent.BALANCE))
    openai_client, _ = _openai_stub(content="not json")  # rejected, tokens still counted
    with record_llm_calls() as calls:
        AnthropicLLM(model="claude-x", client=anthropic_client).structured(
            system="s", user="u", schema=IntentClassification
        )
        with pytest.raises(LLMError):
            OpenAICompatibleLLM(
                model="qwen", base_url="http://x/v1", client=openai_client
            ).structured(system="s", user="u", schema=IntentClassification)
    assert [(c.model, c.ok, c.input_tokens, c.output_tokens) for c in calls] == [
        ("claude-x", True, 11, 7),
        ("qwen", False, 21, 9),
    ]
    assert calls[1].error.startswith("LLM output does not match")
