# 0001. Record architecture decisions

- Status: accepted
- Date: 2026-10-28

## Context and problem statement

ClearWise is an open-source project that we want retailers to adopt and contributors to join. Both groups need to understand why the system is built the way it is. Without a record, decisions get re-argued with every new contributor, and adopters cannot judge whether the project was designed with care.

## Decision drivers

- Decisions should be versioned with the code they shape.
- Proposing and reviewing a decision should work like proposing and reviewing code.
- Rejected alternatives should be recorded, so they are not re-proposed without new arguments.

## Considered options

1. Markdown ADRs in the repository, using the MADR template
2. A GitHub wiki
3. An external documentation tool

## Decision outcome

Chosen option: "Markdown ADRs in the repository, using the MADR template".

ADRs live in `docs/adr/` as numbered Markdown files (`NNNN-short-title.md`), based on `template.md`. A new ADR arrives as a pull request with status `proposed`; merging it with status `accepted` is the decision. Open-ended debate before a decision is ready happens in GitHub Discussions, and the ADR links to it.

Accepted ADRs are not rewritten. When a decision changes, a new ADR supersedes it, and the old ADR's status line is updated to point to the new one. `docs/adr/README.md` keeps an index.

### Consequences

- Good: decisions are reviewed, versioned and shipped with every clone of the repository.
- Good: the history of changed decisions is preserved.
- Bad: small overhead per significant decision. Only decisions that are expensive to reverse or likely to be challenged need an ADR.

## More information

- MADR: https://adr.github.io/madr/
- Michael Nygard, "Documenting Architecture Decisions" (2011)
