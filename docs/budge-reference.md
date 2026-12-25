# BudgE as a reference for Kinbudget

BudgE is a third-party envelope-budgeting app ([github.com/linuxserver/budge](https://github.com/linuxserver/budge), GPL-3.0). It is a reference only: Kinbudget uses none of its code. This page maps its parts to Kinbudget so a question like "how does BudgE do X, and what is our equivalent?" has a quick answer.

Paths starting `budge/` are inside the BudgE repository. Paths starting `apps/` are in this repo.

## 1. What each app is

| | BudgE | Kinbudget |
|---|---|---|
| Goal | Plan money: assign income to envelopes, then spend from them | Understand money first (statements checked to the cent), then plan it with envelopes |
| Users | Multi-user, many budgets per user | One household, a login per member, all see the same data |
| Currency | Per-budget, any (Dinero.js) | EUR only |
| Money type | Integer minor units (via Dinero.js) | Integer cents (`*_cents`) |
| Accounts | Bank, credit card, tracking | Several banks, credit cards, one cash account |
| Stack | Express + TypeORM + SQLite, tsoa routes, React + Redux + MUI | FastAPI + SQLAlchemy + Postgres, React + TanStack Query + Tailwind |
| Import | Generic CSV with column mapping | Bank PDF (upload or mailbox) or CSV with column mapping, reconciled row by row |
| Core idea | Cached running totals updated by DB hooks | Totals computed from transactions when asked |

## 2. Data model map

| BudgE entity (`budge/backend/src/entities/`) | Kinbudget equivalent | Notes |
|---|---|---|
| `User` | `models/auth.py` | BudgE: bcrypt + 1h JWT. Kinbudget: argon2 + server-side session cookie |
| `Budget` | none (one household) | This is the "multiple budgets per user" BudgE lists as planned |
| `Account` (`Bank`, `CreditCard`, `Tracking`) | `Account` (`bank`, `cash`) in `models/ledger.py` | BudgE stores `balance/cleared/uncleared` on the row. Kinbudget derives balance in `ledger.balance()` |
| `Transaction` | `Transaction` | See field map below |
| `Payee` | `Merchant` | BudgE also uses a payee as the target of a transfer ("Transfer : Account"). Kinbudget uses `transfer_id` instead |
| `Category`, `CategoryGroup` | `Category` with `parent_id` | Two levels in both. BudgE has a separate group table, Kinbudget a self-reference. BudgE has special locked categories (see section 4) |
| `BudgetMonth`, `CategoryMonth` | none, by design | Per-month cached rows holding budgeted, activity, balance. Kinbudget computes months in `services/analytics.py` |
| none | `Rule`, `StatementImport`, `StatementLine`, `StatementHold`, `Document`, `UtilityBill`, `Transfer` | Things BudgE has no concept of |

### Transaction field map

| BudgE `Transaction` | Kinbudget `Transaction` | Difference |
|---|---|---|
| `amount` (int, signed) | `amount_cents` (BigInteger, signed, never 0) | Same sign convention: outflow negative |
| `date` (datetime) | `date` (date) | Kinbudget has no time of day |
| `memo` | `description` (bank text, immutable) + `notes` (yours) | Kinbudget keeps the bank's text separate from yours |
| `payeeId` | `merchant_id` | |
| `categoryId` | `category_id` | |
| `status`: Pending / Cleared / Reconciled | `status`: unclassified / auto / confirmed | Different meaning. BudgE's is about whether the bank has cleared it. Kinbudget's is about whether *you* have classified it |
| `transferAccountId` + `transferTransactionId` | `transfer_id` + `is_mirror` | BudgE links two rows to each other. Kinbudget links both to a `Transfer` row |
| no equivalent | `kind` (expense / income / transfer) | BudgE infers income from a category flagged `inflow` and transfer from the payee |
| no equivalent | `payment_method`, `essential`, `recurring`, `keep_separate`, `statement_line_id` | |

## 3. Feature map

BudgE's own feature list (from its README) against Kinbudget:

| BudgE feature | In Kinbudget? | Where, or what to do |
|---|---|---|
| Multi user | Yes, one household | `routers/users.py`, Settings > People in the household |
| Envelope budgeting with monthly rollover | Yes | `services/envelopes.py` (computed, nothing cached), `pages/Budget.tsx` |
| Transaction management | Yes | `routers/transactions.py`, `pages/Transactions.tsx` |
| Standard bank accounts | Yes | `bank` account, balance from latest committed statement |
| Credit card with payment handling | Yes | `services/card_payments.py` pairs the bank and card sides of a payment |
| Tracking accounts | Partly | The `cash` account is the closest thing |
| Export transactions | Yes | `/api/export/transactions.csv` in `routers/transactions.py` |
| CSV import | Yes, and PDF | `importers/csv_file.py` (column mapping, remembered per account), `importers/atlantico.py` |
| Reconcile account | Stronger | BudgE asks "is this balance right?" and writes the difference. Kinbudget checks every row (`importers/base.reconcile`) |
| Planned: Goals, Reports, Payee management, Category hiding, Mobile input | Kinbudget has Reports (analytics), merchants, a phone layout | |

## 4. Where BudgE's logic lives, and the Kinbudget counterpart

| Concern | BudgE | Kinbudget |
|---|---|---|
| Update totals when a transaction changes | `subscribers/TransactionSubscriber.ts` (547 lines): `bookkeepingOnAdd / OnUpdate / OnDelete` | Nothing to update. `ledger.totals()` sums on demand |
| Account balance | Same subscriber: `updateAccountBalanceOn*` adjusts `cleared` / `uncleared` | `ledger.balance()`: cash is opening + movements. Bank is last closing balance + later manual entries |
| Month rollover | `subscribers/CategoryMonthSubscriber.ts`, `BudgetMonthSubscriber.ts`: carry balance forward, cascade into later months | `analytics.report()` over the last 12 months. No rollover |
| Creating months on demand | `repositories/BudgetMonths.ts`, `CategoryMonths.ts` (`findOrCreate`, fills gaps month by month) | `analytics.shift()` and a list of month strings |
| Transfers between accounts | `TransactionSubscriber.createTransferTransaction`: inserts a second row with the negated amount | `ledger.sync_cash_side()`: only for bank transfers paid by `atm`, creates the cash mirror |
| Mirror stays in sync | `updateTransferTransaction`, `beforeRemove` | `sync_cash_side()` runs after every change. Mirrors are never edited directly |
| New account side effects | `AccountSubscriber`: creates a transfer payee, and for credit cards a locked "Credit Card Payments" category | `services/seed.py`: starter categories and rules (only added when their tables are empty). I did not check whether it also creates the accounts |
| New budget side effects | `BudgetSubscriber`: three months, an "Internal Category" with "To be Budgeted" (inflow), and "Starting Balance" and "Reconciliation Balance Adjustment" payees | `seed.py` for categories and rules. No equivalent of the special payees |
| Income | A category with `inflow = true` | `kind = income` |
| Spending in a month | `BudgetMonth.activity`, only for non-inflow, non-credit-card-tracking categories | `ledger.totals()`: `kind = expense` only, refunds reduce it |
| Auto-classification | None | `ledger.classify()` and `apply_rules()`. Confirmed rows are skipped |
| Duplicate protection | None | Hash on files, statement number and period, `keep_separate`, `/matches` |
| Auth | `middleware/authentication.ts`, `RootController` `/login`, `/me` | `routers/auth.py`, `services/auth.py` |
| API contract | tsoa decorators generate `routes` and `swagger.json` (served at `/docs`) | FastAPI + `schemas.py`. The OpenAPI and docs pages are switched off in `main.py` |
| Tests | `backend/test/BudgE.test.js`: 7 scenarios (rollover, income and "to be budgeted", transfers, credit card x3, delete budget) | `apps/api/tests/`, with synthetic PDFs. Playwright e2e at desktop and phone sizes |

## 5. Ideas worth borrowing, and ones to avoid

**Borrow, if wanted**

1. **CSV export of transactions.** Small and self-contained. Do it server-side on the filtered list, in cents formatted as decimals with a fixed locale, so it matches the screen.
2. **CSV import for non-bank sources** (cash spreadsheet, another account). BudgE's flow is upload, then map columns (Ignore / Amount / Inflow / Outflow / Payee / Memo / Date), then import. Keep Kinbudget's rules: parse to integer cents from a string, route through `classify()`, land as drafts, never commit unreconciled.
3. **Inflow and Outflow as separate columns.** Many banks export them that way. BudgE handles both forms.
4. **Cleared vs uncleared.** Kinbudget's `statement_holds` already holds the "uncleared" idea, which is kept out of totals.
5. **Envelope budgets, if you ever want them.** Model them as a separate table, `budget(category_id, month, planned_cents)`, and compute `planned - spent` at read time. That gives BudgE's "available" without its cached counters.

**Avoid**

1. **Cached running totals updated by hooks.** BudgE keeps `BudgetMonth` and `CategoryMonth` totals consistent through chained ORM subscribers, with module-level caches of "original values" (`TransactionCache`, `CategoryMonthCache`). One missed path and the numbers drift, and its own source carries `@TODO` notes for transfers changing type. The Kinbudget rule "totals come from the transactions" avoids this class of bug.
2. **Dummy-value tricks.** `checkCreateTransferTransaction` sets `transferTransactionId = '0'` as a flag and `createTransferTransaction` later tests for it. `sync_cash_side` is the cleaner shape.
3. **Credit cards, as a first feature.** In BudgE they account for about half of `TransactionSubscriber` (every add, update and delete has a second branch for the payment category). The plan to drop them from v1 is well supported by this code.
4. **Currency by float.** See the first issue below.

## 6. Defects seen in BudgE (do not copy)

Found while reading `budge/frontend/src/components/ImportCSV.js` and `utils/Currency.js`. Not run, only read.

1. **Float money on input.** `Currency.inputToDinero` does `parseFloat(amount).toFixed(2).replace('.', '')`. That breaks on thousands separators, European decimals (`1.234,56`), and any amount that is not already two decimals. Kinbudget parses Portuguese-format numbers from text into integer cents.
2. **Import stops after 100 rows.** In `importTransactions`, the `bulk.length >= 100` branch posts the batch and then runs `break`, which exits the loop. Rows 101 onward are dropped without an error. It looks like it should be `continue`.
3. **Sign stripping bug.** `value.replace(/[^0-9\.-]/, '')` has no `g` flag, so only the first unwanted character is removed.
4. **Reconcile writes a plug.** The reconcile popover sends a new balance (`editAccount`), and `AccountsController.ts` books the difference as a transaction to the "Reconciliation Balance Adjustment" payee, marked Reconciled. That hides an unexplained gap. Kinbudget refuses to commit instead.
5. **CORS accepts everything.** In `backend/src/app.ts` the origin callback returns allowed in every branch, and the rejection line after it is unreachable.

## 7. Suggested questions to ask against this page

- "How would BudgE's CSV import map onto our `statement_lines`, and what would a `CsvImporter` need to implement from `importers/base.py`?"
- "If I wanted envelopes, what is the smallest change to our schema, and what would the dashboard show?"
- "Walk through what BudgE does when I move a transaction to a different month, and compare with what happens in Kinbudget."
- "Which of BudgE's `TransactionSubscriber` branches would we have to replicate to add credit cards?"
- "How does BudgE keep a transfer's two sides in sync, and does `sync_cash_side` handle the same cases?"

## 8. Not covered

I did not read BudgE's `ynab/import.js`, its Docker setup, the MUI table components in detail (`AccountTable.js` is 1,283 lines), or run its tests. Ask and I will go through any of them.
