<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Versioning

This page defines how the `appkettle` integration is versioned and how it
pins the `aioappkettle` library (NFR-MNT-004).

## Components and version locations

The integration and the library live in separate repositories and have
**independent** versions:

| Component | Repository | Version source | Changelog |
| --- | --- | --- | --- |
| Integration `appkettle` | this repository | `version` in `custom_components/appkettle/manifest.json` | `CHANGELOG.md` |
| Library `aioappkettle` | [OleksiyAntonov/aioappkettle](https://github.com/OleksiyAntonov/aioappkettle) | `__version__` in `src/aioappkettle/__init__.py` | the library's `CHANGELOG.md` |

The integration manifest pins the exact library version as
`aioappkettle==X.Y.Z` in `requirements`. The manifest pin, the `uv.lock`
entry and the installed PyPI version must agree. For local testing with
unreleased library changes, `make dev-bundle` uses a sibling checkout
(`AIOAPPKETTLE_LOCAL`, default `../ws.558`) without changing the lockfile or
the normal environment. Those bundles are never published.

Both versions use [Semantic Versioning](https://semver.org/) in the form
`MAJOR.MINOR.PATCH` without pre-release or development suffixes. Both started
at `0.1.0`.

## Which part to bump

| Part | Integration |
| --- | --- |
| MAJOR | Breaking change for users: removed entities or options, changed unique IDs, a config entry migration that cannot be undone |
| MINOR | New entities, buttons, options or services |
| PATCH | Bug fix, translation or documentation fix |

While the integration is below `1.0.0`, breaking changes bump MINOR instead
of MAJOR. A library release does not by itself require an integration bump;
bump the integration when its behaviour changes or when a release must ship
a new library pin. The library's bump rules are defined in its repository.

## Changelog flow

Every change to the integration or this repository (CI, documentation,
tooling) adds an entry to the *Unreleased* section of `CHANGELOG.md`.
A bump turns the current *Unreleased* entries into a section
`## [X.Y.Z] - YYYY-MM-DD` (local date) and leaves an empty *Unreleased*
section above it. Released sections are listed newest first.

## Make targets

| Target | Effect |
| --- | --- |
| `make version-show` | Print the integration version, its library pin and the installed library version |
| `make version-check` | Fail on an invalid version, a pin different from the installed library, or a changelog whose newest released section differs from the current version |
| `make version-pin` | Set the manifest pin to the installed library version |
| `make version-integration-major`, `-minor`, `-patch` | Bump the integration and release the changelog |
| `make version-bump PART=major\|minor\|patch` | Parameterised form of the bump targets |

`make version-check` is part of `make check` and CI. A bump refuses to run
when the repository is inconsistent or the *Unreleased* section is empty.
The targets only edit files: review the diff, run `make check`, then commit
and tag yourself; they never commit, tag or push.

Example release of an integration that ships a new library fix:

```console
# Publish the library first; substitute the selected version for X.Y.Z.
uv lock --upgrade-package aioappkettle==X.Y.Z
uv sync
make version-pin
make traceability
make version-integration-patch
make check
```

## Releases and tags

The [development workflow](development.md) describes branch protection,
validation and GitHub Pages setup. The integration does not publish to PyPI;
its pinned library must already be there.

1. Prepare the version and changelog in `dev`. Run `make check` and
   `uv run python scripts/traceability.py --require-verified`, then merge the
   release candidate by PR and wait for checks on `main`.
2. Fetch the GitHub remote. Verify the integration version with
   `make version-show`, then tag the checked `main` commit. The following
   assumes your GitHub remote is named `github`:

   ```bash
   git fetch github
   git tag -a vX.Y.Z -m "AppKettle X.Y.Z" github/main
   git push github vX.Y.Z
   ```

3. In **Actions → Release → Run workflow**, select **Tags → vX.Y.Z** and
   start it manually. Pushing a tag does not publish anything. The workflow
   requires the latest `vX.Y.Z` tag, on `main`, matching the manifest version.
   It checks verification and builds the site and ZIP from that commit.
   Publishing then waits for maintainer approval in the `release` environment
   (*Review deployments → Approve and deploy*). After approval it attaches
   `appkettle.zip` to the GitHub release, then deploys those docs to GitHub Pages.
   The `release` environment has the maintainer as required reviewer, allows
   only tags `v*`, and does not let administrators bypass it.
4. Confirm the GitHub release has `appkettle.zip` and the site title shows
   the same `vX.Y.Z`. If the release succeeded but Pages failed, fix the
   deployment setting and re-run the failed job; do not move the tag.
