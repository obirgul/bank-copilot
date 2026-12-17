"""The reply trace: intent source, stage timings and LLM calls of one turn."""

from __future__ import annotations

from multi_agent_bank_assistant.agents.account.prompts import AgentStep
from multi_agent_bank_assistant.agents.concierge.prompts import IntentClassification, ReplyDraft
from multi_agent_bank_assistant.config import Settings
from multi_agent_bank_assistant.llm import FakeLLM, LLMError
from multi_agent_bank_assistant.llm.trace import Usage, record_llm_calls, traced
from multi_agent_bank_assistant.orchestrator import build_assistant
from multi_agent_bank_assistant.schemas import ChatRequest


def _ask(data, llm, message, **settings):
    assistant = build_assistant(
        settings=Settings(llm_provider="none", **settings), data=data, llm=llm
    )
    return assistant.handle(ChatRequest(customer_id="cust_001", message=message))


def _echo(user: str) -> dict:
    return {
        "uncovered": "",
        "reply": user.split("(the only source of facts):\n", 1)[-1].split("\n\n")[0],
    }


def test_rules_only_turn(data):
    trace = _ask(data, None, "What is my balance?").trace
    assert trace.intent_source == "rules"
    assert trace.model is None and trace.llm_calls == []
    assert set(trace.stages_ms) == {"classify", "account"}
    assert trace.total_ms >= 0


def test_llm_turn_lists_every_call_in_order(data):
    llm = FakeLLM(
        by_schema={
            IntentClassification: {"intent": "balance", "language": "en"},
            AgentStep: lambda user: {"calls": [] if "->" in user else [
                {"tool": "get_accounts", "limit": 5, "category": "", "card_last4": ""}
            ]},
            ReplyDraft: _echo,
        }
    )  # fmt: skip
    trace = _ask(data, llm, "How much money do I have?").trace
    assert trace.intent_source == "llm"
    assert trace.model == "fake"
    assert [c.purpose for c in trace.llm_calls] == [
        "IntentClassification",
        "AgentStep",
        "AgentStep",
        "ReplyDraft",
    ]
    assert all(c.ok for c in trace.llm_calls)
    assert set(trace.stages_ms) == {"classify", "account", "reply"}


def test_failed_classification_is_rules_fallback(data):
    llm = FakeLLM(by_schema={IntentClassification: LLMError("timeout")})
    trace = _ask(data, llm, "What is my balance?", account_tool_loop=False).trace
    assert trace.intent_source == "rules_fallback"
    [call] = trace.llm_calls
    assert call.ok is False and call.error == "timeout"


def test_screened_message_never_calls_the_llm(data):
    llm = FakeLLM(by_schema={})
    trace = _ask(data, llm, "my pin is 1234").trace
    assert trace.intent_source == "safety"
    assert trace.llm_calls == [] and llm.calls == []


def test_tokens_are_kept_when_the_output_is_rejected():
    def bad_output(usage: Usage):
        usage.input_tokens, usage.output_tokens = 120, 300  # ran into the cap
        raise LLMError("truncated JSON")

    with record_llm_calls() as calls:
        try:
            traced("m", "ReplyDraft", bad_output)
        except LLMError:
            pass
    assert [(c.ok, c.input_tokens, c.output_tokens) for c in calls] == [(False, 120, 300)]


def test_calls_outside_a_recording_are_dropped():
    assert traced("m", "X", lambda usage: 42) == 42
