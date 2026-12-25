---
applyTo: "**/*.md"
---
<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Documentation rules

- Requirement IDs are stable: never renumber or reuse an ID; mark obsolete
  requirements as `Rejected` or `Obsolete` instead of deleting them.
- Requirements live in `docs/requirements/`, one document per type:
  stakeholder (`STK`), functional (`FR-LIB`, `FR-INT`), user interface
  (`UI`), safety (`SR`), security (`NFR-SEC`), non-functional (`NFR-PERF`,
  `NFR-REL`, `NFR-MNT`, `NFR-CMP`, `NFR-I18N`, `NFR-DOC`), legal
  (`NFR-LEG`) and constraints. `index.md` holds scope, definitions,
  attributes and the document list; add a new type there and to its
  toctree.
- Every requirement lists ID, statement, rationale, priority, verification
  method and status, and appears in the Traceability section of its
  document.
- Stakeholder and requirement tables, including the generated matrix,
  omit Owner. Repository scope establishes integration ownership; library
  requirements are cited in a separate versioned matrix section, and their
  JSON manifest retains `owner: Library`.
- Prio values are Critical, High, Medium or Low. All SR-* requirements are
  Critical; former Must/Should/Could map to High/Medium/Low respectively.
  Rationale columns use a 100px minimum width and otherwise auto-size.
- `docs/requirements/traceability.md` and `requirements.json` are generated
  by `belaypin trace` (`make traceability`); never edit them by hand.
  Trace tables use exactly the columns Requirement, Design element,
  Verification; requirement tables start with `ID` and contain `Status`
  (and `Source` with `STK` IDs where applicable). Trace rows may use lists
  (`UI-001, UI-004`) and ranges (`NFR-SEC-001..003`). The check fails when
  a requirement is untraced, traced in another document, cites an unknown
  `STK`, a stakeholder need is not refined, or the matrix is stale.
- Diagrams live as Mermaid sources in `docs/diagrams/*.mmd` and are copied
  into `docs/design.md`; keep both in sync.
- Requirement IDs in tables stay plain text in Markdown (the traceability
  generator parses them). The Sphinx extension `docs/_ext/reqlinks.py`
  gives every row of a table whose first header is `ID` an anchor (the
  lower-case ID, for example `#fr-lib-001`) and links every ID in any
  table to that row; page links whose text is a single ID are pointed at
  the row. IDs carry the `req-id` class and must never wrap
  (`white-space: nowrap` in `docs/_static/custom.css`); targeted rows are
  highlighted.
- Library-owned IDs (`FR-LIB-*`, `NFR-PERF-002`) link to the aioappkettle
  site through `reqlinks_external` in `docs/conf.py`; local definitions
  take priority.
- Do not mention private infrastructure, hosts or credentials.
