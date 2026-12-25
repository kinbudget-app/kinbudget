"""Statement import: store, check, commit, revert, and match manual entries."""

import hashlib
import os
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from kinbudget_api.config import get_settings
from kinbudget_api.importers import IMPORTERS, csv_file
from kinbudget_api.importers.base import ParsedStatement, StatementError, reconcile
from kinbudget_api.models import (
    AccountType,
    Document,
    DocumentSource,
    ImportStatus,
    Kind,
    PaymentMethod,
    StatementHold,
    StatementImport,
    StatementLine,
    Status,
    Transaction,
)
from kinbudget_api.services import app_settings, ledger

MATCH_WINDOW = timedelta(days=5)
_WRITE_LOCK = 4_711_001


class DuplicateStatement(Exception):
    """This file or this month is already here."""


class ImportConflict(Exception):
    """The requested change is not allowed in the current state."""


def lock_imports(session: Session) -> None:
    """One import change at a time, so an upload and an email cannot both add the same month."""
    session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _WRITE_LOCK})


def document_path(sha256: str) -> Path:
    return get_settings().data_dir / "documents" / sha256[:2] / f"{sha256}.pdf"


def store_file(content: bytes, sha256: str) -> None:
    path = document_path(sha256)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary.write(content)
        temporary.flush()
        os.fsync(temporary.fileno())
    os.replace(temporary.name, path)


def _parse(content: bytes, currency: str) -> tuple[str, int, ParsedStatement]:
    error: StatementError | None = None
    for importer in IMPORTERS:
        try:
            parsed = importer.parse(content)
        except StatementError as caught:
            error = caught
            continue
        if importer.currency != currency:
            raise StatementError(
                f"This statement is in {importer.currency}, but the household uses {currency}. "
                "Kinbudget does not convert currencies."
            )
        return importer.name, importer.version, parsed
    raise error or StatementError("No importer is available.")


def create_draft(
    session: Session,
    content: bytes,
    filename: str,
    source: DocumentSource,
    account_id: int | None = None,
) -> StatementImport:
    """Raises StatementError if unreadable, DuplicateStatement if already imported.

    Without an account the statement goes to the main bank account.
    """
    lock_imports(session)
    account_id = account_id or ledger.account(session, AccountType.BANK).id
    sha256 = _check_new_file(session, content)
    name, version, parsed = _parse(content, app_settings.currency(session))
    return _save_draft(
        session, content, sha256, filename, source, account_id, (name, version, parsed, [])
    )


def create_csv_draft(
    session: Session,
    content: bytes,
    filename: str,
    account_id: int,
    parsed: ParsedStatement,
    more_problems: list[str],
) -> StatementImport:
    """A draft from a CSV file the user has mapped. The caller has parsed it already."""
    lock_imports(session)
    sha256 = _check_new_file(session, content)
    return _save_draft(
        session,
        content,
        sha256,
        filename,
        DocumentSource.UPLOAD,
        account_id,
        (csv_file.IMPORTER, csv_file.VERSION, parsed, more_problems),
    )


def _check_new_file(session: Session, content: bytes) -> str:
    sha256 = hashlib.sha256(content).hexdigest()
    if session.scalar(select(Document.id).where(Document.sha256 == sha256)):
        raise DuplicateStatement("This file has already been added.")
    return sha256


def _save_draft(
    session: Session,
    content: bytes,
    sha256: str,
    filename: str,
    source: DocumentSource,
    account_id: int,
    read: tuple[str, int, ParsedStatement, list[str]],
) -> StatementImport:
    name, version, parsed, more_problems = read
    if parsed.number and parsed.period_start:
        existing = session.scalar(
            select(StatementImport.id).where(
                StatementImport.account_id == account_id,
                StatementImport.number == parsed.number,
                StatementImport.period_start == parsed.period_start,
            )
        )
        if existing:
            raise DuplicateStatement(f"Statement {parsed.number} has already been added.")

    store_file(content, sha256)
    document = Document(sha256=sha256, source=source, filename=Path(filename).name[:255])
    draft = StatementImport(
        account_id=account_id,
        document=document,
        importer=name,
        importer_version=version,
        status=ImportStatus.DRAFT,
        number=parsed.number,
        period_start=parsed.period_start,
        period_end=parsed.period_end,
        opening_cents=parsed.opening_cents,
        closing_cents=parsed.closing_cents,
        problems=[*reconcile(parsed), *more_problems],
        lines=[
            StatementLine(
                position=position,
                page=line.page,
                row=line.row,
                booking_date=line.booking_date,
                value_date=line.value_date,
                description=line.description[:300],
                amount_cents=line.amount_cents,
                balance_cents=line.balance_cents,
            )
            for position, line in enumerate(parsed.lines)
        ],
        holds=[
            StatementHold(
                booking_date=hold.booking_date,
                value_date=hold.value_date,
                description=hold.description[:300],
                amount_cents=hold.amount_cents,
            )
            for hold in parsed.holds
        ],
    )
    session.add(draft)
    session.flush()
    return draft


def _committed(session: Session, account_id: int | None = None) -> list[StatementImport]:
    query = select(StatementImport).where(StatementImport.status == ImportStatus.COMMITTED)
    if account_id is not None:
        query = query.where(StatementImport.account_id == account_id)
    return list(session.scalars(query.order_by(StatementImport.period_start)))


def warnings(session: Session, item: StatementImport) -> list[str]:
    """Things worth knowing that do not block the commit."""
    if item.period_start is None or item.period_end is None:
        return []
    found = []
    others = [other for other in _committed(session, item.account_id) if other.id != item.id]
    before = [o for o in others if o.period_end and o.period_end < item.period_start]
    after = [o for o in others if o.period_start and o.period_start > item.period_end]
    if before and before[-1].period_end:
        if before[-1].period_end + timedelta(days=1) != item.period_start:
            found.append("There is a gap between this statement and the one before it.")
        elif before[-1].closing_cents != item.opening_cents:
            found.append("The opening balance differs from the previous closing balance.")
    if after and after[0].period_start:
        if item.period_end + timedelta(days=1) != after[0].period_start:
            found.append("There is a gap between this statement and the one after it.")
        elif after[0].opening_cents != item.closing_cents:
            found.append("The closing balance differs from the next opening balance.")
    return found


def commit(session: Session, item: StatementImport) -> None:
    from kinbudget_api.services import card_payments

    lock_imports(session)
    session.refresh(item)
    if item.status is ImportStatus.COMMITTED:
        raise ImportConflict("This statement is already committed.")
    if item.problems or item.period_start is None or item.period_end is None:
        raise ImportConflict("This statement does not reconcile, so it cannot be committed.")
    for other in _committed(session, item.account_id):
        assert other.period_start and other.period_end
        if other.period_start <= item.period_end and item.period_start <= other.period_end:
            raise ImportConflict(f"It overlaps statement {other.number}, already committed.")

    created = [
        Transaction(
            account_id=item.account_id,
            date=line.booking_date,
            amount_cents=line.amount_cents,
            description=line.description,
            kind=ledger.default_kind(line.amount_cents, item.account.type),
            status=Status.UNCLASSIFIED,
            statement_line_id=line.id,
            non_discretionary=False,
            recurring=False,
            is_mirror=False,
            keep_separate=False,
            notes="",
        )
        for line in item.lines
        if line.amount_cents != 0
    ]
    session.add_all(created)
    session.flush()
    ledger.apply_rules(session, created)
    card_payments.auto_pair(session)  # imported here: card_payments needs this module too
    item.status = ImportStatus.COMMITTED
    item.committed_at = datetime.now(UTC)
    session.flush()


def imported_transactions(session: Session, item: StatementImport) -> list[Transaction]:
    return list(
        session.scalars(
            select(Transaction)
            .join(StatementLine, StatementLine.id == Transaction.statement_line_id)
            .where(StatementLine.import_id == item.id)
        )
    )


def confirmed_count(session: Session, item: StatementImport) -> int:
    """Work the user would lose by reverting."""
    return sum(t.status is Status.CONFIRMED for t in imported_transactions(session, item))


def revert(session: Session, item: StatementImport) -> None:
    """Remove the statement's transactions. The bank's original rows are kept."""
    lock_imports(session)
    session.refresh(item)
    if item.status is not ImportStatus.COMMITTED:
        raise ImportConflict("Only a committed statement can be reverted.")
    for transaction in imported_transactions(session, item):
        ledger.delete_transaction(session, transaction)
    item.status = ImportStatus.REVERTED
    item.committed_at = None
    session.flush()


def discard(session: Session, item: StatementImport) -> str:
    """Delete an uncommitted statement. Returns the file hash, to delete after the commit."""
    lock_imports(session)
    session.refresh(item)
    if item.status is ImportStatus.COMMITTED:
        raise ImportConflict("Revert this statement before deleting it.")
    document = item.document
    session.delete(item)
    session.flush()
    session.delete(document)
    session.flush()
    return document.sha256


# --- Manual entries that the bank later reports ------------------------------------------------


def possible_matches(session: Session) -> list[tuple[Transaction, list[Transaction]]]:
    banks = ledger.statement_ids(session)
    manual = session.scalars(
        select(Transaction)
        .where(
            Transaction.account_id.in_(banks),
            Transaction.statement_line_id.is_(None),
            Transaction.keep_separate.is_(False),
        )
        .order_by(Transaction.date, Transaction.id)
    )
    found = []
    for entry in manual:
        candidates = list(
            session.scalars(
                select(Transaction)
                .where(
                    Transaction.account_id == entry.account_id,
                    Transaction.statement_line_id.is_not(None),
                    Transaction.amount_cents == entry.amount_cents,
                    Transaction.date.between(entry.date - MATCH_WINDOW, entry.date + MATCH_WINDOW),
                )
                .order_by(Transaction.date, Transaction.id)
            )
        )
        if candidates:
            found.append((entry, candidates))
    return found


def merge(session: Session, manual: Transaction, imported: Transaction) -> None:
    """Keep the bank's row and carry over what the user entered by hand."""
    if manual.is_imported or manual.is_mirror or not imported.is_imported:
        raise ImportConflict("Choose one manual entry and one imported transaction.")
    if manual.account_id != imported.account_id or manual.amount_cents != imported.amount_cents:
        raise ImportConflict("The two entries have different accounts or amounts.")
    carried: dict[str, Kind | PaymentMethod | int | bool | str | None] = {
        "kind": manual.kind,
        "payment_method": manual.payment_method,
        "merchant_id": manual.merchant_id,
        "category_id": manual.category_id,
        "non_discretionary": manual.non_discretionary,
        "recurring": manual.recurring,
        "notes": manual.notes or imported.notes,
    }
    ledger.delete_transaction(session, manual)
    for name, value in carried.items():
        setattr(imported, name, value)
    imported.status = Status.CONFIRMED
    ledger.sync_cash_side(session, imported)


def missing_periods(session: Session) -> list[tuple[int, date, date]]:
    """Gaps between committed statements, as (account id, first day, last day)."""
    gaps = []
    for account_id in ledger.statement_ids(session):
        items = _committed(session, account_id)
        for earlier, later in zip(items, items[1:], strict=False):
            assert earlier.period_end and later.period_start
            start = earlier.period_end + timedelta(days=1)
            end = later.period_start - timedelta(days=1)
            if start <= end:
                gaps.append((account_id, start, end))
    return gaps
