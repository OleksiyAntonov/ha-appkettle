<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# AppKettle integration — Requirements specification

| Item | Value |
| --- | --- |
| Document | Requirements specification overview |
| Product | AppKettle Home Assistant system: `appkettle` integration and the `aioappkettle` library (separate repository) |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| Related | [Design](../design.md) |

## Purpose

The requirements specification is split into one document per requirement
type. Each requirement has a stable ID and is traced to design elements and
verification in the Traceability section of its own document. The
[traceability matrix](traceability.md) is generated from these sections
and shows stakeholder coverage and the status of every requirement.
The same command exports the stakeholder needs and integration requirements
as the manifest `requirements.json`, which the library and companion
repositories cite through pinned snapshots.

## Documents

| Document | Content | ID prefixes |
| --- | --- | --- |
| [Stakeholder needs](stakeholder.md) | Needs of users and the maintainer; source of all requirements. | `STK` |
| [Functional](functional.md) | Behaviour of the integration; library behaviour is specified in the library repository. | `FR-INT` |
| [User interface](ui.md) | Setup steps, checkboxes, errors and texts shown to the user. | `UI` |
| [Safety](safety.md) | Prevention of unintended heating and misleading states. | `SR` |
| [Security](security.md) | Local-only communication and data protection. | `NFR-SEC` |
| [Non-functional](non-functional.md) | Performance, reliability, maintainability, compatibility, localisation, documentation. | `NFR-PERF`, `NFR-REL`, `NFR-MNT`, `NFR-CMP`, `NFR-I18N`, `NFR-DOC` |
| [Legal](legal.md) | Licensing, disclaimers and third-party compliance. | `NFR-LEG` |
| [Constraints and assumptions](constraints.md) | Device and environment facts the requirements rely on. | — |
| [ETSI EN 303 645 review](etsi-en-303-645.md) | Assessment of the consumer IoT security provisions against this project. | — |
| [Writing requirements](writing.md) | Quality checklist and EARS sentence templates for new and changed requirements. | — |
| [Traceability matrix](traceability.md) | Generated STK → requirement → design → verification matrix with coverage summary. | — |

```{toctree}
:hidden:

stakeholder
functional
ui
safety
security
non-functional
legal
constraints
etsi-en-303-645
writing
traceability
```

## Scope

In scope: local control and monitoring of an AppKettle Wi-Fi kettle that is
already connected to the user's network, from Home Assistant.

Out of scope: Wi-Fi scanning, pairing/provisioning or joining another network
(including smart-config), schedule control because time synchronization cannot
be confirmed, heartbeat and firmware-update status commands, firmware updates,
any cloud service, and replacing the kettle's built-in protections. Adding an
integration entry for a kettle that is already connected to the user's network
remains in scope.

## Definitions

| Term | Meaning |
| --- | --- |
| Across | Inner binary protocol layer carried in the `data2` JSON field. |
| Wire frame | Outer frame `##00<len>{json}&&` on TCP port 6002. |
| IMEI | Device identifier reported by the kettle; used as unique ID. |
| Non-idempotent command | Command whose repetition changes the outcome (for example boil). |
| Acknowledgement | Explicit user confirmation, given by ticking a checkbox during setup. |
| HA | Home Assistant. |
| HACS | Home Assistant Community Store; for HA before 2026.11. |
| Marketplace | Catalog built into HA 2026.11 and newer (Settings → Marketplace); uses the HACS catalog and `hacs.json`. |

## Requirement attributes

| Attribute | Values |
| --- | --- |
| Priority | Critical, High, Medium, Low |
| Verification | T = test, I = inspection, A = analysis, D = demonstration |
| Status | Draft, Implemented, Verified, Open (blocked by an open point), Rejected, Obsolete |

Priorities express importance, independently of the normative **shall** wording:
Critical applies to all SR-* safety requirements; High replaces Must,
Medium replaces Should, and Low replaces Could. The library additionally
assigns Critical to its prohibited-command requirements FR-LIB-014..016.
Rationale columns use a 100px minimum width and otherwise auto-size.

Stakeholder and requirement tables omit the redundant Owner column.
Repository scope and separate matrix sections establish ownership.
System-level requirements remain owned by the
integration even when they constrain library implementation; only
component-level library requirements belong to the library.
`FR-LIB-*` and `NFR-PERF-002` are library-owned and maintained in the
[`aioappkettle`](https://github.com/OleksiyAntonov/aioappkettle) repository,
which ships them as the requirements manifest `aioappkettle/requirements.json`.
All requirements in this repository are integration-owned. The traceability
generator ([belaypin](https://github.com/OleksiyAntonov/belaypin))
validates ownership, reads the manifest of the installed (pinned) library,
checks references to library requirements and displays both in the matrix.

| Responsibility | Library requirements | System or integration requirements |
| --- | --- | --- |
| Wire format, commands, discovery and identity | FR-LIB-001..006, FR-LIB-010..012 and the [protocol profile](https://oleksiyantonov.github.io/aioappkettle/protocol.html) | FR-INT-001..004, FR-INT-007, FR-INT-021..022; system safety constraints |
| Sessions and timeouts | FR-LIB-002, FR-LIB-007, FR-LIB-009, NFR-PERF-002 | FR-INT-003, FR-INT-009..010, FR-INT-023, SR-012 |
| Calibration | FR-LIB-008 | FR-INT-016..017, FR-INT-027, UI-006 |
| Network segments | FR-LIB-003 (discovery in the caller's broadcast domain) | FR-INT-028, NFR-DOC-004 |
| Network security | FR-LIB-013 and library isolation guidance | SR-011, SR-014, NFR-SEC-001, NFR-SEC-006; user-managed firewall and acknowledgement |
| User controls and presentation | FR-LIB-005 implements command behavior | FR-INT-007, FR-INT-018..019, UI-007 |

System safety requirements apply across the system; the
[library safety allocation](https://oleksiyantonov.github.io/aioappkettle/requirements/safety-constraints.html)
maps them to component requirements and verification. The system cannot
configure or validate the kettle's firewall; isolation remains a user
responsibility.

IDs are never renumbered or reused, including when a requirement moves
between documents. A new requirement goes into the document of its type and
belongs to this repository's scope without an Owner column.
