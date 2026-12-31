# 0015. Trunk-based development on `main`, with a release branch per minor version

- Status: accepted
- Date: 2026-11-09

## Context and problem statement

Until now, feature branches merged into a `dev` branch, and a pull request from `dev` into `main` released the gathered changes. ADR-0013 publishes `edge` from `main` and versioned images from tags, but it doesn't say where tags are cut or how a fix reaches a release that has already shipped.

The `dev` branch adds a second integration branch and a periodic `dev` → `main` merge without giving us a way to maintain releases. Once retailers run tagged versions, they need patch releases (`1.2.1`) that carry fixes without also picking up whatever has landed on `main` since.

This ADR supersedes the "CI and releases" part of ADR-0013 where the two disagree: `edge` from `main`, tags, and `latest`. The rest of ADR-0013 stands.

## Decision drivers

- One integration branch, so every merged change is tested together right away.
- Patch releases that carry only fixes.
- Little process for a small team: no long-lived branch to keep in sync with `main`.
- Users on `latest` only ever get the newest tested release (ADR-0013).

## Considered options

1. Keep `dev` as the integration branch, with `main` as the release branch.
2. Trunk-based: feature branches merge into `main`, with a release branch per minor version.
3. Trunk-based with tags cut straight on `main` and no release branches.

## Decision outcome

Chosen option: "Trunk-based: feature branches merge into `main`, with a release branch per minor version", because it keeps one integration branch and still allows patch releases.

**Branches**

- `main` is the only integration branch. Feature branches are cut from `main` and merged back by pull request once CI passes. No approval is required. Merges publish `edge` and `sha-<commit>`, as before.
- When `main` is ready for a new minor version, a maintainer cuts `release/<major>.<minor>` (for example `release/1.2`) from it. Only the release branch of the latest minor version is maintained. Once `release/1.3` is cut, `release/1.2` gets no more fixes.
- Fixes go to `main` first. They reach the release branch by cherry-pick (`git cherry-pick -x`) in a pull request into that branch, which needs a code owner's approval. Nothing lands on a release branch that isn't already on `main`, except a change that only makes sense there (for example a fix to code that `main` has since removed).
- The `dev` branch is deleted.

**Tags and images**

- Versions are annotated tags `v<major>.<minor>.<patch>` on a release branch: `v1.2.0` when the branch is cut, then `v1.2.1` and so on. CI refuses to publish a version tag that isn't on a `release/*` branch.
- A version tag publishes `<major>.<minor>.<patch>` and `<major>.<minor>`. It publishes `latest` only if it is the highest stable version tag, so a late tag on an older release line never moves `latest` backwards. Pre-release tags (`v1.3.0-rc.1`) never publish `latest`.
- Renovate opens its pull requests against `main`. Dependency fixes that a release needs (for example a security fix) are cherry-picked like any other fix.

### Consequences

- Good: one integration branch and no `dev` → `main` sync merges.
- Good: patch releases carry only the fixes chosen for them.
- Good: approval is required where it matters, on what is released, rather than on every change.
- Bad: every fix to a release needs a second pull request (the cherry-pick). Supporting only the latest minor version keeps this to one release branch.
- Bad: `main` is always the newest code, so contributors must keep it releasable. Unfinished features stay on their branch or behind a setting.

## Pros and cons of the options

### Keep `dev` as the integration branch

- Good: `main` only moves when a release is made.
- Bad: two long-lived branches to keep in sync, and every change is merged twice.
- Bad: still no way to patch a release without shipping everything on `dev`.

### Trunk-based with a release branch per minor version

- Good: patch releases are possible without pulling in new features.
- Bad: a second pull request for each fix to a release.

### Trunk-based with tags straight on `main`

- Good: the least process.
- Bad: a patch release would include everything merged since the last release, or need a branch created after the fact.

## More information

- ADR-0013: packaging and releases (partly superseded by this ADR).
- `.github/rulesets/`: `main.json`, `release.json` and `release-tags.json` encode these rules. They are not enforced while the repository is private (rulesets need GitHub Pro).
