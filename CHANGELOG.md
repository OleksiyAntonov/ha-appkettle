<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Changelog

All notable changes to the `appkettle` Home Assistant integration and the
repository are documented here. Library changes are in the
[`aioappkettle` changelog](https://github.com/OleksiyAntonov/aioappkettle/blob/main/CHANGELOG.md).
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and both components use independent
[Semantic Versions](https://semver.org/); see
[Versioning](docs/versioning.md).

## [Unreleased]

## [0.3.1] - 2026-12-27

### Fixed

- Require `aioappkettle` 0.4.3 (with the 0.4.2 fixes): a late status reply
  no longer stops the silence probe for the rest of the session, and opening
  a persistent session has its own 20-second handshake timeout.

### Changed

- Build and release with belaypin 0.4.0; `make audit` checks the Makefile
  targets and the GitHub repository settings read-only.
- The Makefile follows the belaypin target names and order:
  `make version-major`, `version-minor` and `version-patch` replace the
  `version-integration-*` targets.

## [0.3.0] - 2026-12-25

### Added

- `make traceability` exports the stakeholder needs and requirements as
  `docs/requirements/requirements.json`, so the library and companion
  repositories can verify their citations.

### Changed

- Requirements traceability and versioning use
  [belaypin](https://github.com/OleksiyAntonov/belaypin) 0.1.2 from PyPI
  instead of repository scripts; the `make` targets are unchanged.

## [0.2.1] - 2026-12-21

### Fixed

- Require `aioappkettle` 0.4.1: an overlong kettle status frame no longer
  marks the kettle as removed from its base after a reconnect.

### Changed

- CI tests older Home Assistant releases under each release's own package
  constraints, so newer transitive dependencies cannot break the matrix.

## [0.2.0] - 2026-12-19

### Added

- Boil water limit: **Configure → Measure boil water limit** records the
  kettle's settled reading with the largest safe amount of water (separate
  from the calibration, own reset, works without a calibration). Switch
  **Max safe water level for boil enabled** (on by default), diagnostic sensor
  **Boil water limit** and binary sensor **Water above boil limit**. Once
  measured, a 100 °C boil from Home Assistant is refused while the settled
  level (5 s, ±20) is more than 20 above the limit or unknown; lower targets
  and keep-warm are unaffected. The kettle's own button is not blocked. The sensor's
  `after_placement` attribute lets notifications skip the retained level
  after a restart.
- Keep-warm remaining sensor attribute `remaining_seconds` (requires
  `aioappkettle` 0.4.0) so the card can show a mm:ss countdown;
  seconds-only changes are not logged.

### Changed

- Require `aioappkettle` 0.4.0: one read-only status probe after 45 s of
  push silence, then reconnect; Boil and Start keep-warm use the newest
  pushed status instead of a separate status read.
- Restore the last On base position after a Home Assistant restart
  regardless of how long ago it was saved; with `aioappkettle` 0.4.0 the
  position is also kept across reconnects, so standby keeps showing
  temperature and volume, and Boil wakes and boils a kettle whose position is
  unknown and retries once after the kettle rejects the boil command.

## [0.1.1] - 2026-12-16

### Fixed

- Calculate the estimated heating time from the extrapolated volume above
  1700 ml, up to a 2500 ml plausibility limit, instead of reporting unknown.
- Require an explicit network interface for manual discovery captures and
  stop if the interface or the fixed UDP port cannot be bound.

### Changed

- Run CodeQL advanced setup for Python and GitHub Actions on pull requests,
  pushes to `main` and weekly, replacing the repository default setup.
- Target Dependabot version-update pull requests at `dev`.
- Advise checking that the water level is not above the MAX mark when the
  kettle refuses to start boiling, and document the observed refusal and
  short-abort behaviour with too much water in the troubleshooting guide.

## [0.1.0] - 2026-12-16

Initial Home Assistant release for AppKettle, using `aioappkettle==0.3.0`.

- Monitor kettle state, base position, temperature and calibrated water
  volume, with automatic reconnection after a connection loss.
- Use boil, stop, keep-warm and standby controls, or call the boil action
  from an automation. Commands are not replayed after reconnecting.
- Configure and calibrate the kettle in Home Assistant. Read or edit its
  name when local discovery is available.
- Install as a custom repository through Marketplace on Home Assistant
  2026.11 or later, or through HACS on 2026.3–2026.10. See the
  [installation and user guide](docs/user-guide.md).
