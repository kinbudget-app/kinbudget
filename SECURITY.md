# Security

Kinbudget holds a household's bank statements, so security problems matter even in an early
version. Thank you for reporting them carefully.

## Reporting a problem

**Please do not open a public issue for a security problem.**

Report it privately through GitHub: open the repository's **Security** tab and choose
**Report a vulnerability**. Only the maintainers can see the report.

Please include:

- what an attacker could do, and what they need first (a login, access to the home network, …)
- the steps to reproduce it, against a fresh install with invented data
- the version, from the chart or the image tag

**Never send real bank statements, account numbers or other personal data**, yours or anyone
else's. Invented data is always enough to show the problem.

## What to expect

Kinbudget is maintained in spare time, so there are no guaranteed response times. The aim is to
confirm a report within a week, then fix it and publish a release that names the problem in the
[changelog](CHANGELOG.md). You will be credited unless you would rather not be.

## Supported versions

Only the newest release gets security fixes. Please upgrade before reporting.

## How Kinbudget is meant to be run

Kinbudget is designed for a private home network or a cluster you control, not for the open
internet. The defaults assume that:

- Every page and API route except sign-in needs a login. Session cookies are `HttpOnly` and
  `SameSite=Strict`, and sent only over HTTPS unless you set `KINBUDGET_COOKIE_SECURE=false` for a
  plain-HTTP test install.
- Repeated failed sign-ins from one address are blocked for a while.
- The container runs as a non-root user.
- Plugins may only connect to addresses on the home network, and their API keys are never sent back
  to the browser.

If you expose it beyond your own network, put it behind HTTPS and preferably a VPN or an
authenticating proxy, and keep regular backups (see [docs/restore.md](docs/restore.md)).

## No warranty

Kinbudget is free software under the [GNU AGPL-3.0](LICENSE), provided without any warranty. Check
its numbers against your bank before relying on them.
