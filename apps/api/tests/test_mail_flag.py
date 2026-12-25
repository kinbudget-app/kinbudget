"""Email import is a feature flag. Without it the app is manual upload only."""

import pytest
from fastapi.testclient import TestClient

from kinbudget_api.config import Settings, get_settings
from kinbudget_api.services import mail_sync


def configure(monkeypatch: pytest.MonkeyPatch, *, on: bool, url: str | None) -> None:
    monkeypatch.setattr(get_settings(), "use_gmail_import", on)
    monkeypatch.setattr(get_settings(), "gmail_service_url", url)


def test_off_by_default() -> None:
    assert Settings(_env_file=None).use_gmail_import is False  # type: ignore[call-arg]


def test_off_ignores_a_configured_service(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch, on=False, url="http://gmail-service:3000")
    assert mail_sync.configured_gateway() is None
    status = api.get("/api/mail").json()
    assert status["enabled"] is False
    answer = api.post("/api/mail/check")
    assert answer.status_code == 409
    assert "turned off" in answer.json()["detail"]


def test_manual_upload_still_works_when_off(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    configure(monkeypatch, on=False, url="http://gmail-service:3000")
    assert api.get("/api/statements").status_code == 200


def test_on_without_a_service_says_it_is_not_set_up(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    configure(monkeypatch, on=True, url=None)
    status = api.get("/api/mail").json()
    assert (status["enabled"], status["configured"]) == (True, False)
    answer = api.post("/api/mail/check")
    assert answer.status_code == 409
    assert "not set up" in answer.json()["detail"]


def test_on_with_a_service_connects(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch, on=True, url="http://gmail-service:3000")
    gateway = mail_sync.configured_gateway()
    assert gateway is not None
    gateway.client.close()
    status = api.get("/api/mail").json()
    assert (status["enabled"], status["configured"]) == (True, True)
