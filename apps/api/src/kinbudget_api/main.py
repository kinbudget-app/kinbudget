"""The FastAPI app: routers, security headers, error mapping, health checks and the web app."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlalchemy import text
from starlette.middleware.base import RequestResponseEndpoint

from kinbudget_api.config import get_settings
from kinbudget_api.db import Db, new_session
from kinbudget_api.importers.base import StatementError
from kinbudget_api.routers import PROTECTED, PUBLIC, auth
from kinbudget_api.services import mail_sync
from kinbudget_api.services.gateway import GatewayError
from kinbudget_api.services.statements import DuplicateStatement, ImportConflict
from kinbudget_api.services.utilities import BillConflict

log = logging.getLogger("kinbudget")

CHECK_EVERY_SECONDS = 30


def _check_mail_once() -> None:
    try:
        gateway = mail_sync.configured_gateway()
    except GatewayError as error:
        log.warning("mail check: %s", error)
        return
    if gateway is None:
        return
    try:
        log.info("mail check: %s new statement(s)", mail_sync.run(gateway))
    except (GatewayError, mail_sync.SyncBusy) as error:
        log.warning("mail check: %s", error)
    finally:
        gateway.client.close()


def _check_mail_if_due() -> None:
    with new_session() as session:
        due = mail_sync.is_due(session)
    if due:
        _check_mail_once()


async def _check_mail_forever() -> None:
    """The interval is set in the app, so look at the clock often and not only once per interval."""
    while True:
        try:
            await asyncio.to_thread(_check_mail_if_due)
        except Exception:
            log.exception("mail check failed")
        await asyncio.sleep(CHECK_EVERY_SECONDS)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    task = asyncio.create_task(_check_mail_forever()) if mail_sync.enabled() else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="Kinbudget", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
for router in PUBLIC:
    app.include_router(router)
for router in PROTECTED:
    app.include_router(router, dependencies=[Depends(auth.current_user)])


@app.middleware("http")
async def security_headers(request: Request, call_next: RequestResponseEndpoint) -> Response:
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    )
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.exception_handler(StatementError)
async def unreadable(_: Request, error: StatementError) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 422)


@app.exception_handler(DuplicateStatement)
@app.exception_handler(ImportConflict)
@app.exception_handler(BillConflict)
async def conflict(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 409)


@app.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready")
def ready(session: Db) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/{path:path}", include_in_schema=False)
def web(path: str) -> FileResponse:
    """The built web app. Unknown paths get index.html, as the browser does the routing."""
    root = get_settings().web_dir
    if root is None or path.startswith("api/"):
        raise HTTPException(404, "Not found.")
    root = Path(root).resolve()
    target = (root / path).resolve()
    if path and target.is_file() and target.is_relative_to(root):
        immutable = path.startswith("assets/")
        cache = "public, max-age=31536000, immutable" if immutable else "no-cache"
        return FileResponse(target, headers={"Cache-Control": cache})
    return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})
