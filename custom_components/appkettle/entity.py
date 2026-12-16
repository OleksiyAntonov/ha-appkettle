# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Base entity for AppKettle."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, MODEL
from .coordinator import AppKettleCoordinator


class AppKettleEntity(CoordinatorEntity[AppKettleCoordinator]):
    """Common device information and naming for AppKettle entities."""

    _attr_has_entity_name = True

    @property
    def available(self) -> bool:
        """Device values require an active integration connection."""
        return self.coordinator.connected and super().available

    def __init__(self, coordinator: AppKettleCoordinator, key: str) -> None:
        """Initialise the entity for one kettle."""
        super().__init__(coordinator)
        imei = coordinator.client.imei
        self._attr_unique_id = f"{imei}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, imei)},
            manufacturer=MANUFACTURER,
            model=MODEL,
            serial_number=imei,
        )
        if coordinator.firmware_version is not None:
            self._attr_device_info["sw_version"] = coordinator.firmware_version
