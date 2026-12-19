# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Number platform for the local boil settings (FR-INT-018).

The values are stored in Home Assistant only and used by the boil button.
Changing or restoring them never sends anything to the kettle (SR-001).
"""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntityDescription,
    NumberMode,
    RestoreNumber,
)
from homeassistant.const import EntityCategory, UnitOfPower, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from aioappkettle.const import (
    MAX_KEEP_WARM_MIN,
    MAX_TARGET_TEMPERATURE_C,
    MIN_KEEP_WARM_MIN,
    MIN_TARGET_TEMPERATURE_C,
)

from .const import DEFAULT_KEEP_WARM_MIN, DEFAULT_TARGET_TEMPERATURE_C
from .coordinator import AppKettleConfigEntry, AppKettleCoordinator
from .entity import AppKettleEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class AppKettleNumberEntityDescription(NumberEntityDescription):
    """Describes a local boil setting stored on the coordinator."""

    attribute: str
    default: int


NUMBERS: tuple[AppKettleNumberEntityDescription, ...] = (
    AppKettleNumberEntityDescription(
        key="boil_target_temperature",
        translation_key="boil_target_temperature",
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        native_min_value=MIN_TARGET_TEMPERATURE_C,
        native_max_value=MAX_TARGET_TEMPERATURE_C,
        native_step=1,
        mode=NumberMode.SLIDER,
        entity_category=EntityCategory.CONFIG,
        attribute="boil_target_temperature_c",
        default=DEFAULT_TARGET_TEMPERATURE_C,
    ),
    AppKettleNumberEntityDescription(
        key="boil_keep_warm",
        translation_key="boil_keep_warm",
        # No duration device class: HA renders it as a narrow duration ("0min"/"0m").
        native_unit_of_measurement=UnitOfTime.MINUTES,
        native_min_value=MIN_KEEP_WARM_MIN,
        native_max_value=MAX_KEEP_WARM_MIN,
        native_step=1,
        mode=NumberMode.SLIDER,
        entity_category=EntityCategory.CONFIG,
        attribute="boil_keep_warm_min",
        default=DEFAULT_KEEP_WARM_MIN,
    ),
    AppKettleNumberEntityDescription(
        key="estimated_heater_power",
        translation_key="estimated_heater_power",
        device_class=NumberDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        native_min_value=0,
        native_max_value=10000,
        native_step=1,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        attribute="estimated_heater_power_w",
        default=0,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AppKettleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the boil settings."""
    coordinator = entry.runtime_data
    async_add_entities(AppKettleNumber(coordinator, description) for description in NUMBERS)


class AppKettleNumber(AppKettleEntity, RestoreNumber):
    """A boil setting kept in Home Assistant and restored after restarts."""

    entity_description: AppKettleNumberEntityDescription

    def __init__(
        self,
        coordinator: AppKettleCoordinator,
        description: AppKettleNumberEntityDescription,
    ) -> None:
        """Initialise the setting with its default."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_native_value = description.default

    @property
    def available(self) -> bool:
        """Local settings stay editable while the kettle is unreachable."""
        return True

    async def async_added_to_hass(self) -> None:
        """Restore the last valid value; it is only stored, never sent."""
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        low = self.native_min_value
        high = self.native_max_value
        if last is not None and last.native_value is not None and low <= last.native_value <= high:
            self._attr_native_value = round(last.native_value)
        self._store()

    async def async_set_native_value(self, value: float) -> None:
        """Store a new setting."""
        self._attr_native_value = round(value)
        self._store()
        self.async_write_ha_state()

    def _store(self) -> None:
        setattr(self.coordinator, self.entity_description.attribute, self._attr_native_value)
        if self.entity_description.key != "boil_keep_warm":
            # The heating estimate and the boil water limit depend on these values.
            self.coordinator.async_update_listeners()
