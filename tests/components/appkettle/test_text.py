# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Device-backed name tests (FR-INT-026, FR-LIB-019, SR-004, SR-006)."""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import MagicMock

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest

from aioappkettle import (
    AppKettleCommandRejectedError,
    AppKettleConnectionError,
    AppKettleError,
    AppKettleProtocolError,
    AppKettleTimeoutError,
)
from tests.ha_common import MockConfigEntry

from .conftest import IMEI, INFO, STATUS

ENTITY_ID = "text.appkettle_1234_kettle_name"


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_name_read_refresh_and_disconnect(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    await setup(hass, mock_config_entry)
    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == "AK_Test"
    assert state.attributes["max"] == 32
    mock_client.async_set_name.assert_not_awaited()
    device = dr.async_entries_for_config_entry(dr.async_get(hass), mock_config_entry.entry_id)[0]
    assert device.name == "AK_Test"

    mock_client.async_get_info.return_value = replace(INFO, name="Küche")
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).state == "Küche"
    assert (
        dr.async_entries_for_config_entry(dr.async_get(hass), mock_config_entry.entry_id)[0].name
        == "Küche"
    )
    mock_client.async_set_name.assert_not_awaited()

    mock_client.async_get_info.return_value = replace(INFO, name=None)
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert (
        dr.async_entries_for_config_entry(dr.async_get(hass), mock_config_entry.entry_id)[0].name
        == "Küche"
    )

    mock_client.connected = False
    mock_client.async_connect.call_args.args[1](AppKettleConnectionError("offline"))
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).state == STATE_UNAVAILABLE
    assert mock_config_entry.runtime_data.kettle_name is None


async def test_unanswered_status_request_on_live_session_still_reads_name(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """FR-INT-003: an API 36 timeout on a session that still pushes is no disconnect."""
    mock_client.async_get_status.side_effect = AppKettleTimeoutError("no reply")
    await setup(hass, mock_config_entry)
    mock_client.async_get_device_info.assert_awaited_once()
    mock_client.async_get_info.assert_awaited_once()
    assert mock_config_entry.runtime_data.info is not None
    assert hass.states.get(ENTITY_ID).state == STATE_UNAVAILABLE

    mock_client.async_connect.call_args.args[0](STATUS)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).state == "AK_Test"
    assert mock_client.async_connect.await_count == 1


async def test_explicit_name_edit_publishes_verified_value_without_changing_identity(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    await setup(hass, mock_config_entry)
    mock_client.async_set_name.return_value = replace(INFO, name="New-Name")
    device = dr.async_entries_for_config_entry(dr.async_get(hass), mock_config_entry.entry_id)[0]
    dr.async_get(hass).async_update_device(device.id, name_by_user="HA custom name")
    await hass.services.async_call(
        "text", "set_value", {"entity_id": ENTITY_ID, "value": "New-Name"}, blocking=True
    )
    await hass.async_block_till_done()
    mock_client.async_set_name.assert_awaited_once_with("New-Name")
    assert hass.states.get(ENTITY_ID).state == "New-Name"
    registry_entry = er.async_get(hass).async_get(ENTITY_ID)
    assert registry_entry is not None
    assert registry_entry.unique_id == f"{IMEI}_kettle_name"
    device = dr.async_entries_for_config_entry(dr.async_get(hass), mock_config_entry.entry_id)[0]
    assert device is not None
    assert device.name == "New-Name"
    assert device.name_by_user == "HA custom name"
    assert mock_config_entry.title == "AppKettle 1234"
    mock_client.async_get_status.assert_awaited_once()
    mock_client.async_boil.assert_not_awaited()


@pytest.mark.parametrize("name", ["ä" * 16 + "A", " Test", "Test "])
async def test_invalid_name_is_translated_before_io(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry, name: str
) -> None:
    await setup(hass, mock_config_entry)
    mock_client.async_connect.reset_mock()
    with pytest.raises(HomeAssistantError) as exc:
        await hass.services.async_call(
            "text", "set_value", {"entity_id": ENTITY_ID, "value": name}, blocking=True
        )
    assert exc.value.translation_key == "invalid_kettle_name"
    mock_client.async_set_name.assert_not_awaited()
    mock_client.async_connect.assert_not_awaited()
    assert hass.states.get(ENTITY_ID).state == "AK_Test"
    mock_client.connected = False
    with pytest.raises(HomeAssistantError):
        await mock_config_entry.runtime_data.async_set_kettle_name(name)
    mock_client.async_connect.assert_not_awaited()


@pytest.mark.parametrize(
    "error",
    [
        AppKettleCommandRejectedError("rejected", api="SET_NAME"),
        AppKettleTimeoutError("no reply"),
        AppKettleProtocolError("read-back mismatch"),
    ],
)
async def test_failed_name_edit_clears_uncertain_state_and_never_retries(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    error: AppKettleError,
) -> None:
    await setup(hass, mock_config_entry)
    mock_client.async_set_name.side_effect = error
    with pytest.raises(HomeAssistantError) as exc:
        await hass.services.async_call(
            "text", "set_value", {"entity_id": ENTITY_ID, "value": "New-Name"}, blocking=True
        )
    assert exc.value.translation_key == "command_failed"
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).state == STATE_UNAVAILABLE
    assert mock_config_entry.runtime_data.kettle_name is None
    mock_client.async_set_name.assert_awaited_once()

    mock_client.async_get_info.return_value = replace(INFO, name="Observed")
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).state == "Observed"
    mock_client.async_set_name.assert_awaited_once()


@pytest.mark.parametrize("missing_reply", [False, True])
async def test_missing_name_only_disables_text(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    missing_reply: bool,
) -> None:
    if missing_reply:
        mock_client.async_get_info.side_effect = AppKettleTimeoutError("no discovery")
    else:
        mock_client.async_get_info.return_value = replace(INFO, name=None)
    await setup(hass, mock_config_entry)
    assert hass.states.get(ENTITY_ID).state == STATE_UNAVAILABLE
    assert hass.states.get("sensor.appkettle_1234_temperature").state == "21"
    mock_client.async_set_name.assert_not_awaited()
