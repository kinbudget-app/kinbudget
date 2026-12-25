"""Brings new statements from the household mailbox in as drafts."""

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from kinbudget_api.config import get_settings
from kinbudget_api.db import get_engine, new_session
from kinbudget_api.importers.base import StatementError
from kinbudget_api.models import (
    DocumentSource,
    EmailMessage,
    MailboxState,
    MessageStatus,
    PluginKind,
)
from kinbudget_api.services import app_settings, plugins, statements
from kinbudget_api.services.gateway import (
    Discovery,
    FeedDocument,
    Gateway,
    GatewayError,
    Message,
)

log = logging.getLogger("kinbudget.mail")

MAX_ATTEMPTS = 5
_SETTLED = {MessageStatus.IMPORTED, MessageStatus.DUPLICATE, MessageStatus.REJECTED}
_SYNC_LOCK = 4_711_002


class SyncBusy(Exception):
    """Another check is already running."""


@contextmanager
def _only_one() -> Iterator[None]:
    with get_engine().connect() as connection:
        if not connection.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": _SYNC_LOCK}):
            raise SyncBusy("A check is already running.")
        try:
            yield
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _SYNC_LOCK})


def _in_domain(address_or_domain: str, domain: str) -> bool:
    host = address_or_domain.rsplit("@", 1)[-1].lower().rstrip(".")
    return host == domain or host.endswith("." + domain)


def is_verified(message: Message, domain: str) -> bool:
    """The sender is the bank, and Gmail confirmed the bank's DKIM signature."""
    trusted = [d.strip().lower() for d in get_settings().statement_signing_domains.split(",")]
    return _in_domain(message.sender, domain) and any(
        _in_domain(signed, signer)
        for signed in message.dkim_domains
        for signer in trusted
        if signer
    )


def state(session: Session) -> MailboxState:
    found = session.scalar(select(MailboxState))
    if not found:
        found = MailboxState(id=1, last_uid=0)
        session.add(found)
        session.flush()
    return found


def enabled() -> bool:
    """Email import is opt-in. Without it, statements are uploaded by hand."""
    return get_settings().use_gmail_import


def configured_gateway() -> Gateway | None:
    if not enabled():
        return None
    with new_session() as session:
        try:
            found = plugins.endpoint(session, PluginKind.MAIL)
        except plugins.PluginError as error:
            raise GatewayError(str(error)) from error
    return Gateway.connect(*found) if found else None


def is_due(session: Session) -> bool:
    """True when the interval set in the app has passed since the last check began."""
    mailbox = session.scalar(select(MailboxState))
    if mailbox is None or mailbox.checked_at is None:
        return True
    wait = timedelta(minutes=app_settings.sync_interval(session))
    return bool(datetime.now(UTC) - mailbox.checked_at >= wait)


def run(
    gateway: Gateway,
    session_factory: Callable[[], Session] = new_session,
    refresh: bool = False,
) -> int:
    """Check the mailbox once. Returns the number of new drafts. Raises GatewayError or SyncBusy.

    With a stored feed on the service, the new statements are read from it. `refresh` also asks the
    service to look at the mailbox first, for the "Check email" button: the service watches the
    mailbox itself, so the background check does not need to. Without a feed, the mailbox is read
    through jobs, as before.
    """
    domain = get_settings().statement_sender_domain
    with _only_one():
        with session_factory() as session, session.begin():
            mailbox = state(session)
            mailbox.checked_at = datetime.now(UTC)
            last_uid, uid_validity = mailbox.last_uid, mailbox.uid_validity
        try:
            if gateway.has_feed():
                added = _read_feed(gateway, session_factory, domain, refresh)
            else:
                discovery = gateway.discover(last_uid, uid_validity, domain)
                with session_factory() as session, session.begin():
                    _record(session, discovery, domain)
                added = _process(gateway, session_factory, discovery.uid_validity)
                _remember_source(session_factory, "jobs")
        except GatewayError as error:
            with session_factory() as session, session.begin():
                state(session).error = str(error)
            raise
        with session_factory() as session, session.begin():
            mailbox = state(session)
            mailbox.succeeded_at, mailbox.error = datetime.now(UTC), None
        return added


def _remember_source(session_factory: Callable[[], Session], source: str) -> None:
    with session_factory() as session, session.begin():
        state(session).source = source


def _read_feed(
    gateway: Gateway, session_factory: Callable[[], Session], domain: str, refresh: bool
) -> int:
    """Read what is new in the service's feed, oldest first, keeping the place after each one.

    A temporary problem stops the reading where it is. The place is only moved past a document
    once it is dealt with, so the next check starts at the same one.
    """
    kind = get_settings().statement_feed_type
    if refresh:
        gateway.feed_sync()
    with session_factory() as session, session.begin():
        mailbox = state(session)
        epoch, rev = mailbox.feed_epoch, mailbox.feed_rev
    added = 0
    while True:
        page = gateway.feed_documents(rev, kind)
        if page.epoch != epoch:
            # The first time there is no epoch yet, and the page just read is the right one. If a
            # saved epoch has changed, the service's feed was rebuilt and its numbers mean something
            # else now: start again. Mail already imported is recognised by its Message-ID and by
            # the file's hash.
            rebuilt = epoch is not None
            epoch = page.epoch
            with session_factory() as session, session.begin():
                mailbox = state(session)
                mailbox.feed_epoch = epoch
                if rebuilt:
                    rev, mailbox.feed_rev = 0, 0
            if rebuilt:
                page = gateway.feed_documents(rev, kind)
        for document in page.documents:
            added += _take(gateway, session_factory, document, epoch, domain)
            rev = document.rev
            with session_factory() as session, session.begin():
                mailbox = state(session)
                mailbox.feed_epoch, mailbox.feed_rev = epoch, rev
        if not page.more:
            break
    _remember_source(session_factory, "feed")
    return added


def _take(
    gateway: Gateway,
    session_factory: Callable[[], Session],
    document: FeedDocument,
    epoch: str,
    domain: str,
) -> int:
    """Deal with one final document from the feed. Returns the number of drafts it made."""
    with session_factory() as session:
        known = (
            session.scalar(
                select(EmailMessage).where(EmailMessage.message_id == document.message_id).limit(1)
            )
            if document.message_id
            else None
        )
        if known and known.status in _SETTLED:
            return 0  # already dealt with, perhaps by the older way of reading the mailbox
    status, detail, count = _judge(gateway, session_factory, document, domain)
    with session_factory() as session, session.begin():
        row = known and session.get(EmailMessage, known.id)
        if row is None:
            row = EmailMessage(
                uid_validity=f"feed:{epoch}",  # the feed's own numbering, apart from Gmail's UIDs
                uid=document.id,
                message_id=document.message_id,
                sender=document.sender[:320],
                received_at=document.received_at,
                attempts=0,
            )
            session.add(row)
        row.status, row.detail, row.attempts = status, detail, row.attempts + 1
    log.info("message processed: %s", status.value)  # no sender, subject or filename
    return count


def _judge(
    gateway: Gateway,
    session_factory: Callable[[], Session],
    document: FeedDocument,
    domain: str,
) -> tuple[MessageStatus, str | None, int]:
    # The service has already checked the sender against its rule. It is checked again here, so
    # this app does not depend on the service's settings to be strict.
    if document.status == "rejected" or not (
        document.verified and _in_domain(document.sender, domain)
    ):
        return MessageStatus.REJECTED, document.detail or "The sender could not be verified.", 0
    if document.status == "failed":
        # The service gave up after its own tries. Nothing more to retry here.
        return MessageStatus.FAILED, document.detail, 0
    pdfs = [(file.name, gateway.feed_file(file.id)) for file in document.files]
    return _import_pdfs(session_factory, pdfs)


def _record(session: Session, discovery: Discovery, domain: str) -> None:
    for message in discovery.messages:
        if not message.has_pdf or not _in_domain(message.sender, domain):
            continue
        known = None
        if message.message_id:
            # Gmail may renumber messages. The Message-ID shows it is one we already have.
            known = session.scalar(
                select(EmailMessage).where(EmailMessage.message_id == message.message_id).limit(1)
            )
        if known is None:
            known = session.scalar(
                select(EmailMessage).where(
                    EmailMessage.uid_validity == discovery.uid_validity,
                    EmailMessage.uid == message.uid,
                )
            )
        if known:
            known.uid, known.uid_validity = message.uid, discovery.uid_validity
            session.flush()
            continue
        verified = is_verified(message, domain)
        session.add(
            EmailMessage(
                uid_validity=discovery.uid_validity,
                uid=message.uid,
                message_id=message.message_id,
                sender=message.sender[:320],
                received_at=message.received_at,
                status=MessageStatus.PENDING if verified else MessageStatus.REJECTED,
                attempts=0,
                detail=None if verified else "The sender could not be verified.",
            )
        )
        session.flush()
    mailbox = state(session)
    mailbox.uid_validity, mailbox.last_uid = discovery.uid_validity, discovery.last_uid


def _process(gateway: Gateway, session_factory: Callable[[], Session], uid_validity: str) -> int:
    with session_factory() as session:
        waiting = session.execute(
            select(EmailMessage.id, EmailMessage.uid)
            .where(
                EmailMessage.uid_validity == uid_validity,
                EmailMessage.status.in_([MessageStatus.PENDING, MessageStatus.FAILED]),
                EmailMessage.attempts < MAX_ATTEMPTS,
            )
            .order_by(EmailMessage.uid)
        ).all()
    added = 0
    for message_id, uid in waiting:
        try:
            pdfs = gateway.fetch_pdfs("atlantico", uid)
            status, detail, count = _import_pdfs(session_factory, pdfs)
        except GatewayError as error:
            status, detail, count = MessageStatus.FAILED, str(error), 0
        added += count
        with session_factory() as session, session.begin():
            row = session.get_one(EmailMessage, message_id)
            row.status, row.detail, row.attempts = status, detail, row.attempts + 1
        log.info("message processed: %s", status.value)  # no sender, subject or filename
    return added


def _import_pdfs(
    session_factory: Callable[[], Session], pdfs: list[tuple[str, bytes]]
) -> tuple[MessageStatus, str | None, int]:
    added, duplicate, problem = 0, None, "The email has no PDF."
    for filename, content in pdfs:
        try:
            with session_factory() as session, session.begin():
                statements.create_draft(session, content, filename, DocumentSource.EMAIL)
            added += 1
        except statements.DuplicateStatement as error:
            duplicate = str(error)
        except StatementError as error:
            problem = str(error)
    if added:
        return MessageStatus.IMPORTED, None, added
    if duplicate:
        return MessageStatus.DUPLICATE, duplicate, 0
    return MessageStatus.REJECTED, problem, 0
