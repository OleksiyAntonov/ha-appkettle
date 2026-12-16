<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Stakeholder needs

| Item | Value |
| --- | --- |
| Document | Stakeholder requirements |
| Product | AppKettle Home Assistant system: `appkettle` integration and the `aioappkettle` library (separate repository) |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| ID prefixes | `STK` |
| Related | [Requirements overview](index.md), [Design](../design.md) |

Stakeholder needs are the source of every system and software requirement;
each requirement lists the needs it refines in its Source column.

| ID | Need |
| --- | --- |
| STK-001 | As a user I want to see the kettle's temperature, water volume and state in HA. |
| STK-002 | As a user I want to start and stop boiling from HA dashboards and automations. |
| STK-003 | As a user I want everything to work without cloud services or extra servers. |
| STK-004 | As a user I want the kettle to never heat unless I deliberately asked for it. |
| STK-005 | As the maintainer I want to publish the integration via HACS and keep it eligible for HA Core. |
| STK-006 | As the maintainer I want to be legally safe: clear license, no copied third-party code, no warranty. |
| STK-007 | As the maintainer I want every user to confirm network isolation and accept the risks of use before a kettle is added. |
