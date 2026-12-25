"""Small helpers shared by the routers: lookups, uploads, stored files and common parameters."""

from pathlib import Path
from typing import Annotated

from fastapi import HTTPException, Query, UploadFile
from fastapi import Path as PathParam
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from kinbudget_api.config import get_settings
from kinbudget_api.models import Transaction
from kinbudget_api.schemas import TransactionOut

# A calendar month as "YYYY-MM", used by the budget and analytics screens.
MONTH_PATTERN = r"^20\d\d-(0[1-9]|1[0-2])$"
MonthQuery = Annotated[str | None, Query(pattern=MONTH_PATTERN)]
MonthPath = Annotated[str, PathParam(pattern=MONTH_PATTERN)]

# Downloads hold financial data, so no browser or proxy keeps a copy.
PRIVATE = {"Cache-Control": "private, no-store"}


def found[T](session: Session, model: type[T], key: int) -> T:
    """The row with this primary key, or a 404 that names what was missing."""
    item = session.get(model, key)
    if item is None:
        raise HTTPException(404, f"{model.__name__} not found.")
    return item


def tidy_name(text: str) -> str:
    """A name as people type it, with repeated and surrounding spaces removed."""
    return " ".join(text.split())


def read_upload(file: UploadFile) -> bytes:
    """The whole upload, refused with 413 once it passes the configured size."""
    limit = get_settings().max_upload_mb * 1024 * 1024
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, f"The file is larger than {get_settings().max_upload_mb} MB.")
    return content


def stored_file(
    path: Path | None, *, filename: str, media_type: str, inline: bool = True
) -> FileResponse:
    """A stored statement or bill, never cached. A 404 if the file is not on disk."""
    if path is None or not path.exists():
        raise HTTPException(404, "The stored file is missing.")
    return FileResponse(
        path,
        media_type=media_type,
        filename=filename,
        content_disposition_type="inline" if inline else "attachment",
        headers=PRIVATE,
    )


def transaction_out(item: Transaction) -> TransactionOut:
    """A transaction as the web app shows it: account type and merchant name instead of ids."""
    own = TransactionOut.model_fields.keys() - {"account", "merchant"}
    return TransactionOut(
        **{name: getattr(item, name) for name in own},
        account=item.account.type,
        merchant=item.merchant.name if item.merchant else None,
    )
