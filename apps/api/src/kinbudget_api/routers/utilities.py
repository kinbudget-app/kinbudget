"""Utility bills typed in by hand, with the invoice PDF if there is one."""

from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from pydantic import Field, TypeAdapter, ValidationError
from sqlalchemy.orm import Session

from kinbudget_api.db import Db, new_session
from kinbudget_api.models import UtilityBill
from kinbudget_api.routers.common import found, read_upload, stored_file, tidy_name
from kinbudget_api.schemas import BillIn, BillOut
from kinbudget_api.services import statements, utilities

router = APIRouter(prefix="/api/bills", tags=["utilities"])

# One invoice holds at most one bill per utility.
NEW_BILLS = TypeAdapter(Annotated[list[BillIn], Field(min_length=1, max_length=3)])


def _listed(session: Session) -> list[BillOut]:
    return [BillOut.model_validate(item) for item in utilities.report(session)]


def _delete_file(sha256: str | None) -> None:
    """Remove a stored file that no bill or statement points at any more."""
    if sha256:
        statements.document_path(sha256).unlink(missing_ok=True)


@router.get("")
def bills(session: Db) -> list[BillOut]:
    return _listed(session)


@router.post("", status_code=201)
def create(
    session: Db,
    bills: Annotated[str, Form(max_length=20_000)],
    file: Annotated[UploadFile | None, File()] = None,
) -> list[BillOut]:
    """All or nothing: the bills of one invoice, and its PDF if there is one."""
    try:
        items = NEW_BILLS.validate_json(bills)
    except ValidationError as error:
        raise RequestValidationError(error.errors(include_context=False)) from error
    statements.lock_imports(session)
    document = (
        utilities.store_document(session, read_upload(file), file.filename or "bill.pdf")
        if file
        else None
    )
    for item in items:
        bill = UtilityBill(**item.model_dump(), document=document)
        utilities.check_custom(session, bill)
        utilities.check_overlap(session, bill)
        session.add(bill)
        session.flush()
    return _listed(session)


@router.put("/{bill_id}")
def update(bill_id: int, body: BillIn, session: Db) -> list[BillOut]:
    statements.lock_imports(session)
    bill = found(session, UtilityBill, bill_id)
    for name, value in body.model_dump().items():
        setattr(bill, name, value)
    utilities.check_custom(session, bill)
    utilities.check_overlap(session, bill)
    session.flush()
    return _listed(session)


@router.put("/{bill_id}/file")
def attach(bill_id: int, file: Annotated[UploadFile, File()]) -> None:
    content = read_upload(file)
    # Commits here, so an old file is only deleted once nothing points at it.
    with new_session() as session, session.begin():
        statements.lock_imports(session)
        bill = found(session, UtilityBill, bill_id)
        old = bill.document
        bill.document = utilities.store_document(session, content, file.filename or "bill.pdf")
        unused = utilities.release(session, old) if old is not bill.document else None
    _delete_file(unused)


@router.get("/{bill_id}/file")
def get_file(bill_id: int, session: Db) -> FileResponse:
    bill = found(session, UtilityBill, bill_id)
    path = statements.document_path(bill.document.sha256) if bill.document else None
    name = f"{tidy_name(bill.label).replace(' ', '-').lower()}-{bill.period_end}.pdf"
    return stored_file(path, filename=name, media_type="application/pdf")


@router.delete("/{bill_id}", status_code=204)
def delete(bill_id: int) -> None:
    with new_session() as session, session.begin():
        statements.lock_imports(session)
        bill = found(session, UtilityBill, bill_id)
        document = bill.document
        session.delete(bill)
        unused = utilities.release(session, document)
    _delete_file(unused)
