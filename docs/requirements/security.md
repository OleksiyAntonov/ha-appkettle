<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Security requirements

| Item | Value |
| --- | --- |
| Document | Cybersecurity requirements |
| Product | `appkettle` Home Assistant integration |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| ID prefixes | `NFR-SEC` |
| Related | [Requirements overview](index.md), [Design](../design.md) |

The kettle protocol has no authentication or encryption. These requirements
limit what the integration exposes; residual risks are described in
`SECURITY.md` and mitigated organisationally by the setup acknowledgement
([FR-INT-011](functional.md), [SR-011](safety.md)). The
[ETSI EN 303 645 review](etsi-en-303-645.md) maps the consumer IoT security
provisions to these requirements.

| ID | Requirement | Prio | Verif. | Status |
| --- | --- | --- | --- | --- |
| NFR-SEC-001 | The system shall use the configured kettle destination without automatically contacting a built-in cloud endpoint (FR-LIB-013). It shall not claim to validate local scope, control the kettle's own traffic or enforce isolation. Configured DNS names use the host's resolver. | High | I | Verified |
| NFR-SEC-002 | Diagnostics and logs shall not expose the IMEI, host address, Wi-Fi network name or router details. | High | T | Verified |
| NFR-SEC-003 | The repository shall contain no real device identifiers, addresses, captures or secrets. | High | I | Verified |
| NFR-SEC-004 | `SECURITY.md` of the integration and the library shall state the support period: only the latest release receives fixes while the project is maintained, without a fixed end date. | High | I | Verified |
| NFR-SEC-005 | The user guide shall state which data the integration processes, where it is stored, that it is sent only to the kettle, which sensors the kettle has, and how to delete the data. | High | I | Verified |
| NFR-SEC-006 | The user guide shall describe how users can check the network isolation they confirm during setup (allowed host and ports, no internet access, discovery scope). | Medium | I | Verified |

## Traceability

| Requirement | Design element | Verification |
| --- | --- | --- |
| NFR-SEC-001 | FR-LIB-013, integration uses the library for device I/O | Inspection |
| NFR-SEC-002..003 | Diagnostics and logging, repository rules | Inspection |
| NFR-SEC-004 | `SECURITY.md` (both repositories) | Inspection |
| NFR-SEC-005 | `docs/user-guide.md` "Data and privacy" | Inspection |
| NFR-SEC-006 | `docs/user-guide.md` "Checking the network setup" | Inspection |
