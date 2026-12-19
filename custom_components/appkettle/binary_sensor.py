# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Connection diagnostic (FR-INT-020), base position (FR-INT-030) and water limit (FR-INT-031)."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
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
    """Set up the connection diagnostic and the base position sensor."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            AppKettleConnected(coordinator),
            AppKettleOnBase(coordinator),
            AppKettleWaterAboveLimit(coordinator),
        ]
    )


class AppKettleConnected(AppKettleEntity, BinarySensorEntity):
    """Report off, not unavailable, when the TCP session is lost."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "connected"

    def __init__(self, coordinator: AppKettleCoordinator) -> None:
        """Initialise the connection diagnostic."""
        super().__init__(coordinator, "connected")

    @property
    def available(self) -> bool:
        """Connection loss is the measured state, not sensor unavailability."""
        return True

    @property
    def is_on(self) -> bool:
        """Return whether the integration is receiving kettle status."""
        return self.coordinator.connected


class AppKettleOnBase(AppKettleEntity, BinarySensorEntity, RestoreEntity):
    """Report the library's base position; unknown when not established.

    The entity is restorable so that Home Assistant saves its state on stop;
    setup reads it before connecting (FR-INT-030). The restored value is never
    shown: the state always follows the current status.
    """

    _attr_translation_key = "on_base"

    def __init__(self, coordinator: AppKettleCoordinator) -> None:
        """Initialise the base position sensor."""
        super().__init__(coordinator, "on_base")

    @property
    def is_on(self) -> bool | None:
        """Return whether the kettle is on its base, or None when unknown."""
        return self.coordinator.data.status.on_base


class AppKettleWaterAboveLimit(AppKettleEntity, BinarySensorEntity):
    """Report a settled level above the measured boil water limit.

    Off while the limit is disabled or not measured; unknown while the kettle
    is off base or the level is still settling, so each placement above the
    limit is one off/unknown to on transition.
    ``after_placement`` is false until this run has seen the kettle lifted:
    after a restart the retained level also settles to on, which automations
    should not report again.
    """

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_translation_key = "water_above_boil_limit"

    def __init__(self, coordinator: AppKettleCoordinator) -> None:
        """Initialise the water limit sensor."""
        super().__init__(coordinator, "water_above_boil_limit")

    @property
    def is_on(self) -> bool | None:
        """Return whether the settled level exceeds the enabled limit."""
        return self.coordinator.water_above_limit

    @property
    def extra_state_attributes(self) -> dict[str, int | bool | None]:
        """Expose the limit and the settled level, in ml only when calibrated."""
        return {
            "limit_raw": self.coordinator.water_limit_raw,
            "limit_ml": self.coordinator.water_limit_ml,
            "stable_level_raw": self.coordinator.stable_level_raw,
            "stable_volume_ml": self.coordinator.stable_volume_ml,
            "limit_enabled": self.coordinator.water_limit_enabled,
            "after_placement": self.coordinator.placement_seen,
        }
