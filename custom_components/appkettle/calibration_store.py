# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Per-kettle measurements kept outside the config entry (FR-INT-027, FR-INT-031).

The files ``.storage/appkettle_<IMEI>`` (water-level calibration) and
``.storage/appkettle_<IMEI>_boil_limit`` (measured boil water limit) are keyed
by the kettle, not by the entry, so removing and re-adding the integration
keeps them. Only an explicit reset in the options flow deletes either one.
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


def _limit_store(hass: HomeAssistant, imei: str) -> Store[dict[str, Any]]:
    """Keep the boil water limit apart, so neither reset affects the other."""
    return Store(hass, STORAGE_VERSION, f"{storage_key(imei)}_boil_limit")


async def async_load_boil_limit(hass: HomeAssistant, imei: str) -> int | None:
    """Return the measured raw boil limit (FR-INT-031), or ``None``."""
    data = await _limit_store(hass, imei).async_load()
    if data is None:
        return None
    level = data.get("level_raw") if isinstance(data, dict) else None
    if data.get("imei") != imei or type(level) is not int or level <= 0:
        LOGGER.warning("Ignoring invalid boil water limit")
        return None
    return level


async def async_save_boil_limit(hass: HomeAssistant, imei: str, level_raw: int) -> None:
    """Replace the measured raw boil limit."""
    await _limit_store(hass, imei).async_save(
        {"imei": imei, "level_raw": level_raw, "updated_at": dt_util.utcnow().isoformat()}
    )


async def async_remove_boil_limit(hass: HomeAssistant, imei: str) -> None:
    """Delete the measured boil limit; the limit is inactive afterwards."""
    await _limit_store(hass, imei).async_remove()
