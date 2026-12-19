# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""The AppKettle integration."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, STATE_OFF, STATE_ON, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.restore_state import async_get as async_get_restore_state
from homeassistant.helpers.typing import ConfigType

from aioappkettle import AppKettleClient

from .calibration_store import async_load_boil_limit, async_load_calibration
from .const import CONF_IMEI, CONF_PROTOCOL_LOGGING, DOMAIN, LOGGER
from .coordinator import AppKettleConfigEntry, AppKettleCoordinator
from .services import async_setup_services

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TEXT,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the service actions (FR-INT-019)."""
    async_setup_services(hass)
    return True


def _restored_on_base(hass: HomeAssistant, imei: str) -> bool | None:
    """Return the On base state saved before a restart (FR-INT-030).

    Home Assistant saves restorable states when it stops or the entry unloads.
    The last on/off state is reused regardless of its age, because lifting the
    kettle or re-powering the base reports a new position. An unavailable or
    unknown state is not reused.
    """
    entity_id = er.async_get(hass).async_get_entity_id(
        Platform.BINARY_SENSOR, DOMAIN, f"{imei}_on_base"
    )
    if entity_id is None:
        return None
    data = async_get_restore_state(hass)
    # Newer HA releases replaced the entity-id keyed ``last_states`` with a lookup method.
    if hasattr(data, "async_get_stored_state"):
        stored = data.async_get_stored_state(entity_id)
    else:  # pragma: no cover - exercised by the older HA CI matrix
        stored = getattr(data, "last_states", {}).get(entity_id)
    if stored is None:
        return None
    return {STATE_ON: True, STATE_OFF: False}.get(stored.state.state)


async def async_setup_entry(hass: HomeAssistant, entry: AppKettleConfigEntry) -> bool:
    """Set up AppKettle from a config entry."""
    imei = entry.data[CONF_IMEI]
    client = AppKettleClient(entry.data[CONF_HOST], imei, on_base=_restored_on_base(hass, imei))
    calibration = await async_load_calibration(hass, entry.data[CONF_IMEI])
    coordinator = AppKettleCoordinator(hass, entry, client, calibration)
    coordinator.water_limit_raw = await async_load_boil_limit(hass, imei)
    if entry.options.get(CONF_PROTOCOL_LOGGING) is True:
        try:
            await coordinator.async_set_protocol_logging(True)
        except HomeAssistantError as err:
            LOGGER.error("Could not resume AppKettle protocol logging: %s", err)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.async_sync_device_registry()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AppKettleConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
