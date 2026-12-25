"""Services Kinbudget can call, such as gmail-service, and how to reach them."""

from enum import StrEnum

from sqlalchemy import Boolean, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from kinbudget_api.models.base import Base, Created, text_enum


class PluginKind(StrEnum):
    MAIL = "mail"  # reads the household mailbox and hands out documents
    SUBSCRIPTIONS = "subscriptions"  # keeps the household's list of subscriptions
    OTHER = "other"  # listed and tested, with no role in the app yet


class Adapter(StrEnum):
    """How to read a subscriptions plugin. See kinbudget_api/subscriptions/."""

    WALLOS = "wallos"
    JSON = "json"  # any service serving the list in Kinbudget's own format


class Connection(StrEnum):
    CLUSTER = "cluster"  # a Service in this cluster: namespace, service and port
    ADDRESS = "address"  # another computer, or Docker, on the home network: host and port


class AppSettings(Base):
    """A single row of settings changed in the app. Null means the deployment's default."""

    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    sync_interval_minutes: Mapped[int | None]
    # The household's currency (ISO code) and how numbers are written (a locale).
    currency: Mapped[str | None] = mapped_column(String(3))
    number_locale: Mapped[str | None] = mapped_column(String(10))


class Plugin(Created, Base):
    """A service Kinbudget can use, reached by cluster name or by an address on the home network."""

    __tablename__ = "plugins"
    __table_args__ = (
        # Only one plugin of a kind is in use at a time.
        Index("uq_plugins_in_use_kind", "kind", unique=True, postgresql_where=text("in_use")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    description: Mapped[str] = mapped_column(String(200), default="")
    kind: Mapped[PluginKind] = mapped_column(text_enum(PluginKind, "kind"))
    connection: Mapped[Connection] = mapped_column(text_enum(Connection, "connection"))
    namespace: Mapped[str | None] = mapped_column(String(63))
    service: Mapped[str | None] = mapped_column(String(63))
    scheme: Mapped[str] = mapped_column(String(5), default="http")
    host: Mapped[str | None] = mapped_column(String(255))
    port: Mapped[int]
    health_path: Mapped[str] = mapped_column(String(200), default="/health/ready")
    api_key: Mapped[str | None] = mapped_column(String(200))
    # Subscriptions plugins only: which app it is.
    adapter: Mapped[Adapter | None] = mapped_column(text_enum(Adapter, "adapter"))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    in_use: Mapped[bool] = mapped_column(Boolean, default=False)
