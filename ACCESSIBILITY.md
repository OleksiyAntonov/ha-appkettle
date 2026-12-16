<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Accessibility

## Commitment

AppKettle for Home Assistant aims to be usable by everyone, including people
who use assistive technologies such as screen readers, keyboard-only
navigation, magnification or high-contrast settings. Accessibility barriers
are treated as bugs. The project makes no formal conformance claim (for
example to WCAG 2.2) because no accessibility audit has been performed.

## Supported environments

- **Home Assistant user interface:** the integration adds no custom frontend.
  Its entities, setup and options dialogs, errors and repairs are rendered by
  the standard Home Assistant frontend, which provides their keyboard, screen
  reader and theme support. Every entity has a translated name and states;
  user-facing texts are available in English and German.
- **Documentation:** the
  [documentation site](https://oleksiyantonov.github.io/ha-appkettle/) uses
  the Sphinx Furo theme with light and dark modes and works in current
  desktop and mobile browsers. The README is readable directly on GitHub.

## Known limitations

- Accessibility has not been tested with screen readers or other assistive
  technologies.
- Texts are available in English and German only.
- Requirement and traceability tables on the documentation site are wide and
  need horizontal scrolling on narrow screens.
- Recalibrating the water level requires physically filling the kettle with
  measured volumes of water and confirming each step in Home Assistant.
- The accessibility of the Home Assistant frontend itself is outside this
  project; report such barriers to the
  [Home Assistant frontend](https://github.com/home-assistant/frontend/issues).

## Reporting barriers

Please report any barrier you encounter with the
[accessibility issue form](https://github.com/OleksiyAntonov/ha-appkettle/issues/new?template=accessibility.yml).
Describe what you tried to do, what happened, and which assistive technology,
browser or Home Assistant app you used. Reports are answered on a best-effort
basis; barriers that prevent using a function are prioritized like other
functional bugs.
