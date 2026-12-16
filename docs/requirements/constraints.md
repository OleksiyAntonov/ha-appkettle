<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Constraints and assumptions

| Item | Value |
| --- | --- |
| Document | Constraints and assumptions |
| Product | AppKettle Home Assistant system: `appkettle` integration and the `aioappkettle` library (separate repository) |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| Related | [Requirements overview](index.md), [Design](../design.md) |

- The kettle firmware cannot be modified; the protocol is undocumented by the
  manufacturer, which no longer exists.
- The integration supports only kettles that have already joined a Wi-Fi
  network. Wi-Fi pairing (provisioning) of a new or reset kettle is not
  implemented; see the independent
  [AppKettle Revival pairing guide](https://github.com/narthexfire/appkettle-revival/blob/main/docs/re-pairing.md).
- The kettle accepts one TCP client at a time; the original app and HA
  cannot be connected simultaneously.
- The local protocol has no authentication or encryption (see `SECURITY.md`).
- The kettle answers every discovery probe, unicast or broadcast, with a
  broadcast to UDP 15103 of its own subnet. Routers normally do not forward
  such broadcasts, so discovery, name reading/verification, calibration and
  the optional water-level
  fallback only work when HA is in the kettle's broadcast domain (same VLAN),
  unless a UDP broadcast relay
  or proxy forwards the reply. No such relay has been tested.
- Requirements marked Open depend on the open points listed in the
  [design](../design.md#open-points).
