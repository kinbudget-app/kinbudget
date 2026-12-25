from typing import Any

from fastapi.testclient import TestClient

from tests.pdfs import FakeStatement


def upload(api: TestClient, fake: FakeStatement, status: int = 201) -> dict[str, Any]:
    answer = api.post("/api/statements", files={"file": ("m.pdf", fake.pdf(), "application/pdf")})
    assert answer.status_code == status, answer.text
    return answer.json()


def add(api: TestClient, fake: FakeStatement) -> dict[str, Any]:
    draft = upload(api, fake)
    answer = api.post(f"/api/statements/{draft['id']}/commit")
    assert answer.status_code == 200, answer.text
    return answer.json()


def listing(api: TestClient, **params: Any) -> dict[str, Any]:
    answer = api.get("/api/transactions", params=params)
    assert answer.status_code == 200, answer.text
    return answer.json()


def one(api: TestClient, q: str) -> dict[str, Any]:
    items = [i for i in listing(api, q=q)["items"] if not i["is_mirror"]]
    assert len(items) == 1
    return items[0]


def balances(api: TestClient) -> dict[str, int | None]:
    return {a["type"]: a["balance_cents"] for a in api.get("/api/accounts").json()}


def category(api: TestClient, name: str) -> int:
    return next(c["id"] for c in api.get("/api/categories").json() if c["name"] == name)


def manual(api: TestClient, status: int = 201, **changes: Any) -> dict[str, Any]:
    body = {
        "account": "cash",
        "date": "2026-03-06",
        "amount_cents": -3_000,
        "description": "Feira",
        "kind": "expense",
    } | changes
    answer = api.post("/api/transactions", json=body)
    assert answer.status_code == status, answer.text
    return answer.json()
