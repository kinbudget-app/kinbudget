"""Plugins: services in the cluster, reached by name. Settings changed in the app."""

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from kinbudget_api.config import get_settings
from kinbudget_api.db import new_session
from kinbudget_api.models import MailboxState
from kinbudget_api.services import app_settings, mail_sync, plugins

GOOD: dict[str, Any] = {
    "name": "Mail reader",
    "description": "Reads the mailbox",
    "namespace": "mail",
    "service": "reader",
    "port": 3000,
}


def make(api: TestClient, **changes: Any) -> dict[str, Any]:
    answer = api.post("/api/plugins", json=GOOD | changes)
    assert answer.status_code == 201, answer.text
    return answer.json()  # type: ignore[no-any-return]


def fake_cluster(
    monkeypatch: pytest.MonkeyPatch, *, key: str | None = None, healthy: bool = True
) -> list[httpx.Request]:
    """Stands in for a plugin. Records every request, so tests can see where it went."""
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/health/ready":
            return httpx.Response(200 if healthy else 503, json={"status": "ok"})
        if key and request.headers.get("x-api-key") != key:
            return httpx.Response(401)
        return httpx.Response(200, json=["discover", "atlantico"])

    monkeypatch.setattr(
        plugins, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handle))
    )
    return seen


# --- how often email is checked ---


def test_interval_defaults_to_the_deployment_value(api: TestClient) -> None:
    got = api.get("/api/settings/sync").json()
    assert got["interval_minutes"] == got["default_minutes"] == 240
    assert (got["minimum"], got["maximum"]) == (5, 1440)


def test_interval_is_saved_and_survives_reading_again(api: TestClient) -> None:
    assert (
        api.put("/api/settings/sync", json={"interval_minutes": 30}).json()["interval_minutes"]
        == 30
    )
    assert api.get("/api/settings/sync").json()["interval_minutes"] == 30


@pytest.mark.parametrize("minutes", [0, 4, 1441, -5, "soon", None, 12.5])
def test_interval_outside_the_limits_is_refused(api: TestClient, minutes: object) -> None:
    assert api.put("/api/settings/sync", json={"interval_minutes": minutes}).status_code == 422
    assert api.get("/api/settings/sync").json()["interval_minutes"] == 240


def test_the_deployment_default_is_kept_inside_the_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "sync_interval_hours", 0.001)
    assert app_settings.default_interval() == 5
    monkeypatch.setattr(get_settings(), "sync_interval_hours", 100)
    assert app_settings.default_interval() == 1440


def test_a_check_is_due_only_after_the_interval(api: TestClient) -> None:
    api.put("/api/settings/sync", json={"interval_minutes": 60})
    with new_session() as session, session.begin():
        assert mail_sync.is_due(session)  # never checked
        mail_sync.state(session).checked_at = datetime.now(UTC) - timedelta(minutes=59)
    with new_session() as session:
        assert not mail_sync.is_due(session)
    api.put("/api/settings/sync", json={"interval_minutes": 30})  # shorter: due at once
    with new_session() as session:
        assert mail_sync.is_due(session)


def test_settings_need_a_login(anonymous: TestClient) -> None:
    assert anonymous.get("/api/settings/sync").status_code == 401
    assert anonymous.put("/api/settings/sync", json={"interval_minutes": 30}).status_code == 401
    assert anonymous.get("/api/plugins").status_code == 401


# --- the plugin list ---


def test_the_deployment_plugin_is_listed_first_and_used_by_default(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "gmail_service_url", "http://gmail:3000")
    listed = api.get("/api/plugins").json()
    assert [p["builtin"] for p in listed] == [True]
    assert listed[0]["in_use"] and listed[0]["address"] == "http://gmail:3000"


def test_without_a_deployment_plugin_nothing_is_in_use(api: TestClient) -> None:
    builtin = api.get("/api/plugins").json()[0]
    assert (builtin["enabled"], builtin["in_use"], builtin["address"]) == (False, False, None)


def test_add_a_plugin_by_cluster_name(api: TestClient) -> None:
    item = make(api)
    assert item["address"] == "http://reader.mail.svc.cluster.local:3000"
    assert (item["enabled"], item["in_use"], item["has_key"]) == (True, False, False)
    assert [p["name"] for p in api.get("/api/plugins").json()] == ["Gmail service", "Mail reader"]


def test_the_api_key_is_never_sent_back(api: TestClient) -> None:
    item = make(api, api_key="s3cret-value")
    assert item["has_key"] is True
    everything = api.get("/api/plugins").text + str(item)
    assert "s3cret-value" not in everything
    assert "api_key" not in item


def test_the_key_can_be_kept_replaced_and_removed(api: TestClient) -> None:
    item = make(api, api_key="one")
    stored = lambda: _stored_key(item["id"])  # noqa: E731
    api.patch(f"/api/plugins/{item['id']}", json={"description": "x"})
    assert stored() == "one"
    api.patch(f"/api/plugins/{item['id']}", json={"api_key": "two"})
    assert stored() == "two"
    out = api.patch(f"/api/plugins/{item['id']}", json={"api_key": ""}).json()
    assert stored() is None and out["has_key"] is False


def _stored_key(plugin_id: int) -> str | None:
    from kinbudget_api.models import Plugin

    with new_session() as session:
        return session.get_one(Plugin, plugin_id).api_key


@pytest.mark.parametrize(
    "bad",
    [
        {"namespace": "Mail"},
        {"namespace": "mail.evil.test"},
        {"namespace": "a/b"},
        {"namespace": ""},
        {"namespace": "-x"},
        {"service": "reader:80@evil.test"},
        {"service": "127.0.0.1"} | {"namespace": "x@y"},
        {"service": "r" * 64},
        {"port": 0},
        {"port": 65536},
        {"port": "80; rm"},
        {"health_path": "http://evil.test/"},
        {"health_path": "//evil.test/x"},
        {"health_path": "/ok?x=1"},
        {"health_path": "ready"},
        {"health_path": "/a/../b"},
        {"health_path": "/a//b"},
        {"health_path": "/" + "a" * 200},
        {"name": ""},
        {"name": "x" * 61},
        {"kind": "anything"},
        {"extra": "field"},
    ],
)
def test_names_that_could_point_elsewhere_are_refused(api: TestClient, bad: dict[str, Any]) -> None:
    assert api.post("/api/plugins", json=GOOD | bad).status_code == 422
    assert api.post("/api/plugins/test", json=GOOD | bad).status_code == 422


def test_kubernetes_own_namespaces_are_refused(api: TestClient) -> None:
    for namespace in ("kube-system", "kube-public", "kube-node-lease"):
        assert api.post("/api/plugins", json=GOOD | {"namespace": namespace}).status_code == 422
    item = make(api)
    changed = api.patch(f"/api/plugins/{item['id']}", json={"namespace": "kube-system"})
    assert changed.status_code == 422


def test_names_are_unique(api: TestClient) -> None:
    item = make(api)
    assert api.post("/api/plugins", json=GOOD).status_code == 409
    other = make(api, name="Second")
    answer = api.patch(f"/api/plugins/{other['id']}", json={"name": item["name"]})
    assert answer.status_code == 409


def test_edit_and_remove(api: TestClient) -> None:
    item = make(api)
    out = api.patch(f"/api/plugins/{item['id']}", json={"port": 8080, "service": "other"}).json()
    assert out["address"] == "http://other.mail.svc.cluster.local:8080"
    assert api.delete(f"/api/plugins/{item['id']}").status_code == 204
    assert api.patch(f"/api/plugins/{item['id']}", json={"port": 1}).status_code == 404
    assert api.delete(f"/api/plugins/{item['id']}").status_code == 404


# --- which plugin is in use ---


def test_only_one_plugin_is_in_use_and_it_replaces_the_deployment_one(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "gmail_service_url", "http://gmail:3000")
    first, second = make(api), make(api, name="Second")
    api.patch(f"/api/plugins/{first['id']}", json={"in_use": True})
    listed = {p["name"]: p["in_use"] for p in api.get("/api/plugins").json()}
    assert listed == {"Gmail service": False, "Mail reader": True, "Second": False}
    api.patch(f"/api/plugins/{second['id']}", json={"in_use": True})
    listed = {p["name"]: p["in_use"] for p in api.get("/api/plugins").json()}
    assert listed == {"Gmail service": False, "Mail reader": False, "Second": True}
    api.patch(f"/api/plugins/{second['id']}", json={"in_use": False})
    assert api.get("/api/plugins").json()[0]["in_use"] is True  # back to the deployment one


def test_a_switched_off_plugin_cannot_be_used(api: TestClient) -> None:
    item = make(api)
    api.patch(f"/api/plugins/{item['id']}", json={"enabled": False})
    assert api.patch(f"/api/plugins/{item['id']}", json={"in_use": True}).status_code == 409
    api.patch(f"/api/plugins/{item['id']}", json={"enabled": True, "in_use": True})
    off = api.patch(f"/api/plugins/{item['id']}", json={"enabled": False}).json()
    assert (off["enabled"], off["in_use"]) == (False, False)


def test_mail_goes_to_the_plugin_in_use(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "use_gmail_import", True)
    monkeypatch.setattr(get_settings(), "gmail_service_url", "http://builtin:3000")
    monkeypatch.setattr(get_settings(), "gmail_service_key", None)
    gateway = mail_sync.configured_gateway()
    assert gateway and str(gateway.client.base_url).startswith("http://builtin:3000")
    gateway.client.close()

    item = make(api, api_key="k")
    api.patch(f"/api/plugins/{item['id']}", json={"in_use": True})
    gateway = mail_sync.configured_gateway()
    assert gateway
    assert str(gateway.client.base_url).startswith("http://reader.mail.svc.cluster.local:3000")
    assert gateway.client.headers["x-api-key"] == "k"
    gateway.client.close()
    assert api.get("/api/mail").json()["configured"] is True


def test_with_the_feature_off_no_plugin_is_called(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    item = make(api)
    api.patch(f"/api/plugins/{item['id']}", json={"in_use": True})
    assert mail_sync.configured_gateway() is None  # use_gmail_import is off


# --- trying a plugin ---


def test_test_a_saved_plugin(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = fake_cluster(monkeypatch, key="k")
    item = make(api, api_key="k")
    got = api.post(f"/api/plugins/{item['id']}/test").json()
    assert got == {
        "reachable": True,
        "ready": True,
        "job_types": ["atlantico", "discover"],
        "error": None,
        "http_status": None,
        "found": None,
    }
    assert {str(r.url.host) for r in seen} == {"reader.mail.svc.cluster.local"}


def test_test_before_saving(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_cluster(monkeypatch)
    got = api.post("/api/plugins/test", json=GOOD).json()
    assert got["ready"] and got["job_types"] == ["atlantico", "discover"]
    assert api.get("/api/plugins").json()[1:] == []  # nothing was saved


def test_an_edit_can_test_with_the_saved_key(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_cluster(monkeypatch, key="saved")
    item = make(api, api_key="saved")
    plain = api.post("/api/plugins/test", json=GOOD).json()
    assert "API key" in plain["error"]
    reused = api.post(f"/api/plugins/test?key_from={item['id']}", json=GOOD).json()
    assert reused["error"] is None and reused["ready"]
    typed = api.post(f"/api/plugins/test?key_from={item['id']}", json=GOOD | {"api_key": "wrong"})
    assert "API key" in typed.json()["error"]  # a typed key wins over the saved one
    assert api.post("/api/plugins/test?key_from=999", json=GOOD).status_code == 404


def test_a_missing_key_is_explained(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_cluster(monkeypatch, key="needed")
    got = api.post("/api/plugins/test", json=GOOD).json()
    assert got["reachable"] and "API key" in got["error"]


def test_an_unreachable_plugin_is_reported_not_raised(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(
        plugins, "_client", lambda: httpx.Client(transport=httpx.MockTransport(refuse))
    )
    got = api.post("/api/plugins/test", json=GOOD).json()
    assert got["reachable"] is False and "cannot be reached" in got["error"]


def test_something_that_is_not_a_plugin_is_recognised(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        plugins,
        "_client",
        lambda: httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<html>"))
        ),
    )
    got = api.post("/api/plugins/test", json=GOOD).json()
    assert "not look like a plugin" in got["error"]


def test_a_redirect_is_not_followed(api: TestClient) -> None:
    assert plugins._client().follow_redirects is False


def test_test_the_deployment_plugin(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    assert api.post("/api/plugins/builtin/test").status_code == 409
    monkeypatch.setattr(get_settings(), "gmail_service_url", "http://gmail:3000")
    fake_cluster(monkeypatch)
    assert api.post("/api/plugins/builtin/test").json()["ready"] is True


def test_the_state_row_is_not_created_by_looking(api: TestClient) -> None:
    with new_session() as session:
        mail_sync.is_due(session)
        assert session.scalar(select(MailboxState)) is None
