from fastapi.testclient import TestClient

from bank_copilot.api import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json()["status"] == "ok"


def test_chat_endpoint():
    resp = client.post("/chat", json={"customer_id": "cust_002", "message": "show my cards"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["intent"] == "card_status"
    assert "1177" in body["reply"]


def test_chat_validates_input():
    assert client.post("/chat", json={"customer_id": "cust_001", "message": ""}).status_code == 422
