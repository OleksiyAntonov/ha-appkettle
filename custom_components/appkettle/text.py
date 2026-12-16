# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Editable, device-backed kettle name (FR-INT-026)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from aioappkettle.const import MAX_KETTLE_NAME_BYTES

from .coordinator import AppKettleConfigEntry, AppKettleCoordinator
from .entity import AppKettleEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AppKettleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the name without restoring or writing a value."""
    async_add_entities([AppKettleName(entry.runtime_data)])


class AppKettleName(AppKettleEntity, TextEntity):
    """The literal AP name; every edit is a single explicit device command."""

    _attr_translation_key = "kettle_name"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min = 1
    _attr_native_max = MAX_KETTLE_NAME_BYTES
    _attr_mode = TextMode.TEXT

    def __init__(self, coordinator: AppKettleCoordinator) -> None:
        """Initialise with an immutable IMEI-derived identity."""
        super().__init__(coordinator, "kettle_name")

    @property
    def available(self) -> bool:
        """Editing requires both connectivity and a readable device name."""
        return super().available and self.coordinator.kettle_name is not None

    @property
    def native_value(self) -> str | None:
        """Return the last verified literal name, never an optimistic edit."""
        return self.coordinator.kettle_name

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Mark a stored name that could not be read again (FR-INT-028)."""
        return {"cached": self.coordinator.kettle_name_cached}

    async def async_set_value(self, value: str) -> None:
        """Change and verify the device name; byte validation lives in the library."""
        await self.coordinator.async_set_kettle_name(value)
