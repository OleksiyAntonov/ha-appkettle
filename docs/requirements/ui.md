<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# User interface requirements

| Item | Value |
| --- | --- |
| Document | UI/UX requirements |
| Product | `appkettle` Home Assistant integration |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| ID prefixes | `UI` |
| Related | [Requirements overview](index.md), [Design](../design.md) |

These requirements define what the user sees and does in the Home Assistant
user interface. Texts and translations are covered by
[NFR-I18N](non-functional.md#localisation).

| ID | Requirement | Rationale | Prio | Verif. | Status | Source |
| --- | --- | --- | --- | --- | --- | --- |
| UI-001 | Both acknowledgements shall be presented as checkboxes that are unticked whenever the step opens; they shall never be pre-ticked or carried over from an earlier flow. | Consent must be an active choice. | High | T | Verified | STK-007 |
| UI-002 | Each checkbox shall show a short label and the full statement as its description. The step description shall explain that the kettle has no authentication or encryption and receives no security updates. | The user must understand what they confirm. | High | I | Verified | STK-007 |
| UI-003 | Submitting the step with an unticked checkbox shall show the error "Confirm both statements to continue." and keep the choices already made. | Clear feedback without re-entry. | High | T | Verified | STK-007 |
| UI-004 | The acknowledgement step shall be the first step of the initial setup, before host and IMEI are requested. | Nothing is configured before consent. | High | T | Verified | STK-007 |
| UI-005 | All texts of the setup and recalibration steps shall come from `strings.json` and the translation files; no user-facing text shall be hard-coded. | Localisation (NFR-I18N-001). | High | I | Verified | STK-005 |
| UI-006 | The recalibration wizard shall first explain the procedure (cold water, exact amounts, kettle on its base, still water, no boiling, closing keeps the previous calibration), then show one step per point titled "Point N of 8" with the volume to fill in total, confirmed with a single submit button. An error shall keep the same point. With a stored calibration the flow shall first show a menu (Recalibrate, Reset calibration); Reset shall explain that the stored calibration is deleted and require a confirmation. | Each measurement is a deliberate, understood action. | Medium | T | Verified | STK-001 |
| UI-007 | Commands shall be offered as separate buttons with translated names (Boil, Stop, Start keeping warm, Standby); the boil settings shall be configuration sliders on the device page. Start keeping warm shall use the configured keep-warm duration. The `appkettle.boil` action shall describe its fields with ranges and tell the user to use it only with water in the kettle and under supervision. Command failures shall be shown as translated errors. | Each command is an explicit, understood action. | Medium | T | Verified | STK-002, STK-004 |
| UI-008 | The keep-warm duration setting and the keep-warm time remaining sensor shall report minutes (`min`) without the duration device class, so that Home Assistant shows the value and unit separated by a space (for example "0 min") instead of a narrow duration such as "0min" or "0m". | Readable values in every interface language. | Low | T | Verified | STK-005 |

## Traceability

| Requirement | Design element | Verification |
| --- | --- | --- |
| UI-001, UI-004 | `ACKNOWLEDGE_SCHEMA` defaults, step order | `test_config_flow.py::test_acknowledgement_step_first_and_unticked` |
| UI-002, UI-005 | `strings.json` `config.step.user` | Inspection, `test_translations.py::test_every_flow_text_is_translated` |
| UI-003 | `acknowledgement_required` error, suggested values | `test_config_flow.py::test_acknowledgements_required` |
| UI-005, UI-006 | `strings.json` `options.step`, `options.error` | Inspection, `test_config_flow.py::test_recalibration_all_points`, `test_config_flow.py::test_recalibration_errors_repeat_the_point`, `test_translations.py::test_every_flow_text_is_translated`, `test_config_flow.py::test_recalibration_points_titled_point_n_of_8_with_single_submit` |
| UI-005, UI-007 | `strings.json` `entity.button`, `entity.number`, `services.boil`, `exceptions` | Inspection, `test_translations.py`, `test_commands.py::test_command_failure_raises`, `test_commands.py::test_buttons_have_translated_names_and_settings_are_sliders` |
| UI-008 | `number.py` `boil_keep_warm`, `sensor.py` `keep_warm_remaining` | `test_init.py::test_minute_values_are_not_duration_formatted` |
