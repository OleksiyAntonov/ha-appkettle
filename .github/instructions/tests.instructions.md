---
applyTo: "tests/**"
---
<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Test rules

- Integration tests patch `AppKettleClient` (see `conftest.py`) and drive
  Home Assistant through config entries and states, not internals.
- Library network tests use loopback servers only and opt in with the
  `socket_enabled` fixture; never contact real devices.
- Name the verified requirement IDs in the test module docstring.
- Use documentation addresses (`192.0.2.0/24`) and fake IMEIs.
- Import Home Assistant test helpers only from `tests/ha_common.py`, never
  from `pytest_homeassistant` or `pytest_homeassistant_custom_component`
  directly: the locked environment uses `pytest-homeassistant` (HA
  2026.11+), the `test-ha-compat` CI matrix the legacy package. Never install
  both packages in one environment.
- Never commit real discovery captures from `scripts/capture_discovery.py`
  (even masked ones); turn verified facts into synthetic fixtures with fake
  IMEIs and documentation addresses. Discovery tests mock the UDP transport.
