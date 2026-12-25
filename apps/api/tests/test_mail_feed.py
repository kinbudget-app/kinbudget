"""Reading statements from gmail-service's stored feed."""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from kinbudget_api.db import new_session
from kinbudget_api.models import EmailMessage, MailboxState, MessageStatus, StatementImport
from kinbudget_api.services import mail_sync
from kinbudget_api.services.gateway import Gateway, GatewayError
from tests.pdfs import march


class FakeFeed:
    """Behaves like the feed of gmail-service. Documents are final, numbered by rev."""

    def __init__(self) -> None:
        self.epoch = "epoch-1"
        self.docs: list[dict[str, Any]] = []
        self.files: dict[int, bytes] = {}
        self.requests: list[tuple[str, str]] = []
        self.page_size = 50
        self.offline = False
        self.sync_error: str | None = None
        self.broken_files: set[int] = set()
        self.no_feed = False

    def add(self, doc_id: int, pdf: bytes | None = None, **changes: Any) -> dict[str, Any]:
        doc = {
            "id": doc_id,
            "rev": doc_id,
            "type": "atlantico",
            "messageId": f"<{doc_id}@atlantico.eu>",
            "sender": "extratos@atlantico.eu",
            "receivedAt": "2026-04-03T08:00:00.000Z",
            "verified": True,
            "status": "ready",
            "detail": None,
            "files": [{"id": doc_id * 10, "name": f"statement-{doc_id}.pdf"}],
        } | changes
        self.docs.append(doc)
        self.files[doc_id * 10] = pdf if pdf is not None else march().pdf()
        return doc

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.requests.append((request.method, path))
        if self.offline:
            raise httpx.ConnectError("offline")
        if not path.startswith("/api/feed/"):
            return httpx.Response(500, json={"error": "jobs are not used with a feed"})
        if self.no_feed:
            return httpx.Response(503, json={"error": "The feed is not turned on."})
        if path == "/api/feed/status":
            return httpx.Response(200, json={"epoch": self.epoch})
        if path == "/api/feed/sync":
            if self.sync_error:
                return httpx.Response(502, json={"error": self.sync_error})
            return httpx.Response(200, json={"added": 0, "ready": 0})
        if path == "/api/feed/documents":
            q = request.url.params
            after, wanted = int(q["after"]), q["type"]
            found = [d for d in self.docs if d["rev"] > after and d["type"] == wanted]
            page = found[: self.page_size]
            return httpx.Response(
                200,
                json={
                    "epoch": self.epoch,
                    "documents": page,
                    "next": page[-1]["rev"] if page else after,
                    "more": len(page) == self.page_size and len(found) > self.page_size,
                },
            )
        file_id = int(path.rsplit("/", 1)[1])
        if file_id in self.broken_files:
            return httpx.Response(500)
        return httpx.Response(200, content=self.files[file_id])

    def gateway(self) -> Gateway:
        client = httpx.Client(base_url="http://gateway", transport=httpx.MockTransport(self.handle))
        return Gateway(client, poll_seconds=0)

    def calls(self, path: str) -> int:
        return sum(1 for _, p in self.requests if p == path)


@pytest.fixture
def feed() -> FakeFeed:
    fake = FakeFeed()
    fake.add(5)
    return fake


@pytest.fixture
def read(feed: FakeFeed) -> Callable[..., int]:
    return lambda **kwargs: mail_sync.run(feed.gateway(), **kwargs)


def messages() -> list[EmailMessage]:
    with new_session() as session:
        return list(session.scalars(select(EmailMessage).order_by(EmailMessage.id)))


def mailbox() -> MailboxState:
    with new_session() as session:
        return session.scalars(select(MailboxState)).one()


def drafts() -> int:
    with new_session() as session:
        return session.scalar(select(func.count()).select_from(StatementImport)) or 0


def test_a_new_statement_becomes_a_draft(api: TestClient, read: Callable[..., int]) -> None:
    assert read() == 1
    [item] = api.get("/api/statements").json()["items"]
    assert (item["status"], item["source"]) == ("draft", "email")
    [message] = messages()
    assert message.status == MessageStatus.IMPORTED
    assert message.message_id == "<5@atlantico.eu>"
    status = api.get("/api/mail").json()
    assert status["source"] == "feed" and status["error"] is None and status["succeeded_at"]


def test_nothing_is_read_twice(read: Callable[..., int], feed: FakeFeed) -> None:
    read()
    assert read() == 0
    assert feed.calls("/api/feed/files/50") == 1
    assert mailbox().feed_rev == 5 and mailbox().feed_epoch == "epoch-1"
    assert drafts() == 1


def test_only_statements_are_asked_for(read: Callable[..., int], feed: FakeFeed) -> None:
    feed.add(6, type="receipts")
    assert read() == 1
    assert drafts() == 1
    assert [m.message_id for m in messages()] == ["<5@atlantico.eu>"]


def test_no_job_is_ever_created(read: Callable[..., int], feed: FakeFeed) -> None:
    read()
    assert all(path.startswith("/api/feed/") for _, path in feed.requests)
    assert not any(method == "POST" for method, _ in feed.requests)  # no sync unless asked


def test_the_button_asks_the_service_to_look_first(
    read: Callable[..., int], feed: FakeFeed
) -> None:
    read(refresh=True)
    assert feed.requests.index(("POST", "/api/feed/sync")) < feed.requests.index(
        ("GET", "/api/feed/documents")
    )


def test_a_mailbox_problem_on_refresh_is_reported(
    api: TestClient, read: Callable[..., int], feed: FakeFeed
) -> None:
    feed.sync_error = "Could not connect to Gmail"
    with pytest.raises(GatewayError, match="Could not connect to Gmail"):
        read(refresh=True)
    assert api.get("/api/mail").json()["error"] == "Could not connect to Gmail"
    assert read() == 1  # reading what the feed already has still works


def test_a_sender_the_service_could_not_verify_is_not_imported(
    read: Callable[..., int], feed: FakeFeed
) -> None:
    feed.add(6, status="rejected", detail="The sender could not be verified.", files=[])
    assert read() == 1
    rejected = [m for m in messages() if m.status == MessageStatus.REJECTED]
    assert len(rejected) == 1 and "verified" in (rejected[0].detail or "")
    assert feed.calls("/api/feed/files/60") == 0


@pytest.mark.parametrize(
    "changes",
    [
        {"verified": False},
        {"sender": "extratos@evilatlantico.eu"},
        {"sender": "extratos@atlantico.eu.evil.test"},
    ],
)
def test_it_does_not_trust_the_service_alone(
    read: Callable[..., int], feed: FakeFeed, changes: dict[str, Any]
) -> None:
    feed.docs.clear()
    feed.add(7, **changes)
    assert read() == 0
    assert [m.status for m in messages()] == [MessageStatus.REJECTED]
    assert feed.calls("/api/feed/files/70") == 0 and drafts() == 0


def test_a_document_the_service_gave_up_on_is_recorded_and_not_retried(
    read: Callable[..., int], feed: FakeFeed
) -> None:
    feed.add(6, status="failed", detail="The email has no PDF.", files=[])
    read()
    failed = [m for m in messages() if m.status == MessageStatus.FAILED]
    assert len(failed) == 1 and failed[0].detail == "The email has no PDF."
    read()
    assert len(messages()) == 2 and mailbox().feed_rev == 6


def test_a_download_problem_stops_where_it_is_and_the_next_check_continues(
    read: Callable[..., int], feed: FakeFeed
) -> None:
    feed.add(6, pdf=march().pdf())
    feed.docs[1]["messageId"] = "<six@atlantico.eu>"
    feed.broken_files.add(60)
    with pytest.raises(GatewayError):
        read()
    assert mailbox().feed_rev == 5  # the first was done, the second is still ahead
    assert drafts() == 1
    feed.broken_files.clear()
    assert read() == 0  # same statement as the first (same file), so it is a duplicate
    assert mailbox().feed_rev == 6
    assert [m.status for m in messages()] == [MessageStatus.IMPORTED, MessageStatus.DUPLICATE]


def test_a_pdf_that_is_not_a_statement_is_rejected(
    read: Callable[..., int], feed: FakeFeed
) -> None:
    feed.docs.clear()
    feed.add(7, pdf=b"%PDF-1.4 not a statement")
    assert read() == 0
    [message] = messages()
    assert message.status == MessageStatus.REJECTED and message.detail


def test_mail_the_older_way_already_imported_is_not_taken_again(
    read: Callable[..., int], feed: FakeFeed
) -> None:
    with new_session() as session, session.begin():
        session.add(
            EmailMessage(
                uid_validity="gmail-1",
                uid=99,
                message_id="<5@atlantico.eu>",
                sender="extratos@atlantico.eu",
                status=MessageStatus.IMPORTED,
                attempts=1,
            )
        )
    assert read() == 0
    assert feed.calls("/api/feed/files/50") == 0
    assert len(messages()) == 1 and mailbox().feed_rev == 5


def test_a_temporary_failure_from_the_older_way_is_finished_by_the_feed(
    read: Callable[..., int],
) -> None:
    with new_session() as session, session.begin():
        session.add(
            EmailMessage(
                uid_validity="gmail-1",
                uid=99,
                message_id="<5@atlantico.eu>",
                sender="extratos@atlantico.eu",
                status=MessageStatus.FAILED,
                detail="The Gmail gateway cannot be reached.",
                attempts=2,
            )
        )
    assert read() == 1
    [message] = messages()
    assert (message.status, message.attempts) == (MessageStatus.IMPORTED, 3)


def test_a_rebuilt_feed_is_read_from_the_start_without_duplicates(
    read: Callable[..., int], feed: FakeFeed
) -> None:
    read()
    feed.epoch = "epoch-2"  # the service lost its volume; its numbers start over
    feed.docs = []
    feed.add(1, pdf=march().pdf(), messageId="<5@atlantico.eu>")  # the same mail, a new number
    feed.add(2, messageId="<new@atlantico.eu>", pdf=b"%PDF-1.4 other")
    assert read() == 0
    assert mailbox().feed_epoch == "epoch-2" and mailbox().feed_rev == 2
    assert drafts() == 1
    assert len(messages()) == 2  # the known mail was recognised, the other recorded


def test_many_documents_are_read_in_pages(read: Callable[..., int], feed: FakeFeed) -> None:
    feed.docs.clear()
    feed.page_size = 2
    for n in range(1, 6):
        feed.add(n, pdf=f"%PDF-1.4 not a statement {n}".encode())
    read()
    assert len(messages()) == 5 and mailbox().feed_rev == 5
    assert feed.calls("/api/feed/documents") == 3


def test_a_service_without_a_feed_is_read_through_jobs(api: TestClient, feed: FakeFeed) -> None:
    feed.no_feed = True
    assert feed.gateway().has_feed() is False
    from tests.test_mail_sync import FakeService, mail

    service = FakeService()
    service.mails, service.pdfs = [mail(5)], {5: march().pdf()}
    client = httpx.Client(
        base_url="http://gateway",
        transport=httpx.MockTransport(service.handle),
        headers={"X-Api-Key": "secret"},
    )
    assert mail_sync.run(Gateway(client, poll_seconds=0)) == 1
    assert api.get("/api/mail").json()["source"] == "jobs"


def test_an_unreachable_service_is_an_error_not_a_crash(
    api: TestClient, read: Callable[..., int], feed: FakeFeed
) -> None:
    feed.offline = True
    with pytest.raises(GatewayError, match="cannot be reached"):
        read()
    assert "cannot be reached" in api.get("/api/mail").json()["error"]


def test_a_garbled_answer_is_reported(read: Callable[..., int], feed: FakeFeed) -> None:
    original = feed.handle

    def garbled(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/feed/documents":
            return httpx.Response(200, content=json.dumps({"epoch": "x"}).encode())
        return original(request)

    gateway = Gateway(httpx.Client(base_url="http://g", transport=httpx.MockTransport(garbled)))
    with pytest.raises(GatewayError, match="unexpected"):
        mail_sync.run(gateway)


def test_the_check_button_uses_the_feed(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from kinbudget_api.config import get_settings

    feed = FakeFeed()
    feed.add(5)
    monkeypatch.setattr(get_settings(), "use_gmail_import", True)
    monkeypatch.setattr(get_settings(), "gmail_service_url", "http://gateway")
    monkeypatch.setattr(mail_sync, "configured_gateway", feed.gateway)
    answer = api.post("/api/mail/check")
    assert answer.status_code == 200 and answer.json() == {"added": 1}
    assert ("POST", "/api/feed/sync") in feed.requests
