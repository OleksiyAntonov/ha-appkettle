# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Sensor platform for AppKettle."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from ipaddress import IPv4Address
from math import ceil, isfinite
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    EntityCategory,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from aioappkettle import KettleState
from aioappkettle.const import MAX_TARGET_TEMPERATURE_C

from .const import MAX_ESTIMATE_VOLUME_ML, SEGMENT_LOCAL, SEGMENT_ROUTED
from .coordinator import AppKettleConfigEntry, AppKettleCoordinator, AppKettleData
from .entity import AppKettleEntity


def _ip_address(coordinator: AppKettleCoordinator) -> str | None:
    """Return the connected IP; a DNS host name is shown only after it resolved (FR-INT-015)."""
    client = coordinator.client
    if client.remote_address:
        return client.remote_address
    try:
        return str(IPv4Address(client.host))
    except ValueError:
        return None


def _last_temperature(coordinator: AppKettleCoordinator, data: AppKettleData) -> dict[str, Any]:
    """While the temperature is unknown, expose the last valid reading as such (FR-INT-004)."""
    if data.status.temperature_c is not None or coordinator.last_temperature is None:
        return {}
    value, received = coordinator.last_temperature
    return {"last_temperature_c": value, "last_reading": received}


def _heating_seconds(coordinator: AppKettleCoordinator, data: AppKettleData) -> int | None:
    """Estimate ideal water heating time in seconds, not a device countdown."""
    status = data.status
    volume = data.volume_ml
    temperature = status.temperature_c
    target = status.target_temperature_c
    power = coordinator.estimated_heater_power_w or (data.info.rated_power_w if data.info else None)
    if (
        status.state is not KettleState.HEATING
        or volume is None
        or not 0 < volume <= MAX_ESTIMATE_VOLUME_ML
        or temperature is None
        or target is None
        or not 0 <= temperature < target <= MAX_TARGET_TEMPERATURE_C
        or power is None
        or not isfinite(power)
        or power <= 0
    ):
        return None
    return ceil(volume * 4.186 * (target - temperature) / power)


def _heating_minutes(coordinator: AppKettleCoordinator, data: AppKettleData) -> int | None:
    """Keep the sensor's existing rounded-minute state."""
    seconds = _heating_seconds(coordinator, data)
    return ceil(seconds / 60) if seconds is not None else None


def _keep_warm_remaining(data: AppKettleData, value: int | None) -> int | None:
    """Show zero in ready, where the kettle may still report a stale duration."""
    return 0 if data.status.state is KettleState.READY and value is not None else value


def _keep_warm_attributes(_: AppKettleCoordinator, data: AppKettleData) -> dict[str, Any]:
    """Return reported minutes and seconds for a mm:ss countdown (FR-INT-004)."""
    # Libraries before keep_warm_remaining_s report minutes only.
    seconds = getattr(data.status, "keep_warm_remaining_s", None)
    return {
        "reported_minutes": data.status.keep_warm_remaining_min,
        "remaining_seconds": _keep_warm_remaining(data, seconds),
    }


# The coordinator serialises all kettle access.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class AppKettleSensorEntityDescription(SensorEntityDescription):
    """Describes an AppKettle sensor."""

    value_fn: Callable[[AppKettleCoordinator, AppKettleData], str | float | None]
    attributes_fn: Callable[[AppKettleCoordinator, AppKettleData], Mapping[str, Any]] | None = None


SENSORS: tuple[AppKettleSensorEntityDescription, ...] = (
    AppKettleSensorEntityDescription(
        key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda _, data: data.status.temperature_c,
        attributes_fn=_last_temperature,
    ),
    AppKettleSensorEntityDescription(
        key="target_temperature",
        translation_key="target_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda _, data: data.status.target_temperature_c,
    ),
    AppKettleSensorEntityDescription(
        key="volume",
        translation_key="volume",
        device_class=SensorDeviceClass.VOLUME_STORAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfVolume.MILLILITERS,
        value_fn=lambda _, data: data.volume_ml,
    ),
    AppKettleSensorEntityDescription(
        key="state",
        translation_key="state",
        device_class=SensorDeviceClass.ENUM,
        options=[state.value for state in KettleState if state is not KettleState.UNKNOWN],
        value_fn=lambda _, data: (
            None if data.status.state is KettleState.UNKNOWN else data.status.state.value
        ),
        # Raw code, so undocumented states such as the "000" display can be identified.
        attributes_fn=lambda _, data: {"state_code": data.status.state_code},
    ),
    AppKettleSensorEntityDescription(
        key="estimated_heating_time",
        translation_key="estimated_heating_time",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=_heating_minutes,
        attributes_fn=lambda coordinator, data: {
            "estimated_seconds": _heating_seconds(coordinator, data)
        },
    ),
    AppKettleSensorEntityDescription(
        key="keep_warm_remaining",
        translation_key="keep_warm_remaining",
        # No duration device class: HA renders it as a narrow duration ("0min"/"0m").
        native_unit_of_measurement=UnitOfTime.MINUTES,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda _, data: _keep_warm_remaining(data, data.status.keep_warm_remaining_min),
        attributes_fn=_keep_warm_attributes,
    ),
    # Uncalibrated sensor value used for recalibration (FR-INT-017).
    AppKettleSensorEntityDescription(
        key="water_level_raw",
        translation_key="water_level_raw",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda _, data: data.water_level_raw,
    ),
    # Measured in the options flow; raw so it does not depend on calibration (FR-INT-031).
    AppKettleSensorEntityDescription(
        key="boil_water_limit",
        translation_key="boil_water_limit",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator, _: coordinator.water_limit_raw,
        attributes_fn=lambda coordinator, _: {"volume_ml": coordinator.water_limit_ml},
    ),
    # Network and MCU diagnostics (FR-INT-015).
    AppKettleSensorEntityDescription(
        key="ip_address",
        translation_key="ip_address",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator, _: _ip_address(coordinator),
    ),
    # Same segment as HA or routed; discovery features need "local" (FR-INT-028).
    AppKettleSensorEntityDescription(
        key="network_segment",
        translation_key="network_segment",
        device_class=SensorDeviceClass.ENUM,
        options=[SEGMENT_LOCAL, SEGMENT_ROUTED],
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator, _: coordinator.network_segment,
    ),
    AppKettleSensorEntityDescription(
        key="wifi_network",
        translation_key="wifi_network",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda _, data: data.info.wifi_ssid if data.info else None,
    ),
    AppKettleSensorEntityDescription(
        key="mcu_version",
        translation_key="mcu_version",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda _, data: data.info.mcu_version if data.info else None,
    ),
    AppKettleSensorEntityDescription(
        key="rated_power",
        translation_key="rated_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda _, data: data.info.rated_power_w if data.info else None,
    ),
    AppKettleSensorEntityDescription(
        key="response_time",
        translation_key="response_time",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MILLISECONDS,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda _, data: data.response_time_ms,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AppKettleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up AppKettle sensors."""
    coordinator = entry.runtime_data
    async_add_entities(AppKettleSensor(coordinator, description) for description in SENSORS)


class AppKettleSensor(AppKettleEntity, SensorEntity):
    """A read-only kettle measurement."""

    def __init__(
        self,
        coordinator: AppKettleCoordinator,
        description: AppKettleSensorEntityDescription,
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._value_fn = description.value_fn
        self._attributes_fn = description.attributes_fn
        self._update_value()

    def _update_value(self) -> None:
        """Copy the value; ``None`` keeps unknown values unknown."""
        data = self.coordinator.data
        self._attr_native_value = self._value_fn(self.coordinator, data)
        if self._attributes_fn is not None:
            self._attr_extra_state_attributes = dict(self._attributes_fn(self.coordinator, data))

    @callback
    def _handle_coordinator_update(self) -> None:
        """Refresh the value before writing the state."""
        self._update_value()
        super()._handle_coordinator_update()
