# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Button platform for AppKettle commands (FR-INT-007)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import AppKettleConfigEntry, AppKettleCoordinator
from .entity import AppKettleEntity

# The client lock serialises all kettle access.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class AppKettleButtonEntityDescription(ButtonEntityDescription):
    """Describes an AppKettle command button."""

    press_fn: Callable[[AppKettleCoordinator], Awaitable[None]]
    only_disconnected: bool = False


BUTTONS: tuple[AppKettleButtonEntityDescription, ...] = (
    AppKettleButtonEntityDescription(
        key="boil",
        translation_key="boil",
        press_fn=lambda coordinator: coordinator.async_boil(),
    ),
    # Like every command, stop needs a connected kettle (SR-003).
    AppKettleButtonEntityDescription(
        key="stop",
        translation_key="stop",
        press_fn=lambda coordinator: coordinator.async_command(coordinator.client.async_stop),
    ),
    AppKettleButtonEntityDescription(
        key="keep_warm_start",
        translation_key="keep_warm_start",
        press_fn=lambda coordinator: coordinator.async_keep_warm_start(),
    ),
    AppKettleButtonEntityDescription(
        key="standby",
        translation_key="standby",
        press_fn=lambda coordinator: coordinator.async_command(coordinator.client.async_standby),
    ),
    # Sends only KeepConnect; offered only while disconnected to skip the backoff (FR-INT-023).
    AppKettleButtonEntityDescription(
        key="reconnect",
        translation_key="reconnect",
        entity_category=EntityCategory.DIAGNOSTIC,
        only_disconnected=True,
        press_fn=lambda coordinator: coordinator.async_reconnect_now(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AppKettleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up AppKettle command buttons."""
    coordinator = entry.runtime_data
    registry = er.async_get(hass)
    old_id = registry.async_get_entity_id(
        "button", DOMAIN, f"{coordinator.client.imei}_keep_warm_stop"
    )
    if old_id is not None:
        old_entry = registry.async_get(old_id)
        if old_entry is not None and old_entry.config_entry_id == entry.entry_id:
            registry.async_remove(old_id)
    async_add_entities(AppKettleButton(coordinator, description) for description in BUTTONS)


class AppKettleButton(AppKettleEntity, ButtonEntity):
    """One kettle command; each press sends it once without retry (SR-004)."""

    entity_description: AppKettleButtonEntityDescription

    def __init__(
        self,
        coordinator: AppKettleCoordinator,
        description: AppKettleButtonEntityDescription,
    ) -> None:
        """Initialise the button."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """Return whether the button can be pressed; reconnect only while disconnected."""
        if self.entity_description.only_disconnected:
            return not self.coordinator.connected
        if self.entity_description.key == "boil":
            return (
                super().available
                and not self.coordinator.boil_in_progress
                and not self.coordinator.boil_above_water_limit()
            )
        if self.entity_description.key == "keep_warm_start":
            return (
                super().available
                and self.coordinator.keep_warm_temperature_ok
                and not self.coordinator.keep_warm_in_standby
            )
        return super().available

    async def async_press(self) -> None:
        """Send the command."""
        if self.entity_description.key == "boil" and self.coordinator.boil_in_progress:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="boil_in_progress")
        await self.entity_description.press_fn(self.coordinator)
