# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Data update coordinator for AppKettle."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import datetime
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
import time

from homeassistant.components.network import async_get_adapters
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from aioappkettle import (
    AppKettleClient,
    AppKettleCommandRejectedError,
    AppKettleError,
    AppKettleIdentityError,
    KettleDeviceInfo,
    KettleInfo,
    KettleState,
    KettleStatus,
    VolumeCalibration,
    validate_kettle_name,
)

from .const import (
    CONF_KETTLE_NAME,
    CONF_PROTOCOL_LOGGING,
    DEFAULT_KEEP_WARM_MIN,
    DEFAULT_TARGET_TEMPERATURE_C,
    DOMAIN,
    LOGGER,
    MIN_KEEP_WARM_TEMPERATURE_C,
    SEGMENT_LOCAL,
    SEGMENT_ROUTED,
    WATER_LIMIT_MEASURE_TIMEOUT_S,
    WATER_LIMIT_TARGET_C,
    WATER_LIMIT_TOLERANCE_RAW,
)
from .protocol_log import ProtocolJournal
from .water_limit import StableLevelTracker

type AppKettleConfigEntry = ConfigEntry[AppKettleCoordinator]

# No live values survive a lost session (SR-006).
UNKNOWN_STATUS = KettleStatus(
    state=KettleState.UNKNOWN,
    temperature_c=None,
    target_temperature_c=None,
    water_level_raw=None,
    keep_warm_remaining_min=None,
)


def _displayed_status(status: KettleStatus) -> KettleStatus:
    """Show a kettle the library knows is lifted as off base (FR-INT-004).

    The base reports standby about three minutes after the kettle is lifted;
    ``state_code`` keeps the raw device code for diagnostics.
    """
    if status.on_base is False and status.state is not KettleState.OFF_BASE:
        return replace(status, state=KettleState.OFF_BASE)
    return status


def _logged_fields(status: KettleStatus | None) -> tuple[object, ...] | None:
    """Status fields whose changes are logged (FR-INT-024)."""
    if status is None:
        return None
    return (
        status.state,
        status.state_code,
        status.on_base,
        status.temperature_c,
        status.target_temperature_c,
        status.water_level_raw,
        status.keep_warm_remaining_min,
    )


@dataclass(frozen=True, slots=True)
class AppKettleData:
    """Everything the entities need from the current status."""

    status: KettleStatus
    info: KettleDeviceInfo | None
    response_time_ms: float | None
    # From the current status or explicit refresh only; never carried over (SR-006).
    water_level_raw: int | None = None
    volume_ml: int | None = None
    # Settled level for the boil water limit (FR-INT-031); None while measuring.
    stable_level_raw: int | None = None
    stable_volume_ml: int | None = None


class AppKettleCoordinator(DataUpdateCoordinator[AppKettleData]):
    """Share pushed status and reconnect without replaying commands.

    The boil settings are local values of the number entities; they are not
    device state and never start heating on their own (SR-001).
    """

    config_entry: AppKettleConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: AppKettleConfigEntry,
        client: AppKettleClient,
        calibration: VolumeCalibration | None = None,
    ) -> None:
        """Initialise the coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
        )
        self.client = client
        self.connected = False
        self.status_ok = True
        self._stopping = False
        self._identity_logged = False
        self._retry_delay = 5
        self._cancel_reconnect: Callable[[], None] | None = None
        self._reconnect_task: asyncio.Task[None] | None = None
        self._latest_status: KettleStatus | None = None
        # Last valid temperature of this session and when it was received (FR-INT-004).
        self.last_temperature: tuple[int, datetime] | None = None
        self._response_time_ms: float | None = None
        self.boil_target_temperature_c = DEFAULT_TARGET_TEMPERATURE_C
        self.boil_keep_warm_min = DEFAULT_KEEP_WARM_MIN
        self.estimated_heater_power_w = 0
        # Boil water limit (FR-INT-031): the switch restores the enable flag;
        # the measured raw limit is loaded from storage, None until measured.
        self.water_limit_enabled = True
        self.water_limit_raw: int | None = None
        self._level_tracker = StableLevelTracker()
        # A retained level after startup is not a new placement; alerts wait for a lift.
        self.placement_seen = False
        self._clock: Callable[[], float] = time.monotonic
        self.info: KettleDeviceInfo | None = None
        self.firmware_version: str | None = None
        self.kettle_name: str | None = None
        # True when the displayed name is the stored one, not a fresh reading.
        self.kettle_name_cached = False
        self.network_segment: str | None = None
        self._latest_discovery_info: KettleInfo | None = None
        self.calibration = calibration
        self.protocol_journal = ProtocolJournal(
            hass,
            client,
            Path(hass.config.path("appkettle_diagnostics", entry.entry_id, "protocol.jsonl")),
            self.async_update_listeners,
        )

    async def async_set_protocol_logging(self, enabled: bool) -> None:
        """Change only local diagnostics, preserving all other entry options."""
        try:
            if enabled:
                await self.protocol_journal.async_start()
            else:
                await self.protocol_journal.async_stop()
        except OSError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="protocol_logging_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            options={**self.config_entry.options, CONF_PROTOCOL_LOGGING: enabled},
        )

    async def _async_update_info(self) -> KettleDeviceInfo | None:
        """Read API 33 once per connection or explicit refresh."""
        try:
            info = await self.client.async_get_device_info()
        except AppKettleError as err:
            LOGGER.debug("No usable device information reply: %s", err)
            return None
        self.info = info
        return info

    async def async_command(self, command: Callable[[], Awaitable[None]]) -> None:
        """Run one user-requested command; subsequent status arrives by push.

        The command is never retried (SR-004); an error is raised to the
        caller as a translated :class:`HomeAssistantError`.
        """
        try:
            if not self.client.connected:
                await self.client.async_connect(
                    self._async_status_received, self._async_disconnected
                )
            await command()
        except AppKettleCommandRejectedError as err:
            reason = getattr(err, "reason", None)
            if err.api == "START_KEEP_WARM" and reason in (
                "keep_warm_standby",
                "keep_warm_temperature_required",
            ):
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key=reason,
                ) from err
            if err.api == "START_BOIL" and err.reply_content is not None:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="boil_rejected",
                    translation_placeholders={
                        "reply": err.reply_content.hex().upper(),
                    },
                ) from err
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        except AppKettleError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err

    async def async_boil(
        self, target_temperature_c: int | None = None, keep_warm_min: int | None = None
    ) -> None:
        """Boil with the given values or, if omitted, the number settings."""
        target = (
            self.boil_target_temperature_c if target_temperature_c is None else target_temperature_c
        )
        keep_warm = self.boil_keep_warm_min if keep_warm_min is None else keep_warm_min
        if self.data is not None and self.data.status.state is KettleState.OFF_BASE:
            # The library would refuse after reading the status; avoid the traffic.
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="boil_off_base",
            )
        self._check_water_limit(target)
        await self.async_command(lambda: self.client.async_boil(target, keep_warm))

    def _check_water_limit(self, target_temperature_c: int) -> None:
        """Refuse a full boil above the water limit or before it is known (SR-015)."""
        if not self.boil_blocked_by_water(target_temperature_c):
            return
        limit = self._level_text(self.water_limit_raw)
        stable = self.stable_level_raw
        if stable is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="boil_water_unknown",
                translation_placeholders={"limit": limit},
            )
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="boil_water_above_limit",
            translation_placeholders={"level": self._level_text(stable), "limit": limit},
        )

    def _level_text(self, raw: int | None) -> str:
        """Show millilitres when calibrated, otherwise the raw level."""
        volume = self._volume_ml(raw)
        return f"{volume} ml" if volume is not None else str(raw)

    @property
    def stable_level_raw(self) -> int | None:
        """Return the settled raw level, or None while unknown or measuring."""
        return self.data.stable_level_raw if self.data is not None else None

    @property
    def stable_volume_ml(self) -> int | None:
        """Return the calibrated settled volume, or None."""
        return self.data.stable_volume_ml if self.data is not None else None

    @property
    def water_limit_ml(self) -> int | None:
        """Return the calibrated volume of the measured limit, or None."""
        return self._volume_ml(self.water_limit_raw)

    @property
    def water_above_limit(self) -> bool | None:
        """Return whether the settled level exceeds the measured limit.

        False while the limit is disabled or not measured; None while the
        level is unknown or settling. Readings within the noise tolerance of
        the measured level count as at the limit.
        """
        if not self.water_limit_enabled or self.water_limit_raw is None:
            return False
        stable = self.stable_level_raw
        if stable is None:
            return None
        return stable > self.water_limit_raw + WATER_LIMIT_TOLERANCE_RAW

    async def async_measure_water_limit(self) -> int:
        """Wait for a settled level on the base and return it (FR-INT-031).

        Raises ``ValueError`` with a flow error key when the kettle is not
        connected, not on the base or the level does not settle in time.
        Only pushed status is used; no command is sent to the kettle.
        """
        for _ in range(WATER_LIMIT_MEASURE_TIMEOUT_S + 1):
            if not self.connected:
                raise ValueError("not_connected")
            if self.data.status.state in (KettleState.OFF_BASE, KettleState.NEEDS_RESEAT):
                raise ValueError("off_base")
            if (stable := self.stable_level_raw) is not None:
                return stable
            await asyncio.sleep(1)
        raise ValueError("not_settled")

    @callback
    def async_set_water_limit(self, level_raw: int | None) -> None:
        """Apply a measured or reset limit without reloading the entry."""
        self.water_limit_raw = level_raw
        self.async_update_listeners()

    def _limit_applies(self, target_temperature_c: int | None) -> bool:
        target = (
            self.boil_target_temperature_c if target_temperature_c is None else target_temperature_c
        )
        return self.water_limit_enabled and target >= WATER_LIMIT_TARGET_C

    def boil_blocked_by_water(self, target_temperature_c: int | None = None) -> bool:
        """Check whether a boil to the target is refused, also while measuring."""
        return self._limit_applies(target_temperature_c) and self.water_above_limit is not False

    def boil_above_water_limit(self, target_temperature_c: int | None = None) -> bool:
        """Check whether a boil to the target is refused for a measured volume.

        The Boil button is unavailable only then; while the volume is unknown
        a press explains why the boil is refused.
        """
        return self._limit_applies(target_temperature_c) and self.water_above_limit is True

    async def async_set_kettle_name(self, name: str) -> None:
        """Validate before connecting, then publish only verified device state."""
        if self.network_segment == SEGMENT_ROUTED:
            # The read-back needs the kettle's broadcast reply (FR-INT-028).
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="routed_segment_name",
            )
        try:
            validate_kettle_name(name)
        except AppKettleCommandRejectedError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="invalid_kettle_name",
            ) from err

        async def rename() -> None:
            info = await self.client.async_set_name(name)
            self._set_verified_name(info.name if self.connected else None)
            self._latest_discovery_info = info
            self._async_update_device_registry(info)
            self.async_update_listeners()

        try:
            await self.async_command(rename)
        except HomeAssistantError:
            # A lost acknowledgement/read-back can follow an applied write.
            self._set_verified_name(None)
            self._store_kettle_name(None)
            self.async_update_listeners()
            raise

    async def async_keep_warm_start(self) -> None:
        """Start keep-warm using the configured duration."""
        duration = self.boil_keep_warm_min
        if duration == 0:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="keep_warm_duration_required",
            )

        def check_start_conditions() -> None:
            if self.keep_warm_in_standby:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="keep_warm_standby",
                )
            if not self.keep_warm_temperature_ok:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="keep_warm_temperature_required",
                )

        async def start() -> None:
            check_start_conditions()
            await self.client.async_keep_warm_start(duration)

        check_start_conditions()
        await self.async_command(start)

    @property
    def keep_warm_in_standby(self) -> bool:
        """Check the latest reported state for standalone keep-warm."""
        return self.data is not None and self.data.status.state == KettleState.STANDBY

    @property
    def boil_in_progress(self) -> bool:
        """Check the latest reported state for an active boil."""
        return self.data is not None and self.data.status.state == KettleState.HEATING

    @property
    def keep_warm_temperature_ok(self) -> bool:
        """Only enable standalone keep-warm with a known warm temperature."""
        temperature = self.data.status.temperature_c if self.data is not None else None
        return temperature is not None and temperature >= MIN_KEEP_WARM_TEMPERATURE_C

    @property
    def discovery_available(self) -> bool:
        """Discovery replies reach HA unless the kettle is known to be routed."""
        return self.network_segment != SEGMENT_ROUTED

    def _set_verified_name(self, name: str | None) -> None:
        """Publish a name just read from the kettle and remember it."""
        self.kettle_name = name
        self.kettle_name_cached = False
        if name is not None:
            self._store_kettle_name(name)

    def _store_kettle_name(self, name: str | None) -> None:
        """Keep the last verified name in the entry for a routed segment."""
        entry = self.config_entry
        if entry.data.get(CONF_KETTLE_NAME) == name:
            return
        data = {key: value for key, value in entry.data.items() if key != CONF_KETTLE_NAME}
        if name is not None:
            data[CONF_KETTLE_NAME] = name
        self.hass.config_entries.async_update_entry(entry, data=data)

    def _stored_kettle_name(self) -> str | None:
        """Return the remembered name; the device name covers older entries."""
        name = self.config_entry.data.get(CONF_KETTLE_NAME)
        if isinstance(name, str):
            return name
        registry = dr.async_get(self.hass)
        device = registry.async_get_device(identifiers={(DOMAIN, self.client.imei)})
        return device.name if device is not None else None

    async def _async_update_network_segment(self) -> None:
        """Compare the session address with HA's own IPv4 subnets (FR-INT-028)."""
        segment = None
        try:
            address = IPv4Address(self.client.remote_address or "")
        except ValueError:
            address = None
        if address is not None:
            networks = [
                IPv4Network(f"{ipv4['address']}/{ipv4['network_prefix']}", strict=False)
                for adapter in await async_get_adapters(self.hass)
                for ipv4 in adapter["ipv4"]
            ]
            if networks:
                local = any(address in network for network in networks)
                segment = SEGMENT_LOCAL if local else SEGMENT_ROUTED
        if segment != self.network_segment:
            if segment == SEGMENT_ROUTED:
                LOGGER.info(
                    "Kettle at %s is outside Home Assistant's network segments; "
                    "discovery, calibration and renaming are unavailable",
                    address,
                )
            self.network_segment = segment

    def _volume_ml(self, raw: int | None) -> int | None:
        """Return the calibrated volume; unknown without calibration."""
        if raw is None or self.calibration is None:
            return None
        return self.calibration.volume_ml(raw)

    def _async_update_device_registry(self, info: KettleInfo) -> None:
        """Sync verified kettle name and discovery firmware to the device."""
        if info.firmware_version is not None:
            self.firmware_version = info.firmware_version
        registry = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(registry, self.config_entry.entry_id):
            if (DOMAIN, self.client.imei) not in device.identifiers:
                continue
            if info.name is not None and device.name != info.name:
                registry.async_update_device(device.id, name=info.name)
            if info.firmware_version is not None and device.sw_version != info.firmware_version:
                registry.async_update_device(device.id, sw_version=info.firmware_version)

    @callback
    def async_sync_device_registry(self) -> None:
        """Apply cached discovery metadata after entities register the device."""
        if self._latest_discovery_info is not None:
            self._async_update_device_registry(self._latest_discovery_info)

    async def _async_update_data(self) -> AppKettleData:
        """Connect or explicitly refresh; no periodic status polling."""
        try:
            response_time = await self.client.async_connect(
                self._async_status_received, self._async_disconnected
            )
        except AppKettleError as err:
            self._async_disconnected(err)
            return self._data(UNKNOWN_STATUS)
        self._response_time_ms = round(response_time * 1000, 1)
        self._latest_status = None
        status = await self._async_get_status()
        if not self.client.connected:
            return self._data(UNKNOWN_STATUS)
        status = self._latest_status or status
        if status is not UNKNOWN_STATUS:
            self._async_status_received(status)
        await self._async_update_info()
        # A newer push can arrive while awaiting device information.
        if not self.client.connected:
            return self._data(UNKNOWN_STATUS)
        status = self._latest_status or status
        fresh = None
        await self._async_update_network_segment()
        if not self.discovery_available:
            # No probe: its broadcast reply cannot reach HA (FR-INT-028).
            self.kettle_name = self._stored_kettle_name()
            self.kettle_name_cached = True
        else:
            self._set_verified_name(None)
            try:
                fresh = await self.client.async_get_info()
            except AppKettleError as err:
                LOGGER.debug("No usable discovery information: %s", err)
            else:
                self._set_verified_name(fresh.name)
                self._latest_discovery_info = fresh
                self._async_update_device_registry(fresh)
        if not self.client.connected:
            self.kettle_name = None
            return self._data(UNKNOWN_STATUS)
        status = _displayed_status(self._latest_status or status)
        raw = (
            None
            if status.state in (KettleState.OFF_BASE, KettleState.NEEDS_RESEAT)
            else status.water_level_raw
        )
        if (
            raw is None
            and status.state
            not in (
                KettleState.OFF_BASE,
                KettleState.NEEDS_RESEAT,
            )
            and status.temperature_c is not None
            and fresh
        ):
            raw = fresh.water_level_raw
        return self._build_data(status, raw, self._response_time_ms)

    def _data(self, status: KettleStatus) -> AppKettleData:
        status = _displayed_status(status)
        raw = (
            None
            if status.state in (KettleState.OFF_BASE, KettleState.NEEDS_RESEAT)
            else status.water_level_raw
        )
        return self._build_data(status, raw, self._response_time_ms if self.connected else None)

    def _build_data(
        self, status: KettleStatus, raw: int | None, response_time_ms: float | None
    ) -> AppKettleData:
        if status.state in (KettleState.OFF_BASE, KettleState.NEEDS_RESEAT):
            self.placement_seen = True
        stable = self._level_tracker.add(self._clock(), raw)
        return AppKettleData(
            status=status,
            info=self.info,
            response_time_ms=response_time_ms,
            water_level_raw=raw,
            volume_ml=self._volume_ml(raw),
            stable_level_raw=stable,
            stable_volume_ml=self._volume_ml(stable),
        )

    @callback
    def _async_status_received(self, status: KettleStatus) -> None:
        """Publish a fresh status even when a command is waiting for its ACK."""
        if self._stopping:
            return
        if not self.connected:
            LOGGER.info("Kettle connection established")
        self.connected = True
        self.status_ok = True
        self._retry_delay = 5
        self._identity_logged = False
        if _logged_fields(status) != _logged_fields(self._latest_status):
            # Only changes: status is pushed every few seconds and the
            # keep-warm seconds would otherwise log every push (FR-INT-024).
            LOGGER.debug(
                "Kettle status: state %s (code %s), temperature %s, target %s, "
                "water level raw %s, keep warm remaining %s min",
                status.state.value,
                status.state_code,
                status.temperature_c,
                status.target_temperature_c,
                status.water_level_raw,
                status.keep_warm_remaining_min,
            )
        self._latest_status = status
        if status.temperature_c is not None:
            self.last_temperature = (status.temperature_c, dt_util.utcnow())
        if self._cancel_reconnect is not None:
            self._cancel_reconnect()
            self._cancel_reconnect = None
        self.async_set_updated_data(self._data(status))

    @callback
    def _async_disconnected(self, error: AppKettleError) -> None:
        """Clear live values and schedule a bounded-backoff reconnect."""
        if self._stopping:
            return
        if isinstance(error, AppKettleIdentityError):
            # Logged once per episode; nothing is controlled meanwhile (SR-013).
            if not self._identity_logged:
                LOGGER.error(
                    "Device at %s is not kettle %s (reported: %s); "
                    "use Reconfigure to fix the address",
                    self.client.host,
                    self.client.imei,
                    error.reported or "no IMEI",
                )
                self._identity_logged = True
        elif self.status_ok:
            LOGGER.warning("Kettle connection lost: %s", error)
        self.connected = False
        self.status_ok = False
        self._latest_status = None
        self.last_temperature = None
        self.kettle_name = None
        self.async_set_updated_data(self._data(UNKNOWN_STATUS))
        if self._cancel_reconnect is None:
            self._cancel_reconnect = async_call_later(
                self.hass, self._retry_delay, self._async_reconnect
            )
            self._retry_delay = min(self._retry_delay * 2, 60)

    async def async_reconnect_now(self) -> None:
        """Connect immediately instead of waiting for the backoff (FR-INT-023).

        Runs the read-only refresh sequence and never repeats a command (SR-004).
        """
        if self.connected:
            return
        if self._cancel_reconnect is not None:
            self._cancel_reconnect()
            self._cancel_reconnect = None
        self._retry_delay = 5
        await self.async_refresh()
        if not self.connected:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="reconnect_failed",
                translation_placeholders={"host": self.client.host},
            )

    @callback
    def _async_reconnect(self, _now: object) -> None:
        self._cancel_reconnect = None
        self._reconnect_task = self.config_entry.async_create_background_task(
            self.hass, self.async_refresh(), "AppKettle reconnect"
        )

    async def async_shutdown(self) -> None:
        """Release timers, reader and socket on unload or HA shutdown."""
        self._stopping = True
        if self._cancel_reconnect is not None:
            self._cancel_reconnect()
            self._cancel_reconnect = None
        if self._reconnect_task is not None:
            self._reconnect_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._reconnect_task
        await self.client.async_disconnect()
        await self.protocol_journal.async_stop("integration_shutdown")
        await super().async_shutdown()

    async def _async_get_status(self) -> KettleStatus:
        """Read fresh status; a lost session invalidates availability until recovery."""
        try:
            status = await self.client.async_get_status()
        except AppKettleError as err:
            if self.client.connected:
                # The library keeps a session that still pushes status after an
                # unanswered request (FR-LIB-009); the next push publishes it.
                if self.status_ok:
                    LOGGER.warning("No reply to the kettle status request: %s", err)
                self.status_ok = False
            else:
                self._async_disconnected(err)
            return UNKNOWN_STATUS
        return status
