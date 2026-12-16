# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Default-disabled local diagnostic control (FR-INT-025), not a kettle command."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import AppKettleConfigEntry, AppKettleCoordinator
from .entity import AppKettleEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AppKettleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Offer one disabled-by-default diagnostic entity."""
    async_add_entities([ProtocolLoggingSwitch(entry.runtime_data)])


class ProtocolLoggingSwitch(AppKettleEntity, SwitchEntity):
    """Enable local recording without requiring or changing a kettle connection."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False
    _attr_translation_key = "protocol_logging"

    def __init__(self, coordinator: AppKettleCoordinator) -> None:
        """Bind the local recorder, independent of live entity availability."""
        super().__init__(coordinator, "protocol_logging")

    @property
    def available(self) -> bool:
        """Allow turning recording off even while the kettle is disconnected."""
        return True

    @property
    def is_on(self) -> bool:
        """Reflect the actual writer state, including file-error shutdown."""
        return self.coordinator.protocol_journal.enabled

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        """Expose the local file and any recorder failure."""
        return {
            "log_file": str(self.coordinator.protocol_journal.path),
            "error": self.coordinator.protocol_journal.error,
        }

    async def async_turn_on(self, **kwargs: object) -> None:
        """Start recording and remember the explicit opt-in across HA restarts."""
        await self.coordinator.async_set_protocol_logging(True)

    async def async_turn_off(self, **kwargs: object) -> None:
        """Flush recording and persist the disabled state."""
        await self.coordinator.async_set_protocol_logging(False)
