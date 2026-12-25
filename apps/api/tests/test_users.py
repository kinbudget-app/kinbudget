"""Several people in one household, signed in separately, seeing the same money."""

import pytest
from fastapi.testclient import TestClient

from tests.conftest import PASSWORD
from tests.helpers import listing, manual

SECRET = "anna's long password"


def add(api: TestClient, username: str = "anna", password: str = SECRET, status: int = 201) -> dict:  # type: ignore[type-arg]
    answer = api.post("/api/users", json={"username": username, "password": password})
    assert answer.status_code == status, answer.text
    return answer.json()  # type: ignore[no-any-return]


def sign_in(app_client: TestClient, username: str, password: str) -> TestClient:
    other = TestClient(app_client.app)
    answer = other.post("/api/auth/login", json={"username": username, "password": password})
    assert answer.status_code == 200, answer.text
    return other


def test_the_household_lists_its_members(api: TestClient) -> None:
    members = api.get("/api/users").json()
    assert [(m["username"], m["signed_in"]) for m in members] == [("family", True)]
    assert "password" not in str(members) and "hash" not in str(members)
    add(api)
    assert [m["username"] for m in api.get("/api/users").json()] == ["family", "anna"]
    assert api.get("/api/users").json()[1]["signed_in"] is False


def test_a_new_member_signs_in_and_sees_the_same_money(api: TestClient) -> None:
    manual(api, description="Shared shop", amount_cents=-1_234)
    add(api)
    anna = sign_in(api, "anna", SECRET)
    assert anna.get("/api/auth/me").json()["username"] == "anna"
    assert [r["description"] for r in listing(anna)["items"]] == ["Shared shop"]
    manual(anna, description="Anna's shop", amount_cents=-100)
    assert listing(api)["total"] == 2
    assert [m["signed_in"] for m in api.get("/api/users").json()] == [True, True]


def test_usernames_are_unique_ignoring_case(api: TestClient) -> None:
    add(api, "Anna")
    add(api, "anna", status=409)
    add(api, "ANNA", status=409)
    add(api, "FAMILY", status=409)
    sign_in(api, "ANNA", SECRET)  # signing in ignores case too
    sign_in(api, "Family", PASSWORD)


@pytest.mark.parametrize(
    "username", ["", "ab", "a b", "anna@home", "x" * 51, "ánna", "a/b", "<b>", "a\nb"]
)
def test_usernames_are_plain(api: TestClient, username: str) -> None:
    add(api, username, status=422)


def test_passwords_must_be_long_enough(api: TestClient) -> None:
    add(api, password="short", status=422)
    add(api, password="x" * 201, status=422)
    assert len(api.get("/api/users").json()) == 1


def test_a_member_can_be_removed_and_is_signed_out(api: TestClient) -> None:
    anna_id = add(api)["id"]
    anna = sign_in(api, "anna", SECRET)
    assert api.delete(f"/api/users/{anna_id}").status_code == 204
    assert anna.get("/api/auth/me").status_code == 401
    assert [m["username"] for m in api.get("/api/users").json()] == ["family"]
    gone = TestClient(api.app).post(
        "/api/auth/login", json={"username": "anna", "password": SECRET}
    )
    assert gone.status_code == 401


def test_you_cannot_remove_yourself_or_a_missing_member(api: TestClient) -> None:
    me = api.get("/api/auth/me").json()["id"]
    assert api.delete(f"/api/users/{me}").status_code == 409
    assert api.delete("/api/users/999").status_code == 404
    assert len(api.get("/api/users").json()) == 1


def test_removing_a_member_keeps_the_money(api: TestClient) -> None:
    anna_id = add(api)["id"]
    anna = sign_in(api, "anna", SECRET)
    manual(anna, description="Kept")
    api.delete(f"/api/users/{anna_id}")
    assert listing(api)["total"] == 1


def test_another_members_password_can_be_reset(api: TestClient) -> None:
    anna_id = add(api)["id"]
    anna = sign_in(api, "anna", SECRET)
    answer = api.post(f"/api/users/{anna_id}/password", json={"new": "a fresh long password"})
    assert answer.status_code == 204
    assert anna.get("/api/auth/me").status_code == 401  # signed out everywhere
    bad = TestClient(api.app).post("/api/auth/login", json={"username": "anna", "password": SECRET})
    assert bad.status_code == 401
    sign_in(api, "anna", "a fresh long password")
    assert api.get("/api/auth/me").status_code == 200  # the one who reset it stays signed in


def test_resetting_needs_a_valid_password_and_a_real_member(api: TestClient) -> None:
    anna_id = add(api)["id"]
    assert api.post(f"/api/users/{anna_id}/password", json={"new": "short"}).status_code == 422
    assert api.post("/api/users/999/password", json={"new": "long enough now"}).status_code == 404
    me = api.get("/api/auth/me").json()["id"]
    assert api.post(f"/api/users/{me}/password", json={"new": "long enough now"}).status_code == 409


def test_changing_your_own_password_leaves_other_members_alone(api: TestClient) -> None:
    add(api)
    anna = sign_in(api, "anna", SECRET)
    api.post("/api/auth/password", json={"current": PASSWORD, "new": "a brand new one"})
    assert anna.get("/api/auth/me").status_code == 200


def test_the_member_list_needs_a_login(anonymous: TestClient) -> None:
    assert anonymous.get("/api/users").status_code == 401
    body = {"username": "mallory", "password": "long enough now"}
    assert anonymous.post("/api/users", json=body).status_code == 401
    assert anonymous.delete("/api/users/1").status_code == 401
    assert (
        anonymous.post("/api/users/1/password", json={"new": "long enough now"}).status_code == 401
    )
