export type AccountType = "bank" | "cash" | "credit";
export type Kind = "expense" | "income" | "transfer";
export type Status = "unclassified" | "auto" | "confirmed";
export type PaymentMethod =
  | "debit_card"
  | "mb_way"
  | "direct_debit"
  | "bank_transfer"
  | "atm"
  | "cash";
export type MatchType = "contains" | "starts_with" | "exact";

export const KINDS: Kind[] = ["expense", "income", "transfer"];
export const STATUSES: Status[] = ["unclassified", "auto", "confirmed"];
export const PAYMENT_METHODS: PaymentMethod[] = [
  "debit_card",
  "mb_way",
  "direct_debit",
  "bank_transfer",
  "atm",
  "cash",
];
export const MATCH_TYPES: MatchType[] = ["contains", "starts_with", "exact"];

export interface Account {
  id: number;
  type: AccountType;
  name: string;
  opening_cents: number;
  balance_cents: number | null;
  /** balance = base + movements. */
  base_cents: number | null;
  movements_cents: number;
}

export interface Category {
  id: number;
  name: string;
  parent_id: number | null;
  non_discretionary: boolean;
  is_income: boolean;
}

export interface Transaction {
  id: number;
  account_id: number;
  account: AccountType;
  date: string;
  amount_cents: number;
  description: string;
  kind: Kind;
  status: Status;
  payment_method: PaymentMethod | null;
  merchant: string | null;
  category_id: number | null;
  non_discretionary: boolean;
  recurring: boolean;
  notes: string;
  is_imported: boolean;
  is_mirror: boolean;
  card_payment: boolean;
}

export interface TransactionPage {
  items: Transaction[];
  total: number;
  spending_cents: number;
  income_cents: number;
}

export interface Rule {
  id: number;
  priority: number;
  match_type: MatchType;
  pattern: string;
  kind: Kind | null;
  payment_method: PaymentMethod | null;
  merchant: string | null;
  category_id: number | null;
}

export interface RulePreview {
  matching: number;
  confirmed: number;
  examples: string[];
}

export interface Statement {
  id: number;
  account_id: number;
  status: "draft" | "committed" | "reverted";
  number: string | null;
  period_start: string | null;
  period_end: string | null;
  opening_cents: number | null;
  closing_cents: number | null;
  problems: string[];
  source: "upload" | "email";
  line_count: number;
}

export interface StatementDetail extends Statement {
  lines: {
    page: number;
    row: number;
    booking_date: string;
    description: string;
    amount_cents: number;
    balance_cents: number;
  }[];
  holds: {
    booking_date: string;
    value_date: string;
    description: string;
    amount_cents: number;
  }[];
  warnings: string[];
  confirmed_count: number;
}

export interface StatementList {
  items: Statement[];
  missing: { account_id: number; start: string; end: string }[];
}

export interface CardPaymentSuggestion {
  payment: Transaction;
  candidates: Transaction[];
}

export interface Match {
  manual: Transaction;
  candidates: Transaction[];
}

export interface MailStatus {
  enabled: boolean;
  configured: boolean;
  checked_at: string | null;
  succeeded_at: string | null;
  error: string | null;
  source: "feed" | "jobs" | null;
  messages: {
    id: number;
    received_at: string | null;
    status: "pending" | "imported" | "duplicate" | "rejected" | "failed";
    detail: string | null;
  }[];
}

export interface MonthTotals {
  month: string;
  spending_cents: number;
  income_cents: number;
}

export interface CategorySpend {
  id: number | null;
  name: string | null;
  cents: number;
  previous_cents: number | null;
  trend_cents: number[];
}

export interface Analytics {
  month: string;
  /** The month of the newest transaction. Pages showing what happened go no further. */
  latest_month: string | null;
  previous: string | null;
  months: MonthTotals[];
  categories: CategorySpend[];
  recurring: {
    name: string;
    category_id: number | null;
    typical_cents: number;
    latest_cents: number;
    previous_cents: number | null;
    months_seen: number;
    first_month: string;
    last_date: string;
    marked: boolean;
    /** Subscription creep: started recently, or costs more than it used to. */
    change: "new" | "up" | null;
  }[];
  /** Large one-off expenses this month. typical_cents is null for a category's first expense. */
  surprises: { id: number; date: string; name: string; category_id: number | null; cents: number; typical_cents: number | null }[];
}

export const UTILITIES = ["electricity", "water", "gas"] as const;
export type Utility = (typeof UTILITIES)[number];
export const UNITS = ["kwh", "m3", "l", "kg"] as const;
export type Unit = (typeof UNITS)[number];

/** A utility the household added. Without a unit it shows payments only, with no bills. */
export interface CustomUtility {
  id: number;
  name: string;
  category_id: number;
  unit: Unit | null;
  bills: number;
}

export interface BillFields {
  /** One of the two: a built-in utility or a custom one. */
  utility: Utility | null;
  custom_utility_id: number | null;
  provider: string;
  period_start: string;
  period_end: string;
  consumption_milli: number;
  unit: Unit;
  total_cents: number;
  energy_cents: number | null;
  fixed_cents: number | null;
  tax_cents: number | null;
  estimated: boolean;
  notes: string;
}

/** Percentages are in tenths: 294 is +29.4%. */
export interface BillChange {
  previous_start: string;
  previous_end: string;
  previous_estimated: boolean;
  cost: number | null;
  consumption: number | null;
  unit_price: number | null;
  cost_per_day: number | null;
  consumption_per_day: number | null;
  consumption_effect_cents: number | null;
  price_effect_cents: number | null;
}

export interface Bill extends BillFields {
  id: number;
  has_file: boolean;
  days: number;
  cost_per_day_cents: number;
  consumption_per_day_milli: number;
  unit_price_millicents: number | null;
  change: BillChange | null;
}

export interface EnvelopeRow {
  category_id: number;
  name: string;
  non_discretionary: boolean;
  carried_cents: number;
  planned_cents: number;
  /** Spending is negative and a refund is positive. */
  activity_cents: number;
  available_cents: number;
}

export interface EnvelopeGroup {
  id: number;
  name: string;
  non_discretionary: boolean;
  carried_cents: number;
  planned_cents: number;
  activity_cents: number;
  available_cents: number;
  rows: EnvelopeRow[];
}

export interface EnvelopeReport {
  month: string;
  started: string;
  income_cents: number;
  /** Median income of the earlier months that had any: a guide when pay varies. */
  typical_income_cents: number;
  planned_cents: number;
  activity_cents: number;
  overspent_cents: number;
  to_assign_cents: number;
  uncategorised_cents: number;
  non_discretionary: { planned_cents: number; activity_cents: number };
  discretionary: { planned_cents: number; activity_cents: number };
  groups: EnvelopeGroup[];
}

export interface Plugin {
  id: number | null; // null for the built-in plugin set by the deployment
  builtin: boolean;
  name: string;
  description: string;
  kind: "mail" | "subscriptions" | "other";
  /** Subscriptions plugins only: which app it is. */
  adapter: "wallos" | "json" | null;
  connection: "cluster" | "address";
  scheme: "http" | "https";
  host: string | null;
  namespace: string | null;
  service: string | null;
  port: number | null;
  health_path: string | null;
  address: string | null;
  has_key: boolean;
  enabled: boolean;
  in_use: boolean;
}

export interface PluginProbe {
  reachable: boolean;
  ready: boolean;
  job_types: string[];
  error: string | null;
  http_status: number | null;
  /** Subscriptions plugins: how many subscriptions it lists. */
  found: number | null;
}

export interface Member {
  id: number;
  username: string;
  created_at: string;
  signed_in: boolean;
}

/** The household's currency and number format. Amounts are relabelled, never converted. */
export interface MoneySettings {
  currency: string;
  number_locale: string;
  currencies: string[];
  number_locales: string[];
  has_transactions: boolean;
}

export interface SyncSettings {
  interval_minutes: number;
  default_minutes: number;
  minimum: number;
  maximum: number;
}

export interface CsvMapping {
  delimiter: "," | ";" | "\t" | "|";
  has_header: boolean;
  date: number;
  value_date: number | null;
  description: number[];
  amounts: "amount" | "split";
  amount: number | null;
  debit: number | null;
  credit: number | null;
  balance: number | null;
  date_format: string;
  decimal: "," | ".";
  negate: boolean;
}

export interface CsvPreview {
  delimiter: string;
  columns: string[];
  rows: string[][];
  row_count: number;
  guess: CsvMapping | null;
}

export type SubscriptionStatus =
  | "charged"
  | "price_differs"
  | "not_charged"
  | "not_due"
  | "unknown"
  | "still_charged"
  | "cancelled"
  | "once";

/** The subscriptions plugin's list, set against what the bank charged. source is null without one. */
export interface SubscriptionReport {
  month: string;
  source: { id: number; name: string; adapter: "wallos" | "json" } | null;
  error: string | null;
  items: {
    name: string;
    price_cents: number;
    currency: string;
    every: number;
    unit: "day" | "week" | "month" | "year" | "once";
    next_payment: string | null;
    category: string | null;
    active: boolean;
    per_year_cents: number;
    status: SubscriptionStatus;
    charged_name: string | null;
    charged_cents: number | null;
  }[];
  untracked: { name: string; typical_cents: number; category_id: number | null }[];
  renewals: { name: string; date: string; price_cents: number; currency: string }[];
  renewals_cents: number;
  per_year_cents: number;
  other_currencies: number;
}
