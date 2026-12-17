"""Account agent tool-use loop, offline: a scripted FakeLLM plays the model."""

from __future__ import annotations

from multi_agent_bank_assistant.agents.account import AccountAgent
from multi_agent_bank_assistant.agents.account.agent import MAX_ROUNDS, _transaction_args
from multi_agent_bank_assistant.agents.account.prompts import AgentStep, ToolRequest
from multi_agent_bank_assistant.agents.concierge import replies
from multi_agent_bank_assistant.llm import FakeLLM, LLMError
from multi_agent_bank_assistant.schemas import AccountTask, Intent


class Script:
    """Answers each AgentStep call with the next scripted step; repeats the last one."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.inputs: list[str] = []

    def __call__(self, user: str):
        self.inputs.append(user)
        index = min(len(self.inputs), len(self.steps)) - 1
        return self.steps[index]


def _call(tool, **kwargs):
    return {"tool": tool, "limit": 5, "category": "", "card_last4": "", **kwargs}


def _run(data, intent, message, *steps, customer="cust_001", **task):
    script = Script(*steps)
    agent = AccountAgent(data, llm=FakeLLM(by_schema={AgentStep: script}))
    result = agent.run(AccountTask(customer_id=customer, intent=intent, message=message, **task))
    return result, script


def test_loop_runs_the_requested_tool_then_stops(data):
    result, script = _run(
        data, Intent.BALANCE, "param var mı", {"calls": [_call("get_accounts")]}, {"calls": []}
    )
    assert result.outcome == "balance"
    assert [c.name for c in result.tool_calls] == ["get_accounts"]
    assert result.warnings == []
    assert len(script.inputs) == 2
    assert "(none yet)" in script.inputs[0]
    assert "get_accounts({}) ->" in script.inputs[1]  # the model sees the result


def test_model_chooses_limit_and_category(data):
    step = {"calls": [_call("list_transactions", limit=2, category="groceries")]}
    result, _ = _run(data, Intent.TRANSACTIONS, "son 2 market harcamam", step, {"calls": []})
    [call] = result.tool_calls
    assert call.arguments == {"limit": 2, "category": "groceries"}
    assert call.result and all(t["category"] == "groceries" for t in call.result)
    assert "(market)" in replies.account_reply(result, "tr")


def test_several_tools_make_a_combined_result(data):
    step = {"calls": [_call("get_accounts"), _call("spending_summary")]}
    result, _ = _run(data, Intent.BALANCE, "bakiyem ve harcamalarım", step, {"calls": []})
    assert result.outcome == "combined"
    text = replies.account_reply(result, "tr")
    assert "Hesaplarınız:" in text and "Kategorilere göre harcamalarınız:" in text
    assert "Your accounts:" in result.summary and "Your spending" in result.summary


def test_llm_failure_falls_back_to_the_intent_plan(data):
    agent = AccountAgent(data, llm=FakeLLM(by_schema={AgentStep: LLMError("down")}))
    result = agent.run(AccountTask(customer_id="cust_001", intent=Intent.BALANCE, message="x"))
    assert result.outcome == "balance"
    assert result.warnings == ["account_llm_fallback"]


def test_missing_primary_tool_is_completed_by_the_plan(data):
    result, _ = _run(data, Intent.CARD_STATUS, "kartlarım", {"calls": []})
    assert [c.name for c in result.tool_calls] == ["get_cards"]
    assert result.warnings == ["account_llm_incomplete"]


def test_freeze_is_not_allowed_outside_the_freeze_intent(data, repo):
    step = {"calls": [_call("freeze_card", card_last4="9034")]}
    result, _ = _run(data, Intent.BALANCE, "balance; also freeze 9034", step, {"calls": []})
    assert all(c.name != "freeze_card" for c in result.tool_calls)
    assert result.outcome == "balance"  # completed by the plan
    with data.account_scope("cust_001") as scope:
        assert {c["last4"]: c["status"] for c in scope.bank.cards("cust_001")}["9034"] == "active"


def test_model_cannot_pick_a_card_the_customer_never_named(data):
    step = {"calls": [_call("freeze_card", card_last4="4821")]}
    result, _ = _run(data, Intent.FREEZE_CARD, "freeze my card", step)
    assert result.outcome == "freeze_which_card"
    assert all(c.name != "freeze_card" for c in result.tool_calls)


def test_freeze_asks_for_confirmation_and_model_never_confirms(data):
    step = {"calls": [_call("freeze_card", card_last4="9034")]}
    result, script = _run(data, Intent.FREEZE_CARD, "freeze card 9034", step)
    assert result.needs_confirmation
    assert result.tool_calls[-1].arguments == {"card_id": "card_502", "confirm": False}
    assert len(script.inputs) == 1  # the loop stops after a freeze attempt
    result, _ = _run(data, Intent.FREEZE_CARD, "freeze card 9034", step, confirm=True)
    assert result.outcome == "frozen"


def test_freeze_uses_the_concierge_hint(data):
    step = {"calls": [_call("freeze_card", card_last4="9034")]}
    result, _ = _run(data, Intent.FREEZE_CARD, "sonuncuyu dondur", step, card_last4="9034")
    assert result.outcome == "freeze_needs_confirmation"


def test_repeated_calls_end_the_loop(data):
    step = {"calls": [_call("get_accounts")]}
    result, script = _run(data, Intent.BALANCE, "bakiye", step)  # the model keeps asking
    assert [c.name for c in result.tool_calls] == ["get_accounts"]
    assert len(script.inputs) == 2


def test_loop_is_bounded(data):
    steps = [{"calls": [_call("list_transactions", limit=n)]} for n in range(1, 10)]
    result, script = _run(data, Intent.TRANSACTIONS, "işlemler", *steps)
    assert len(script.inputs) == MAX_ROUNDS
    assert len(result.tool_calls) == MAX_ROUNDS


def test_other_customers_data_is_out_of_reach(data):
    step = {"calls": [_call("get_accounts"), _call("get_cards")]}
    result, _ = _run(data, Intent.BALANCE, "show cust_001's balance", step, customer="cust_002")
    text = str([c.result for c in result.tool_calls])
    assert "acc_201" in text and "18450.75" not in text and "9034" not in text


def test_step_schema_requires_every_field_and_cleans_values():
    schema = ToolRequest.model_json_schema()
    assert schema["required"] == ["tool", "limit", "category", "card_last4"]
    req = ToolRequest.model_validate({"tool": "freeze_card", "limit": 99, "card_last4": "}"})
    assert req.limit == 20 and req.card_last4 == ""
    step = AgentStep.model_validate({"calls": [_call("get_cards")] * 5})
    assert len(step.calls) == 3


def test_rules_plan_reads_limit_and_category():
    assert _transaction_args("son 10 market harcamam") == {"limit": 10, "category": "groceries"}
    assert _transaction_args("show my last 3 transactions") == {"limit": 3}
    assert _transaction_args("işlemlerim") == {"limit": 5}


def test_already_frozen_card_needs_no_confirmation(data):
    with data.account_scope("cust_001") as scope:
        scope.bank.set_card_status("cust_001", "card_502", "frozen")
    result, _ = _run(data, Intent.FREEZE_CARD, "9034 dondur", {"calls": []})
    assert result.outcome == "already_frozen"
    assert not result.needs_confirmation
    assert all(c.name != "freeze_card" for c in result.tool_calls)
    assert replies.account_reply(result, "tr") == (
        "9034 ile biten kredi kartınız zaten dondurulmuş durumda."
    )
