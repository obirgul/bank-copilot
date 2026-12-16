"""HTTP API. Run with: uvicorn bank_copilot.api:app --reload --app-dir src"""

from __future__ import annotations

from fastapi import FastAPI

from bank_copilot import __version__
from bank_copilot.orchestrator import build_assistant
from bank_copilot.schemas import ChatRequest, ChatResponse

app = FastAPI(
    title="bank-copilot",
    version=__version__,
    description="Two-agent AI assistant for retail-bank customers (mock data).",
)
assistant = build_assistant()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    # NOTE: customer_id in the body stands in for an authenticated session (see roadmap).
    return assistant.handle(request)
