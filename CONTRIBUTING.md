<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Contributing

Participation in this project is governed by the
[Code of Conduct](CODE_OF_CONDUCT.md). Accessibility barriers are bugs; see
[ACCESSIBILITY.md](ACCESSIBILITY.md) for how to report them.

## Setup

Requires [uv](https://docs.astral.sh/uv/), Python 3.14.2 or newer and
[Node.js](https://nodejs.org/) (for markdownlint via `npx`). `make setup`
installs the locked dependencies from PyPI, including the version of
`aioappkettle` pinned in the integration manifest. CI and Release check the
same lockfile and install the same pin. Only the non-blocking
`test-library-main` job tests the library's current `main`.

```bash
make setup   # uv sync --python 3.14
make check   # ruff, markdownlint, mypy, reuse, pytest with coverage, docs
make docs-serve  # documentation preview at http://127.0.0.1:8000
```

Run `make help` for all targets.

## Development bundle

Home Assistant installs the pinned `aioappkettle` from PyPI, so a plain copy
of `custom_components/appkettle` can only test a published library version.
To test the integration with an unreleased library on a real Home Assistant,
run `make dev-bundle` locally (with the library checked out at `../ws.558`).
It writes `dist/appkettle-dev.zip`: a copy of the integration with the
library embedded, no `requirements` and the version `<version>+dev` (for
example `0.1.0+dev`), so Home Assistant shows it apart from a release. Unpack
it into the Home Assistant `config/` folder (it contains
`custom_components/appkettle/`), replacing any previous copy, and restart
Home Assistant. CI never builds this bundle; never publish it as a release.

## Rules

- **License:** contributions are accepted under Apache-2.0 (inbound =
  outbound). Every new file needs the SPDX header (see existing files);
  JSON files are covered by `REUSE.toml`. `make reuse` must pass.
- **Clean room:** never copy code from projects without a license or with an
  incompatible license (for example GPL). Protocol facts may be
  re-implemented. Name the source of each protocol fact in `docs/design.md`.
- **Traceability:** reference requirement IDs from
  [docs/requirements/](docs/requirements/index.md) in code docstrings and
  tests where they implement or verify a requirement. Add a new requirement
  to the document of its type and update that document's Traceability
  section when you add or change a requirement. Library requirements
  (`FR-LIB`, `NFR-PERF-002`) are changed in the library repository; here they
  are only cited by ID. Then run
  `make traceability` to regenerate the
  [traceability matrix](docs/requirements/traceability.md) and the exported
  requirements manifest; never edit them by hand. `make check` and CI fail
  when they are stale.
- **Home Assistant rules:** follow the Home Assistant developer documentation
  and keep `custom_components/appkettle/quality_scale.yaml` accurate.
- **Safety:** read the safety requirements (SR-*) first. Never send commands
  to a real kettle from automated tests.
- **Documentation:** the site in `docs/` is built with Sphinx and MyST
  Markdown. Keep the README compact and edit the detailed instructions in
  [the user guide](docs/user-guide.md). See the
  [development workflow](docs/development.md) for branch protection and releases.
- **Changelog:** keep *Unreleased* in `CHANGELOG.md` empty until the first
  release is published; afterwards add an entry there for each change.
  Library changes go to the library repository's changelog.
- **Versions:** bump only with the `make version-*` targets; see
  [docs/versioning.md](docs/versioning.md).

## Commit messages

Use short imperative subjects, for example `Add boil command`.
