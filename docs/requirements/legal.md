<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Legal and licensing requirements

| Item | Value |
| --- | --- |
| Document | Compliance requirements |
| Product | `appkettle` Home Assistant integration |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| ID prefixes | `NFR-LEG` |
| Related | [Requirements overview](index.md), [Design](../design.md) |

| ID | Requirement | Prio | Verif. | Status |
| --- | --- | --- | --- | --- |
| NFR-LEG-001 | All files shall be licensed Apache-2.0 with SPDX headers naming Oleksiy Antonov (REUSE compliant). | High | T | Verified |
| NFR-LEG-002 | No code shall be copied from unlicensed or incompatibly licensed projects; protocol facts are re-implemented with their sources recorded. | High | I | Verified |
| NFR-LEG-003 | Documentation shall state non-affiliation with the device maker and the "AS IS" warranty disclaimer. | High | I | Verified |
| NFR-LEG-004 | Runtime dependencies shall have OSI licenses compatible with Apache-2.0. | High | A | Verified |
| NFR-LEG-005 | The risk acknowledgement shall match the Apache-2.0 disclaimer (sections 7 and 8), limit liability only "to the extent permitted by applicable law" and not replace the license. Changes to its wording require maintainer review. | High | I | Verified |

## Traceability

| Requirement | Design element | Verification |
| --- | --- | --- |
| NFR-LEG-001..004 | `LICENSE`, `NOTICE`, `REUSE.toml` | `reuse lint`, inspection |
| NFR-LEG-005 | `strings.json` `accept_risks` | Inspection |
