# 0010. React frontend with a client generated from the OpenAPI schema

- Status: accepted
- Date: 2026-10-28

## Context and problem statement

ClearWise needs a browser UI with two very different experiences: a fast, mobile-first store screen used at the shelf on weak connections, and a desktop-first central review UI with dashboards, data grids and charts. The backend team works in Python.

## Decision drivers

- Polished, responsive UX that encourages adoption.
- Strong ecosystem for grids, charts and forms.
- API changes must not silently break the UI.
- Easy to attract frontend contributors.

## Considered options

1. React, TypeScript and Vite, with a generated API client
2. Python UI frameworks (Streamlit, Dash, NiceGUI, Reflex)
3. Server-rendered HTMX with Jinja templates

## Decision outcome

Chosen option: "React, TypeScript and Vite, with a generated API client".

- TanStack Query for server state, polling the central views every 10 to 30 seconds.
- A TypeScript client generated from FastAPI's OpenAPI schema (e.g. hey-api or orval). Pydantic models are the single source of truth, and CI fails if the generated client is out of date.
- One app with role-based routes for store and central users, and route-level code splitting so store screens do not download grid and chart libraries.
- Installable as a PWA. Offline support is deferred.
- Built into static files and served by the API (ADR-0013).

### Consequences

- Good: deep ecosystem for grids and charts; API drift caught at compile time.
- Bad: a second language and toolchain in the repository.

## Pros and cons of the options

### Python UI frameworks

- Good: one language; fast for prototypes.
- Bad: weak at multi-user state, fine-grained interactivity and polished mobile UX.

### HTMX with Jinja

- Good: minimal JavaScript.
- Bad: complex grids, charts and offline-capable store screens fight the approach.
