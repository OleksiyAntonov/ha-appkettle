# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for setup, sensors and diagnostics.

Covers FR-INT-003..006, FR-INT-009, FR-INT-014, FR-INT-015, FR-INT-017, FR-INT-020,
FR-INT-029, FR-INT-030, SR-006, SR-013 and NFR-SEC-002.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
import logging
from typing import Any
from unittest.mock import MagicMock, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest

from aioappkettle import (
    AppKettleConnectionError,
    AppKettleIdentityError,
    AppKettleTimeoutError,
    KettleState,
    KettleStatus,
)
from custom_components.appkettle.const import DOMAIN
from custom_components.appkettle.diagnostics import async_get_config_entry_diagnostics
from tests.ha_common import MockConfigEntry, async_fire_time_changed

from .conftest import DEVICE_INFO, HOST, IMEI, INFO, STATUS, store_calibration

ON_BASE = "binary_sensor.appkettle_1234_on_base"


def _state(hass: HomeAssistant, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    assert state is not None, entity_id
    return state.state


def _device(hass: HomeAssistant, entry: MockConfigEntry) -> dr.DeviceEntry:
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert len(devices) == 1
    assert (DOMAIN, IMEI) in devices[0].identifiers
    return devices[0]


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_setup_and_unload(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    await _setup(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED


async def test_setup_retry_when_unreachable(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_client.connected = False
    mock_client.async_connect.side_effect = AppKettleConnectionError("offline")
    await _setup(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert _state(hass, "binary_sensor.appkettle_1234_connected") == "off"
    assert _state(hass, "sensor.appkettle_1234_temperature") == STATE_UNAVAILABLE


async def test_loaded_when_status_fails(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A reachable kettle loads; status values stay unknown, never invented."""
    mock_client.async_get_status.side_effect = AppKettleTimeoutError("no status")
    await _setup(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert _state(hass, "sensor.appkettle_1234_temperature") == STATE_UNAVAILABLE
    assert _state(hass, "sensor.appkettle_1234_state") == STATE_UNAVAILABLE
    diagnostics = await async_get_config_entry_diagnostics(hass, mock_config_entry)
    assert diagnostics["status_ok"] is False

    mock_client.async_get_status.side_effect = None
    await _poll(hass, freezer)
    assert _state(hass, "sensor.appkettle_1234_state") == "ready"
    diagnostics = await async_get_config_entry_diagnostics(hass, mock_config_entry)
    assert diagnostics["status_ok"] is True


async def test_sensor_states(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    await _setup(hass, mock_config_entry)
    assert _state(hass, "sensor.appkettle_1234_temperature") == "21"
    assert _state(hass, "sensor.appkettle_1234_target_temperature") == "100"
    assert _state(hass, "sensor.appkettle_1234_water_volume") == STATE_UNKNOWN
    assert _state(hass, "sensor.appkettle_1234_state") == "ready"
    assert hass.states.get("sensor.appkettle_1234_keep_warm_time_remaining") is None


async def test_keep_warm_remaining_in_ready(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """FR-INT-004: Ready is not an active countdown, but retain the reported value."""
    mock_config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "sensor", DOMAIN, f"{IMEI}_keep_warm_remaining", config_entry=mock_config_entry
    )
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{IMEI}_keep_warm_remaining")
    assert entity_id is not None
    on_status, _ = mock_client.async_connect.call_args.args
    for kettle_state, reported, expected in (
        (KettleState.KEEP_WARM, 3, "3"),
        (KettleState.HEATING, 3, "3"),
        (KettleState.READY, 3, "0"),
        (KettleState.READY, 0, "0"),
        (KettleState.READY, None, STATE_UNKNOWN),
        (KettleState.UNKNOWN, 3, "3"),
    ):
        on_status(replace(STATUS, state=kettle_state, keep_warm_remaining_min=reported))
        await hass.async_block_till_done()
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == expected
        assert state.attributes["reported_minutes"] == reported


@pytest.mark.skipif(
    not hasattr(STATUS, "keep_warm_remaining_s"), reason="needs aioappkettle with seconds"
)
async def test_keep_warm_remaining_seconds(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """FR-INT-004/FR-INT-024: seconds attribute; seconds-only changes are not logged."""
    mock_config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "sensor", DOMAIN, f"{IMEI}_keep_warm_remaining", config_entry=mock_config_entry
    )
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{IMEI}_keep_warm_remaining")
    assert entity_id is not None
    on_status, _ = mock_client.async_connect.call_args.args
    caplog.set_level(logging.DEBUG, logger="custom_components.appkettle")
    for kettle_state, seconds, expected in (
        (KettleState.KEEP_WARM, 179, 179),
        (KettleState.KEEP_WARM, 178, 178),
        (KettleState.READY, 178, 0),
        (KettleState.READY, None, None),
    ):
        caplog.clear()
        on_status(
            replace(
                STATUS,
                state=kettle_state,
                keep_warm_remaining_min=3 if seconds else None,
                keep_warm_remaining_s=seconds,
            )
        )
        await hass.async_block_till_done()
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.attributes["remaining_seconds"] == expected
        if seconds == 178 and kettle_state is KettleState.KEEP_WARM:
            assert "Kettle status" not in caplog.text


async def test_minute_values_are_not_duration_formatted(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """UI-008: Minutes are shown as "0 min", not as a narrow duration."""
    mock_config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "sensor", DOMAIN, f"{IMEI}_keep_warm_remaining", config_entry=mock_config_entry
    )
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    for platform, unique_id in (("number", "boil_keep_warm"), ("sensor", "keep_warm_remaining")):
        entity_id = registry.async_get_entity_id(platform, DOMAIN, f"{IMEI}_{unique_id}")
        assert entity_id is not None
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.attributes["unit_of_measurement"] == "min"
        assert "device_class" not in state.attributes


async def test_unknown_values_stay_unknown(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_client.async_get_status.return_value = KettleStatus(
        state=KettleState.UNKNOWN,
        temperature_c=None,
        target_temperature_c=None,
        water_level_raw=None,
        keep_warm_remaining_min=None,
        state_code=7,
    )
    await _setup(hass, mock_config_entry)
    assert _state(hass, "sensor.appkettle_1234_water_volume") == STATE_UNKNOWN
    state = hass.states.get("sensor.appkettle_1234_state")
    assert state is not None
    assert state.state == STATE_UNKNOWN
    # The raw code stays visible so undocumented states can be identified.
    assert state.attributes["state_code"] == 7
    diagnostics = await async_get_config_entry_diagnostics(hass, mock_config_entry)
    assert diagnostics["status"]["state_code"] == 7


async def test_entities_unavailable_after_failed_poll(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    await _setup(hass, mock_config_entry)
    mock_client.connected = False
    mock_client.async_connect.call_args.args[1](AppKettleConnectionError("offline"))
    await hass.async_block_till_done()
    assert _state(hass, "sensor.appkettle_1234_temperature") == STATE_UNAVAILABLE
    assert _state(hass, "binary_sensor.appkettle_1234_connected") == "off"


async def test_diagnostics_redacts_identity(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    await _setup(hass, mock_config_entry)
    diagnostics = await async_get_config_entry_diagnostics(hass, mock_config_entry)
    serialized = str(diagnostics)
    assert HOST not in serialized
    assert IMEI not in serialized
    assert "example-net" not in serialized
    assert "router-secret" not in serialized
    assert diagnostics["status"]["temperature_c"] == 21
    assert diagnostics["response_time_ms"] == 12.3
    assert diagnostics["device_info"]["mcu_version"] == "1.7"


async def test_device_info_from_discovery(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Firmware and the IMEI as device ID are registry fields; no MAC is invented."""
    await _setup(hass, mock_config_entry)
    device = _device(hass, mock_config_entry)
    assert device.sw_version == "V3.1"
    assert device.serial_number == IMEI
    assert device.connections == set()
    assert _state(hass, "sensor.appkettle_1234_ip_address") == HOST


async def test_ip_address_of_dns_host(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """A DNS host shows the address it resolved to, never the name (FR-INT-015)."""
    mock_client.host = "kettle.example"
    await _setup(hass, mock_config_entry)
    assert _state(hass, "sensor.appkettle_1234_ip_address") == STATE_UNKNOWN
    mock_client.remote_address = "192.0.2.30"
    mock_client.async_connect.call_args.args[0](STATUS)
    await hass.async_block_till_done()
    assert _state(hass, "sensor.appkettle_1234_ip_address") == "192.0.2.30"


async def test_disabled_diagnostic_sensors(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    for key in ("wifi_network", "mcu_version", "rated_power", "response_time"):
        registry.async_get_or_create(
            "sensor", DOMAIN, f"{IMEI}_{key}", config_entry=mock_config_entry
        )
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    expected = {
        "wifi_network": "example-net",
        "mcu_version": "1.7",
        "rated_power": "1500",
        "response_time": "12.3",
    }
    for key, value in expected.items():
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{IMEI}_{key}")
        assert entity_id is not None
        assert _state(hass, entity_id) == value
        if key == "rated_power":
            assert hass.states.get(entity_id).attributes["unit_of_measurement"] == "W"


async def test_missing_discovery_reply_keeps_entities_available(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_client.async_get_info.side_effect = AppKettleTimeoutError("no reply")
    await _setup(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert _state(hass, "sensor.appkettle_1234_ip_address") == HOST
    device = _device(hass, mock_config_entry)
    assert device.sw_version is None


async def test_device_info_uses_tcp_and_name_uses_discovery_when_status_has_level(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_client.async_get_status.return_value = replace(STATUS, water_level_raw=700)
    await _setup(hass, mock_config_entry)
    mock_client.async_get_device_info.assert_awaited_once()
    mock_client.async_get_info.assert_awaited_once()
    assert _device(hass, mock_config_entry).sw_version == "V3.1"


async def test_device_info_failure_preserves_status_and_old_information(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_client.async_get_status.return_value = replace(STATUS, water_level_raw=700)
    await _setup(hass, mock_config_entry)
    device = _device(hass, mock_config_entry)
    dr.async_get(hass).async_update_device(device.id, sw_version="V3.1")
    mock_client.async_get_device_info.side_effect = AppKettleTimeoutError("no reply")
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, "sensor.appkettle_1234_temperature") == "21"
    assert _device(hass, mock_config_entry).sw_version == "V3.1"
    assert mock_config_entry.runtime_data.info == DEVICE_INFO
    assert mock_client.async_get_info.await_count == 2


async def test_device_info_preserves_existing_registry_firmware(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_client.async_get_status.return_value = replace(STATUS, water_level_raw=700)
    mock_config_entry.add_to_hass(hass)
    dr.async_get(hass).async_get_or_create(
        config_entry_id=mock_config_entry.entry_id,
        identifiers={(DOMAIN, IMEI)},
        sw_version="V3.1",
    )
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    device = _device(hass, mock_config_entry)
    assert device.sw_version == "V3.1"
    assert device.name == "AK_Test"
    mock_client.async_get_info.assert_awaited_once()


async def _poll(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    # Explicit refresh only: pushed status replaces the old periodic poll.
    for entry in hass.config_entries.async_entries(DOMAIN):
        await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def test_discovery_probe_rate_and_firmware_update(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """One probe per poll; a new firmware version reaches the registry."""
    await _setup(hass, mock_config_entry)
    assert mock_client.async_get_info.await_count == 1

    mock_client.async_get_info.return_value = replace(INFO, firmware_version="V3.2")
    await _poll(hass, freezer)
    assert mock_client.async_get_info.await_count == 2
    device = _device(hass, mock_config_entry)
    assert device.sw_version == "V3.2"


CALIBRATION = [[400, 0], [500, 250], [900, 1250]]


@pytest.fixture
def calibrated_entry(
    hass_storage: dict[str, Any], mock_config_entry: MockConfigEntry
) -> MockConfigEntry:
    """Return the entry of a kettle with a stored calibration (FR-INT-027)."""
    store_calibration(hass_storage, CALIBRATION)
    return mock_config_entry


async def test_heating_estimate(
    hass: HomeAssistant, mock_client: MagicMock, calibrated_entry: MockConfigEntry
) -> None:
    """FR-INT-029: estimate from calibrated volume and reported or configured power."""
    mock_client.async_get_status.return_value = replace(
        STATUS,
        state=KettleState.HEATING,
        temperature_c=20,
        target_temperature_c=80,
        water_level_raw=800,
    )
    await _setup(hass, calibrated_entry)
    registry = er.async_get(hass)
    sensor = registry.async_get_entity_id("sensor", DOMAIN, f"{IMEI}_estimated_heating_time")
    power = registry.async_get_entity_id("number", DOMAIN, f"{IMEI}_estimated_heater_power")
    assert sensor
    assert power
    assert _state(hass, sensor) == "3"
    assert hass.states.get(sensor).attributes["estimated_seconds"] == 168
    await hass.services.async_call(
        "number", "set_value", {"entity_id": power, "value": 2400}, blocking=True
    )
    assert _state(hass, sensor) == "2"
    assert hass.states.get(sensor).attributes["estimated_seconds"] == 105
    mock_client.async_boil.assert_not_awaited()
    on_status, on_disconnect = mock_client.async_connect.call_args.args
    # 1000 ml * 4.186 J/(ml °C) * (target - temperature) / 2400 W, rounded up.
    for temperature, target, minutes, expected in (
        (21, 80, "2", 103),
        (25, 80, "2", 96),
        (25, 100, "3", 131),
        (25, 40, "1", 27),
    ):
        on_status(
            replace(
                STATUS,
                state=KettleState.HEATING,
                temperature_c=temperature,
                target_temperature_c=target,
                water_level_raw=800,
            )
        )
        await hass.async_block_till_done()
        assert _state(hass, sensor) == minutes
        assert hass.states.get(sensor).attributes["estimated_seconds"] == expected
    # Extrapolated volumes above 1700 ml up to the 2500 ml plausibility limit.
    for raw, minutes, expected in ((1100, "4", 229), (1400, "6", 328)):
        on_status(
            replace(
                STATUS,
                state=KettleState.HEATING,
                temperature_c=25,
                target_temperature_c=100,
                water_level_raw=raw,
            )
        )
        await hass.async_block_till_done()
        assert _state(hass, sensor) == minutes
        assert hass.states.get(sensor).attributes["estimated_seconds"] == expected
    for update in (
        replace(STATUS, state=KettleState.READY, water_level_raw=800),
        replace(STATUS, state=KettleState.HEATING, temperature_c=None, water_level_raw=800),
        replace(STATUS, state=KettleState.HEATING, target_temperature_c=None, water_level_raw=800),
        replace(STATUS, state=KettleState.HEATING, temperature_c=100, water_level_raw=800),
        replace(STATUS, state=KettleState.HEATING, water_level_raw=None),
        replace(STATUS, state=KettleState.HEATING, water_level_raw=400),
        replace(STATUS, state=KettleState.HEATING, water_level_raw=1401),
    ):
        on_status(update)
        await hass.async_block_till_done()
        assert _state(hass, sensor) == STATE_UNKNOWN
        assert hass.states.get(sensor).attributes["estimated_seconds"] is None
    mock_client.connected = False
    on_disconnect(AppKettleConnectionError("offline"))
    await hass.async_block_till_done()
    assert _state(hass, sensor) == STATE_UNAVAILABLE
    assert _state(hass, power) == "2400"


async def test_heating_estimate_without_power_or_calibration(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Missing inputs stay unknown and a configured power never invents volume."""
    mock_client.async_get_device_info.return_value = replace(DEVICE_INFO, rated_power_w=None)
    mock_client.async_get_status.return_value = replace(
        STATUS, state=KettleState.HEATING, temperature_c=20, water_level_raw=800
    )
    await _setup(hass, mock_config_entry)
    registry = er.async_get(hass)
    sensor = registry.async_get_entity_id("sensor", DOMAIN, f"{IMEI}_estimated_heating_time")
    power = registry.async_get_entity_id("number", DOMAIN, f"{IMEI}_estimated_heater_power")
    assert sensor
    assert power
    assert _state(hass, sensor) == STATE_UNKNOWN
    await hass.services.async_call(
        "number", "set_value", {"entity_id": power, "value": 2400}, blocking=True
    )
    assert _state(hass, sensor) == STATE_UNKNOWN


async def test_heating_estimate_manual_power_when_device_does_not_report_it(
    hass: HomeAssistant, mock_client: MagicMock, calibrated_entry: MockConfigEntry
) -> None:
    """Zero never invents a power rating; a manual rating can be reset to automatic."""
    mock_client.async_get_device_info.return_value = replace(DEVICE_INFO, rated_power_w=None)
    mock_client.async_get_status.return_value = replace(
        STATUS,
        state=KettleState.HEATING,
        temperature_c=20,
        target_temperature_c=80,
        water_level_raw=800,
    )
    await _setup(hass, calibrated_entry)
    registry = er.async_get(hass)
    sensor = registry.async_get_entity_id("sensor", DOMAIN, f"{IMEI}_estimated_heating_time")
    power = registry.async_get_entity_id("number", DOMAIN, f"{IMEI}_estimated_heater_power")
    assert sensor
    assert power
    assert _state(hass, sensor) == STATE_UNKNOWN
    for value, expected in ((2400, "2"), (0, STATE_UNKNOWN)):
        await hass.services.async_call(
            "number", "set_value", {"entity_id": power, "value": value}, blocking=True
        )
        assert _state(hass, sensor) == expected


async def test_calibrated_volume_from_raw_level(
    hass: HomeAssistant,
    mock_client: MagicMock,
    calibrated_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The raw level of the current poll is converted; stale or off-base is unknown."""
    mock_client.async_get_status.return_value = replace(STATUS, water_level_raw=None)
    mock_client.async_get_info.return_value = replace(INFO, on_base=True, water_level_raw=700)
    entry = calibrated_entry
    await _setup(hass, entry)
    assert _state(hass, "sensor.appkettle_1234_water_volume") == "750"

    mock_client.async_get_info.return_value = replace(INFO, on_base=True, water_level_raw=1000)
    await _poll(hass, freezer)
    assert _state(hass, "sensor.appkettle_1234_water_volume") == "1500"

    mock_client.async_get_info.side_effect = AppKettleTimeoutError("no reply")
    await _poll(hass, freezer)
    assert _state(hass, "sensor.appkettle_1234_water_volume") == STATE_UNKNOWN

    mock_client.async_get_info.side_effect = None
    mock_client.async_get_info.return_value = replace(INFO, on_base=False)
    await _poll(hass, freezer)
    assert _state(hass, "sensor.appkettle_1234_water_volume") == STATE_UNKNOWN


async def test_standby_after_removal_does_not_use_discovery_level(
    hass: HomeAssistant,
    mock_client: MagicMock,
    calibrated_entry: MockConfigEntry,
) -> None:
    """FR-INT-017: discovery fallback requires a current seated temperature."""
    mock_client.async_get_status.return_value = replace(
        STATUS,
        state=KettleState.STANDBY,
        temperature_c=None,
        water_level_raw=None,
    )
    mock_client.async_get_info.return_value = replace(INFO, on_base=True, water_level_raw=700)
    await _setup(hass, calibrated_entry)

    assert _state(hass, "sensor.appkettle_1234_water_volume") == STATE_UNKNOWN


async def test_lifted_standby_is_shown_off_base(
    hass: HomeAssistant,
    mock_client: MagicMock,
    calibrated_entry: MockConfigEntry,
) -> None:
    """FR-INT-004: standby after a confirmed removal still shows the kettle off base."""
    lifted = replace(
        STATUS,
        state=KettleState.STANDBY,
        state_code=2,
        temperature_c=None,
        water_level_raw=None,
        on_base=False,
    )
    mock_client.async_get_status.return_value = lifted
    mock_client.async_get_info.return_value = replace(INFO, on_base=True, water_level_raw=700)
    await _setup(hass, calibrated_entry)

    state = hass.states.get("sensor.appkettle_1234_state")
    assert state.state == "off_base"
    assert state.attributes["state_code"] == 2
    assert _state(hass, "sensor.appkettle_1234_water_volume") == STATE_UNKNOWN
    assert _state(hass, ON_BASE) == "off"

    on_status, _ = mock_client.async_connect.call_args.args
    on_status(
        replace(lifted, state=KettleState.READY, state_code=3, temperature_c=25, on_base=True)
    )
    await hass.async_block_till_done()
    assert _state(hass, "sensor.appkettle_1234_state") == "ready"
    assert _state(hass, ON_BASE) == "on"
    on_status(lifted)
    await hass.async_block_till_done()
    assert _state(hass, "sensor.appkettle_1234_state") == "off_base"
    assert _state(hass, ON_BASE) == "off"


async def test_on_base_unknown_without_position(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """FR-INT-030: an unestablished position is unknown, not on or off."""
    await _setup(hass, mock_config_entry)
    assert _state(hass, ON_BASE) == STATE_UNKNOWN
    entry = er.async_get(hass).async_get(ON_BASE)
    assert entry is not None
    assert entry.disabled_by is None


@pytest.mark.parametrize(
    ("status_on_base", "age", "seeded"),
    [
        (True, timedelta(seconds=60), True),
        (False, timedelta(seconds=60), False),
        (True, timedelta(days=2), True),
        (None, timedelta(seconds=60), None),
    ],
)
async def test_restart_seeds_recent_base_position(  # noqa: PLR0917
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    status_on_base: bool | None,
    age: timedelta,
    seeded: bool | None,
) -> None:
    """FR-INT-030: a position saved on unload seeds the client regardless of age."""
    mock_client.async_get_status.return_value = replace(STATUS, on_base=status_on_base)
    await _setup(hass, mock_config_entry)
    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    freezer.tick(age)
    with patch("custom_components.appkettle.AppKettleClient", return_value=mock_client) as factory:
        assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()
    assert factory.call_args.kwargs == {"on_base": seeded}


async def test_unavailable_base_position_is_not_seeded(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """FR-INT-030: a position lost with the connection is not reused after restart."""
    mock_client.async_get_status.return_value = replace(STATUS, on_base=True)
    await _setup(hass, mock_config_entry)
    _, on_disconnect = mock_client.async_connect.call_args.args
    mock_client.connected = False
    on_disconnect(AppKettleConnectionError("closed"))
    await hass.async_block_till_done()
    assert _state(hass, ON_BASE) == STATE_UNAVAILABLE
    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    with patch("custom_components.appkettle.AppKettleClient", return_value=mock_client) as factory:
        assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()
    assert factory.call_args.kwargs == {"on_base": None}


async def test_needs_reseat_hides_status_and_discovery_water_levels(
    hass: HomeAssistant,
    mock_client: MagicMock,
    calibrated_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Unreliable readings remain unknown after push and discovery refresh."""
    status = replace(STATUS, state=KettleState.NEEDS_RESEAT, water_level_raw=700)
    mock_client.async_get_status.return_value = status
    mock_client.async_get_info.return_value = replace(INFO, on_base=True, water_level_raw=700)
    entry = calibrated_entry
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create("sensor", DOMAIN, f"{IMEI}_water_level_raw", config_entry=entry)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{IMEI}_water_level_raw")
    assert entity_id is not None
    assert _state(hass, entity_id) == STATE_UNKNOWN
    assert _state(hass, "sensor.appkettle_1234_water_volume") == STATE_UNKNOWN

    on_status, _ = mock_client.async_connect.call_args.args
    on_status(status)
    await hass.async_block_till_done()
    assert _state(hass, entity_id) == STATE_UNKNOWN
    mock_client.async_get_status.return_value = replace(status, water_level_raw=None)
    await _poll(hass, freezer)
    assert _state(hass, entity_id) == STATE_UNKNOWN
    assert _state(hass, "sensor.appkettle_1234_water_volume") == STATE_UNKNOWN
    on_status(replace(STATUS, water_level_raw=700))
    await hass.async_block_till_done()
    assert _state(hass, entity_id) == "700"
    assert _state(hass, "sensor.appkettle_1234_water_volume") == "750"


@pytest.mark.parametrize(
    ("points", "imei"),
    [(None, None), ([[1, 2]], IMEI), (CALIBRATION, "000000000009999")],
    ids=["missing", "invalid", "other_kettle"],
)
async def test_uncalibrated_volume_is_unknown(  # noqa: PLR0917
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    points: list[list[int]] | None,
    imei: str | None,
) -> None:
    """Without a valid calibration for this kettle only the raw value is known."""
    mock_client.async_get_status.return_value = replace(STATUS, water_level_raw=None)
    mock_client.async_get_info.return_value = replace(INFO, on_base=True, water_level_raw=700)
    if points is not None and imei is not None:
        store_calibration(hass_storage, points, imei)
    mock_config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "sensor", DOMAIN, f"{IMEI}_water_level_raw", config_entry=mock_config_entry
    )
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert _state(hass, "sensor.appkettle_1234_water_volume") == STATE_UNKNOWN
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{IMEI}_water_level_raw")
    assert entity_id is not None
    assert _state(hass, entity_id) == "700"


async def test_calibration_survives_entry_removal(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    calibrated_entry: MockConfigEntry,
) -> None:
    """Removing and re-adding the same kettle reuses its calibration (FR-INT-027)."""
    mock_client.async_get_status.return_value = replace(STATUS, water_level_raw=700)
    await _setup(hass, calibrated_entry)
    assert await hass.config_entries.async_remove(calibrated_entry.entry_id)
    await hass.async_block_till_done()
    assert hass_storage[f"{DOMAIN}_{IMEI}"]["data"]["points"] == CALIBRATION

    entry = MockConfigEntry(
        domain=DOMAIN, title="AppKettle 1234", unique_id=IMEI, data=calibrated_entry.data
    )
    await _setup(hass, entry)
    assert _state(hass, "sensor.appkettle_1234_water_volume") == "750"


async def test_status_level_takes_priority(
    hass: HomeAssistant,
    mock_client: MagicMock,
    calibrated_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The status level wins; off the base the discovery level is not used."""
    mock_client.async_get_status.return_value = replace(STATUS, water_level_raw=1000)
    mock_client.async_get_info.return_value = replace(INFO, on_base=True, water_level_raw=700)
    await _setup(hass, calibrated_entry)
    assert _state(hass, "sensor.appkettle_1234_water_volume") == "1500"

    mock_client.async_get_status.return_value = replace(
        STATUS, state=KettleState.OFF_BASE, temperature_c=None
    )
    await _poll(hass, freezer)
    assert _state(hass, "sensor.appkettle_1234_water_volume") == STATE_UNKNOWN
    assert _state(hass, "sensor.appkettle_1234_state") == "off_base"


async def test_push_updates_without_polling_and_keeps_off_base_connected(
    hass: HomeAssistant,
    mock_client: MagicMock,
    calibrated_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """FR-INT-003/020: push is immediate; Connected describes the base session."""
    await _setup(hass, calibrated_entry)
    on_status, _ = mock_client.async_connect.call_args.args
    on_status(replace(STATUS, state=KettleState.HEATING, temperature_c=60, water_level_raw=700))
    await hass.async_block_till_done()
    assert _state(hass, "sensor.appkettle_1234_temperature") == "60"
    assert _state(hass, "sensor.appkettle_1234_state") == "heating"
    assert _state(hass, "sensor.appkettle_1234_water_volume") == "750"
    assert _state(hass, "binary_sensor.appkettle_1234_connected") == "on"

    on_status(replace(STATUS, state=KettleState.OFF_BASE, temperature_c=None, water_level_raw=None))
    await hass.async_block_till_done()
    assert _state(hass, "binary_sensor.appkettle_1234_connected") == "on"
    assert _state(hass, "sensor.appkettle_1234_temperature") == STATE_UNKNOWN
    assert _state(hass, "sensor.appkettle_1234_water_volume") == STATE_UNKNOWN

    freezer.tick(timedelta(seconds=91))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    mock_client.async_get_status.assert_awaited_once()
    mock_client.async_get_info.assert_awaited_once()


async def test_unknown_temperature_exposes_last_valid_reading(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """FR-INT-004: off base the state stays unknown; the last reading is labelled."""
    sensor = "sensor.appkettle_1234_temperature"
    await _setup(hass, mock_config_entry)
    on_status, on_disconnect = mock_client.async_connect.call_args.args
    assert "last_temperature_c" not in hass.states.get(sensor).attributes

    freezer.tick(timedelta(seconds=30))
    received = dt_util.utcnow()
    on_status(replace(STATUS, temperature_c=92))
    await hass.async_block_till_done()
    assert "last_reading" not in hass.states.get(sensor).attributes

    off_base = replace(STATUS, state=KettleState.OFF_BASE, temperature_c=None)
    for _ in range(2):
        freezer.tick(timedelta(seconds=60))
        on_status(off_base)
        await hass.async_block_till_done()
        state = hass.states.get(sensor)
        assert state.state == STATE_UNKNOWN
        assert state.attributes["last_temperature_c"] == 92
        assert state.attributes["last_reading"] == received

    on_status(replace(STATUS, temperature_c=88))
    await hass.async_block_till_done()
    assert _state(hass, sensor) == "88"
    assert "last_temperature_c" not in hass.states.get(sensor).attributes

    # A lost session discards the reading (SR-006).
    mock_client.connected = False
    on_disconnect(AppKettleConnectionError("offline"))
    await hass.async_block_till_done()
    mock_client.connected = True
    on_status(off_base)
    await hass.async_block_till_done()
    assert _state(hass, sensor) == STATE_UNKNOWN
    assert "last_temperature_c" not in hass.states.get(sensor).attributes


async def test_offline_start_recovers_with_backoff_and_unload_cancels_retry(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """NFR-REL-001, SR-001/004: reconnect only, never restore a heating command."""
    mock_client.connected = False
    mock_client.async_connect.side_effect = AppKettleConnectionError("offline")
    await _setup(hass, mock_config_entry)
    for delay, expected in ((5, 2), (10, 3), (20, 4), (40, 5), (60, 6), (60, 7)):
        freezer.tick(timedelta(seconds=delay))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert mock_client.async_connect.await_count == expected
        assert _state(hass, "binary_sensor.appkettle_1234_connected") == "off"

    mock_client.async_connect.side_effect = None
    mock_client.connected = True
    freezer.tick(timedelta(seconds=60))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert _state(hass, "binary_sensor.appkettle_1234_connected") == "on"
    assert _state(hass, "sensor.appkettle_1234_temperature") == "21"
    mock_client.async_boil.assert_not_awaited()

    mock_client.connected = False
    on_status, on_disconnect = mock_client.async_connect.call_args.args
    on_disconnect(AppKettleConnectionError("lost"))
    await hass.async_block_till_done()
    assert _state(hass, "binary_sensor.appkettle_1234_connected") == "off"
    count = mock_client.async_connect.await_count
    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    mock_client.async_disconnect.assert_awaited_once()
    # Late socket callbacks after unload must neither publish nor reconnect.
    on_status(STATUS)
    on_disconnect(AppKettleConnectionError("late"))
    freezer.tick(timedelta(seconds=120))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert mock_client.async_connect.await_count == count


async def test_push_during_discovery_is_not_overwritten(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """SR-006: never overwrite a new push with an earlier status read."""

    async def discovery() -> object:
        mock_client.async_connect.call_args.args[0](replace(STATUS, temperature_c=61))
        return INFO

    mock_client.async_get_info.side_effect = discovery
    await _setup(hass, mock_config_entry)
    assert _state(hass, "sensor.appkettle_1234_temperature") == "61"


async def test_push_during_device_info_is_not_overwritten(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """A fresh push during API 33 supplies status while discovery reads the name."""
    device_info = mock_client.async_get_device_info.return_value

    async def device_info_read() -> object:
        mock_client.async_connect.call_args.args[0](
            replace(STATUS, temperature_c=62, water_level_raw=700)
        )
        return device_info

    mock_client.async_get_device_info.side_effect = device_info_read
    await _setup(hass, mock_config_entry)
    assert _state(hass, "sensor.appkettle_1234_temperature") == "62"
    mock_client.async_get_info.assert_awaited_once()


async def test_multiple_pushes_before_status_request_returns_keep_newest(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """FR-INT-003, SR-006: multiple frames in one TCP chunk can precede resumption."""

    async def status_read() -> KettleStatus:
        on_status = mock_client.async_connect.call_args.args[0]
        on_status(STATUS)
        on_status(replace(STATUS, temperature_c=62))
        return STATUS

    mock_client.async_get_status.side_effect = status_read
    await _setup(hass, mock_config_entry)
    assert _state(hass, "sensor.appkettle_1234_temperature") == "62"


async def test_status_changes_are_logged_once(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """FR-INT-024: each status change is logged at debug level, repeats are not."""
    caplog.set_level(logging.DEBUG, logger="custom_components.appkettle")
    await _setup(hass, mock_config_entry)
    on_status, _ = mock_client.async_connect.call_args.args
    caplog.clear()
    keep_warm = replace(
        STATUS, state=KettleState.KEEP_WARM, state_code=5, keep_warm_remaining_min=3
    )
    for status in (STATUS, keep_warm, keep_warm, replace(keep_warm, keep_warm_remaining_min=2)):
        on_status(status)
    await hass.async_block_till_done()
    messages = [
        r.getMessage() for r in caplog.records if r.getMessage().startswith("Kettle status")
    ]
    assert messages == [
        "Kettle status: state keep_warm (code 5), temperature 21, target 100, "
        "water level raw None, keep warm remaining 3 min",
        "Kettle status: state keep_warm (code 5), temperature 21, target 100, "
        "water level raw None, keep warm remaining 2 min",
    ]


async def test_other_device_at_address_is_reported_once_and_never_controlled(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """SR-013: a foreign IMEI keeps the kettle disconnected and is logged once."""
    mock_client.connected = False
    mock_client.async_connect.side_effect = AppKettleIdentityError("GD0-00000-abcd")
    await _setup(hass, mock_config_entry)
    for delay in (5, 10):
        freezer.tick(timedelta(seconds=delay))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert mock_client.async_connect.await_count == 3
    assert _state(hass, "binary_sensor.appkettle_1234_connected") == "off"
    assert _state(hass, "sensor.appkettle_1234_temperature") == STATE_UNAVAILABLE
    messages = [r.getMessage() for r in caplog.records if "is not kettle" in r.getMessage()]
    assert messages == [
        f"Device at {HOST} is not kettle {IMEI} (reported: GD0-00000-abcd); "
        "use Reconfigure to fix the address"
    ]
    mock_client.async_boil.assert_not_awaited()
    mock_client.async_stop.assert_not_awaited()


VOLUME = "sensor.appkettle_1234_water_volume"
CONNECTED = "binary_sensor.appkettle_1234_connected"


def _reads(mock_client: MagicMock) -> tuple[int, int, int]:
    """Return the status, API 33 and discovery read counts."""
    return (
        mock_client.async_get_status.await_count,
        mock_client.async_get_device_info.await_count,
        mock_client.async_get_info.await_count,
    )


async def test_explicit_refresh_and_reconnection_read_all_with_one_discovery(
    hass: HomeAssistant,
    mock_client: MagicMock,
    calibrated_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """FR-INT-003: each refresh reads status, API 33 and exactly one discovery reply.

    The same discovery reply supplies the missing water level; no second probe.
    """
    assert await async_setup_component(hass, "homeassistant", {})
    mock_client.async_get_status.return_value = replace(STATUS, water_level_raw=None)
    mock_client.async_get_info.return_value = replace(INFO, on_base=True, water_level_raw=700)
    await _setup(hass, calibrated_entry)
    assert _reads(mock_client) == (1, 1, 1)
    assert _state(hass, VOLUME) == "750"

    mock_client.async_get_info.return_value = replace(INFO, on_base=True, water_level_raw=1000)
    await hass.services.async_call(
        "homeassistant", "update_entity", {"entity_id": VOLUME}, blocking=True
    )
    await hass.async_block_till_done()
    assert _reads(mock_client) == (2, 2, 2)
    assert _state(hass, VOLUME) == "1500"

    mock_client.async_get_info.return_value = replace(INFO, on_base=True, water_level_raw=700)
    mock_client.connected = False
    mock_client.async_connect.call_args.args[1](AppKettleConnectionError("lost"))
    await hass.async_block_till_done()
    assert _state(hass, VOLUME) == STATE_UNAVAILABLE
    mock_client.connected = True
    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert mock_client.async_connect.await_count == 3
    assert _reads(mock_client) == (3, 3, 3)
    assert _state(hass, VOLUME) == "750"
    mock_client.async_set_name.assert_not_awaited()


async def test_volume_extrapolates_above_official_maximum(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """FR-INT-017: levels above the 1700 ml point follow the last segment."""
    store_calibration(hass_storage, [[400, 0], [500, 250], [1080, 1700]])
    mock_client.async_get_status.return_value = replace(STATUS, water_level_raw=1080)
    await _setup(hass, mock_config_entry)
    assert _state(hass, VOLUME) == "1700"
    on_status, _ = mock_client.async_connect.call_args.args
    on_status(replace(STATUS, water_level_raw=1120))
    await hass.async_block_till_done()
    assert _state(hass, VOLUME) == "1800"


@pytest.mark.parametrize(
    ("points", "imei", "message"),
    [
        ([[500, 0], [400, 250]], IMEI, "Ignoring invalid water-level calibration"),
        ("not a list", IMEI, "Ignoring invalid water-level calibration"),
        (CALIBRATION, "000000000009999", "Ignoring water-level calibration stored for another"),
    ],
    ids=["decreasing", "malformed", "other_kettle"],
)
async def test_invalid_calibration_is_ignored_with_warning(  # noqa: PLR0917
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
    points: Any,
    imei: str,
    message: str,
) -> None:
    """FR-INT-017: an unusable stored calibration is not used and is logged."""
    store_calibration(hass_storage, points, imei)
    mock_client.async_get_status.return_value = replace(STATUS, water_level_raw=700)
    await _setup(hass, mock_config_entry)
    assert mock_config_entry.runtime_data.calibration is None
    assert _state(hass, VOLUME) == STATE_UNKNOWN
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any(r.getMessage().startswith(message) for r in warnings)


async def test_push_never_reuses_discovery_level_and_volume_unavailable_offline(
    hass: HomeAssistant, mock_client: MagicMock, calibrated_entry: MockConfigEntry
) -> None:
    """FR-INT-017: a later push without level is unknown; disconnected is unavailable."""
    mock_client.async_get_status.return_value = replace(STATUS, water_level_raw=None)
    mock_client.async_get_info.return_value = replace(INFO, on_base=True, water_level_raw=700)
    await _setup(hass, calibrated_entry)
    assert _state(hass, VOLUME) == "750"

    on_status, on_disconnect = mock_client.async_connect.call_args.args
    on_status(replace(STATUS, temperature_c=22, water_level_raw=None))
    await hass.async_block_till_done()
    assert _state(hass, "sensor.appkettle_1234_temperature") == "22"
    assert _state(hass, VOLUME) == STATE_UNKNOWN
    mock_client.async_get_info.assert_awaited_once()

    mock_client.connected = False
    on_disconnect(AppKettleConnectionError("offline"))
    await hass.async_block_till_done()
    assert _state(hass, VOLUME) == STATE_UNAVAILABLE


async def test_connected_sensor_is_enabled_connectivity_diagnostic(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """FR-INT-020: enabled diagnostic connectivity sensor with IMEI-derived unique ID."""
    await _setup(hass, mock_config_entry)
    entry = er.async_get(hass).async_get(CONNECTED)
    assert entry is not None
    assert entry.unique_id == f"{IMEI}_connected"
    assert entry.disabled_by is None
    assert entry.entity_category is EntityCategory.DIAGNOSTIC
    assert entry.translation_key == "connected"
    state = hass.states.get(CONNECTED)
    assert state is not None
    assert state.attributes["device_class"] == BinarySensorDeviceClass.CONNECTIVITY
    assert state.state == "on"


async def test_connected_turns_on_only_after_valid_status(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """FR-INT-020: an open session without valid status is not yet connected."""
    mock_client.async_get_status.side_effect = AppKettleTimeoutError("no status")
    await _setup(hass, mock_config_entry)
    mock_client.async_connect.assert_awaited_once()
    assert _state(hass, CONNECTED) == "off"

    mock_client.async_connect.call_args.args[0](STATUS)
    await hass.async_block_till_done()
    assert _state(hass, CONNECTED) == "on"


@pytest.mark.parametrize(
    "error",
    [AppKettleConnectionError("lost"), AppKettleTimeoutError("No kettle status")],
    ids=["disconnect", "status_silence_timeout"],
)
async def test_connected_off_but_available_after_session_loss(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    error: Exception,
) -> None:
    """FR-INT-020: disconnect and the library's status-silence timeout switch it off."""
    await _setup(hass, mock_config_entry)
    assert _state(hass, CONNECTED) == "on"
    mock_client.connected = False
    mock_client.async_connect.call_args.args[1](error)
    await hass.async_block_till_done()
    assert _state(hass, CONNECTED) == "off"
    assert _state(hass, "sensor.appkettle_1234_temperature") == STATE_UNAVAILABLE
