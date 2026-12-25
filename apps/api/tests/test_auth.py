from fastapi.testclient import TestClient

from tests.conftest import PASSWORD


def test_everything_needs_a_login(anonymous: TestClient) -> None:
    for path in (
        "accounts",
        "transactions",
        "statements",
        "statements/1/file",
        "analytics",
        "rules",
        "mail",
    ):
        assert anonymous.get(f"/api/{path}").status_code == 401, path
    assert anonymous.post("/api/mail/check").status_code == 401
    assert anonymous.get("/health/ready").status_code == 200


def test_login_and_logout(api: TestClient) -> None:
    assert api.get("/api/auth/me").json() == {"id": 1, "username": "family"}
    token = api.cookies["kinbudget_session"]
    assert api.post("/api/auth/logout").status_code == 204
    # The session is ended on the server, so a copied cookie stops working too.
    api.cookies.set("kinbudget_session", token)
    assert api.get("/api/auth/me").status_code == 401


def test_cookie_is_protected(anonymous: TestClient) -> None:
    answer = anonymous.post("/api/auth/login", json={"username": "family", "password": PASSWORD})
    cookie = answer.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_repeated_failures_are_blocked(anonymous: TestClient) -> None:
    for _ in range(10):
        bad = anonymous.post("/api/auth/login", json={"username": "family", "password": "x"})
        assert bad.status_code == 401
    good = anonymous.post("/api/auth/login", json={"username": "family", "password": PASSWORD})
    assert good.status_code == 429


def test_change_password(api: TestClient, anonymous: TestClient) -> None:
    other = TestClient(anonymous.app)
    other.post("/api/auth/login", json={"username": "family", "password": PASSWORD})
    wrong = api.post("/api/auth/password", json={"current": "nope", "new": "a brand new one"})
    assert wrong.status_code == 400
    short = api.post("/api/auth/password", json={"current": PASSWORD, "new": "short"})
    assert short.status_code == 422
    done = api.post("/api/auth/password", json={"current": PASSWORD, "new": "a brand new one"})
    assert done.status_code == 204
    # This session stays; any other device is signed out.
    assert api.get("/api/auth/me").status_code == 200
    assert other.get("/api/auth/me").status_code == 401
    api.post("/api/auth/logout")
    old = api.post("/api/auth/login", json={"username": "family", "password": PASSWORD})
    assert old.status_code == 401
    new = api.post("/api/auth/login", json={"username": "family", "password": "a brand new one"})
    assert new.status_code == 200
