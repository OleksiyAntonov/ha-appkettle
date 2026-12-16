# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Service actions for AppKettle (FR-INT-019)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
import homeassistant.helpers.config_validation as cv

if TYPE_CHECKING:
    import probatio as vol
else:
    try:
        import probatio as vol
    except ImportError:  # pragma: no cover - HA before 2026.9 ships voluptuous (NFR-CMP-001)
        import voluptuous as vol

from aioappkettle.const import (
    MAX_KEEP_WARM_MIN,
    MAX_TARGET_TEMPERATURE_C,
    MIN_KEEP_WARM_MIN,
    MIN_TARGET_TEMPERATURE_C,
)

from .const import (
    ATTR_CONFIG_ENTRY_ID,
    ATTR_KEEP_WARM,
    ATTR_TARGET_TEMPERATURE,
    DOMAIN,
    SERVICE_BOIL,
)
from .coordinator import AppKettleConfigEntry

BOIL_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_TARGET_TEMPERATURE): vol.All(
            vol.Coerce(int), vol.Range(MIN_TARGET_TEMPERATURE_C, MAX_TARGET_TEMPERATURE_C)
        ),
        vol.Optional(ATTR_KEEP_WARM, default=MIN_KEEP_WARM_MIN): vol.All(
            vol.Coerce(int), vol.Range(MIN_KEEP_WARM_MIN, MAX_KEEP_WARM_MIN)
        ),
    }
)


def _get_entry(hass: HomeAssistant, entry_id: str) -> AppKettleConfigEntry:
    entry: AppKettleConfigEntry | None = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entry_not_found",
            translation_placeholders={"entry_id": entry_id},
        )
    if entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entry_not_loaded",
            translation_placeholders={"entry_id": entry_id},
        )
    return entry


async def _async_boil(call: ServiceCall) -> None:
    entry = _get_entry(call.hass, call.data[ATTR_CONFIG_ENTRY_ID])
    await entry.runtime_data.async_boil(
        call.data[ATTR_TARGET_TEMPERATURE], call.data[ATTR_KEEP_WARM]
    )


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the service actions once per Home Assistant instance."""
    hass.services.async_register(DOMAIN, SERVICE_BOIL, _async_boil, schema=BOIL_SCHEMA)
