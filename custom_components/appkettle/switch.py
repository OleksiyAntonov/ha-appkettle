# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Local switches that never send kettle commands.

Protocol logging is a default-disabled diagnostic (FR-INT-025); the boil
water limit is an enabled configuration setting (FR-INT-031, SR-015).
"""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .coordinator import AppKettleConfigEntry, AppKettleCoordinator
from .entity import AppKettleEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AppKettleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Offer protocol logging and the boil water limit switch."""
    coordinator = entry.runtime_data
    async_add_entities([ProtocolLoggingSwitch(coordinator), WaterLimitSwitch(coordinator)])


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


class WaterLimitSwitch(AppKettleEntity, SwitchEntity, RestoreEntity):
    """Enable the boil water limit; on by default and kept across restarts."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "boil_water_limit_enabled"

    def __init__(self, coordinator: AppKettleCoordinator) -> None:
        """Bind the local setting stored on the coordinator."""
        super().__init__(coordinator, "boil_water_limit_enabled")

    @property
    def available(self) -> bool:
        """Local settings stay editable while the kettle is unreachable."""
        return True

    @property
    def is_on(self) -> bool:
        """Return whether full boils are checked against the water limit."""
        return self.coordinator.water_limit_enabled

    async def async_added_to_hass(self) -> None:
        """Restore an explicit opt-out; anything else keeps the limit on."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        self._set(last is None or last.state != STATE_OFF)

    async def async_turn_on(self, **kwargs: object) -> None:
        """Check full boils against the water limit."""
        self._set(True)

    async def async_turn_off(self, **kwargs: object) -> None:
        """Allow full boils regardless of the water volume."""
        self._set(False)

    def _set(self, enabled: bool) -> None:
        self.coordinator.water_limit_enabled = enabled
        self.coordinator.async_update_listeners()
