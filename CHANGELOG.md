# Changelog

What changed in each release. Versions follow [semantic versioning](https://semver.org/). When a
release changes the database schema, upgrading migrates it for you: take a backup first (see
[docs/restore.md](docs/restore.md)). Releases before 1.0.0 were not published.

## 1.0.0

First public release.

### Added

- **Custom utilities.** Add your own utilities next to electricity, water and gas, such as heating
  oil, bottled gas or waste collection. Each one shows the payments in its own spending category,
  a new one under Utilities or one you choose. Give it a unit (kWh, m³, L or kg) to add bills and
  compare use and price from bill to bill, or leave it without one for payments only.
- **The household's currency.** Choose it in Settings, with how amounts are written (1,234.56,
  1.234,56, 1 234,56 or 1'234.56). Currencies with cents are offered: EUR, USD, GBP, CHF, PLN, SEK,
  NOK, DKK, CZK, HUF, RON, CAD, AUD, NZD and BRL. Changing it relabels amounts; nothing is
  converted. A CSV whose amounts are marked with another currency is refused, and so is a PDF
  from a bank in another currency. Subscriptions are compared and added up in the household's
  currency.
- **A security policy, [SECURITY.md](SECURITY.md),** and this changelog.

### Changed

- The README says what to expect from an early version, and which statements can be read.

### Database

- Migration `0014` adds the custom utilities table, and lets bills be measured in litres or
  kilograms.
- Migration `0015` adds the household's currency and number format to the settings.

## 0.6.0

### Added

- **Subscriptions plugins.** Connect a subscriptions tracker: [Wallos](https://github.com/ellite/Wallos),
  or any service that serves Kinbudget's simple JSON list ([docs/subscriptions.md](docs/subscriptions.md)).
  Analytics compares each subscription with the bank: charged, price differs, not charged or
  cancelled but still charged. It also lists repeating payments that no subscription covers. The
  budget shows renewals due this month.

### Database

- Migration `0013` adds the subscriptions plugin type.

## 0.5.0

### Added

- **Budget insights.** Plan a month from the average of the last three, see the household's typical
  income, and check spending against the 50/30/20 split.
- **Subscription creep and surprise expenses** in Analytics: payments that started recently or cost
  more than before, and large one-off expenses.

### Changed

- Renamed to **Kinbudget**, with a new logo.
- Moving forward in months stops at the newest data, so charts no longer fill with empty months.

## 0.4.0

### Added

- **Household members.** Each person has their own login and sees the same data.

## 0.3.0

### Added

- **Credit cards.** Card accounts, with the two sides of a card payment paired so it is never
  counted twice.

## 0.2.0

### Added

- **Several bank accounts.**
- **CSV import** with a saved column mapping per account, and **CSV export**.
- **Plugins**, such as a mail service that collects statements from a mailbox, reachable in the
  cluster or at an address on the home network.

## 0.1.0

### Added

- Statements checked to the cent and turned into a ledger, with rules, categories, an envelope
  budget, analytics and utility bills.
