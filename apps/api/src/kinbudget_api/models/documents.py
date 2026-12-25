"""Stored documents, bank statements and their lines, and the mailbox state."""

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, BigInteger, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from kinbudget_api.models.base import Base, Created, text_enum
from kinbudget_api.models.ledger import Account


class DocumentSource(StrEnum):
    UPLOAD = "upload"
    EMAIL = "email"


class ImportStatus(StrEnum):
    DRAFT = "draft"
    COMMITTED = "committed"
    REVERTED = "reverted"


class MessageStatus(StrEnum):
    PENDING = "pending"
    IMPORTED = "imported"
    DUPLICATE = "duplicate"
    REJECTED = "rejected"  # sender not verified, or the PDF is not a statement
    FAILED = "failed"  # temporary problem; retried


class Document(Created, Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    source: Mapped[DocumentSource] = mapped_column(text_enum(DocumentSource, "source"))
    filename: Mapped[str] = mapped_column(String(255))


class StatementImport(Created, Base):
    __tablename__ = "statement_imports"
    __table_args__ = (UniqueConstraint("account_id", "number", "period_start"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), unique=True)
    importer: Mapped[str] = mapped_column(String(50))
    importer_version: Mapped[int]
    status: Mapped[ImportStatus] = mapped_column(
        text_enum(ImportStatus, "status"), default=ImportStatus.DRAFT
    )
    number: Mapped[str | None] = mapped_column(String(50))
    period_start: Mapped[date | None]
    period_end: Mapped[date | None]
    opening_cents: Mapped[int | None] = mapped_column(BigInteger)
    closing_cents: Mapped[int | None] = mapped_column(BigInteger)
    problems: Mapped[list[Any]] = mapped_column(JSON, default=list)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    account: Mapped["Account"] = relationship()
    document: Mapped[Document] = relationship()
    lines: Mapped[list["StatementLine"]] = relationship(
        order_by="StatementLine.position", cascade="all, delete-orphan"
    )
    holds: Mapped[list["StatementHold"]] = relationship(
        order_by="StatementHold.id", cascade="all, delete-orphan"
    )


class StatementLine(Base):
    """Exactly what the bank printed. Never edited."""

    __tablename__ = "statement_lines"
    __table_args__ = (UniqueConstraint("import_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    import_id: Mapped[int] = mapped_column(ForeignKey("statement_imports.id"))
    position: Mapped[int]
    page: Mapped[int]
    row: Mapped[int]
    booking_date: Mapped[date]
    value_date: Mapped[date]
    description: Mapped[str] = mapped_column(String(300))
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    balance_cents: Mapped[int] = mapped_column(BigInteger)


class StatementHold(Base):
    """Pending card holds. Information only: excluded from every total."""

    __tablename__ = "statement_holds"

    id: Mapped[int] = mapped_column(primary_key=True)
    import_id: Mapped[int] = mapped_column(ForeignKey("statement_imports.id"), index=True)
    booking_date: Mapped[date]
    value_date: Mapped[date]
    description: Mapped[str] = mapped_column(String(300))
    amount_cents: Mapped[int] = mapped_column(BigInteger)


class MailboxState(Base):
    """A single row: how far the mailbox has been read."""

    __tablename__ = "mailbox_state"

    id: Mapped[int] = mapped_column(primary_key=True)
    uid_validity: Mapped[str | None] = mapped_column(String(50))
    last_uid: Mapped[int] = mapped_column(BigInteger, default=0)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    succeeded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None]
    # Where Kinbudget is in gmail-service's stored feed, and which way mail was last read.
    feed_epoch: Mapped[str | None] = mapped_column(String(50))
    feed_rev: Mapped[int] = mapped_column(BigInteger, default=0)
    source: Mapped[str | None] = mapped_column(String(10))  # "feed" or "jobs"


class EmailMessage(Created, Base):
    __tablename__ = "email_messages"
    __table_args__ = (UniqueConstraint("uid_validity", "uid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    uid_validity: Mapped[str] = mapped_column(String(50))
    uid: Mapped[int] = mapped_column(BigInteger)
    message_id: Mapped[str | None] = mapped_column(String(998), index=True)
    sender: Mapped[str] = mapped_column(String(320))
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[MessageStatus] = mapped_column(text_enum(MessageStatus, "status"))
    attempts: Mapped[int] = mapped_column(default=0)
    detail: Mapped[str | None]
