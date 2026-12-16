from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from bank_copilot.agents import ConciergeAgent
from bank_copilot.api.deps import get_assistant
from bank_copilot.schemas import ChatRequest, ChatResponse

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest, assistant: Annotated[ConciergeAgent, Depends(get_assistant)]
) -> ChatResponse:
    # NOTE: customer_id in the body stands in for an authenticated session (see roadmap).
    return assistant.handle(request)
