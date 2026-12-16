# bank-copilot

An AI assistant for retail-bank customers, built from **two cooperating agents** over a
mock core-banking backend. Customers ask in plain language ("What's my balance?",
"How much did I spend on dining?", "I lost my card, freeze it") and get grounded,
account-specific answers, while sensitive actions stay behind explicit confirmation.

> Status: **v0.1 scaffold + LLM intent classification.** By default the agents run fully
> offline with a deterministic, rule-based router. Set `LLM_PROVIDER=anthropic` to let
> Claude classify intents with structured output; the keyword router stays as the
> fallback. All data is fictional.

## Architecture

```
            POST /chat  {customer_id, message, confirm}
                              │
                              ▼
   ┌──────────────────────────────────────────────────┐
   │ Agent 1 · Concierge (customer-facing)             │
   │  1. safety checks (card numbers, PINs, OTPs)      │
   │  2. intent detection                              │
   │  3. FAQ / greeting answered directly        ──────┼──► reply
   │  4. account intents → AccountTask hand-off        │
   └───────────────────────┬──────────────────────────┘
                           │ AccountTask (customer_id, intent, message, confirm)
                           ▼
   ┌──────────────────────────────────────────────────┐
   │ Agent 2 · Account agent (tool-using)              │
   │  picks & runs tools, scoped to one customer       │
   │  read: get_accounts, list_transactions,           │
   │        spending_summary, get_cards                │
   │  action: freeze_card (requires confirm=True)      │
   └───────────────────────┬──────────────────────────┘
                           │ AccountResult (summary, tool_calls, needs_confirmation)
                           ▼
              Concierge writes the final reply
```

### Why two agents

| Agent | Owns | Never does |
|---|---|---|
| **Concierge** | The conversation: safety screening, intent, general banking FAQ, final wording | Touch account data directly |
| **Account agent** | Customer data and actions through a scoped tool layer | Small talk, policy answers, acting outside the customer's own data |

Splitting the roles keeps the part that talks to the customer away from the part that can
read and change data. The Account agent only ever receives a structured task with a
`customer_id` from the authenticated request (never from the message text), so a prompt
injection in the chat cannot widen its reach. Each side can later get its own model, prompt
and evaluation set.

### Safety boundaries (already enforced in v0.1)

- Every tool is bound to one `customer_id`; other customers' accounts and cards are invisible.
- State-changing tools (`freeze_card`) return `requires_confirmation` until the client
  re-sends the request with `confirm: true`.
- Messages that look like they contain a card number, PIN, password, CVV or OTP are
  rejected before any processing.
- Responses include `tool_calls`, so every answer is traceable to the data it came from.

## Project layout

```
src/bank_copilot/
  api.py              FastAPI app: GET /health, POST /chat
  orchestrator.py     wires the agents and the repository
  schemas.py          contracts: ChatRequest/Response, AccountTask/Result, Intent
  config.py           settings from environment variables
  agents/
    concierge.py      Agent 1
    account.py        Agent 2
  tools/
    bank_tools.py     customer-scoped tools + provider-agnostic TOOL_SPECS
  data/mock_bank.json fictional customers, accounts, cards, transactions
tests/                tools, agents and API tests (offline)
```

## Getting started

Requires Python 3.11+.

```bash
make install          # creates .venv and installs the project with dev extras
make test             # runs the test suite, no API keys needed
make run              # http://localhost:8000, interactive docs at /docs
```

If `python3.13` is not on your PATH, pass your interpreter: `make install PY=python3.12`.

Optional, LLM intent classification with Claude:

```bash
.venv/bin/pip install -e ".[llm]"
export LLM_PROVIDER=anthropic ANTHROPIC_API_KEY=...   # model: LLM_MODEL, default claude-sonnet-5-5
make run
```

Safety screening runs before the model call, so card numbers and secrets are never sent
to it. If the call fails or is declined, the keyword router answers and the response
carries the warning `intent_llm_fallback`.

Try it:

```bash
curl -s localhost:8000/chat -H 'content-type: application/json' \
  -d '{"customer_id": "cust_001", "message": "How much did I spend by category?"}'
```

Mock customers: `cust_001` (two TRY accounts, debit + credit card) and `cust_002`
(one EUR account, debit card).

## Roadmap

1. **LLM in the Concierge** – intent classification with structured (JSON) output
   (done), multi-turn conversation memory, replies grounded only on the Account agent's result.
2. **LLM tool-use loop in the Account agent** – the model chooses from `TOOL_SPECS`; the
   same customer scoping and confirmation rules apply.
3. **Authentication** – replace `customer_id` in the body with a session/JWT.
4. **Evaluation** – a fixed set of conversations with expected intents, tool calls and
   refusals; run in CI to compare models and prompts.
5. **Persistence** – PostgreSQL behind `BankRepository` (SQLAlchemy + Alembic),
   audit log of every tool call.
6. **More tools** – transfers between own accounts, scheduled payments, dispute a transaction.
7. **MCP server** – expose the read tools to AI assistants via MCP (FastMCP).
8. **Simple chat UI** and Docker / docker-compose for one-command demo.

## License

MIT
