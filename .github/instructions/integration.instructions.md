---
applyTo: "custom_components/appkettle/**"
---
<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Integration rules

- No sockets or protocol code here; call `aioappkettle`.
- Raise translated exceptions (`translation_domain=DOMAIN`) and add the keys
  to `strings.json`, `translations/en.json` and `translations/de.json`.
- Command entities (buttons, switches) must map 1:1 to an explicit user
  action and must not retry automatically (SR-001, SR-004).
- Update `quality_scale.yaml` when a rule becomes done, todo or exempt.
- Keep `manifest.json` `requirements` pinned to the released library
  version, and keep its `categories` (`appliances_cleaning.cooking`) and
  `connectivity` (`network`).
- Stay compatible with the minimum HA version in `hacs.json` (2026.3.0):
  use only APIs available there, or a guarded fallback such as the
  probatio/voluptuous schema import in `config_flow.py`. Raising the minimum
  requires updating `hacs.json`, NFR-CMP-001, README and the
  `test-ha-compat` matrix in `ci.yml` together.
