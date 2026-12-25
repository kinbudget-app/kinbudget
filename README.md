# Kinbudget

A private, self-hosted app that shows where a household's money goes. Bank statements come in, are
checked to the cent, and become a ledger you can budget, search and chart. It runs on your own
machine or cluster and uses no paid services.

<a href="https://buymeacoffee.com/kinbudget"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy me a coffee" height="50"></a>

[Docker image](https://github.com/kinbudget-app/kinbudget/pkgs/container/kinbudget) · [Helm chart](https://github.com/kinbudget-app/kinbudget/pkgs/container/charts%2Fkinbudget) · [Changelog](CHANGELOG.md)

> [!WARNING]
> ⚠️ Kinbudget is under active development and considered an alpha version. You may encounter
> significant bugs and breaking changes. Keep backups, and feel free to
> [file an issue](https://github.com/kinbudget-app/kinbudget/issues)! ⚠️

What to know before you start:

- **PDF statements** are read for one bank's layout only. **CSV** works for any bank: you map the
  columns once and the mapping is saved. Readers for more banks are welcome.
- The app is in **English** only. Amounts are in **one currency per household**, chosen in
  Settings (euro, dollar, pound, Swiss franc, Nordic and Central European currencies, and more).
  Nothing is converted between currencies.
- Mail import and the subscriptions plugin expect a separate service on your own network. Without
  one, everything else works with manual uploads.
- The database schema may still change between versions. Upgrades migrate it for you, but read
  the [changelog](CHANGELOG.md) before upgrading.

## What it does

- **Statements, checked.** Upload a CSV from any bank, or a PDF from a supported bank. Every row
  must add up to the printed balance before it can be added. Optional: collect statements from a
  mailbox.
- **Envelope budget.** Plan money per category each month. What you do not spend carries over.
- **Transactions.** Rules classify new rows. Search, filter, edit in bulk and export to CSV.
- **Accounts.** Several bank accounts, credit cards (payments are paired, never counted twice) and cash.
- **Analytics and utilities.** Spending by category over a year, repeating payments, and how
  electricity, water and gas use and prices change. Add your own utilities, such as heating oil or
  waste collection, with bills in kWh, m³, litres or kg, or payments only.
- **Household.** Everyone gets their own login and sees the same data. Choose the household's
  currency and number format. Light and dark themes, and it works on phones.

## Screenshots

![The dashboard: spending, income and savings for the month, with six months of history](docs/screenshots/dashboard.png)

| | |
|---|---|
| ![Envelope budget with the 50/30/20 check](docs/screenshots/budget.png) | ![Transactions, classified by rules](docs/screenshots/transactions.png) |
| **Budget.** Envelopes, what is left to budget, and the 50/30/20 check. | **Transactions.** Rules classify every row; balances per account. |
| ![Analytics: income and spending by month and by category](docs/screenshots/analytics.png) | ![Utilities: an electricity bill compared with the one before](docs/screenshots/utilities.png) |
| **Analytics.** Months side by side, and spending by category. | **Utilities.** Each bill compared with the one before, per day. |

The screenshots show an invented household. To take them again:
`cd apps/web && npm run build && npx playwright test -c playwright.screenshots.config.ts`.

## Install

### Docker

You need Docker. The image is `ghcr.io/kinbudget-app/kinbudget`, tagged with each version and
`latest`. It runs on amd64 and arm64 (such as a Raspberry Pi 4 or 5).

```yaml
# compose.yaml
services:
  db:
    image: postgres:16
    environment:
      POSTGRES_USER: kinbudget
      POSTGRES_PASSWORD: change-me
      POSTGRES_DB: kinbudget
    volumes: [db:/var/lib/postgresql/data]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U kinbudget -d kinbudget"]
      interval: 3s
      retries: 20
  app:
    image: ghcr.io/kinbudget-app/kinbudget:1.0.0
    depends_on:
      db: { condition: service_healthy }
    ports: ["8010:8010"]
    environment:
      KINBUDGET_DATABASE_URL: postgresql+psycopg://kinbudget:change-me@db:5432/kinbudget
      KINBUDGET_COOKIE_SECURE: "false" # only while you serve it without HTTPS
    volumes: [documents:/data]
volumes:
  db:
  documents:
```

```bash
docker compose up -d --wait db
docker compose run --rm app python -m alembic upgrade head                 # create the tables
docker compose run --rm -it app python -m kinbudget_api.setup              # choose the first password
docker compose up -d                                                       # http://localhost:8010
```

The first login is `family`. Add the rest of the household under **Settings**.

### Kubernetes (Helm)

```bash
helm install kinbudget oci://ghcr.io/kinbudget-app/charts/kinbudget --version 1.0.0 \
  -n kinbudget --create-namespace -f my-values.yaml
kubectl -n kinbudget exec -it deploy/kinbudget -c kinbudget -- python -m kinbudget_api.setup
```

In `my-values.yaml`, set at least your host name, and your storage if the cluster has no default
storage class. Every setting is explained in
[deploy/helm/kinbudget/values.yaml](deploy/helm/kinbudget/values.yaml). The chart creates the
database password and runs the migrations itself. [docs/restore.md](docs/restore.md) covers
backups and restoring.

### From source

You need Docker (for Postgres), Node 22 and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/kinbudget-app/kinbudget.git kinbudget && cd kinbudget
scripts/setup.sh    # once: database, starting categories and the first password
scripts/start.sh    # builds and runs on http://localhost:8010
```

For a phone on your home network, run `HOST=0.0.0.0 scripts/start.sh`. Traffic is not encrypted
until you put HTTPS in front of it.

## First steps

1. Open **Documents**, choose **Upload PDF** or **Upload CSV**, and check the statement.
2. Choose **Add to transactions**. Rules classify what they can; the rest is marked *To review*.
3. On **Transactions**, give a row a category. Kinbudget offers to turn it into a rule.
4. Plan the month on **Budget**, and see how it went on **Dashboard** and **Analytics**.

## Configuration

Every setting is an environment variable starting with `KINBUDGET_`. All of them, with defaults, are
in [apps/api/src/kinbudget_api/config.py](apps/api/src/kinbudget_api/config.py). The usual ones:

| Variable | Default | What it does |
|---|---|---|
| `KINBUDGET_DATABASE_URL` | local Postgres on port 5433 | Where the data lives |
| `KINBUDGET_DATA_DIR` | `../../data` | Where uploaded PDFs and CSVs are kept |
| `KINBUDGET_COOKIE_SECURE` | `true` | Set `false` only without HTTPS |
| `KINBUDGET_USE_GMAIL_IMPORT` | `false` | Collect statements from a mailbox |
| `KINBUDGET_GMAIL_SERVICE_URL` | none | The service that reads the mailbox |

**Email import** is optional. It needs a separate mailbox-reading service, `gmail-service`, which
holds the mailbox password so Kinbudget never does. With it on, Kinbudget checks for new statements on
a schedule you set under **Settings**, and **Plugins** lets you test it or point at another service.

**Subscriptions** can come from an app that keeps them, added under **Plugins**: [Wallos](https://github.com/ellite/Wallos),
or any service that serves Kinbudget's simple JSON list ([docs/subscriptions.md](docs/subscriptions.md)).
Kinbudget compares the list with what the bank charges and shows what renews each month on **Budget**.

## Development

```
apps/api   FastAPI, SQLAlchemy, Alembic, Postgres   one router and one service per feature
apps/web   React, TanStack Query, Tailwind          one file per page, shared parts in components/ui
deploy     Dockerfile and Helm chart
docs       statement format, subscriptions, deploy and restore
```

```bash
scripts/check.sh    # lint, types, unit tests, and browser tests at desktop and phone sizes
```

The rules for money (signed integer cents, what counts as spending, how statements reconcile) are
in [CLAUDE.md](CLAUDE.md). Tests use invented data only: never commit real statements. `private/`,
`data/`, `.env` and all PDFs are ignored by git.

Every push runs the same checks on GitHub Actions. To release, push a tag such as `v0.5.0`:
the image (amd64 and arm64) and the chart are built and published to the GitHub registry.

To add an API feature, write a router in `apps/api/src/kinbudget_api/routers/` and list it in
`routers/__init__.py`. To add a screen, add a page in `apps/web/src/pages/` and a route in `main.tsx`.

## Community

Questions, ideas and bugs are welcome in the [issue tracker](https://github.com/kinbudget-app/kinbudget/issues).
Report security problems privately, as [SECURITY.md](SECURITY.md) describes.

## Licence

[GNU AGPL-3.0](LICENSE). You may use, change and share Kinbudget. If you run a changed version for
other people, for example as a hosted service, you must offer them its source code.
