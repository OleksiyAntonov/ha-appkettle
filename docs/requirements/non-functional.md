<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Non-functional requirements

| Item | Value |
| --- | --- |
| Document | Quality requirements |
| Product | `appkettle` Home Assistant integration |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| ID prefixes | `NFR-PERF`, `NFR-REL`, `NFR-MNT`, `NFR-CMP`, `NFR-I18N`, `NFR-DOC` |
| Related | [Requirements overview](index.md), [Design](../design.md) |

Security and legal requirements are specified in [security.md](security.md)
and [legal.md](legal.md). The library timeout requirement NFR-PERF-002 is
owned and verified by the
[`aioappkettle`](https://github.com/OleksiyAntonov/aioappkettle) repository.

## Performance

| ID | Requirement | Prio | Verif. | Status |
| --- | --- | --- | --- | --- |
| NFR-PERF-001 | Status shall arrive by push over one persistent session, with no periodic status polling. Reconnect attempts shall use bounded 5–60-second backoff (SR-012). | High | I, T | Verified |

## Reliability

| ID | Requirement | Prio | Verif. | Status |
| --- | --- | --- | --- | --- |
| NFR-REL-001 | The integration shall recover from kettle power cycles and network outages without user action. | High | T | Verified |

## Maintainability

| ID | Requirement | Prio | Verif. | Status |
| --- | --- | --- | --- | --- |
| NFR-MNT-001 | Code shall pass ruff, strict mypy and REUSE lint in CI. | High | T | Verified |
| NFR-MNT-002 | Test coverage shall be at least 95 %. | High | T | Verified |
| NFR-MNT-003 | All device I/O shall live in the separate `aioappkettle` library, maintained and released in its own repository; the integration shall contain no protocol code. | High | I | Verified |
| NFR-MNT-004 | The integration shall have its own `MAJOR.MINOR.PATCH` version and changelog, independent of the library's; the manifest shall pin the exact library version, checks shall fail when the pin differs from the installed library, and make targets shall bump the integration version, release its changelog section and update the pin without committing or tagging ([Versioning](../versioning.md)). | High | T | Verified |

## Compatibility

| ID | Requirement | Prio | Verif. | Status |
| --- | --- | --- | --- | --- |
| NFR-CMP-001 | Support Home Assistant 2026.3.0 (the minimum declared in `hacs.json`) and newer, on Python 3.14.2+. CI shall test the latest locked release, the oldest supported minor release and the last release before the built-in Marketplace (2026.10). | High | T | Verified |
| NFR-CMP-002 | Follow HA Core development rules and track the integration quality scale in `quality_scale.yaml`. | High | I | Verified |
| NFR-CMP-003 | Pass hassfest and HACS validation. | High | T | Verified |
| NFR-CMP-004 | Be installable from the same catalog entry through the built-in Marketplace (HA 2026.11+) and HACS (older releases); `manifest.json` shall declare `categories` and `connectivity`, and a brand icon shall be shipped in `custom_components/appkettle/brand/`. | High | T | Verified |
| NFR-CMP-005 | `make dev-bundle` shall build locally a test-only integration bundle that embeds the installed library as a subpackage (without its requirements manifest), uses relative imports for it, declares no `requirements` and has the integration version with the build suffix `+dev`, so that it installs by copying into the Home Assistant configuration, also with an unreleased library, and is distinguishable from a release; the source tree shall stay unchanged and the bundle shall not be released. | Medium | T | Verified |

## Localisation

| ID | Requirement | Prio | Verif. | Status |
| --- | --- | --- | --- | --- |
| NFR-I18N-001 | From the first release, English and German translations shall cover every key in `strings.json` with non-empty text. | High | T | Verified |
| NFR-I18N-002 | German texts shall use the informal "du" form and the terminology of the German HA user interface; both languages shall state the same meaning. | High | I | Verified |

## Documentation

| ID | Requirement | Prio | Verif. | Status |
| --- | --- | --- | --- | --- |
| NFR-DOC-001 | The README shall summarize the integration and link to the published user guide covering installation, configuration, entities, data updates, limitations, troubleshooting and removal. | High | I | Verified |
| NFR-DOC-002 | The documentation site shall contain the user guide, requirements and design without duplicating the library API documentation. The build shall treat warnings as errors. Only the manually dispatched Release workflow shall publish the site to GitHub Pages, from the same tag on `main` as the integration ZIP, showing that tag's version. | Medium | I, T | Verified |
| NFR-DOC-003 | A traceability matrix (stakeholder need → requirement → owner → design element → verification, with a status summary) shall be generated from the requirement documents and the requirements manifest of the installed library; generation shall fail on missing/invalid ownership, untraced requirements, unknown or unrefined stakeholder needs, unknown library requirement references and an invalid manifest, and CI shall fail when the committed matrix is stale. The stakeholder needs and integration requirements shall be exported as the requirements manifest `docs/requirements/requirements.json` for companion repositories, and CI shall fail when it is stale. | Medium | T | Verified |
| NFR-DOC-004 | The user guide shall document the network requirements: every port with protocol and direction (TCP 6002 HA → kettle with return traffic; UDP 15103 probe with broadcast reply in the kettle's subnet), which functions work across routed segments and which need the same segment or a broadcast relay, the Network segment states and the behaviour of each, and a procedure for moving the kettle to another segment without opening traffic from the kettle's segment or to the internet. | Medium | I | Verified |

## Traceability

| Requirement | Design element | Verification |
| --- | --- | --- |
| NFR-PERF-001 | Push coordinator, bounded reconnect timer | `test_init.py::test_push_updates_without_polling_and_keeps_off_base_connected`, `test_init.py::test_offline_start_recovers_with_backoff_and_unload_cancels_retry` |
| NFR-REL-001 | Coordinator reconnect timer, single-reader session | `test_init.py::test_offline_start_recovers_with_backoff_and_unload_cancels_retry`, aioappkettle `tests/test_client.py::test_persistent_off_base_and_reconnect` |
| NFR-MNT-001 | `ci.yml` | CI `lint` job, `make check` |
| NFR-MNT-002 | `ci.yml`, coverage threshold in `pyproject.toml` | `make check`, HA compatibility runs (see Design, Verification strategy) |
| NFR-MNT-003 | Layered architecture | Inspection |
| NFR-MNT-004 | `belaypin version` (`pyproject.toml`), Makefile `version-*` | `make version-check`, CI |
| NFR-CMP-001 | `hacs.json`, `tests/ha_common.py`, schema fallback in `config_flow.py` | `ci.yml` jobs `test` and `test-ha-compat` |
| NFR-CMP-002..003 | `manifest.json`, `hacs.json`, `quality_scale.yaml`, `validate.yml` | CI |
| NFR-CMP-004 | `manifest.json` `categories`/`connectivity`, `hacs.json`, light/dark icons in `brand/` | `test_brand.py`, `validate.yml` HACS action |
| NFR-CMP-005 | `scripts/build_dev_bundle.py`, `Makefile` target `dev-bundle` | `test_build_dev_bundle.py` |
| NFR-I18N-001 | `strings.json`, `translations/` | `test_translations.py` |
| NFR-I18N-002 | `translations/de.json` | Inspection |
| NFR-DOC-001 | `README.md`, `docs/user-guide.md` | Inspection |
| NFR-DOC-002 | `docs/conf.py`, `docs.yml`, `release.yml` | `make docs`, CI |
| NFR-DOC-003 | `belaypin trace` (`pyproject.toml`), `traceability.md`, `requirements.json` | `make traceability-check`, CI |
| NFR-DOC-004 | `docs/user-guide.md` (Configuration → Network requirements) | Inspection |
