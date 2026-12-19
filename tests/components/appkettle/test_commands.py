# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for command buttons, boil settings and the boil action.

Covers FR-INT-007, FR-INT-018, FR-INT-019, FR-INT-023, UI-007, SR-001, SR-003, SR-004 and
SR-008.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
from unittest.mock import MagicMock

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.components.number import (
    ATTR_VALUE,
    DOMAIN as NUMBER_DOMAIN,
    SERVICE_SET_VALUE,
    NumberMode,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE, EntityCategory
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
import pytest
import voluptuous as vol

from aioappkettle import (
    AppKettleCommandRejectedError,
    AppKettleConnectionError,
    KettleState,
    KettleStatus,
)
from custom_components.appkettle.const import DOMAIN, SERVICE_BOIL
from tests.ha_common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache_with_extra_data,
)

from .conftest import IMEI, STATUS

COMPONENT = Path(__file__).parents[3] / "custom_components" / "appkettle"

BOIL = "button.appkettle_1234_boil"
STOP = "button.appkettle_1234_stop"
RECONNECT = "button.appkettle_1234_reconnect"
TARGET = "number.appkettle_1234_boil_target_temperature"
KEEP_WARM = "number.appkettle_1234_keep_warm_duration"
WATER_LIMIT_SWITCH = "switch.appkettle_1234_max_safe_water_level_for_boil_enabled"


@pytest.fixture
def water_limit_off(hass: HomeAssistant) -> None:
    """Boil at 100 °C without a known volume; the limit is tested separately."""
    mock_restore_cache_with_extra_data(hass, [(State(WATER_LIMIT_SWITCH, "off"), {})])


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _stored(value: float, low: float, high: float, unit: str) -> dict[str, object]:
    return {
        "native_max_value": high,
        "native_min_value": low,
        "native_step": 1,
        "native_unit_of_measurement": unit,
        "native_value": value,
    }


async def _press(hass: HomeAssistant, entity_id: str) -> None:
    await hass.services.async_call(
        BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: entity_id}, blocking=True
    )


@pytest.mark.parametrize(
    ("entity_id", "method"),
    [
        (STOP, "async_stop"),
        ("button.appkettle_1234_standby", "async_standby"),
    ],
)
async def test_simple_command_buttons(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    entity_id: str,
    method: str,
) -> None:
    await _setup(hass, mock_config_entry)
    polls = mock_client.async_get_status.await_count
    await _press(hass, entity_id)
    await hass.async_block_till_done()
    getattr(mock_client, method).assert_awaited_once_with()
    mock_client.async_boil.assert_not_awaited()
    assert mock_client.async_get_status.await_count == polls


async def test_start_keep_warm_uses_duration_and_rejects_zero(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_client.async_get_status.return_value = replace(STATUS, temperature_c=60)
    await _setup(hass, mock_config_entry)
    start = "button.appkettle_1234_start_keeping_warm"
    with pytest.raises(HomeAssistantError) as err:
        await _press(hass, start)
    assert err.value.translation_key == "keep_warm_duration_required"
    mock_client.async_keep_warm_start.assert_not_awaited()

    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: KEEP_WARM, ATTR_VALUE: 15},
        blocking=True,
    )
    mock_client.async_keep_warm_start.assert_not_awaited()
    await _press(hass, start)
    mock_client.async_keep_warm_start.assert_awaited_once_with(15)


async def test_keep_warm_availability_tracks_temperature(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Block unknown and sub-60 temperatures, and enable exactly at 60 °C."""
    await _setup(hass, mock_config_entry)
    start = "button.appkettle_1234_start_keeping_warm"
    on_status, _ = mock_client.async_connect.call_args.args
    for temperature, unavailable in ((59, True), (None, True), (60, False), (59, True)):
        on_status(replace(STATUS, temperature_c=temperature))
        await hass.async_block_till_done()
        assert (hass.states.get(start).state == STATE_UNAVAILABLE) is unavailable
        if unavailable:
            await _press(hass, start)
            mock_client.async_keep_warm_start.assert_not_awaited()


async def test_keep_warm_command_guard_blocks_unavailable_temperature(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """The coordinator also rejects direct calls that bypass entity availability."""
    await _setup(hass, mock_config_entry)
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: KEEP_WARM, ATTR_VALUE: 3},
        blocking=True,
    )
    for temperature in (59, None):
        on_status, _ = mock_client.async_connect.call_args.args
        on_status(replace(STATUS, temperature_c=temperature))
        await hass.async_block_till_done()
        with pytest.raises(HomeAssistantError) as err:
            await mock_config_entry.runtime_data.async_keep_warm_start()
        assert err.value.translation_key == "keep_warm_temperature_required"
        mock_client.async_keep_warm_start.assert_not_awaited()


async def test_keep_warm_rechecks_temperature_after_connect(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_client.async_get_status.return_value = replace(STATUS, temperature_c=60)
    await _setup(hass, mock_config_entry)
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: KEEP_WARM, ATTR_VALUE: 3},
        blocking=True,
    )
    mock_client.connected = False

    async def connect(on_status: Callable[[KettleStatus], None], _on_disconnect: object) -> float:
        on_status(replace(STATUS, temperature_c=59))
        return 0.0123

    mock_client.async_connect.side_effect = connect
    with pytest.raises(HomeAssistantError) as err:
        await mock_config_entry.runtime_data.async_keep_warm_start()
    assert err.value.translation_key == "keep_warm_temperature_required"
    mock_client.async_keep_warm_start.assert_not_awaited()


@pytest.mark.parametrize("reason", ["keep_warm_standby", "keep_warm_temperature_required"])
async def test_keep_warm_library_rejection_is_translated(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    reason: str,
) -> None:
    mock_client.async_get_status.return_value = replace(STATUS, temperature_c=65)
    await _setup(hass, mock_config_entry)
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: KEEP_WARM, ATTR_VALUE: 3},
        blocking=True,
    )
    rejection = AppKettleCommandRejectedError("status changed", api="START_KEEP_WARM")
    rejection.reason = reason
    mock_client.async_keep_warm_start.side_effect = rejection
    with pytest.raises(HomeAssistantError) as err:
        await _press(hass, "button.appkettle_1234_start_keeping_warm")
    assert err.value.translation_key == reason
    mock_client.async_keep_warm_start.assert_awaited_once_with(3)


async def test_keep_warm_availability_tracks_standby(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_client.async_get_status.return_value = replace(STATUS, temperature_c=66)
    await _setup(hass, mock_config_entry)
    start = "button.appkettle_1234_start_keeping_warm"
    on_status, _ = mock_client.async_connect.call_args.args
    for kettle_state, unavailable in (
        (KettleState.STANDBY, True),
        (KettleState.READY, False),
        (KettleState.HEATING, False),
        (KettleState.KEEP_WARM, False),
        (KettleState.STANDBY, True),
    ):
        on_status(replace(STATUS, state=kettle_state, temperature_c=66))
        await hass.async_block_till_done()
        assert (hass.states.get(start).state == STATE_UNAVAILABLE) is unavailable
    await _press(hass, start)
    mock_client.async_keep_warm_start.assert_not_awaited()


async def test_boil_unavailable_while_heating(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    await _setup(hass, mock_config_entry)
    on_status, _ = mock_client.async_connect.call_args.args
    for kettle_state, unavailable in (
        (KettleState.HEATING, True),
        (KettleState.KEEP_WARM, False),
        (KettleState.READY, False),
        (KettleState.HEATING, True),
    ):
        on_status(replace(STATUS, state=kettle_state))
        await hass.async_block_till_done()
        assert (hass.states.get(BOIL).state == STATE_UNAVAILABLE) is unavailable
    await _press(hass, BOIL)
    mock_client.async_boil.assert_not_awaited()


async def test_boil_press_guard_rejects_heating(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_client.async_get_status.return_value = replace(STATUS, state=KettleState.HEATING)
    await _setup(hass, mock_config_entry)
    platform = hass.data["entity_components"][BUTTON_DOMAIN]
    with pytest.raises(HomeAssistantError) as err:
        await platform.get_entity(BOIL).async_press()
    assert err.value.translation_key == "boil_in_progress"
    mock_client.async_boil.assert_not_awaited()


@pytest.mark.parametrize("standby_after_connect", [False, True])
async def test_keep_warm_command_guard_blocks_standby(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    standby_after_connect: bool,
) -> None:
    mock_client.async_get_status.return_value = replace(STATUS, temperature_c=66)
    await _setup(hass, mock_config_entry)
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: KEEP_WARM, ATTR_VALUE: 3},
        blocking=True,
    )
    standby = replace(STATUS, state=KettleState.STANDBY, temperature_c=66)
    if standby_after_connect:
        mock_client.connected = False

        async def connect(
            on_status: Callable[[KettleStatus], None], _on_disconnect: object
        ) -> float:
            on_status(standby)
            return 0.0123

        mock_client.async_connect.side_effect = connect
    else:
        mock_client.async_connect.call_args.args[0](standby)
        await hass.async_block_till_done()

    with pytest.raises(HomeAssistantError) as err:
        await mock_config_entry.runtime_data.async_keep_warm_start()
    assert err.value.translation_key == "keep_warm_standby"
    mock_client.async_keep_warm_start.assert_not_awaited()


async def test_removed_keep_warm_stop_entity_is_cleaned_up(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_config_entry.add_to_hass(hass)
    registry = er.async_get(hass)
    old = registry.async_get_or_create(
        "button",
        DOMAIN,
        f"{mock_client.imei}_keep_warm_stop",
        config_entry=mock_config_entry,
    )
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(old.entity_id) is None
    assert hass.states.get(STOP) is not None


@pytest.mark.usefixtures("water_limit_off")
async def test_boil_uses_settings_and_never_sends_on_change(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    await _setup(hass, mock_config_entry)
    await _press(hass, BOIL)
    mock_client.async_boil.assert_awaited_once_with(100, 0)

    for entity_id, value in ((TARGET, 80), (KEEP_WARM, 15)):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {ATTR_ENTITY_ID: entity_id, ATTR_VALUE: value},
            blocking=True,
        )
    assert mock_client.async_boil.await_count == 1
    await _press(hass, BOIL)
    mock_client.async_boil.assert_awaited_with(80, 15)


@pytest.mark.usefixtures("water_limit_off")
async def test_standby_does_not_block_keep_warm_after_boil(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_client.async_get_status.return_value = replace(
        STATUS, state=KettleState.STANDBY, temperature_c=66
    )
    await _setup(hass, mock_config_entry)
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: KEEP_WARM, ATTR_VALUE: 3},
        blocking=True,
    )
    await _press(hass, BOIL)
    mock_client.async_boil.assert_awaited_once_with(100, 3)


async def test_settings_are_restored_within_range(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(TARGET, "85"),
                _stored(85, 40, 100, "°C"),
            ),
            (
                State(KEEP_WARM, "99"),
                _stored(99, 0, 30, "min"),
            ),
            (
                State("number.appkettle_1234_heating_estimate_power", "2400"),
                _stored(2400, 0, 10000, "W"),
            ),
        ],
    )
    await _setup(hass, mock_config_entry)
    assert hass.states.get(TARGET).state == "85"
    assert hass.states.get(KEEP_WARM).state == "0"
    assert hass.states.get("number.appkettle_1234_heating_estimate_power").state == "2400"
    await _press(hass, BOIL)
    mock_client.async_boil.assert_awaited_once_with(85, 0)


async def test_command_failure_raises(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    await _setup(hass, mock_config_entry)
    mock_client.async_stop.side_effect = AppKettleCommandRejectedError("nack")
    with pytest.raises(HomeAssistantError) as err:
        await _press(hass, STOP)
    assert err.value.translation_key == "command_failed"
    mock_client.async_stop.assert_awaited_once()


@pytest.mark.usefixtures("water_limit_off")
async def test_boil_rejection_has_actionable_message(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    await _setup(hass, mock_config_entry)
    mock_client.async_boil.side_effect = AppKettleCommandRejectedError(
        "Kettle rejected command START_BOIL",
        api="START_BOIL",
        reply_content=b"\x00\x01",
    )
    with pytest.raises(HomeAssistantError) as err:
        await _press(hass, BOIL)
    assert err.value.translation_key == "boil_rejected"
    assert err.value.translation_placeholders == {"reply": "0001"}
    mock_client.async_boil.assert_awaited_once_with(100, 0)


@pytest.mark.parametrize(
    "status",
    [
        replace(STATUS, state=KettleState.OFF_BASE, temperature_c=None, on_base=False),
        replace(STATUS, state=KettleState.STANDBY, state_code=2, temperature_c=None, on_base=False),
    ],
)
async def test_boil_off_base_has_translated_message(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    status: KettleStatus,
) -> None:
    """A kettle known to be lifted is refused locally, without kettle traffic."""
    mock_client.async_get_status.return_value = status
    await _setup(hass, mock_config_entry)
    with pytest.raises(HomeAssistantError) as err:
        await _press(hass, BOIL)
    assert err.value.translation_key == "boil_off_base"
    mock_client.async_boil.assert_not_awaited()


async def test_commands_unavailable_while_disconnected(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Stop, like every command, needs a connection; reconnect stays offered (SR-003)."""
    await _setup(hass, mock_config_entry)
    mock_client.connected = False
    mock_client.async_connect.call_args.args[1](AppKettleConnectionError("offline"))
    await hass.async_block_till_done()
    assert hass.states.get(BOIL).state == STATE_UNAVAILABLE
    assert hass.states.get(STOP).state == STATE_UNAVAILABLE
    assert hass.states.get(RECONNECT).state != STATE_UNAVAILABLE
    assert hass.states.get(TARGET).state != STATE_UNAVAILABLE
    await _press(hass, STOP)
    mock_client.async_stop.assert_not_awaited()


async def test_reconnect_skips_backoff(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Reconnect connects at once and sends no command (FR-INT-023, SR-004)."""
    await _setup(hass, mock_config_entry)
    assert hass.states.get(RECONNECT).state == STATE_UNAVAILABLE

    mock_client.connected = False
    mock_client.async_connect.call_args.args[1](AppKettleConnectionError("offline"))
    await hass.async_block_till_done()
    mock_client.async_connect.side_effect = AppKettleConnectionError("offline")
    with pytest.raises(HomeAssistantError) as err:
        await _press(hass, RECONNECT)
    assert err.value.translation_key == "reconnect_failed"
    assert mock_client.async_connect.await_count == 2
    assert hass.states.get(RECONNECT).state != STATE_UNAVAILABLE

    mock_client.async_connect.side_effect = None
    mock_client.connected = True
    await _press(hass, RECONNECT)
    await hass.async_block_till_done()
    assert mock_client.async_connect.await_count == 3
    assert hass.states.get(BOIL).state != STATE_UNAVAILABLE
    assert hass.states.get(RECONNECT).state == STATE_UNAVAILABLE
    for command in ("async_boil", "async_stop", "async_keep_warm_start", "async_standby"):
        getattr(mock_client, command).assert_not_awaited()


async def test_boil_action(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    await _setup(hass, mock_config_entry)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_BOIL,
        {"config_entry_id": mock_config_entry.entry_id, "target_temperature": 90},
        blocking=True,
    )
    mock_client.async_boil.assert_awaited_once_with(90, 0)


@pytest.mark.parametrize(
    "data",
    [
        {"target_temperature": 39},
        {"target_temperature": 101},
        {"target_temperature": 90, "keep_warm": 31},
        {"target_temperature": 90, "keep_warm": -1},
    ],
)
async def test_boil_action_rejects_out_of_range(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    data: dict[str, int],
) -> None:
    await _setup(hass, mock_config_entry)
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_BOIL,
            {"config_entry_id": mock_config_entry.entry_id, **data},
            blocking=True,
        )
    mock_client.async_boil.assert_not_awaited()


async def test_boil_action_unknown_or_unloaded_entry(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    await _setup(hass, mock_config_entry)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_BOIL,
            {"config_entry_id": "missing", "target_temperature": 90},
            blocking=True,
        )
    assert err.value.translation_key == "entry_not_found"

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_BOIL,
            {"config_entry_id": mock_config_entry.entry_id, "target_temperature": 90},
            blocking=True,
        )
    assert err.value.translation_key == "entry_not_loaded"
    mock_client.async_boil.assert_not_awaited()


@pytest.mark.parametrize(
    ("status", "session_lost", "reason"),
    [
        (replace(STATUS, state=KettleState.STANDBY, temperature_c=66), False, "keep_warm_standby"),
        (replace(STATUS, temperature_c=59), False, "keep_warm_temperature_required"),
        (replace(STATUS, temperature_c=None), False, "keep_warm_temperature_required"),
        (replace(STATUS, temperature_c=66), True, "keep_warm_temperature_required"),
    ],
    ids=["standby", "below_60", "unknown", "disconnected"],
)
async def test_keep_warm_guard_rejects_before_connecting(  # noqa: PLR0917
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    status: KettleStatus,
    session_lost: bool,
    reason: str,
) -> None:
    """FR-INT-007: a guarded direct invocation fails translated before any connect."""
    await _setup(hass, mock_config_entry)
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: KEEP_WARM, ATTR_VALUE: 3},
        blocking=True,
    )
    on_status, on_disconnect = mock_client.async_connect.call_args.args
    on_status(status)
    await hass.async_block_till_done()
    # The session is gone; a command would have to establish a new one first.
    mock_client.connected = False
    if session_lost:
        on_disconnect(AppKettleConnectionError("offline"))
        await hass.async_block_till_done()
    connects = mock_client.async_connect.await_count
    with pytest.raises(HomeAssistantError) as err:
        await mock_config_entry.runtime_data.async_keep_warm_start()
    assert err.value.translation_domain == DOMAIN
    assert err.value.translation_key == reason
    assert mock_client.async_connect.await_count == connects
    mock_client.async_keep_warm_start.assert_not_awaited()


async def test_failed_reconnect_keeps_backoff_and_reconnect_is_read_only(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """FR-INT-023: retries continue after a failed press; a press only refreshes."""
    await _setup(hass, mock_config_entry)
    mock_client.connected = False
    mock_client.async_connect.call_args.args[1](AppKettleConnectionError("offline"))
    await hass.async_block_till_done()
    mock_client.async_connect.side_effect = AppKettleConnectionError("offline")
    with pytest.raises(HomeAssistantError) as err:
        await _press(hass, RECONNECT)
    assert err.value.translation_key == "reconnect_failed"
    assert mock_client.async_connect.await_count == 2

    for delay, expected in ((5, 3), (10, 4)):
        freezer.tick(timedelta(seconds=delay))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert mock_client.async_connect.await_count == expected

    mock_client.async_connect.side_effect = None
    before = len(mock_client.method_calls)
    reads = (
        mock_client.async_get_status.await_count,
        mock_client.async_get_device_info.await_count,
        mock_client.async_get_info.await_count,
    )
    mock_client.connected = True
    await _press(hass, RECONNECT)
    await hass.async_block_till_done()
    assert hass.states.get(RECONNECT).state == STATE_UNAVAILABLE
    assert (
        mock_client.async_get_status.await_count,
        mock_client.async_get_device_info.await_count,
        mock_client.async_get_info.await_count,
    ) == (reads[0] + 1, reads[1] + 1, reads[2] + 1)
    called = [call[0] for call in mock_client.method_calls[before:]]
    assert called == [
        "async_connect",
        "async_get_status",
        "async_get_device_info",
        "async_get_info",
    ]


async def test_buttons_have_translated_names_and_settings_are_sliders(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """UI-007: separate translated command buttons; boil settings are sliders."""
    await _setup(hass, mock_config_entry)
    english = json.loads((COMPONENT / "translations" / "en.json").read_text(encoding="utf-8"))
    registry = er.async_get(hass)
    for key, name in (
        ("boil", "Boil"),
        ("stop", "Stop"),
        ("keep_warm_start", "Start keeping warm"),
        ("standby", "Standby"),
    ):
        entity_id = registry.async_get_entity_id(BUTTON_DOMAIN, DOMAIN, f"{IMEI}_{key}")
        assert entity_id is not None
        entry = registry.async_get(entity_id)
        assert entry is not None
        assert entry.translation_key == key
        assert english["entity"]["button"][key]["name"] == name
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.attributes["friendly_name"].endswith(f" {name}")
    for entity_id in (TARGET, KEEP_WARM):
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.attributes["mode"] == NumberMode.SLIDER
        entry = registry.async_get(entity_id)
        assert entry is not None
        assert entry.entity_category is EntityCategory.CONFIG
