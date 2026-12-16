# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Home Assistant test helpers for every supported HA version (NFR-CMP-001).

HA 2026.11 and newer ship the official ``pytest-homeassistant`` package; the
compatibility matrix tests older releases with
``pytest-homeassistant-custom-component``. Import helpers from here only.
"""

from __future__ import annotations

try:
    from pytest_homeassistant.common import (
        MockConfigEntry,
        async_fire_time_changed,
        mock_restore_cache_with_extra_data,
    )

    LEGACY_TEST_PACKAGE = False
except ImportError:  # pragma: no cover - exercised by the legacy CI matrix
    from pytest_homeassistant_custom_component.common import (  # type: ignore[no-redef]
        MockConfigEntry,
        async_fire_time_changed,
        mock_restore_cache_with_extra_data,
    )

    LEGACY_TEST_PACKAGE = True

__all__ = [
    "LEGACY_TEST_PACKAGE",
    "MockConfigEntry",
    "async_fire_time_changed",
    "mock_restore_cache_with_extra_data",
]
