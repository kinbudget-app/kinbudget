"""Bank statements: upload a PDF or CSV, check it, add it to the ledger or take it out."""

import datetime as dt
import hashlib
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from kinbudget_api.db import Db, new_session
from kinbudget_api.importers import csv_file
from kinbudget_api.importers.base import StatementError
from kinbudget_api.models import (
    Account,
    AccountType,
    DocumentSource,
    EmailMessage,
    MailboxState,
    PluginKind,
    StatementImport,
    StatementLine,
)
from kinbudget_api.routers.common import found, read_upload, stored_file
from kinbudget_api.schemas import (
    Gap,
    HoldOut,
    LineOut,
    MailStatus,
    MessageOut,
    StatementDetail,
    StatementList,
    StatementOut,
    SyncResult,
)
from kinbudget_api.services import app_settings, mail_sync, plugins, statements
from kinbudget_api.services.gateway import GatewayError

router = APIRouter(prefix="/api", tags=["statements"])


def _out(item: StatementImport, line_count: int) -> StatementOut:
    names = StatementOut.model_fields.keys() - {"source", "line_count"}
    return StatementOut(
        **{name: getattr(item, name) for name in names},
        source=item.document.source,
        line_count=line_count,
    )


def _detail(session: Session, item: StatementImport) -> StatementDetail:
    return StatementDetail(
        **_out(item, len(item.lines)).model_dump(),
        lines=[LineOut.model_validate(line) for line in item.lines],
        holds=[HoldOut.model_validate(hold) for hold in item.holds],
        warnings=statements.warnings(session, item),
        confirmed_count=statements.confirmed_count(session, item),
    )


@router.get("/statements")
def list_statements(session: Db) -> StatementList:
    counts = select(StatementLine.import_id, func.count().label("n")).group_by(
        StatementLine.import_id
    )
    by_import = {row.import_id: row.n for row in session.execute(counts)}
    rows = session.scalars(
        select(StatementImport).order_by(
            StatementImport.period_start.desc().nulls_first(), StatementImport.id.desc()
        )
    )
    return StatementList(
        items=[_out(row, by_import.get(row.id, 0)) for row in rows],
        missing=[
            Gap(account_id=a, start=s, end=e) for a, s, e in statements.missing_periods(session)
        ],
    )


def _statement_account(session: Session, account_id: int) -> Account:
    """The account a statement goes to. Cash has no statements."""
    account = found(session, Account, account_id)
    if account.type is AccountType.CASH:
        raise HTTPException(422, "Statements belong to a bank account or a credit card.")
    return account


@router.post("/statements", status_code=201)
def upload(
    file: Annotated[UploadFile, File()], session: Db, account_id: int | None = None
) -> StatementDetail:
    """A PDF statement, read and checked but not yet added. Without an account, the main bank."""
    if account_id is not None:
        _statement_account(session, account_id)
    content = read_upload(file)
    name = file.filename or "statement.pdf"
    return _detail(
        session, statements.create_draft(session, content, name, DocumentSource.UPLOAD, account_id)
    )


@router.post("/statements/csv/preview")
def csv_preview(
    file: Annotated[UploadFile, File()], session: Db, account_id: int | None = None
) -> csv_file.CsvPreview:
    """What the file looks like, and a guess at its columns, for the user to check."""
    content = read_upload(file)
    result = csv_file.preview(content)
    account = found(session, Account, account_id) if account_id else None
    if account and account.csv_profile:
        saved = _usable_profile(account.csv_profile, content)
        if saved:
            result.guess = saved
    return result


def _usable_profile(profile: dict[str, Any], content: bytes) -> csv_file.CsvMapping | None:
    """The mapping used last time, if it still fits this file."""
    try:
        mapping = csv_file.CsvMapping.model_validate(profile)
        _, rows = csv_file.read_rows(content, mapping.delimiter)
        body = rows[1:] if mapping.has_header else rows
        first = body[0]
        datetime.strptime(first[mapping.date], mapping.date_format)  # noqa: DTZ007
    except (ValueError, IndexError, StatementError):
        return None
    return mapping


@router.post("/statements/csv", status_code=201)
def upload_csv(
    file: Annotated[UploadFile, File()],
    session: Db,
    account_id: Annotated[int, Form()],
    mapping: Annotated[str, Form()],
    opening_cents: Annotated[int | None, Form()] = None,
    closing_cents: Annotated[int | None, Form()] = None,
    period_start: Annotated[dt.date | None, Form()] = None,
    period_end: Annotated[dt.date | None, Form()] = None,
) -> StatementDetail:
    """A CSV statement read with the user's column choices. The choices are kept for next time."""
    account = _statement_account(session, account_id)
    try:
        chosen = csv_file.CsvMapping.model_validate_json(mapping)
    except ValidationError as error:
        raise HTTPException(422, "The column choices are not valid.") from error
    if (period_start is None) != (period_end is None):
        raise HTTPException(422, "Give both ends of the period, or neither.")
    if period_start and period_end and period_start > period_end:
        raise HTTPException(422, "The period ends before it starts.")
    content = read_upload(file)
    number = f"csv-{hashlib.sha256(content).hexdigest()[:10]}"
    parsed, problems = csv_file.parse(
        content,
        chosen,
        opening_cents,
        closing_cents,
        (period_start, period_end) if period_start and period_end else None,
        number,
        app_settings.currency(session),
    )
    draft = statements.create_csv_draft(
        session, content, file.filename or "statement.csv", account.id, parsed, problems
    )
    account.csv_profile = chosen.model_dump()
    return _detail(session, draft)


@router.get("/statements/{statement_id}")
def get_statement(statement_id: int, session: Db) -> StatementDetail:
    return _detail(session, found(session, StatementImport, statement_id))


@router.get("/statements/{statement_id}/file")
def get_file(statement_id: int, session: Db) -> FileResponse:
    """The original file: a PDF opens in the browser, a CSV downloads."""
    item = found(session, StatementImport, statement_id)
    path = statements.document_path(item.document.sha256)
    if item.importer == csv_file.IMPORTER:
        return stored_file(
            path,
            filename=f"statement-{item.id}.csv",
            media_type="text/csv; charset=utf-8",
            inline=False,
        )
    name = f"statement-{item.number or item.id}.pdf"
    return stored_file(path, filename=name, media_type="application/pdf")


@router.post("/statements/{statement_id}/commit")
def commit(statement_id: int, session: Db) -> StatementDetail:
    item = found(session, StatementImport, statement_id)
    statements.commit(session, item)
    return _detail(session, item)


@router.post("/statements/{statement_id}/revert")
def revert(statement_id: int, session: Db) -> StatementDetail:
    item = found(session, StatementImport, statement_id)
    statements.revert(session, item)
    return _detail(session, item)


@router.delete("/statements/{statement_id}", status_code=204)
def discard(statement_id: int) -> None:
    # Commits here, so the file is only deleted once its database row is certainly gone.
    with new_session() as session, session.begin():
        sha256 = statements.discard(session, found(session, StatementImport, statement_id))
    statements.document_path(sha256).unlink(missing_ok=True)


def _configured(session: Db) -> bool:
    try:
        return plugins.endpoint(session, PluginKind.MAIL) is not None
    except plugins.PluginError:
        return True  # something is chosen; the check will say what is wrong with it


@router.get("/mail")
def mail_status(session: Db) -> MailStatus:
    mailbox = session.scalar(select(MailboxState))
    rows = session.scalars(select(EmailMessage).order_by(EmailMessage.id.desc()).limit(20))
    return MailStatus(
        enabled=mail_sync.enabled(),
        configured=_configured(session),
        checked_at=mailbox.checked_at if mailbox else None,
        succeeded_at=mailbox.succeeded_at if mailbox else None,
        error=mailbox.error if mailbox else None,
        source=mailbox.source if mailbox else None,
        messages=[MessageOut.model_validate(row) for row in rows],
    )


@router.post("/mail/check")
def check_mail() -> SyncResult:
    if not mail_sync.enabled():
        raise HTTPException(409, "Email import is turned off.")
    try:
        gateway = mail_sync.configured_gateway()
    except GatewayError as error:
        raise HTTPException(502, str(error)) from error
    if gateway is None:
        raise HTTPException(409, "The Gmail gateway is not set up.")
    try:
        return SyncResult(added=mail_sync.run(gateway, refresh=True))
    except GatewayError as error:
        raise HTTPException(502, str(error)) from error
    except mail_sync.SyncBusy as error:
        raise HTTPException(409, str(error)) from error
    finally:
        gateway.client.close()
