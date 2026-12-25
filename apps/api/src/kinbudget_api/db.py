"""Database access. Schema is created only by Alembic migrations."""

from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from kinbudget_api.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        get_settings().database_url, pool_pre_ping=True, connect_args={"connect_timeout": 3}
    )


def new_session() -> Session:
    return sessionmaker(get_engine(), expire_on_commit=False)()


def get_session() -> Iterator[Session]:
    """One transaction per request: commits if the handler succeeds, rolls back if it raises."""
    with new_session() as session, session.begin():
        yield session


# scope="function" commits before the response is sent, so a client never sees success too early.
Db = Annotated[Session, Depends(get_session, scope="function")]
