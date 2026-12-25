<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Copilot instructions for ha-appkettle

Local-only Home Assistant integration for the AppKettle Wi-Fi kettle.

## Repository layout

| Path | Content |
| --- | --- |
| `aioappkettle` (separate repository) | Device library (all network I/O), its requirements manifest, tests and PyPI release. |
| `custom_components/appkettle/` | Home Assistant integration (no direct I/O). |
| `tests/components/appkettle/`, `tests/scripts/` | Integration and tooling tests. |
| `pyproject.toml` `[tool.belaypin]` | Traceability and versioning configuration for [belaypin](https://github.com/OleksiyAntonov/belaypin) (PyPI, pinned in `pyproject.toml`). |
| `docs/requirements/` | Requirements, one document per type (overview in `index.md`). |
| `docs/design.md`, `docs/diagrams/` | Architecture and detailed design. |
| `docs/conf.py`, `docs/index.md` | Sphinx documentation site (MyST Markdown). |
| `.github/workflows/` | Callers of the belaypin reusable workflows: CI (including docs, plus the HA version matrix and library-main jobs), hassfest/HACS validation, CodeQL and release. |

## Commands

Use `uv` with Python 3.14.2+. `make check` must pass before you finish:

- `make setup` — install the locked PyPI dependencies with uv and Python 3.14
- `make ci-deps` — install hash-checked dependencies from `uv.lock`, requiring
  the exact library pin in `manifest.json`. CI and releases MUST use the
  published PyPI artifact; only `test-library-main` may override it, in its
  own non-blocking job. Workflows set `UV_NO_SYNC=1`.
- `make lint` / `make format` — ruff
- `make spell` — cspell on every tracked text file
- `make typecheck` — strict mypy
- `make reuse` — SPDX/REUSE compliance
- `make test` — pytest with coverage (minimum 95 %)
- `make build` — `dist/appkettle.zip` for HACS releases
- `make docs` — Sphinx site with warnings as errors; `make docs-serve`
  previews it
- `make dev-bundle` — test-only `dist/appkettle-dev.zip` with the library
  embedded (relative imports, empty `requirements`, version `<version>+dev`)
  for manual installation with an unreleased library; built locally only,
  never in CI and never released. The checkout defaults to `../ws.558` and
  can be overridden with `AIOAPPKETTLE_LOCAL`; do not store a path source in
  `pyproject.toml` or `uv.lock`. The source `manifest.json` keeps its
  published pin; the bundle excludes the library's `requirements.json`.
- `make version-show` / `make version-check` — show or check the integration
  version and its library pin (the check is part of `make check` and CI)
- `make version-pin` — set the manifest pin to the installed library version
- `make version-integration-major|minor|patch` (or
  `make version-bump PART=…`) — bump the integration version and release the
  changelog's Unreleased section

## Mandatory rules

1. **Library boundary.** All protocol and socket code lives in
   `aioappkettle`. The integration only calls the library, as Home Assistant
   Core requires for future inclusion.
2. **Home Assistant conventions.** Follow the current developer
   documentation: config flow only (no YAML), `entry.runtime_data`,
   `DataUpdateCoordinator`, `has_entity_name`, translation keys, entity
   descriptions, `PARALLEL_UPDATES`, unique IDs from the IMEI, diagnostics
   with redaction. Config-flow schemas use `probatio`, not voluptuous.
   Keep `quality_scale.yaml` statuses true to the code.
3. **Translations.** Edit `strings.json`; keep `translations/en.json` equal
   to it (with common keys resolved) and update `translations/de.json`.
   Config-flow descriptions use description placeholders for link URLs.
4. **Requirements traceability.** Reference requirement IDs (for example
   `SR-003`) in docstrings and tests. When behaviour changes, update
   the matching document in `docs/requirements/` (including its
   Traceability section) and `docs/design.md` in the same change.
   Stakeholder need and requirement tables omit Owner; repository scope
   establishes integration ownership. System-level needs and requirements
   stay integration-owned even when they constrain library implementation.
   Library requirements (`FR-LIB-*`, `NFR-PERF-002`) are defined only in the
   library repository and shipped as `aioappkettle/requirements.json`
   (schema 1, owner `Library`, sources citing existing `STK` IDs); never
   redefine them here. `belaypin trace` reads that manifest from
   the installed library (or `--manifest aioappkettle=PATH`), fails on invalid
   manifests, locally defined library IDs, unknown requirement references and
   unrefined needs, and lists the library requirements with the library
   version in a final matrix section. Trace rows citing library tests use
   the form ``aioappkettle `tests/…::…` ``.
   `docs/requirements/traceability.md` is generated: never edit it; run
   `make traceability` and commit the result (`make check` fails on drift).
   The same command writes `docs/requirements/requirements.json` (package
   `ha-appkettle`, owner `Integration`, with stakeholder needs), which the
   library and companion repositories import as pinned snapshots; never
   edit it by hand.
   Release MUST also run `--require-verified`: every integration and pinned
   library requirement MUST be exactly `Verified`, with evidence reviewed
   before tagging. Keep verification and stale-output checks read-only.
   New and changed requirements follow `docs/requirements/writing.md`
   (ISO/IEC/IEEE 29148 quality checklist, EARS sentence templates); do not
   reformat unchanged requirements.
5. **Safety (see SR-*).**
   - Never boil or start heating without an explicit user action.
   - Never retry non-idempotent commands automatically; stop is always
     permitted.
   - Never send bytes for an unverified protocol layer; raise
     `AppKettleNotSupportedError` instead.
   - Never send commands to a real kettle without explicit user approval.
     Tests use mocks or the loopback test server only.
6. **Licensing.** Every file carries the SPDX header naming
   Oleksiy Antonov and `Apache-2.0` (Markdown: HTML comment; JSON: via
   `REUSE.toml`). Never copy code from unlicensed or GPL projects;
   re-implement protocol facts and note their source in `docs/design.md`.
   New runtime dependencies must have an OSI license compatible with
   Apache-2.0 and be recorded in the design document.
7. **Privacy.** Never commit real IMEIs, IP addresses or captures; use
   documentation ranges such as `192.0.2.0/24`.
8. **Git.** Never commit, tag or push autonomously. Branch flow is
   `main` ← `dev` ← feature branches. The persistent `dev` branch MUST be
   protected by the active `protect_dev` ruleset (rule `deletion`, target
   `refs/heads/dev`, no bypass actors) so automatic head-branch deletion
   after a `dev` → `main` merge never removes it; feature branches may be
   deleted automatically. Dependabot update PRs MUST target `dev`, preserving
   the same review and promotion flow.
9. **Lint rules.** When adding or changing a lint/CI rule, update this file
   in the same change with the resulting permanent requirement.
   All stakeholder/requirement source tables and generated matrix tables
   MUST omit Owner. Traceability rejects obsolete Owner columns while
   retaining ID, source and manifest ownership validation. Library
   requirements remain in a separate versioned matrix section and their
   JSON manifest MUST retain `owner: Library`.
   Code scanning MUST use only the CodeQL advanced setup in
   `.github/workflows/codeql.yml`, analysing `python` and `actions` with the
   `default` query suite on pull requests to `main`, pushes to `main`, a
   weekly schedule and manual dispatch, uploading category
   `/language:<language>`. Keep repository default setup disabled; never
   enable both.
10. **Changelog.** Until the first release is published, keep *Unreleased*
    in `CHANGELOG.md` empty and add no entries. Afterwards, add user-visible
    integration and repository changes under *Unreleased*; library changes
    belong to the library repository's changelog.
11. **Documentation site.** Write documentation in MyST Markdown, not RST. The
    library API reference lives in the library repository. `make docs` must
    build without warnings; fix broken links and anchors instead of suppressing
    them. Keep `README.md` compact with direct links to the site; detailed
    usage belongs in `docs/user-guide.md`. New pages must be added to a
    toctree in `docs/index.md`. PRs and `main` builds never deploy the site.
12. **Push lifecycle.** Use one persistent TCP session for integration status
    and commands, not reachability probes or periodic status polling. The
    enabled diagnostic `Connected` binary sensor measures fresh session
    connectivity, not whether the kettle is on its base. Keep it available
    and off when disconnected, including offline startup. Release all resources
    on unload; reconnect with bounded backoff without repeating commands.
13. **Identity.** The host may be an IPv4 address or DNS name, stored
    unresolved and changeable via Reconfigure; the IMEI is immutable. Verify
    the IMEI reported in the kettle's TCP frames (not UDP discovery, which is
    limited to one broadcast domain) before sending any Across request, and
    never control a device that reports another IMEI or none (SR-013).
14. **Versioning (NFR-MNT-004).** The integration (`version` in
    `manifest.json`) has its own `MAJOR.MINOR.PATCH` version without
    suffixes, independent of the library; the manifest pins exactly
    `aioappkettle==<installed library version>`. Never edit the version, pin
    or release sections by hand: use the `make version-*` targets, which
    refuse an empty Unreleased section and never commit or tag.
    `make version-check` fails when the version is invalid, the pin differs
    from the installed library or the newest released changelog section
    differs from the current version. Dispatch `release.yml` manually from
    the latest `v<integration version>` tag on `main`. It builds the ZIP and
    versioned site from the same commit, publishes `appkettle.zip` to GitHub,
    then deploys Pages. The library is released from its own repository
    (see `docs/versioning.md`).
