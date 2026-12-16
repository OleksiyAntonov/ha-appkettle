---
applyTo: "**/*.py"
---
<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Python rules

- Start every file with the two SPDX comment lines, then a module docstring.
- Use `from __future__ import annotations`, full type hints (mypy strict) and
  timezone-aware datetimes.
- Keep lines within 100 characters; let `ruff format` decide formatting.
- Catch specific exceptions. A broad `except Exception` is allowed only in
  config-flow validation with `# noqa: BLE001` and a logged traceback.
