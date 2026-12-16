<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Unsupported kettle commands

The integration exposes only the library's supported command profile. The
library's request encoder allows exactly APIs `33`, `36`, `39`, `3A`, `41`,
`42`, `45` and `4A`; other Across API codes are rejected before a packet is
produced. See the [library command policy](https://oleksiyantonov.github.io/aioappkettle/unsupported-commands.html)
and [protocol profile](https://oleksiyantonov.github.io/aioappkettle/protocol.html).

## Deprecated commands

| API | Reference description | Policy |
| --- | --- | --- |
| `3B` | Old start keep-warm | Deprecated; superseded by `4A`; never sent. |
| `3C` | Old stop keep-warm | Deprecated; use the supported stop behavior (`3A`); never sent. |

## Out of scope

| API / transport | Reference description | Reason and policy |
| --- | --- | --- |
| `31` | Periodic heartbeat | The integration sends no periodic heartbeat; echoes alone do not establish benefit or a required interval. |
| `3D` | Wi-Fi scan | Wi-Fi configuration and network changes are out of scope; never sent. The reference reports this operation as confirmed, but this integration does not use it. |
| `3E` | Join Wi-Fi by BSSID | Wi-Fi provisioning / adding the kettle to a network is out of scope; never sent. It is also listed under “Also avoid” in the reference. |
| `43`, `44` | Read / write schedule | Schedule controls are not implemented because synchronization between the kettle clock and the integration cannot be confirmed. |
| `48`, `49` | Wi-Fi / MCU update status | Firmware-update-related queries are outside the supported profile. |
| UDP `15100` | Wi-Fi smart-config | SSID/password provisioning and adding a kettle to a network are out of scope; no smart-config packets are sent. |

Adding a Home Assistant integration entry for a kettle that is already joined
to the user's network remains supported. This restriction is about changing
the kettle's network configuration, not local integration setup.

## Never send

The [AppKettle Revival reference](https://github.com/narthexfire/appkettle-revival/blob/main/docs/protocol.md#11-untested-and-forbidden-commands-from-the-vendor-app)
explicitly warns against these commands:

| API | Operation reported by the reference | Risk reported by the reference |
| --- | --- | --- |
| `47` | Start MCU firmware update | The update server is no longer available; starting an update could leave the kettle unusable. |
| `35` | Write unique code / serial number | A factory operation could change the device identity relied on by clients. |

These are third-party findings, not independently verified device behavior or
a current check of update-service availability. No live tests are permitted.

## Also avoid

The reference advises avoiding these commands:

| API | Reference description | Integration policy |
| --- | --- | --- |
| `46` | Set Wi-Fi mode; meaning unknown | Not implemented; the library encoder rejects it. |
| `3F`, `52`, `53` | Purpose unknown | Not implemented; the library encoder rejects them. |
| `3E` | Join Wi-Fi by BSSID, except for a reference-described last-resort procedure | Not implemented; no re-pairing exception. |

The reference's re-pairing procedure does not authorize the integration to
send `3E`. Wi-Fi pairing remains a separate setup task and is outside this
integration's scope.

## Boil and schedule fields

The supported boil request (`39`) always sends zero for `boilType`, `brew` and
`delay`. These fields are not exposed as controls and are not an alternate
schedule or delayed-boil feature. Schedule APIs `43`/`44` remain out of scope
until kettle/client time synchronization can be established and separately
reviewed.

## Enforcement and verification

The system safety rules [SR-002 and SR-007](requirements/safety.md) require
these exclusions. The library's public Across encoder uses a closed API
allowlist, rejecting prohibited, avoided, deprecated, out-of-scope and
unknown codes with `AppKettleNotSupportedError`. The integration adds no
separate low-level command sender. Automated tests encode requests locally
only; they never contact a real kettle. Live device tests require explicit
owner approval and must not be initiated autonomously.
