<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# TODO

Deferred maintainer tasks that are not release criteria.

## Open

- [ ] **TODO-001: Protocol logging baseline (FR-INT-025, post-release).**
  Collect a 3–4 day ordinary-use baseline after the first release, then
  disable protocol logging. Review retained journal files privately for
  schema version and absence of host, IMEI, SSID, raw frames and response
  content. Record only the outcome, not the files or session details.
  This baseline does not prove a heartbeat benefit and is not a release gate.
- [ ] **TODO-002: Revisit protocol logging removal for 1.0.0.**
  Keep the protocol journal, its switch and option in place before 1.0.0.
  At the 1.0.0 release, revisit replacing the custom journal with Home
  Assistant debug logging and diagnostics; document the migration and any
  user-visible change before removing the existing logging support.
