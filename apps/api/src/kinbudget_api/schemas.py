"""Request and response bodies of the API. Money is always signed integer cents."""

import datetime as dt
import ipaddress
import re
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from kinbudget_api.models import (
    AccountType,
    Adapter,
    Connection,
    DocumentSource,
    ImportStatus,
    Kind,
    MatchType,
    MessageStatus,
    PaymentMethod,
    PluginKind,
    Status,
    Unit,
    Utility,
)
from kinbudget_api.money import CURRENCIES, LOCALES

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Cents = Annotated[int, Field(ge=-100_000_000_00, le=100_000_000_00)]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(In):
    username: str = Field(max_length=50)
    password: str = Field(max_length=200)


class PasswordChange(In):
    current: str = Field(max_length=200)
    new: str = Field(min_length=8, max_length=200)


class UserOut(Out):
    id: int
    username: str


class MemberOut(Out):
    id: int
    username: str
    created_at: dt.datetime
    signed_in: bool  # has a session that is still valid


class MemberIn(In):
    username: Annotated[str, Field(min_length=3, max_length=50, pattern=r"^[A-Za-z0-9._-]+$")]
    password: str = Field(min_length=8, max_length=200)


class MemberPassword(In):
    new: str = Field(min_length=8, max_length=200)


class AccountOut(Out):
    id: int
    type: AccountType
    name: str
    opening_cents: int
    balance_cents: int | None
    # balance = base + movements. Bank: latest statement closing balance and the entries after it.
    # Cash: starting cash and every movement.
    base_cents: int | None
    movements_cents: int


class AccountUpdate(In):
    opening_cents: Cents


class AccountIn(In):
    name: Name
    type: Literal[AccountType.BANK, AccountType.CREDIT] = AccountType.BANK


class CategoryOut(Out):
    id: int
    name: str
    parent_id: int | None
    non_discretionary: bool
    is_income: bool


class CategoryIn(In):
    name: Name
    parent_id: int | None = None
    non_discretionary: bool = False
    # Ignored inside a group: a category is an income category when its group is.
    is_income: bool = False


class TransactionOut(Out):
    id: int
    account_id: int
    account: AccountType
    date: dt.date
    amount_cents: int
    description: str
    kind: Kind
    status: Status
    payment_method: PaymentMethod | None
    merchant: str | None
    category_id: int | None
    non_discretionary: bool
    recurring: bool
    notes: str
    is_imported: bool
    is_mirror: bool
    card_payment: bool


class TransactionPage(BaseModel):
    items: list[TransactionOut]
    total: int
    spending_cents: int
    income_cents: int


class TransactionCreate(In):
    account: AccountType
    account_id: int | None = None  # which bank account; without it, the main one
    date: dt.date
    amount_cents: Cents
    description: Text
    kind: Kind
    payment_method: PaymentMethod | None = None
    merchant: str = Field("", max_length=200)
    category_id: int | None = None
    non_discretionary: bool | None = None
    recurring: bool = False
    notes: str = Field("", max_length=2000)


class TransactionUpdate(In):
    """Only the fields that are sent are changed."""

    kind: Kind | None = None
    payment_method: PaymentMethod | None = None
    merchant: str | None = Field(None, max_length=200)
    category_id: int | None = None
    non_discretionary: bool | None = None
    recurring: bool | None = None
    notes: str | None = Field(None, max_length=2000)
    # Manual entries only
    date: dt.date | None = None
    amount_cents: Cents | None = None
    description: Text | None = None


class BulkUpdate(In):
    ids: list[int] = Field(min_length=1, max_length=500)
    changes: TransactionUpdate


class RuleFields(In):
    match_type: MatchType = MatchType.CONTAINS
    pattern: Text
    kind: Kind | None = None
    payment_method: PaymentMethod | None = None
    merchant: str = Field("", max_length=200)
    category_id: int | None = None

    @model_validator(mode="after")
    def sets_something(self) -> Self:
        if not (self.kind or self.payment_method or self.merchant.strip() or self.category_id):
            raise ValueError("A rule must set at least one field.")
        return self


class RuleIn(RuleFields):
    priority: int = Field(100, ge=1, le=1000)


class RuleOut(Out):
    id: int
    priority: int
    match_type: MatchType
    pattern: str
    kind: Kind | None
    payment_method: PaymentMethod | None
    merchant: str | None
    category_id: int | None


class RulePreview(BaseModel):
    matching: int
    confirmed: int  # matching, but protected from change
    examples: list[str]


class RuleSaved(BaseModel):
    rule: RuleOut
    changed: int


class LineOut(Out):
    page: int
    row: int
    booking_date: dt.date
    description: str
    amount_cents: int
    balance_cents: int


class HoldOut(Out):
    booking_date: dt.date
    value_date: dt.date
    description: str
    amount_cents: int


class StatementOut(Out):
    id: int
    account_id: int
    status: ImportStatus
    number: str | None
    period_start: dt.date | None
    period_end: dt.date | None
    opening_cents: int | None
    closing_cents: int | None
    problems: list[str]
    source: DocumentSource
    created_at: dt.datetime
    line_count: int


class StatementDetail(StatementOut):
    lines: list[LineOut]
    holds: list[HoldOut]
    warnings: list[str]
    confirmed_count: int


class Gap(BaseModel):
    account_id: int
    start: dt.date
    end: dt.date


class StatementList(BaseModel):
    items: list[StatementOut]
    missing: list[Gap]


class CardPaymentOut(BaseModel):
    payment: TransactionOut  # money out of a bank account
    candidates: list[TransactionOut]  # money in on a card that could be the other side


class CardPaymentLink(In):
    bank_id: int
    card_id: int


class MatchOut(BaseModel):
    manual: TransactionOut
    candidates: list[TransactionOut]


class MergeIn(In):
    manual_id: int
    imported_id: int


class MessageOut(Out):
    id: int
    received_at: dt.datetime | None
    status: MessageStatus
    detail: str | None


class MailStatus(BaseModel):
    enabled: bool  # the feature flag; when false the app shows only manual upload
    configured: bool
    checked_at: dt.datetime | None
    succeeded_at: dt.datetime | None
    error: str | None
    source: str | None  # "feed" or "jobs": how mail was last read
    messages: list[MessageOut]


class SyncResult(BaseModel):
    added: int


class MonthTotals(BaseModel):
    month: str
    spending_cents: int
    income_cents: int


class CategorySpend(BaseModel):
    id: int | None  # None is spending without a category
    name: str | None
    cents: int
    previous_cents: int | None
    trend_cents: list[int]  # one per month, in the order of Analytics.months


class Recurring(BaseModel):
    name: str
    category_id: int | None
    typical_cents: int
    latest_cents: int
    previous_cents: int | None  # the usual amount before the latest payment
    months_seen: int
    first_month: str
    last_date: dt.date
    marked: bool
    change: Literal["new", "up"] | None  # subscription creep: started recently, or costs more


class Surprise(BaseModel):
    """A large one-off expense, against what its category usually costs."""

    id: int
    date: dt.date
    name: str
    category_id: int | None
    cents: int
    typical_cents: int | None  # None: the first expense in this category for months


class Analytics(BaseModel):
    month: str
    latest_month: str | None  # the month of the newest transaction
    previous: str | None
    months: list[MonthTotals]
    categories: list[CategorySpend]
    recurring: list[Recurring]
    surprises: list[Surprise]


class CustomUtilityIn(In):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    # None makes a new category with this name, inside the Utilities group.
    category_id: int | None = None
    unit: Unit | None = None  # None: payments only, no bills


class CustomUtilityOut(Out):
    id: int
    name: str
    category_id: int
    unit: Unit | None
    bills: int


class BillIn(In):
    # Exactly one of the two.
    utility: Utility | None = None
    custom_utility_id: int | None = None
    provider: Name
    period_start: dt.date
    period_end: dt.date
    consumption_milli: int = Field(ge=0, le=1_000_000_000_000)
    unit: Unit
    total_cents: Cents
    energy_cents: Cents | None = None
    fixed_cents: Cents | None = None
    tax_cents: Cents | None = None
    estimated: bool = False
    notes: str = Field("", max_length=2000)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if not 0 <= (self.period_end - self.period_start).days <= 400:
            raise ValueError("The period must end after it starts, within about a year.")
        if (self.utility is None) == (self.custom_utility_id is None):
            raise ValueError("Give either a utility or a custom utility.")
        if self.utility is not None:
            expected = {Utility.ELECTRICITY: Unit.KWH, Utility.WATER: Unit.M3}.get(self.utility)
            if (expected and self.unit is not expected) or self.unit not in (Unit.KWH, Unit.M3):
                raise ValueError("This unit does not fit the utility.")
        parts = [self.energy_cents, self.fixed_cents, self.tax_cents]
        if all(p is not None for p in parts) and sum(p or 0 for p in parts) != self.total_cents:
            raise ValueError("Energy, fixed charges and taxes do not add up to the total.")
        return self


class BillChange(BaseModel):
    """Against the previous bill of the same utility. Percentages are in tenths: 294 is +29.4%."""

    previous_start: dt.date
    previous_end: dt.date
    previous_estimated: bool
    cost: int | None
    consumption: int | None
    unit_price: int | None
    cost_per_day: int | None
    consumption_per_day: int | None
    # These two add up to the difference between the totals.
    consumption_effect_cents: int | None
    price_effect_cents: int | None


class BillOut(Out):
    id: int
    utility: Utility | None
    custom_utility_id: int | None
    provider: str
    period_start: dt.date
    period_end: dt.date
    consumption_milli: int
    unit: Unit
    total_cents: int
    energy_cents: int | None
    fixed_cents: int | None
    tax_cents: int | None
    estimated: bool
    notes: str
    has_file: bool
    days: int
    cost_per_day_cents: int
    consumption_per_day_milli: int
    unit_price_millicents: int | None  # thousandths of a cent per kWh or m³
    change: BillChange | None


class EnvelopeRow(BaseModel):
    category_id: int
    name: str
    non_discretionary: bool
    carried_cents: int
    planned_cents: int
    # Signed: spending is negative and a refund is positive.
    activity_cents: int
    available_cents: int


class EnvelopeGroup(BaseModel):
    id: int
    name: str
    non_discretionary: bool
    carried_cents: int
    planned_cents: int
    activity_cents: int
    available_cents: int
    rows: list[EnvelopeRow]


class NatureTotals(BaseModel):
    planned_cents: int
    activity_cents: int


class EnvelopeReport(BaseModel):
    month: str
    started: str
    income_cents: int
    typical_income_cents: int
    planned_cents: int
    activity_cents: int
    overspent_cents: int
    to_assign_cents: int
    uncategorised_cents: int
    non_discretionary: NatureTotals
    discretionary: NatureTotals
    groups: list[EnvelopeGroup]


class AllocationIn(In):
    amount_cents: Annotated[int, Field(ge=0, le=100_000_000_00)]


class Copied(BaseModel):
    count: int


class SyncSettings(In):
    interval_minutes: Annotated[int, Field(ge=5, le=24 * 60)]


class SyncSettingsOut(Out):
    interval_minutes: int
    default_minutes: int
    minimum: int
    maximum: int


class MoneySettings(In):
    currency: str
    number_locale: str

    @model_validator(mode="after")
    def known(self) -> Self:
        if self.currency not in CURRENCIES:
            raise ValueError("Choose one of the listed currencies.")
        if self.number_locale not in LOCALES:
            raise ValueError("Choose one of the listed number formats.")
        return self


class MoneySettingsOut(Out):
    currency: str
    number_locale: str
    currencies: list[str]
    number_locales: list[str]
    # Changing the currency then relabels amounts already there; it never converts them.
    has_transactions: bool


# A DNS label: what Kubernetes allows for a namespace or service name.
DnsLabel = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$")]
# A plain path: no query, no host, no way to climb out.
HealthPath = Annotated[
    str,
    StringConstraints(
        max_length=200,
        # Every segment starts with a non-dot, so there is no "." or ".." to climb with.
        pattern=r"^/([A-Za-z0-9_~-][A-Za-z0-9._~-]*(/[A-Za-z0-9_~-][A-Za-z0-9._~-]*)*/?)?$",
    ),
]
PluginName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
ApiKey = Annotated[str, StringConstraints(max_length=200)]
PluginText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Port = Annotated[int, Field(ge=1, le=65535)]
_HOSTNAME = re.compile(
    r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$"
)


def _clean_host(value: str | None) -> str | None:
    """An IP address or a plain host name: no scheme, port, path, login or zone."""
    if value is None:
        return None
    host = value.strip().lower().removeprefix("[").removesuffix("]")
    try:
        return str(ipaddress.ip_address(host)) if "%" not in host else _bad_host()
    except ValueError:
        pass
    if len(host) > 253 or not _HOSTNAME.match(host):
        return _bad_host()
    return host


def _bad_host() -> str:
    raise ValueError("Use an IP address or a host name, without http://, a port or a path.")


class PluginIn(In):
    name: PluginName
    description: PluginText = ""
    kind: PluginKind = PluginKind.MAIL
    connection: Connection = Connection.CLUSTER
    # cluster
    namespace: DnsLabel | None = None
    service: DnsLabel | None = None
    # address
    scheme: Literal["http", "https"] = "http"
    host: Annotated[str, StringConstraints(max_length=260)] | None = None
    port: Port
    health_path: HealthPath | None = None
    api_key: ApiKey | None = None
    adapter: Adapter | None = None  # subscriptions plugins only: which app it is

    @field_validator("host")
    @classmethod
    def _host(cls, value: str | None) -> str | None:
        return _clean_host(value)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.connection == Connection.CLUSTER:
            if not (self.namespace and self.service):
                raise ValueError("A cluster plugin needs a namespace and a service name.")
            if self.host:
                raise ValueError("A cluster plugin has no host.")
        else:
            if not self.host:
                raise ValueError("A plugin at an address needs a host.")
            if self.namespace or self.service:
                raise ValueError("A plugin at an address has no namespace or service name.")
        if self.kind == PluginKind.OTHER and self.api_key:
            raise ValueError("This kind of plugin does not use an API key yet.")
        if (self.kind == PluginKind.SUBSCRIPTIONS) != (self.adapter is not None):
            raise ValueError("Say which app a subscriptions plugin is, and only for that kind.")
        if self.health_path is None:
            self.health_path = "/health/ready" if self.kind == PluginKind.MAIL else "/"
        return self


class PluginPatch(In):
    """Only the fields sent change. An empty api_key removes the key; leaving it out keeps it."""

    name: PluginName | None = None
    description: PluginText | None = None
    connection: Connection | None = None
    namespace: DnsLabel | None = None
    service: DnsLabel | None = None
    scheme: Literal["http", "https"] | None = None
    host: Annotated[str, StringConstraints(max_length=260)] | None = None
    port: Port | None = None
    health_path: HealthPath | None = None
    api_key: ApiKey | None = None
    adapter: Adapter | None = None
    enabled: bool | None = None
    in_use: bool | None = None


class PluginOut(BaseModel):
    """The API key is never sent back, only whether there is one."""

    id: int | None  # null for the built-in plugin set by the deployment
    builtin: bool
    name: str
    description: str
    kind: PluginKind
    connection: Connection | None
    namespace: str | None
    service: str | None
    scheme: str | None
    host: str | None
    port: int | None
    health_path: str | None
    address: str | None
    has_key: bool
    adapter: Adapter | None
    enabled: bool
    in_use: bool


class ProbeOut(BaseModel):
    reachable: bool
    ready: bool
    job_types: list[str]
    error: str | None
    http_status: int | None
    found: int | None  # subscriptions plugins: how many subscriptions it lists


class SubscriptionItem(BaseModel):
    name: str
    price_cents: int
    currency: str
    every: int
    unit: Literal["day", "week", "month", "year", "once"]
    next_payment: dt.date | None
    category: str | None
    active: bool
    per_year_cents: int
    # charged / price_differs: matched to a recurring bank payment. not_charged: monthly, yet not
    # seen at the bank. not_due: a longer cycle, not expected every month. unknown: too little
    # bank history. still_charged: cancelled in the app, still charged. cancelled. once.
    status: Literal[
        "charged", "price_differs", "not_charged", "not_due", "unknown",
        "still_charged", "cancelled", "once",
    ]  # fmt: skip
    charged_name: str | None
    charged_cents: int | None


class Untracked(BaseModel):
    """A payment the bank charges every month that the subscriptions app does not list."""

    name: str
    typical_cents: int
    category_id: int | None


class Renewal(BaseModel):
    name: str
    date: dt.date
    price_cents: int
    currency: str


class SubscriptionSource(BaseModel):
    id: int
    name: str
    adapter: Adapter


class SubscriptionReport(BaseModel):
    month: str
    source: SubscriptionSource | None  # None: no subscriptions plugin in use
    error: str | None
    items: list[SubscriptionItem]
    untracked: list[Untracked]
    renewals: list[Renewal]
    renewals_cents: int
    per_year_cents: int
    other_currencies: int  # active subscriptions in another currency, left out of the totals
