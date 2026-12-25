# Kinbudget

Self-hosted household finance app. [README.md](README.md) says what it does; [docs/](docs/) holds the details.

## Privacy
- `private/` holds real bank statements. Do not open its files. Use `tools/check_statement.py`, which prints only
  counts and pass/fail. The same applies to PDFs and databases in the `gmail-gateway` project.
- Never put real names, merchants from real statements, account numbers or amounts in code, tests, docs or commits.
  Tests build PDFs with invented data (`apps/api/tests/pdfs.py`).

## Rules for the numbers
- Money is signed integer cents. Never floats.
- Only `kind = expense` counts as spending. Refunds are positive expenses. Transfers never count.
- A statement that does not reconcile row by row cannot be committed.
- Statement lines are never edited. Rules never overwrite a `confirmed` transaction.
- A transfer paid by `atm` has a mirror entry in the cash account (`services/ledger.py`).

## Commands
- `scripts/setup.sh`: first run, or change the password
- `scripts/start.sh`: build and run on http://localhost:8010
- `scripts/check.sh`: lint, types and all tests, including the browser at desktop and phone sizes
- `tools/check_mailbox.py`: import every real statement into a temporary database; prints only counts
- Schema changes go through Alembic migrations in `apps/api/migrations`.
