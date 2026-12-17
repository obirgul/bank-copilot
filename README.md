# multi-agent-bank-assistant

An AI assistant for retail-bank customers, built from **two cooperating agents** over a
mock core-banking backend. Customers ask in plain language ("What's my balance?",
"How much did I spend on dining?", "I lost my card, freeze it") and get grounded,
account-specific answers, while sensitive actions stay behind explicit confirmation.

> Status: **v0.2.** Two agents over PostgreSQL with per-agent database roles and
> row-level security. Intents are classified by an LLM (structured output) when
> `LLM_PROVIDER` is `anthropic` (Claude) or `openai_compatible` (e.g. a local model in
> LM Studio or Ollama), otherwise by a deterministic keyword router. With an LLM the
> Account agent also picks its own tools and arguments in a bounded tool-use loop
> ("son 3 market harcamam" -> `list_transactions(limit=3, category=groceries)`). Conversations
> are multi-turn (the last 10 messages are context) and replies come in English or
> Turkish: grounded templates, rewritten by the LLM when one is configured; a grounding
> check rejects any number that is not in the bank's data. Without
> `DATABASE_URL` everything runs offline on an in-memory fixture. All data is fictional.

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

### Account agent: tool-use loop

With an LLM configured (and `ACCOUNT_TOOL_LOOP=true`, the default), the Account agent
asks the model which tools to call, runs them, shows the model the results, and repeats
until the model needs nothing more (at most 3 rounds, 3 calls per round). Each step is a
structured output (`AgentStep`) limited to the known tool names and argument shapes, so
the loop works the same with Claude or a small local model and needs no vendor-specific
tool-calling API. Guard rails, enforced in code rather than in the prompt:

- the tools are bound to the request's customer; the model never names a customer;
- `freeze_card` runs only for the `freeze_card` intent and at most once; `confirm` comes
  from the request, never from the model;
- the model names a card only by last 4 digits that occur in the customer's message (or
  the Concierge's card hint), and it is looked up among that customer's own cards;
- repeated calls end the loop; arguments are clamped (`limit` 1-20, known categories).

If the model fails, the agent falls back to a fixed intent -> tool plan (warning
`account_llm_fallback`); if the loop never called the tool the intent needs, the plan adds
it (`account_llm_incomplete`). Several tools in one answer ("balance and spending
summary") produce a combined result.

### Safety boundaries

- Every tool is bound to one `customer_id`; other customers' accounts and cards are
  invisible (in code, and again in PostgreSQL through row-level security).
- State-changing tools (`freeze_card`) return `requires_confirmation` until the client
  re-sends the request with `confirm: true`.
- Messages that look like they contain a card number, PIN, password, CVV or OTP are
  rejected before any processing.
- Responses include `tool_calls`, so every answer is traceable to the data it came from.

## Data and access control (PostgreSQL)

Each data domain is its own PostgreSQL schema, and each agent is its own database role.
The rules are enforced by the database, so a bug or a prompt injection in the Python code
still cannot reach data the agent is not allowed to see.

| Schema | Tables | `bc_concierge` | `bc_account_agent` |
|---|---|---|---|
| `customer` | `customers` | – | SELECT, own row only |
| | `customer_pii` (restricted) | – | – |
| `banking` | `accounts`, `cards`, `transactions` | – | SELECT own rows, UPDATE `cards.status` |
| | `account_identifiers` (restricted) | – | – |
| `knowledge` | `faq_entries` | SELECT | – |
| `audit` | `tool_calls` | INSERT | INSERT |

- **Row-level security:** every banking row is pinned to
  `current_setting('app.customer_id')`. If it is not set, no row matches (fail closed).
- **Agent sessions:** the only way the code gets a session is
  `AgentSessions.open(role, customer_id)`: one transaction that starts with
  `SET LOCAL ROLE <agent>` and sets `app.customer_id`.
- **App login role:** the API logs in as a member of `bc_app`, which has no privileges of
  its own and does not inherit the agent roles. Forgetting `SET ROLE` means "permission
  denied", not "everything".
- **Personal data:** names, national ids, contact details and full IBANs live in
  restricted tables that no agent role can read. Card numbers are never stored, only the
  last 4 digits.
- **Audit:** every tool call is appended to `audit.tool_calls` (call metadata only, never
  the data returned). Agents can insert, not read or change.
- **Migrations:** Alembic, run as the schema owner. `0001` schema, `0002` roles, grants
  and RLS, `0003` fictional sample data, `0004` chat history, `0005`/`0006` Turkish FAQ,
  `0007` reply feedback (thumbs up / down).

## Project layout

```
src/multi_agent_bank_assistant/
  api/                  FastAPI app factory, dependencies, routes (/health, /chat)
  agents/
    concierge/          Agent 1: agent.py, prompts.py (LLM), rules.py (safety, keyword router)
    account/            Agent 2: agent.py (tool-use loop + intent plan), prompts.py (step schema)
  tools/                customer-scoped tools + provider-agnostic TOOL_SPECS (for MCP later)
  llm/                  LLMClient protocol, Anthropic + OpenAI-compatible clients, FakeLLM
  repositories/         data-access contracts (base.py) + memory.py (JSON) + sql.py (Postgres)
  db/                   SQLAlchemy models per schema, agent roles, agent-scoped sessions
  schemas.py            API/agent contracts: ChatRequest/Response, AccountTask/Result, Intent
  orchestrator.py       composition root: data access + LLM + agents
  config.py             settings from environment variables
  data/mock_bank.json   fixture for the offline in-memory backend
frontend/               web UI: Vite + React + TypeScript chat client (nginx image for Docker)
migrations/             Alembic: schema, roles + RLS, seed data
docker/postgres/        init script: the app's restricted login role
tests/unit/             offline tests (in-memory backend, fake LLM)
tests/integration/      PostgreSQL tests: grants, RLS, end-to-end over the database
```

Dependencies point one way: `api -> orchestrator -> agents -> tools -> repositories`.
Agents and tools never import SQLAlchemy; only `repositories/sql.py` and `db/` do.

## Getting started

Requires Python 3.11+ and, for the database, Docker.

```bash
make install          # .venv with dev + llm extras
make test             # unit tests: offline, no database, no API keys
make run              # http://localhost:8000/docs, in-memory data (no DATABASE_URL)
```

If `python3.13` is not on your PATH, pass your interpreter: `make install PY=python3.12`.

With PostgreSQL:

```bash
make up               # whole stack in Docker: db + migrations + API on :8000
# or, for local development:
make db-up            # PostgreSQL in Docker + alembic upgrade head
make test-db          # unit + integration tests (uses a separate *_test database)
```

To run the local API against the database, set `DATABASE_URL` to the app login (see
`.env.example`), then `make run`.

Optional, LLM intent classification with Claude:

```bash
export LLM_PROVIDER=anthropic ANTHROPIC_API_KEY=...   # model: LLM_MODEL, default claude-sonnet-5-5
make run
```

Or with a local model, no API key needed. Load a model in LM Studio (or Ollama), start its
server, then:

```bash
export LLM_PROVIDER=openai_compatible
export LLM_BASE_URL=http://localhost:1234/v1   # Ollama: http://localhost:11434/v1
export LLM_MODEL=qwen3-8b                      # the model id the server lists at /v1/models
make run
```

Run the model on the host, not in Docker (containers cannot use the Apple GPU). For
`make up`, use `LLM_BASE_URL=http://host.docker.internal:1234/v1`. Any server that accepts
`response_format: json_schema` works; small models that break the schema trigger the
fallback below.

Safety screening runs before the model call, so card numbers and secrets are never sent
to it. If the call fails or is declined, the keyword router answers and the response
carries the warning `intent_llm_fallback`.

Try it:

```bash
curl -s localhost:8000/chat -H 'content-type: application/json' \
  -d '{"customer_id": "cust_001", "message": "How much did I spend by category?"}'
```

Sample customers: `cust_001` (two TRY accounts, debit + credit card) and `cust_002`
(one EUR account, debit card).

### Web UI

A small chat client in `frontend/` (Vite + React + TypeScript). Pick a demo customer (no
passwords; names are never shown), chat in multiple conversations, confirm actions such as
freezing a card, and open **Details** under any reply to see the intent, which agents
handled it, warnings (e.g. `intent_llm_fallback`), every tool call with its arguments
and result, and the **trace**: model, where the intent came from (LLM, keyword rules, LLM
failed, safety screening), time per stage (classify / account / reply) and every LLM call
with its time and tokens. Rate any reply with 👍 / 👎 (a thumbs down asks for an optional
note); ratings are stored in `conversation.message_feedback` and are the raw material
for the evaluation set.

The chat rates replies too. A complaint about an answer ("yanlış cevap verdin", "that's
not what I asked") gets an apology, how the previous message was understood ("I took
your last message as a question about your balance") and what the assistant can do; a
second complaint in a row points to customer service. The complaint also rates the
previous reply 👎 with the customer's words as the note (`source = chat`), and a
thank-you rates it 👍; a rating given with the buttons is never overwritten. A
correction ("3 değil 5 işlem istedim") is simply the corrected request, and a problem
with a transaction ("hesabımda yanlış bir işlem var") is a banking issue, not a
complaint: the code overrules a model that mixes the two.

Requires Node.js 20.19+ (e.g. `brew install node`).

```bash
make web-install      # npm ci in frontend/
make run              # API on :8000 (one terminal)
make web-dev          # UI on http://localhost:5173, proxies /api to :8000 (another terminal)
```

With Docker, `make up` also builds the UI and serves it on http://localhost:5173
(`WEB_PORT` to change), with nginx proxying `/api/` to the API container.

### Development in Docker (no rebuild on code change)

`docker-compose.dev.yml` runs the same stack with the code bind-mounted: the API runs
`uvicorn --reload` on the mounted `src/`, and the UI runs the Vite dev server (hot reload)
instead of the nginx build. No Node or Python setup on the host is needed.

```bash
make dev              # UI http://localhost:5173, API http://localhost:8000/docs
make dev-logs         # follow API + UI logs
make dev-migrate      # apply a new migration (migrations/ is mounted too)
make dev-build        # only after pyproject.toml or frontend/package.json changes
make dev-down
```

Settings such as `LLM_PROVIDER` / `LLM_BASE_URL` come from a local `.env` (see
`.env.example`); with a model server on the Mac, use `host.docker.internal` in the URL.

## Roadmap

1. **LLM in the Concierge** – intent classification with structured (JSON) output
   (done), multi-turn conversation memory, replies grounded only on the Account agent's result.
2. **LLM tool-use loop in the Account agent** – the model chooses the tools and their
   arguments; the same customer scoping and confirmation rules apply (done).
3. **Authentication** – replace `customer_id` in the body with a session/JWT.
4. **Evaluation** – a fixed set of conversations with expected intents, tool calls and
   refusals; run in CI to compare models and prompts.
5. **Persistence** – PostgreSQL with SQLAlchemy + Alembic, per-agent roles, row-level
   security, audit log of every tool call (done).
6. **More tools** – transfers between own accounts, scheduled payments, dispute a transaction.
7. **MCP server** – expose the read tools to AI assistants via MCP (FastMCP).
8. **Simple chat UI** – web UI in `frontend/` with a developer details panel (done).

## License

MIT
