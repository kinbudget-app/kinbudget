"""Household members and their login sessions."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, column, func
from sqlalchemy.orm import Mapped, mapped_column

from kinbudget_api.models.base import Base, Created


class User(Created, Base):
    __tablename__ = "users"
    # "Anna" and "anna" are the same person.
    __table_args__ = (
        Index("uq_users_username_lower", func.lower(column("username")), unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str]


class LoginSession(Created, Base):
    __tablename__ = "login_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
