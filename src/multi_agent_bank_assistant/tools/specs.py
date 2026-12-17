"""Provider-agnostic tool specs (JSON schema) for the Account agent's LLM tool-use loop."""

from __future__ import annotations

from typing import Any

from multi_agent_bank_assistant.tools.bank_tools import TRANSACTION_CATEGORIES, BankTools

_NO_ARGS: dict[str, Any] = {"type": "object", "properties": {}}

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "get_accounts",
        "description": BankTools.get_accounts.__doc__,
        "input_schema": _NO_ARGS,
    },
    {
        "name": "list_transactions",
        "description": BankTools.list_transactions.__doc__,
        "input_schema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                "category": {"type": "string", "enum": list(TRANSACTION_CATEGORIES)},
            },
        },
    },
    {
        "name": "spending_summary",
        "description": BankTools.spending_summary.__doc__,
        "input_schema": _NO_ARGS,
    },
    {
        "name": "get_cards",
        "description": BankTools.get_cards.__doc__,
        "input_schema": _NO_ARGS,
    },
    {
        "name": "freeze_card",
        "description": BankTools.freeze_card.__doc__,
        "input_schema": {
            "type": "object",
            "properties": {"card_id": {"type": "string"}},
            "required": ["card_id"],
        },
    },
]
