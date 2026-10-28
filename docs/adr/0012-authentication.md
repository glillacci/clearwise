# 0012. Built-in accounts by default, OIDC for larger retailers

- Status: proposed
- Date: 2026-10-28

## Context and problem statement

Store colleagues must see only their own store; central reviewers see all stores, read-only; administrators manage configuration and the catalog. Small shops often share one tablet per store, and setup must stay simple. Larger retailers will want to use their own identity provider.

The earlier proposal was OIDC from the start, with Keycloak as the self-hosted default. Keycloak is a substantial extra service to deploy and configure before anyone can log in, which conflicts with a quick start for small shops.

## Decision drivers

- A small shop should be running in minutes.
- Shared store devices need fast colleague identification.
- Large retailers need single sign-on with their own identity provider.
- Role-based access from the start, not retrofitted.

## Considered options

1. Built-in accounts by default, with OIDC as an option
2. OIDC only, with Keycloak as the self-hosted default

## Decision outcome

Proposed option: "Built-in accounts by default, with OIDC as an option".

- **Built-in accounts** for administrators and central reviewers.
- **Store device login:** a device is signed in to a store, and colleagues identify themselves with a quick picker and PIN.
- **OIDC** can be switched on to use the retailer's identity provider (Entra ID, Okta, Google, Keycloak, ...), mapping their groups to ClearWise roles.
- Roles: `store_colleague` (own store), `central_reviewer` (all stores, read-only), `admin`.
- The application refuses to start if development authentication is enabled in production.

### Consequences

- Good: no extra service for small shops; enterprise SSO for those who need it.
- Bad: ClearWise owns password and PIN storage for the built-in path (hashing, rate limiting, lockout), which needs care.

## More information

Status is proposed until confirmed.
