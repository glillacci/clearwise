# Security policy

## Reporting a vulnerability

Please don't open a public issue. Report it privately with
[Report a vulnerability](https://github.com/glillacci/clearwise/security/advisories/new) on the
repository's Security tab. Include what you found, how to reproduce it, and what someone could do
with it.

## Supported versions

There is no release yet, so fixes land on `main`. Once there are releases, only the latest minor
version is maintained ([ADR-0015](docs/adr/0015-trunk-based-development-with-release-branches.md)).

## Known limits

ClearWise doesn't have real logins yet. With `CLEARWISE_DEV_AUTH=true`, the default, anyone who can
reach the app can act as any user, including an administrator. This is a known gap
([ADR-0012](docs/adr/0012-authentication.md)), so don't put real data in a ClearWise instance that
others can reach.

The hosted demo at <https://app.clearwise.tech> is open to everyone on purpose. It holds only
simulated data and resets regularly.
