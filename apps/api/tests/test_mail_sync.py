import io
import json
import tarfile
from collections.abc import Callable
from email.parser import BytesParser
from email.policy import HTTP
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from kinbudget_api.services import mail_sync
from kinbudget_api.services.gateway import Gateway, GatewayError
from tests.helpers import listing
from tests.pdfs import march


def archive(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(f"output/{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def mail(uid: int, **changes: Any) -> dict[str, Any]:
    return {
        "uid": uid,
        "from": "extratos@atlantico.eu",
        "messageId": f"<{uid}@atlantico.eu>",
        "receivedAt": "2026-04-03T08:00:00.000Z",
        "hasPdf": True,
        "dkimDomains": ["atlantico.eu"],
    } | changes


class FakeService:
    """Behaves like gmail-service: create a job, poll it, download a tar.gz."""

    def __init__(self) -> None:
        self.validity = "1"
        self.mails: list[dict[str, Any]] = []
        self.pdfs: dict[int, bytes] = {}
        self.fail: set[str] = set()
        self.expired = self.offline = False
        self.jobs: list[tuple[str, dict[str, Any]]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.offline:
            raise httpx.ConnectError("offline")
        if request.headers.get("x-api-key") != "secret":
            return httpx.Response(401)
        parts = request.url.path.strip("/").split("/")
        if parts[:2] == ["api", "feed"]:
            return httpx.Response(503, json={"error": "The feed is not turned on."})
        if request.method == "POST":
            head = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
            form = BytesParser(policy=HTTP).parsebytes(head + request.read())
            fields = {
                part.get_param("name", header="content-disposition"): part.get_content()
                for part in form.iter_parts()  # type: ignore[attr-defined]
            }
            self.jobs.append((fields["type"].strip(), json.loads(fields["payload"])))
            return httpx.Response(202, json={"jobId": str(len(self.jobs) - 1)})
        job_type, payload = self.jobs[int(parts[1])]
        if len(parts) == 2:
            failed = job_type in self.fail
            return httpx.Response(
                200, json={"status": "failed" if failed else "completed", "error": "boom"}
            )
        if self.expired:
            return httpx.Response(410)
        if job_type == "discover":
            same = payload["uidValidity"] == self.validity
            after = payload["afterUid"] if same else 0
            result = {
                "uidValidity": self.validity,
                "lastUid": max([m["uid"] for m in self.mails], default=0),
                "messages": [m for m in self.mails if m["uid"] > after],
            }
            return httpx.Response(
                200, content=archive({"result.json": json.dumps(result).encode()})
            )
        return httpx.Response(200, content=archive({"statement.pdf": self.pdfs[payload["mailId"]]}))


@pytest.fixture
def service() -> FakeService:
    fake = FakeService()
    fake.mails, fake.pdfs = [mail(5)], {5: march().pdf()}
    return fake


@pytest.fixture
def check(service: FakeService) -> Callable[[], int]:
    client = httpx.Client(
        base_url="http://gateway",
        transport=httpx.MockTransport(service.handle),
        headers={"X-Api-Key": "secret"},
    )
    return lambda: mail_sync.run(Gateway(client, poll_seconds=0))


def test_new_statement_becomes_a_draft(api: TestClient, check: Callable[[], int]) -> None:
    assert check() == 1
    [item] = api.get("/api/statements").json()["items"]
    assert (item["status"], item["source"], item["problems"]) == ("draft", "email", [])
    assert listing(api)["total"] == 0  # still needs the user's commit
    status = api.get("/api/mail").json()
    assert status["succeeded_at"] and status["error"] is None


def test_bank_signing_with_its_microsoft_tenant(
    check: Callable[[], int], service: FakeService
) -> None:
    service.mails = [mail(5, dkimDomains=["BancoATLANTICO.onmicrosoft.com"])]
    assert check() == 1


def test_mail_is_fetched_once(check: Callable[[], int], service: FakeService) -> None:
    check()
    assert check() == 0
    assert [job for job, _ in service.jobs] == ["discover", "atlantico", "discover"]


def test_renumbered_mailbox_adds_nothing(check: Callable[[], int], service: FakeService) -> None:
    check()
    service.validity = "2"
    service.mails = [mail(1, messageId="<5@atlantico.eu>")]
    assert check() == 0
    assert [job for job, _ in service.jobs].count("atlantico") == 1


@pytest.mark.parametrize(
    "forged",
    [
        {"dkimDomains": []},
        {"dkimDomains": ["evil.example"]},
        {"dkimDomains": ["notatlantico.eu"]},
        {"dkimDomains": ["onmicrosoft.com"]},
        {"dkimDomains": ["other.onmicrosoft.com"]},
    ],
)
def test_unverified_sender_is_not_imported(
    api: TestClient, check: Callable[[], int], service: FakeService, forged: dict[str, Any]
) -> None:
    service.mails = [mail(5, **forged)]
    assert check() == 0
    assert api.get("/api/mail").json()["messages"][0]["status"] == "rejected"
    assert [job for job, _ in service.jobs] == ["discover"]


def test_other_senders_and_mail_without_pdf_are_ignored(
    api: TestClient, check: Callable[[], int], service: FakeService
) -> None:
    service.mails = [mail(5, hasPdf=False), mail(6, **{"from": "x@shop.example"})]
    assert check() == 0
    assert api.get("/api/mail").json()["messages"] == []


def test_failed_download_is_retried(
    api: TestClient, check: Callable[[], int], service: FakeService
) -> None:
    service.fail = {"atlantico"}
    assert check() == 0
    assert api.get("/api/mail").json()["messages"][0]["status"] == "failed"
    service.fail = set()
    assert check() == 1
    assert api.get("/api/mail").json()["messages"][0]["status"] == "imported"


def test_expired_result_is_an_error(check: Callable[[], int], service: FakeService) -> None:
    service.expired = True
    with pytest.raises(GatewayError):
        check()


def test_offline_gateway_is_reported_and_recovers(
    api: TestClient, check: Callable[[], int], service: FakeService
) -> None:
    service.offline = True
    with pytest.raises(GatewayError):
        check()
    status = api.get("/api/mail").json()
    assert "cannot be reached" in status["error"] and status["succeeded_at"] is None
    service.offline = False
    assert check() == 1
    assert api.get("/api/mail").json()["error"] is None


def test_statement_uploaded_by_hand_first(
    api: TestClient, check: Callable[[], int], service: FakeService
) -> None:
    api.post("/api/statements", files={"file": ("m.pdf", service.pdfs[5], "application/pdf")})
    assert check() == 0
    assert api.get("/api/mail").json()["messages"][0]["status"] == "duplicate"


def test_pdf_that_is_not_a_statement(
    api: TestClient, check: Callable[[], int], service: FakeService
) -> None:
    service.pdfs[5] = b"not a pdf"
    assert check() == 0
    assert api.get("/api/mail").json()["messages"][0]["status"] == "rejected"
