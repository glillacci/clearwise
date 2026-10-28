# 0013. One container image, Docker Compose, and tag-based releases

- Status: accepted
- Date: 2026-10-28

## Context and problem statement

ClearWise must be easy to install for a small shop and trustworthy to run for a large retailer. Users need to know which images are tested releases and which are development builds.

## Decision drivers

- One-command install for small shops.
- The same artefact everywhere, from a laptop to Kubernetes.
- Supply-chain trust: signed, scanned, reproducible images.

## Decision outcome

**Image**

- One multi-stage Dockerfile: Node builds the frontend; a slim Python image (dependencies installed with uv) runs the API and serves the built UI.
- The same image runs as API, worker, scheduler or migration step, depending on its command. It runs as a non-root user.
- Multi-architecture builds (amd64 and arm64).

**Deployment**

- Docker Compose with Postgres, Redis, a one-off migration step, API, worker and scheduler. Postgres and Redis are optional profiles for users who bring their own (ADR-0005).
- A Helm chart for Kubernetes follows later.
- Documented hosting tiers: a VPS or Fly.io/Render for small shops; Cloud Run, Azure Container Apps or ECS for mid-size retailers; Kubernetes for large ones.

**CI and releases (GitHub Actions)**

- Every pull request: Ruff, pyright, pytest against a real Postgres, a migration drift check, a generated-client drift check, frontend build and tests, and an image build scanned with Trivy.
- Merges to `main` publish `edge` and `sha-<commit>` to GitHub Container Registry. `latest` is never published from `main`.
- Version tags publish semver tags (`1.2.0`, `1.2`) and `latest`.
- Published images are signed with Cosign and carry an SBOM and build provenance.
- Renovate keeps dependencies current, pins Actions to commit hashes, and waits 14 days before adopting new releases.

### Consequences

- Good: users on `latest` only ever get tested releases.
- Good: one artefact to build, scan and sign.
- Bad: the image contains both API and worker dependencies, so it is larger than strictly necessary for each role.
