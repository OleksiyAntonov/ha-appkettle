<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# AppKettle for Home Assistant

[![CI](https://github.com/OleksiyAntonov/ha-appkettle/actions/workflows/ci.yml/badge.svg)](https://github.com/OleksiyAntonov/ha-appkettle/actions/workflows/ci.yml)
[![Validate](https://github.com/OleksiyAntonov/ha-appkettle/actions/workflows/validate.yml/badge.svg)](https://github.com/OleksiyAntonov/ha-appkettle/actions/workflows/validate.yml)

Local-only Home Assistant integration for the AppKettle Wi-Fi kettle,
powered by [`aioappkettle`](https://github.com/OleksiyAntonov/aioappkettle).
It reports temperature, water level and kettle state, and exposes controls
for boiling and keeping warm. No cloud account is needed.

For an optional Home Assistant dashboard UI, install
[`ha-appkettle-card`](https://github.com/OleksiyAntonov/ha-appkettle-card).

- [Installation](https://oleksiyantonov.github.io/ha-appkettle/user-guide.html#installation)
- [Configuration and use](https://oleksiyantonov.github.io/ha-appkettle/user-guide.html#configuration)
- [Network isolation and privacy](https://oleksiyantonov.github.io/ha-appkettle/user-guide.html#data-and-privacy)
- [Troubleshooting](https://oleksiyantonov.github.io/ha-appkettle/user-guide.html#troubleshooting)
- [Development and releases](https://oleksiyantonov.github.io/ha-appkettle/development.html)

Requires Home Assistant 2026.3.0 or newer and a kettle already paired to
Wi-Fi. The kettle has no authentication or encryption: isolate it from
the internet and untrusted clients. See the [security policy](SECURITY.md).

This project is not affiliated with iFavine, the former maker of AppKettle.
It is provided "AS IS" under the [Apache License 2.0](LICENSE).
