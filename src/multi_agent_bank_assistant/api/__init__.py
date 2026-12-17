"""HTTP layer. `app` is the ASGI entry point used by uvicorn."""

from multi_agent_bank_assistant.api.app import create_app

app = create_app()

__all__ = ["app", "create_app"]
