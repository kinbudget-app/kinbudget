# Banco Atlântico Europa statement format

Observed on eight emailed PDFs (April to November 2026) and a paper scan (November 2026). No real data belongs in this file.

- **Source:** monthly PDF attached to an email from the bank. It has a text layer, no password, and A4 pages.
- **Page 1:** `Period dd/mm/yyyy - dd/mm/yyyy`, issue date, `Statement number`, currency, summary of assets.
- **Transaction pages:** headed `List of account transactions` or `Extrato de movimentos de contas à ordem`.
  Both languages can appear in one statement.
- **Columns:** date, value date, description, amount, balance. Rows are in date order, oldest first.
- **Money:** `1.234,56`. Debits start with `-`; credits have no sign.
- **Balances:** `Opening balance` comes before the first row and `Closing balance` after the last. Every row has a
  running balance, so `previous balance + amount = balance` must hold throughout.
- **`Captive movements`:** pending card holds, shown as date, value date, description and one amount. They are not
  transactions. The purchase itself appears in a later statement. The list is always last, and can continue on a new
  page under a repeated `List of account transactions` heading.
- **Page number:** `Pág. n/total`. Scans may be out of order.

## Word spacing

Words are set very close together. pdfplumber's default tolerance joins them, so the importer uses
`x_tolerance_ratio=0.15`. All 97 descriptions in the May statement then match `pdftotext -layout`.

## Description prefixes

| Prefix | Meaning |
|---|---|
| `SEPADD` | Direct debit |
| `Trf p/` | Transfer out |
| `SEPA de` | Transfer in |
| `Com.` | Bank fee |
| `Imposto` + `selo` | Stamp tax on a fee |

No label has been seen yet that clearly marks MB WAY payments or ATM withdrawals.
