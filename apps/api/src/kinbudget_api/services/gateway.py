"""Client for gmail-service, a separate service. It holds the Gmail password, not us."""

import io
import json
import tarfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx

MAX_RESULT_BYTES = 50 * 1024 * 1024


class GatewayError(Exception):
    """A temporary problem reaching or using the gateway."""


@dataclass
class Message:
    uid: int
    sender: str
    message_id: str | None = None
    received_at: datetime | None = None
    has_pdf: bool = True
    dkim_domains: list[str] = field(default_factory=list)


@dataclass
class FeedFile:
    id: int
    name: str


@dataclass
class FeedDocument:
    id: int
    rev: int
    message_id: str | None
    sender: str
    received_at: datetime | None
    verified: bool
    status: str  # ready, rejected or failed: the feed only shows final documents
    detail: str | None
    files: list[FeedFile]


@dataclass
class FeedPage:
    epoch: str
    documents: list[FeedDocument]
    more: bool


@dataclass
class Discovery:
    uid_validity: str
    last_uid: int
    messages: list[Message]


class Gateway:
    def __init__(
        self, client: httpx.Client, poll_seconds: float = 1.0, timeout_seconds: float = 120
    ) -> None:
        self.client, self.poll, self.timeout = client, poll_seconds, timeout_seconds

    @classmethod
    def connect(cls, url: str, key: str | None) -> "Gateway":
        headers = {"X-Api-Key": key} if key else {}
        return cls(httpx.Client(base_url=url, headers=headers, timeout=30))

    def discover(self, after_uid: int, uid_validity: str | None, domain: str) -> Discovery:
        files = self._run(
            "discover",
            {"afterUid": after_uid, "uidValidity": uid_validity, "senderDomains": [domain]},
        )
        try:
            data = json.loads(files["result.json"])
            return Discovery(
                uid_validity=str(data["uidValidity"]),
                last_uid=int(data["lastUid"]),
                messages=[
                    Message(
                        uid=int(item["uid"]),
                        sender=str(item["from"]),
                        message_id=item.get("messageId"),
                        received_at=datetime.fromisoformat(item["receivedAt"])
                        if item.get("receivedAt")
                        else None,
                        has_pdf=bool(item.get("hasPdf")),
                        dkim_domains=[str(d).lower() for d in item.get("dkimDomains", [])],
                    )
                    for item in data["messages"]
                ],
            )
        except (KeyError, TypeError, ValueError) as error:
            raise GatewayError("The Gmail gateway sent an unexpected answer.") from error

    def fetch_pdfs(self, job_type: str, uid: int) -> list[tuple[str, bytes]]:
        files = self._run(job_type, {"mailId": uid})
        return [(name, data) for name, data in files.items() if name.lower().endswith(".pdf")]

    # --- the stored feed: plain JSON, no jobs ---

    def _call(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            return self.client.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            raise GatewayError("The Gmail gateway cannot be reached.") from error

    @staticmethod
    def _checked(answer: httpx.Response) -> httpx.Response:
        if answer.status_code == 401:
            raise GatewayError("The Gmail gateway rejected the access key.")
        if answer.status_code >= 400:
            raise GatewayError(f"The Gmail gateway answered with error {answer.status_code}.")
        return answer

    def has_feed(self) -> bool:
        """True when the service keeps a feed. Older services, or one with it off, do not."""
        answer = self._call("GET", "/api/feed/status")
        if answer.status_code in (404, 503):
            return False
        self._checked(answer)
        return True

    def feed_sync(self) -> None:
        """Ask the service to look at the mailbox now."""
        answer = self._call("POST", "/api/feed/sync", timeout=120)
        if answer.status_code == 502:
            try:
                reason = str(answer.json()["error"])
            except (KeyError, TypeError, ValueError):
                reason = "The mailbox could not be checked."
            raise GatewayError(reason)
        self._checked(answer)

    def feed_documents(self, after: int, kind: str, limit: int = 50) -> FeedPage:
        answer = self._checked(
            self._call(
                "GET", "/api/feed/documents", params={"after": after, "limit": limit, "type": kind}
            )
        )
        try:
            data = answer.json()
            return FeedPage(
                epoch=str(data["epoch"]),
                more=bool(data["more"]),
                documents=[
                    FeedDocument(
                        id=int(item["id"]),
                        rev=int(item["rev"]),
                        message_id=item.get("messageId"),
                        sender=str(item["sender"]),
                        received_at=datetime.fromisoformat(item["receivedAt"])
                        if item.get("receivedAt")
                        else None,
                        verified=bool(item["verified"]),
                        status=str(item["status"]),
                        detail=item.get("detail"),
                        files=[
                            FeedFile(id=int(f["id"]), name=str(f["name"])) for f in item["files"]
                        ],
                    )
                    for item in data["documents"]
                ],
            )
        except (KeyError, TypeError, ValueError) as error:
            raise GatewayError("The Gmail gateway sent an unexpected answer.") from error

    def feed_file(self, file_id: int) -> bytes:
        content = self._checked(self._call("GET", f"/api/feed/files/{file_id}")).content
        if len(content) > MAX_RESULT_BYTES:
            raise GatewayError("The Gmail gateway sent too much data.")
        return content

    def _run(self, job_type: str, payload: dict[str, Any]) -> dict[str, bytes]:
        """Create a job, wait for it, and download at once: results expire after a few minutes."""
        try:
            created = self.client.post(
                # multipart/form-data, as the job service expects
                "/api/",
                files={"type": (None, job_type), "payload": (None, json.dumps(payload))},
            )
            created.raise_for_status()
            job_id = created.json()["jobId"]
            deadline = time.monotonic() + self.timeout
            while True:
                answer = self.client.get(f"/api/{job_id}")
                answer.raise_for_status()
                job = answer.json()
                if job["status"] == "completed":
                    break
                if job["status"] == "failed":
                    raise GatewayError(f"The {job_type} job failed: {job.get('error')}")
                if time.monotonic() > deadline:
                    raise GatewayError(f"The {job_type} job took too long.")
                time.sleep(self.poll)
            result = self.client.get(f"/api/{job_id}/download")
            result.raise_for_status()
            return _unpack(result.content)
        except httpx.HTTPStatusError as error:
            code = error.response.status_code
            if code == 401:
                raise GatewayError("The Gmail gateway rejected the access key.") from error
            raise GatewayError(f"The Gmail gateway answered with error {code}.") from error
        except httpx.HTTPError as error:
            raise GatewayError("The Gmail gateway cannot be reached.") from error
        except (KeyError, ValueError) as error:
            raise GatewayError("The Gmail gateway sent an unexpected answer.") from error


def _unpack(archive: bytes) -> dict[str, bytes]:
    """Read files in memory only, so names inside the archive never touch the disk."""
    files: dict[str, bytes] = {}
    total = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            for member in tar:
                if not member.isfile():
                    continue
                total += member.size
                if total > MAX_RESULT_BYTES:
                    raise GatewayError("The Gmail gateway sent too much data.")
                content = tar.extractfile(member)
                if content:
                    files[member.name.rsplit("/", 1)[-1]] = content.read()
    except (tarfile.TarError, EOFError, OSError) as error:
        raise GatewayError("The Gmail gateway sent a damaged file.") from error
    return files
