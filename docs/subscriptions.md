# Subscriptions plugins

A subscriptions plugin is an app that keeps the household's subscriptions. Kinbudget reads its list
and sets it against the bank:

- **Analytics → Subscriptions:** each subscription with what the bank charged, and payments the bank
  takes every month that the app does not list. Payments in categories marked non-discretionary,
  such as rent and utilities, are left out of that list: they repeat, but are not subscriptions.
- **Budget → Renewing in this month:** every payment due in the month, including yearly ones.

Add one under **Plugins**, with the type **Subscriptions**, then press **Use for subscriptions**.
One subscriptions plugin is in use at a time.

## Wallos

Choose the app **Wallos**. Wallos listens on port 8282 unless you changed it. Its API key is in
Wallos under **Profile**. Prices stay in their own currency; only euro prices are added up and
compared with the bank.

## Any other app: Kinbudget's JSON list

Choose **Other app**. Kinbudget calls `GET /api/subscriptions` on the service, with the plugin's
API key (if you set one) in an `X-Api-Key` header. It must answer with:

```json
{
  "subscriptions": [
    {
      "name": "Music",
      "price": "9.99",
      "currency": "EUR",
      "every": 1,
      "unit": "month",
      "next_payment": "2026-05-01",
      "category": "Leisure",
      "active": true
    }
  ]
}
```

| Field | Required | Meaning |
|---|---|---|
| `name` | yes | Shown as is, and matched with the bank description |
| `price` | yes | One payment, as a number or text with a dot: `9.99` |
| `unit` | yes | `day`, `week`, `month`, `year`, or `once` |
| `every` | no, 1 | Renews every this many units: `every: 3, unit: month` is quarterly |
| `currency` | no, EUR | Three-letter code |
| `next_payment` | no | `YYYY-MM-DD`. Without it, no renewal dates are shown |
| `category` | no | Free text |
| `active` | no, true | `false` for a cancelled subscription |

A list that breaks these rules is not used, and Kinbudget shows which entry is wrong.

## How a subscription is matched with the bank

Kinbudget finds payments that come about once a month in the ledger (Analytics → Recurring costs).
A subscription matches one when one name contains the other, ignoring case, accents and anything
that is not a letter or digit: `Music` matches `MUSIC.COM 1234`. Then:

| Shown | Means |
|---|---|
| Charged | The bank takes it, at the listed price (within 5%) |
| Charged €x | The bank takes a different amount |
| Not seen at the bank | Monthly, but the bank has not charged it lately |
| Not monthly | A longer cycle, such as yearly: not expected every month |
| Too little bank history | Fewer than three months in the ledger |
| Cancelled, still charged | Cancelled in the app, but the bank still takes it |

## Adding an app

Write an adapter in `apps/api/src/kinbudget_api/subscriptions/`: a class with a `fetch` method that
reads the app's own format and returns `Subscription`s. Add it to `ADAPTERS` and to the `Adapter`
enum, with a migration for the enum's check constraint.
