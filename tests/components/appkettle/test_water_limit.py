# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for the measured boil water limit (FR-INT-031, SR-015)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any
from unittest.mock import MagicMock, patch

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.components.number import (
    ATTR_VALUE,
    DOMAIN as NUMBER_DOMAIN,
    SERVICE_SET_VALUE,
)
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    EntityCategory,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
import pytest

from aioappkettle import AppKettleConnectionError, KettleState
from custom_components.appkettle.const import DOMAIN, SERVICE_BOIL
from custom_components.appkettle.water_limit import StableLevelTracker
from tests.ha_common import MockConfigEntry, mock_restore_cache_with_extra_data

from .conftest import IMEI, STATUS, store_calibration

BOIL = "button.appkettle_1234_boil"
TARGET = "number.appkettle_1234_boil_target_temperature"
LIMIT = "sensor.appkettle_1234_boil_water_limit"
ENABLED = "switch.appkettle_1234_max_safe_water_level_for_boil_enabled"
ABOVE = "binary_sensor.appkettle_1234_water_above_boil_limit"
LIMIT_KEY = f"{DOMAIN}_{IMEI}_boil_limit"
# Raw level equals millilitres, so tests read like the calibrated volume.
IDENTITY = [[0, 0], [1000, 1000], [2000, 2000]]


def store_limit(hass_storage: dict[str, Any], level_raw: int) -> None:
    """Pre-populate the per-kettle measured boil water limit."""
    hass_storage[LIMIT_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": LIMIT_KEY,
        "data": {"imei": IMEI, "level_raw": level_raw, "updated_at": "2026-12-20T00:00:00+00:00"},
    }


def test_tracker_waits_for_settled_water() -> None:
    """Placement transients and noise from a real capture yield the median."""
    tracker = StableLevelTracker()
    readings = [1783, 1329, 1241, 1250, 1245, 1261, 1248, 1252, 1255]
    results = [tracker.add(float(second), raw) for second, raw in enumerate(readings)]
    # Stable once 1241..1261 covered five seconds (t=2..7).
    assert results[:7] == [None] * 7
    assert results[7] == 1248
    assert tracker.add(9.0, 1243) == 1248
    # Noise inside the spread never clears the stable value.
    assert tracker.add(9.5, 1264) is not None


def test_tracker_resets_on_unknown_and_large_changes() -> None:
    tracker = StableLevelTracker()
    for second in range(6):
        tracker.add(float(second), 1000)
    assert tracker.stable_raw == 1000
    # Water poured in on the base: measure again.
    assert tracker.add(6.0, 1400) is None
    assert tracker.add(9.0, 1405) is None
    assert tracker.add(11.0, 1402) == 1402
    # Lifted or disconnected.
    assert tracker.add(12.0, None) is None
    assert tracker.add(13.0, 1402) is None


def test_tracker_slow_pushes_use_value_at_window_start() -> None:
    """Standby pushes every 15 s: the second push spans the window."""
    tracker = StableLevelTracker()
    assert tracker.add(0.0, 900) is None
    assert tracker.add(15.0, 905) == 900


@pytest.fixture
def clock(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> list[float]:
    """Calibrate the kettle; return a settable monotonic time for the tracker."""
    store_calibration(hass_storage, IDENTITY)
    return [0.0]


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, clock: list[float]) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entry.runtime_data._clock = lambda: clock[0]


async def _settle(
    hass: HomeAssistant, mock_client: MagicMock, clock: list[float], level: int | None
) -> None:
    """Report the same level twice, six seconds apart."""
    on_status, _ = mock_client.async_connect.call_args.args
    for _ in range(2):
        clock[0] += 6
        on_status(replace(STATUS, water_level_raw=level))
        await hass.async_block_till_done()


async def _boil_action(hass: HomeAssistant, entry: MockConfigEntry, target: int) -> None:
    await hass.services.async_call(
        DOMAIN,
        SERVICE_BOIL,
        {"config_entry_id": entry.entry_id, "target_temperature": target},
        blocking=True,
    )


async def _lift(hass: HomeAssistant, mock_client: MagicMock) -> None:
    on_status, _ = mock_client.async_connect.call_args.args
    on_status(replace(STATUS, state=KettleState.OFF_BASE, on_base=False))
    await hass.async_block_till_done()


async def _open_menu_step(hass: HomeAssistant, entry: MockConfigEntry, step: str) -> Any:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result.get("type") is FlowResultType.MENU
    assert step in result.get("menu_options", [])
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": step}
    )


async def test_unmeasured_limit_is_inactive(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    clock: list[float],
) -> None:
    """No manual default: a full boil is allowed until the limit is measured."""
    await _setup(hass, mock_config_entry, clock)
    registry = er.async_get(hass)
    assert hass.states.get(ENABLED).state == STATE_ON
    assert registry.async_get(ENABLED).entity_category is EntityCategory.CONFIG
    limit = registry.async_get(LIMIT)
    assert limit is not None
    assert limit.entity_category is EntityCategory.DIAGNOSTIC
    assert limit.disabled_by is None
    assert hass.states.get(LIMIT).state == STATE_UNKNOWN
    assert registry.async_get_entity_id(NUMBER_DOMAIN, DOMAIN, f"{IMEI}_boil_water_limit") is None
    await _settle(hass, mock_client, clock, 1700)
    state = hass.states.get(ABOVE)
    assert state.state == STATE_OFF
    assert state.attributes["limit_raw"] is None
    assert state.attributes["stable_level_raw"] == 1700
    await _boil_action(hass, mock_config_entry, 100)
    mock_client.async_boil.assert_awaited_once_with(100, 0)


async def test_full_boil_above_limit_is_refused(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    clock: list[float],
) -> None:
    store_limit(hass_storage, 1600)
    await _setup(hass, mock_config_entry, clock)
    assert hass.states.get(LIMIT).state == "1600"
    assert hass.states.get(LIMIT).attributes["volume_ml"] == 1600
    assert hass.states.get(ABOVE).state == STATE_UNKNOWN
    await _settle(hass, mock_client, clock, 1650)
    state = hass.states.get(ABOVE)
    assert state.state == STATE_ON
    assert (state.attributes["limit_raw"], state.attributes["limit_ml"]) == (1600, 1600)
    assert state.attributes["stable_volume_ml"] == 1650
    assert hass.states.get(BOIL).state == STATE_UNAVAILABLE

    with pytest.raises(HomeAssistantError) as err:
        await _boil_action(hass, mock_config_entry, 100)
    assert err.value.translation_key == "boil_water_above_limit"
    assert err.value.translation_placeholders == {"level": "1650 ml", "limit": "1600 ml"}
    mock_client.async_boil.assert_not_awaited()

    # Lower targets do not boil over; the button follows the target setting.
    await _boil_action(hass, mock_config_entry, 99)
    mock_client.async_boil.assert_awaited_once_with(99, 0)
    await hass.services.async_call(
        NUMBER_DOMAIN, SERVICE_SET_VALUE, {ATTR_ENTITY_ID: TARGET, ATTR_VALUE: 90}, blocking=True
    )
    assert hass.states.get(BOIL).state != STATE_UNAVAILABLE


async def test_reading_noise_at_the_limit_is_tolerated(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    clock: list[float],
) -> None:
    """Refilling the measured amount reads slightly differently (±20 raw)."""
    store_limit(hass_storage, 1600)
    await _setup(hass, mock_config_entry, clock)
    await _settle(hass, mock_client, clock, 1620)
    assert hass.states.get(ABOVE).state == STATE_OFF
    await hass.services.async_call(
        BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: BOIL}, blocking=True
    )
    mock_client.async_boil.assert_awaited_once_with(100, 0)

    await _lift(hass, mock_client)
    assert hass.states.get(ABOVE).state == STATE_UNKNOWN
    await _settle(hass, mock_client, clock, 1621)
    assert hass.states.get(ABOVE).state == STATE_ON
    assert hass.states.get(BOIL).state == STATE_UNAVAILABLE


async def test_raw_limit_works_without_calibration(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    store_limit(hass_storage, 1600)
    clock = [0.0]
    await _setup(hass, mock_config_entry, clock)
    assert hass.states.get(LIMIT).attributes["volume_ml"] is None
    await _settle(hass, mock_client, clock, 1650)
    state = hass.states.get(ABOVE)
    assert state.state == STATE_ON
    assert (state.attributes["limit_ml"], state.attributes["stable_volume_ml"]) == (None, None)
    with pytest.raises(HomeAssistantError) as err:
        await _boil_action(hass, mock_config_entry, 100)
    assert err.value.translation_placeholders == {"level": "1650", "limit": "1600"}


async def test_only_lifted_placements_count_for_alerts(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    clock: list[float],
) -> None:
    """The level retained across a restart settles on but is no new placement."""
    store_limit(hass_storage, 1600)
    await _setup(hass, mock_config_entry, clock)
    await _settle(hass, mock_client, clock, 1650)
    state = hass.states.get(ABOVE)
    assert state.state == STATE_ON
    assert state.attributes["after_placement"] is False

    await _lift(hass, mock_client)
    assert hass.states.get(ABOVE).attributes["after_placement"] is True
    await _settle(hass, mock_client, clock, 1650)
    state = hass.states.get(ABOVE)
    assert state.state == STATE_ON
    assert state.attributes["after_placement"] is True


async def test_unknown_level_refuses_full_boil(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    clock: list[float],
) -> None:
    """Fail safe: a press while the level settles is refused with an explanation."""
    store_limit(hass_storage, 1600)
    await _setup(hass, mock_config_entry, clock)
    assert hass.states.get(BOIL).state != STATE_UNAVAILABLE
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: BOIL}, blocking=True
        )
    assert err.value.translation_key == "boil_water_unknown"
    assert err.value.translation_placeholders == {"limit": "1600 ml"}
    mock_client.async_boil.assert_not_awaited()


async def test_disabled_limit_allows_boil(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    clock: list[float],
) -> None:
    store_limit(hass_storage, 1200)
    await _setup(hass, mock_config_entry, clock)
    await _settle(hass, mock_client, clock, 1300)
    assert hass.states.get(ABOVE).state == STATE_ON

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: ENABLED}, blocking=True
    )
    assert hass.states.get(ABOVE).state == STATE_OFF
    assert hass.states.get(BOIL).state != STATE_UNAVAILABLE
    await _boil_action(hass, mock_config_entry, 100)
    mock_client.async_boil.assert_awaited_once_with(100, 0)


async def test_opt_out_survives_restart(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    clock: list[float],
) -> None:
    store_limit(hass_storage, 1200)
    mock_restore_cache_with_extra_data(hass, [(State(ENABLED, STATE_OFF), {})])
    await _setup(hass, mock_config_entry, clock)
    assert hass.states.get(ENABLED).state == STATE_OFF
    await _boil_action(hass, mock_config_entry, 100)
    mock_client.async_boil.assert_awaited_once_with(100, 0)


async def test_measure_and_reset_limit(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    clock: list[float],
) -> None:
    """The settled level is stored per kettle without a reload or a command."""
    await _setup(hass, mock_config_entry, clock)
    connects = mock_client.async_connect.await_count
    before = len(mock_client.method_calls)
    await _settle(hass, mock_client, clock, 1480)
    result = await _open_menu_step(hass, mock_config_entry, "boil_limit")
    assert result.get("step_id") == "boil_limit"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result.get("type") is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass_storage[LIMIT_KEY]["data"]["imei"] == IMEI
    assert hass_storage[LIMIT_KEY]["data"]["level_raw"] == 1480
    assert hass.states.get(LIMIT).state == "1480"
    assert mock_client.async_connect.await_count == connects
    assert mock_client.method_calls[before:] == []

    result = await _open_menu_step(hass, mock_config_entry, "boil_limit_reset")
    assert result.get("step_id") == "boil_limit_reset"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result.get("type") is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert LIMIT_KEY not in hass_storage
    # The calibration is a separate store and stays.
    assert hass_storage[f"{DOMAIN}_{IMEI}"]["data"]["points"] == IDENTITY
    assert hass.states.get(LIMIT).state == STATE_UNKNOWN
    assert hass.states.get(ABOVE).state == STATE_OFF


@pytest.mark.parametrize("error", ["not_settled", "off_base", "not_connected"])
async def test_measure_errors_keep_previous_limit(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    error: str,
) -> None:
    store_limit(hass_storage, 1600)
    await _setup(hass, mock_config_entry, [0.0])
    if error == "off_base":
        await _lift(hass, mock_client)
    elif error == "not_connected":
        mock_client.connected = False
        mock_client.async_connect.call_args.args[1](AppKettleConnectionError("offline"))
        await hass.async_block_till_done()
    result = await _open_menu_step(hass, mock_config_entry, "boil_limit")
    with patch("custom_components.appkettle.coordinator.WATER_LIMIT_MEASURE_TIMEOUT_S", 0):
        result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result.get("step_id") == "boil_limit"
    assert result.get("errors") == {"base": error}
    assert hass_storage[LIMIT_KEY]["data"]["level_raw"] == 1600
    assert mock_config_entry.runtime_data.water_limit_raw == 1600
