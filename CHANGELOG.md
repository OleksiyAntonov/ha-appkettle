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
