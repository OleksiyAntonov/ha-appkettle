# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Per-kettle water-level calibration kept outside the config entry (FR-INT-027).

The file ``.storage/appkettle_<IMEI>`` is keyed by the kettle, not by the
entry, so removing and re-adding the integration keeps the calibration. Only
an explicit reset in the options flow deletes it.
"""

from __future__ import annotations

import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from aioappkettle import VolumeCalibration

from .const import DOMAIN, LOGGER

STORAGE_VERSION = 1


def storage_key(imei: str) -> str:
    """Return the storage key; characters unsafe in a file name become ``_``."""
    return f"{DOMAIN}_{re.sub(r'[^A-Za-z0-9-]', '_', imei)}"


def _store(hass: HomeAssistant, imei: str) -> Store[dict[str, Any]]:
    return Store(hass, STORAGE_VERSION, storage_key(imei))


async def async_load_calibration(hass: HomeAssistant, imei: str) -> VolumeCalibration | None:
    """Return the kettle's calibration, or ``None`` when missing or invalid."""
    data = await _store(hass, imei).async_load()
    if data is None:
        return None
    if not isinstance(data, dict) or data.get("imei") != imei:
        LOGGER.warning("Ignoring water-level calibration stored for another kettle")
        return None
    try:
        return VolumeCalibration.from_list(data.get("points"))
    except ValueError as err:
        LOGGER.warning("Ignoring invalid water-level calibration: %s", err)
        return None


async def async_save_calibration(
    hass: HomeAssistant, imei: str, calibration: VolumeCalibration
) -> None:
    """Replace the kettle's calibration."""
    await _store(hass, imei).async_save(
        {
            "imei": imei,
            "points": calibration.as_list(),
            "updated_at": dt_util.utcnow().isoformat(),
        }
    )


async def async_remove_calibration(hass: HomeAssistant, imei: str) -> None:
    """Delete the kettle's calibration file."""
    await _store(hass, imei).async_remove()
