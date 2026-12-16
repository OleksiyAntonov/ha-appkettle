<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Security policy

## Supported versions

Only the latest release receives fixes, including security fixes, for as
long as the project is maintained. There is no fixed end date.

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub's
[security advisories](https://github.com/OleksiyAntonov/ha-appkettle/security/advisories/new),
not as a public issue. Include the affected version, a description and steps
to reproduce. Do not include your kettle's IMEI or network addresses.

This is a volunteer project with a single maintainer; no response or fix
times are promised. Reports are handled as time allows and fixes are
published in a new release with a CHANGELOG entry.

## Scope notes

The AppKettle local protocol has no authentication or encryption. Anyone on
the same network can control the kettle. Isolate it from other clients and
block its internet access; allow the local traffic needed for Home Assistant.
See [Checking the network setup](docs/user-guide.md#checking-the-network-setup).
This integration cannot configure or verify those firewall rules or add
security to the device itself. Setup asks the user to confirm network
isolation and accept the risks of use; this confirmation is not a technical
check and does not make the kettle secure.
