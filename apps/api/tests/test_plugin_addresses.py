"""Plugins at an address (another computer, or Docker, on the home network), and other services."""

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from kinbudget_api.config import get_settings
from kinbudget_api.services import mail_sync, plugins
from kinbudget_api.services.gateway import GatewayError

ADDRESS: dict[str, Any] = {
    "name": "Docker box",
    "connection": "address",
    "host": "192.168.1.20",
    "port": 3001,
}
OTHER: dict[str, Any] = {"kind": "other"} | ADDRESS | {"name": "Wallos", "port": 8282}


def make(api: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    answer = api.post("/api/plugins", json=body)
    assert answer.status_code == 201, answer.text
    return answer.json()  # type: ignore[no-any-return]


def names(mapping: dict[str, list[str]], monkeypatch: pytest.MonkeyPatch) -> None:
    """Stands in for DNS."""

    def resolve(host: str) -> list[str]:
        if host not in mapping:
            raise plugins.PluginError("This address cannot be found.")
        return mapping[host]

    monkeypatch.setattr(plugins, "_resolve", resolve)


def serve(
    monkeypatch: pytest.MonkeyPatch, status: int = 200, body: Any = None
) -> list[httpx.Request]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/api/job-types":
            return httpx.Response(200, json=["discover"])
        return httpx.Response(status, json=body, headers={})

    monkeypatch.setattr(
        plugins, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handle))
    )
    return seen


# --- adding one at an address ---


def test_add_a_service_by_ip_address(api: TestClient) -> None:
    item = make(api, ADDRESS)
    assert item["address"] == "http://192.168.1.20:3001"
    assert (item["connection"], item["host"], item["namespace"], item["service"]) == (
        "address",
        "192.168.1.20",
        None,
        None,
    )
    assert item["health_path"] == "/health/ready"  # a mail service by default


def test_add_one_by_name_with_https(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    names({"wallos.lan": ["192.168.1.50"]}, monkeypatch)
    item = make(api, ADDRESS | {"host": "Wallos.LAN", "scheme": "https", "port": 443})
    assert item["address"] == "https://wallos.lan:443"


def test_ipv6_addresses_are_bracketed(api: TestClient) -> None:
    assert make(api, ADDRESS | {"host": "fd00::5"})["address"] == "http://[fd00::5]:3001"


@pytest.mark.parametrize(
    "host",
    [
        "192.168.1.20",
        "10.0.0.5",
        "172.16.9.9",
        "172.31.255.254",
        "127.0.0.1",
        "100.64.1.1",
        "::1",
        "fd12::1",
    ],
)
def test_addresses_on_the_home_network_are_allowed(api: TestClient, host: str) -> None:
    assert api.post("/api/plugins", json=ADDRESS | {"host": host}).status_code == 201


@pytest.mark.parametrize(
    "host",
    [
        "8.8.8.8",
        "1.1.1.1",
        "93.184.216.34",
        "172.32.0.1",  # just outside 172.16.0.0/12
        "169.254.169.254",  # cloud metadata
        "169.254.0.1",
        "0.0.0.0",
        "224.0.0.1",
        "2606:4700::1111",
        "::ffff:8.8.8.8",  # a public address written as IPv6
        "fe80::1",
    ],
)
def test_addresses_outside_the_home_network_are_refused(api: TestClient, host: str) -> None:
    answer = api.post("/api/plugins", json=ADDRESS | {"host": host})
    assert answer.status_code == 422
    assert "own network" in answer.json()["detail"]
    assert (
        api.post("/api/plugins/test", json=ADDRESS | {"host": host}).status_code == 200
    )  # reported, not run


def test_a_refused_address_is_never_contacted(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = serve(monkeypatch)
    got = api.post("/api/plugins/test", json=ADDRESS | {"host": "8.8.8.8"}).json()
    assert got["reachable"] is False and "own network" in got["error"]
    assert seen == []


def test_a_name_must_point_inside_the_home_network(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    names(
        {
            "public.example": ["93.184.216.34"],
            "mixed.example": ["192.168.1.5", "8.8.8.8"],
            "lan.example": ["192.168.1.5"],
        },
        monkeypatch,
    )
    for host in ("public.example", "mixed.example"):
        assert api.post("/api/plugins", json=ADDRESS | {"host": host}).status_code == 422
    assert api.post("/api/plugins", json=ADDRESS | {"host": "lan.example"}).status_code == 201
    missing = api.post("/api/plugins", json=ADDRESS | {"host": "nowhere.example"})
    assert missing.status_code == 422 and "cannot be found" in missing.json()["detail"]


@pytest.mark.parametrize(
    "host",
    [
        "http://192.168.1.20",
        "192.168.1.20:3001",
        "192.168.1.20/path",
        "user@192.168.1.20",
        "192.168.1.20 ",  # trailing space is trimmed, so this one is fine: see the next test
        "a b",
        "-x.example",
        "x..example",
        "x_y.example",
        "x.example.",
        "fe80::1%eth0",
        "h" * 254,
        "",
        "?x=1",
    ],
)
def test_hosts_that_are_not_plain_are_refused(
    api: TestClient, host: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    names({"x.example": ["192.168.1.9"]}, monkeypatch)
    if host == "192.168.1.20 ":
        assert api.post("/api/plugins", json=ADDRESS | {"host": host}).status_code == 201
        return
    assert api.post("/api/plugins", json=ADDRESS | {"host": host}).status_code == 422


def test_a_connection_has_only_its_own_fields(api: TestClient) -> None:
    mixed = [
        ADDRESS | {"namespace": "mail"},
        ADDRESS | {"service": "reader"},
        {"name": "x", "port": 80, "namespace": "mail", "service": "r", "host": "192.168.1.5"},
        {"name": "x", "port": 80, "connection": "cluster", "namespace": "mail"},
        {"name": "x", "port": 80, "connection": "address"},
        ADDRESS | {"scheme": "ftp"},
        ADDRESS | {"connection": "other"},
    ]
    for body in mixed:
        assert api.post("/api/plugins", json=body).status_code == 422, body


def test_cluster_plugins_still_work_unchanged(api: TestClient) -> None:
    item = make(api, {"name": "Reader", "namespace": "mail", "service": "reader", "port": 3000})
    assert (item["connection"], item["address"]) == (
        "cluster",
        "http://reader.mail.svc.cluster.local:3000",
    )


# --- other services ---


def test_an_other_service_is_listed_and_has_a_root_health_path(api: TestClient) -> None:
    item = make(api, OTHER)
    assert (item["kind"], item["health_path"], item["address"]) == (
        "other",
        "/",
        "http://192.168.1.20:8282",
    )


def test_an_other_service_has_no_role_and_no_key(api: TestClient) -> None:
    assert api.post("/api/plugins", json=OTHER | {"api_key": "k"}).status_code == 422
    item = make(api, OTHER)
    assert api.patch(f"/api/plugins/{item['id']}", json={"in_use": True}).status_code == 409
    assert api.patch(f"/api/plugins/{item['id']}", json={"api_key": "k"}).status_code == 422
    assert [p["in_use"] for p in api.get("/api/plugins").json()][1:] == [False]


@pytest.mark.parametrize("status", [200, 204, 301, 302, 304])
def test_any_ordinary_answer_shows_an_other_service_is_there(
    api: TestClient, monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    serve(monkeypatch, status=status)
    got = api.post("/api/plugins/test", json=OTHER).json()
    assert got == {
        "reachable": True,
        "ready": True,
        "job_types": [],
        "error": None,
        "http_status": status,
        "found": None,
    }


@pytest.mark.parametrize("status", [401, 404, 500, 503])
def test_an_error_answer_is_reported_with_its_status(
    api: TestClient, monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    serve(monkeypatch, status=status)
    got = api.post("/api/plugins/test", json=OTHER).json()
    assert (got["reachable"], got["ready"], got["http_status"]) == (True, False, status)


def test_other_services_are_not_asked_for_jobs(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = serve(monkeypatch, status=200)
    api.post("/api/plugins/test", json=OTHER)
    assert [r.url.path for r in seen] == ["/"]
    assert not any("x-api-key" in r.headers for r in seen)


def test_the_request_goes_to_the_address_given(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = serve(monkeypatch)
    api.post("/api/plugins/test", json=ADDRESS | {"host": "10.1.2.3", "port": 8123})
    assert {(r.url.scheme, r.url.host, r.url.port) for r in seen} == {("http", "10.1.2.3", 8123)}


def test_an_untrusted_certificate_is_explained(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] self-signed certificate")

    monkeypatch.setattr(
        plugins, "_client", lambda: httpx.Client(transport=httpx.MockTransport(refuse))
    )
    got = api.post("/api/plugins/test", json=OTHER | {"scheme": "https"}).json()
    assert got["reachable"] is False and "certificate is not trusted" in got["error"]


def test_a_saved_other_service_can_be_tested(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(monkeypatch, status=302)
    item = make(api, OTHER)
    assert api.post(f"/api/plugins/{item['id']}/test").json()["http_status"] == 302


# --- changing how a plugin is reached ---


def test_move_a_plugin_from_the_cluster_to_an_address_and_back(api: TestClient) -> None:
    item = make(api, {"name": "Reader", "namespace": "mail", "service": "reader", "port": 3000})
    moved = api.patch(
        f"/api/plugins/{item['id']}", json={"connection": "address", "host": "192.168.1.30"}
    ).json()
    assert (moved["connection"], moved["address"], moved["namespace"], moved["service"]) == (
        "address",
        "http://192.168.1.30:3000",
        None,
        None,
    )
    back = api.patch(
        f"/api/plugins/{item['id']}",
        json={"connection": "cluster", "namespace": "mail", "service": "reader"},
    ).json()
    assert (back["connection"], back["address"], back["host"]) == (
        "cluster",
        "http://reader.mail.svc.cluster.local:3000",
        None,
    )


def test_moving_without_the_new_details_is_refused(api: TestClient) -> None:
    item = make(api, {"name": "Reader", "namespace": "mail", "service": "reader", "port": 3000})
    assert (
        api.patch(f"/api/plugins/{item['id']}", json={"connection": "address"}).status_code == 422
    )
    assert api.get("/api/plugins").json()[1]["connection"] == "cluster"  # unchanged


def test_an_edit_cannot_move_a_plugin_outside_the_home_network(api: TestClient) -> None:
    item = make(api, ADDRESS)
    assert api.patch(f"/api/plugins/{item['id']}", json={"host": "8.8.8.8"}).status_code == 422
    assert (
        api.patch(f"/api/plugins/{item['id']}", json={"port": 9000}).json()["address"]
        == "http://192.168.1.20:9000"
    )


def test_edit_the_scheme_and_host(api: TestClient) -> None:
    item = make(api, ADDRESS)
    out = api.patch(
        f"/api/plugins/{item['id']}", json={"scheme": "https", "host": "10.0.0.9"}
    ).json()
    assert out["address"] == "https://10.0.0.9:3001"


# --- using one for mail ---


def test_mail_goes_to_a_plugin_at_an_address(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "use_gmail_import", True)
    item = make(api, ADDRESS | {"api_key": "k"})
    api.patch(f"/api/plugins/{item['id']}", json={"in_use": True})
    gateway = mail_sync.configured_gateway()
    assert gateway
    assert str(gateway.client.base_url).startswith("http://192.168.1.20:3001")
    assert gateway.client.headers["x-api-key"] == "k"
    gateway.client.close()


def test_a_name_that_later_points_outside_is_refused_when_mail_is_checked(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "use_gmail_import", True)
    names({"box.example": ["192.168.1.7"]}, monkeypatch)
    item = make(api, ADDRESS | {"host": "box.example"})
    api.patch(f"/api/plugins/{item['id']}", json={"in_use": True})
    assert mail_sync.configured_gateway() is not None
    names({"box.example": ["93.184.216.34"]}, monkeypatch)  # the name was changed to point outside
    with pytest.raises(GatewayError, match="own network"):
        mail_sync.configured_gateway()
    answer = api.post("/api/mail/check")
    assert answer.status_code == 502 and "own network" in answer.json()["detail"]
    assert api.get("/api/mail").json()["configured"] is True


def test_an_address_plugin_works_for_the_job_probe(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(monkeypatch)
    got = api.post("/api/plugins/test", json=ADDRESS).json()
    assert got["ready"] and got["job_types"] == ["discover"]
