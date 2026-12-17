import pytest
from fastapi.testclient import TestClient

from multi_agent_bank_assistant.api import create_app


@pytest.fixture
def client(assistant, data):
    # `with` runs the app lifespan; the offline assistant and its data are injected.
    with TestClient(create_app(assistant, data)) as c:
        yield c


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_chat_endpoint(client):
    resp = client.post("/chat", json={"customer_id": "cust_002", "message": "show my cards"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["intent"] == "card_status"
    assert "1177" in body["reply"]


def test_chat_validates_input(client):
    assert client.post("/chat", json={"customer_id": "cust_001", "message": ""}).status_code == 422
