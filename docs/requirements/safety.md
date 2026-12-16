<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Safety requirements

| Item | Value |
| --- | --- |
| Document | Safety requirements |
| Product | AppKettle Home Assistant system: `appkettle` integration and the `aioappkettle` library (separate repository) |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| ID prefixes | `SR` |
| Related | [Requirements overview](index.md), [Design](../design.md) |

The kettle's own thermal and dry-boil protections remain the primary safety
functions. The integration is not a safety device; these requirements prevent
it from causing unintended heating or masking faults.

| ID | Requirement | Rationale | Prio | Verif. | Status | Source |
| --- | --- | --- | --- | --- | --- | --- |
| SR-001 | The integration shall never start heating except as the direct result of a user or user-authored automation action; it shall not resume, restore or repeat heating after restarts, reconnects or reloads. | Unattended heating hazard. | Critical | I, T | Verified | STK-004 |
| SR-002 | The system shall use only the library's fail-closed supported communication profile (FR-LIB-012, FR-LIB-020); apart from the explicit literal-name API 45 (FR-LIB-019, FR-INT-026), Wi-Fi scanning/provisioning/network joining, smart-config, schedule control, heartbeat, deprecated keep-warm APIs, firmware status/update and other configuration APIs shall never be sent. API 35/47 are prohibited, and APIs 46/3F/52/53/3E are explicitly avoided. | Keep the owner-approved name exception narrow; unsupported commands and guessed bytes may trigger undefined device behaviour. | Critical | I, T | Verified | STK-004 |
| SR-003 | A stop command shall be accepted by the library regardless of the known kettle state, including unknown state. The integration shall offer it, like every command, only while connected; while disconnected the Reconnect button (FR-INT-023) restores the session. | Ability to end heating; no seemingly usable control without a connection. | Critical | T | Verified | STK-004 |
| SR-004 | Non-idempotent commands shall not be retried automatically; a failed command shall be reported to the user. | Prevent double execution. | Critical | I, T | Verified | STK-004 |
| SR-005 | The library shall use at most one TCP connection per client, serialise requests and use a single reader for pushed status and API-matched replies. An explicitly connected client shall keep the session until disconnect, failure or unload; standalone exchanges shall close it afterwards. The user shall be told to disable the integration before using another controller. | The device serves one client; avoid competing sockets and readers. | Critical | I, T | Verified | STK-004 |
| SR-006 | Unknown or undecodable values shall be reported as unknown or unavailable, never as a guessed default value. | Prevent misleading readings. | Critical | T | Verified | STK-001 |
| SR-007 | Only an explicit user or user-authored automation edit of the literal kettle name shall change that setting (FR-INT-026); the integration shall not change joined Wi-Fi, credentials, firmware or other device configuration. Wi-Fi setup or adding a kettle to a network, schedule commands (time synchronization is unconfirmed), heartbeat, deprecated commands and firmware-update status are outside scope. Synchronizing the verified name to HA's local device registry is metadata-only and shall not issue a kettle command. | Name-only exception; other configuration is out of scope and risks bricking or operating at an unintended time. | Critical | I, T | Verified | STK-004 |
| SR-008 | Target temperatures and keep-warm durations shall be validated against the device's supported ranges before sending. | Prevent invalid commands. | Critical | T | Verified | STK-004 |
| SR-009 | Automated tests shall never contact a real kettle; manual tests against a real kettle require explicit approval by the owner. | Prevent unintended heating during development. | Critical | I | Verified | STK-004 |
| SR-010 | The integration shall not contact the kettle (no TCP connection, no discovery probe) before both acknowledgements are confirmed. | No device interaction before the user accepted responsibility. | Critical | T | Verified | STK-004, STK-007 |
| SR-011 | The integration shall not claim that the acknowledgement checks network isolation or makes the kettle secure. The acknowledgement is an organisational measure; the residual risk is documented in `README.md` and `SECURITY.md`. | Avoid false assurance. | Critical | I | Verified | STK-007 |
| SR-012 | Automatic traffic shall use one persistent TCP session: `KeepConnect` at connection, one Across API 36 request and one API 33 request at connection/explicit refresh, with one discovery probe for the name, reused for an eligible missing water level, and none while the kettle is in a routed segment (FR-INT-028); no periodic polling or post-command refresh. The sole post-write read-back exception is one discovery probe after an explicit API 45 name edit and one-second settling interval (FR-LIB-019). An explicit boil or standalone keep-warm request may additionally read status before the command in the same session (FR-LIB-005). A session shall expire after 45 seconds without valid API 36 status; reconnect attempts shall back off 5, 10, 20, 40, then 60 seconds, reset only by valid status, and never replay commands. Recalibration shall send one probe per confirmed point; setup shall send at most one discovery broadcast per user flow (pick step) and one `KeepConnect` identity read per host validation (none while the entry's session to that host is connected); heating commands are sent only per SR-001. The manual capture helper shall send nothing but the probe; the manual session helper shall send only `KeepConnect` and at most one Across API 36 request. | Bounded read-only discovery/recovery without unintended heating or repeated writes. | Critical | I, T | Verified | STK-004 |
| SR-013 | The library and integration shall never send an Across request to a device whose reported IMEI differs from the configured one or that reports none (FR-LIB-011). Such a device shall keep the entry disconnected with entities unavailable, be logged once per episode with a hint to Reconfigure, and be retried only with the SR-012 backoff. | A changed DHCP or DNS assignment must not let Home Assistant heat another kettle. | Critical | T | Verified | STK-004 |
| SR-014 | The user documentation shall require isolating the kettle from the internet and other clients, allowing only the local access and network services needed for operation, and shall explain how to check the firewall policy. It shall distinguish this user-managed mitigation from the integration's local-only traffic and state that setup does not verify or enforce isolation. | Prevent external or unauthorised local access to an unauthenticated heating appliance without implying the integration controls the network. | Critical | I | Verified | STK-004, STK-007 |

## Traceability

| Requirement | Design element | Verification |
| --- | --- | --- |
| SR-001 | Commands only from buttons and the action; numbers store locally; no retries or restore | Inspection, `test_commands.py::test_boil_uses_settings_and_never_sends_on_change`, `test_commands.py::test_settings_are_restored_within_range` |
| SR-002 | FR-LIB-012, FR-LIB-019, FR-LIB-020, library protocol profile and encoder allowlist | Inspection, aioappkettle `tests/test_across.py`, aioappkettle `tests/test_client.py::test_simple_commands`, aioappkettle `tests/test_client.py::test_set_name_is_verified_and_private` |
| SR-003 | `async_stop`, stop button availability | aioappkettle `tests/test_client.py::test_simple_commands`, `test_commands.py::test_commands_unavailable_while_disconnected`; manual check confirmed Stop during heating |
| SR-004 | Client and coordinator do not retry | Inspection, `test_commands.py::test_command_failure_raises` |
| SR-005 | Client lock, persistent single-reader session | aioappkettle `tests/test_client.py::test_persistent_push_and_commands_share_one_connection`, aioappkettle `tests/test_client.py::test_persistent_off_base_and_reconnect` |
| SR-006 | `KettleStatus` optional fields | `test_init.py::test_unknown_values_stay_unknown` |
| SR-007 | Only explicit validated name edits; no other configuration or out-of-scope commands | Inspection, aioappkettle `tests/test_across.py`, `test_text.py::test_name_read_refresh_and_disconnect`, `test_text.py::test_invalid_name_is_translated_before_io` |
| SR-008 | FR-LIB-005 validation, integration `BOIL_SCHEMA`, number ranges | aioappkettle `tests/test_client.py::test_boil_ranges_are_checked_before_connecting`, `test_commands.py::test_boil_action_rejects_out_of_range` |
| SR-009 | Test rules, loopback server | Inspection |
| SR-010 | Acknowledgement step before connection step | `test_config_flow.py::test_acknowledgements_required` |
| SR-011 | Step texts, `README.md`, `SECURITY.md` | Inspection |
| SR-012 | Persistent session, coordinator reconnect timer, `AppKettleOptionsFlow`, config flow pick/validation, capture helpers | `test_init.py::test_push_updates_without_polling_and_keeps_off_base_connected`, `test_init.py::test_offline_start_recovers_with_backoff_and_unload_cancels_retry`, aioappkettle `tests/test_client.py::test_persistent_silence_times_out`, `test_config_flow.py::test_recalibration_all_points`, `test_config_flow.py::test_pick_discovered_kettle_prefills_connection`, `test_capture_session.py::test_capture_sends_only_read_only_requests` |
| SR-013 | FR-LIB-011 identity check, coordinator `_async_disconnected` | aioappkettle `tests/test_client.py::test_other_kettle_is_never_controlled`, aioappkettle `tests/test_client.py::test_push_from_other_kettle_disconnects`, `test_init.py::test_other_device_at_address_is_reported_once_and_never_controlled` |
| SR-014 | FR-LIB-013, library network isolation guidance, integration `docs/user-guide.md` "Checking the network setup" and `SECURITY.md` | Inspection |
