# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Routed network segment guardrails (FR-INT-028)."""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock

from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
import pytest

from custom_components.appkettle.const import CONF_KETTLE_NAME, DOMAIN
from tests.ha_common import MockConfigEntry

from .conftest import IMEI, INFO

NAME_ID = "text.appkettle_1234_kettle_name"
SEGMENT_ID = "sensor.appkettle_1234_network_segment"
ROUTED = "198.51.100.20"


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_local_segment_reads_and_remembers_name(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_client.remote_address = "192.0.2.20"
    await setup(hass, mock_config_entry)
    assert hass.states.get(SEGMENT_ID).state == "local"
    state = hass.states.get(NAME_ID)
    assert state.state == "AK_Test"
    assert state.attributes["cached"] is False
    assert mock_config_entry.data[CONF_KETTLE_NAME] == "AK_Test"
    mock_client.async_get_info.assert_awaited_once()


async def test_routed_segment_keeps_name_and_skips_discovery(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """The stored name stays visible; no probe is sent that cannot be answered."""
    mock_client.remote_address = "192.0.2.20"
    await setup(hass, mock_config_entry)
    coordinator = mock_config_entry.runtime_data

    mock_client.remote_address = ROUTED
    mock_client.async_get_info.reset_mock()
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    mock_client.async_get_info.assert_not_awaited()
    assert hass.states.get(SEGMENT_ID).state == "routed"
    state = hass.states.get(NAME_ID)
    assert state.state == "AK_Test"
    assert state.attributes["cached"] is True

    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            "text", "set_value", {"entity_id": NAME_ID, "value": "Küche"}, blocking=True
        )
    assert err.value.translation_key == "routed_segment_name"
    mock_client.async_set_name.assert_not_awaited()
    assert hass.states.get(NAME_ID).state == "AK_Test"

    mock_client.remote_address = "192.0.2.20"
    mock_client.async_get_info.return_value = replace(INFO, name="Küche")
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(SEGMENT_ID).state == "local"
    assert hass.states.get(NAME_ID).attributes["cached"] is False
    assert mock_config_entry.data[CONF_KETTLE_NAME] == "Küche"


async def test_routed_segment_uses_device_name_of_older_entries(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Entries created before the name was stored fall back to the device name."""
    mock_config_entry.add_to_hass(hass)
    dr.async_get(hass).async_get_or_create(
        config_entry_id=mock_config_entry.entry_id,
        identifiers={(DOMAIN, IMEI)},
        name="Example Kettle",
    )
    mock_client.remote_address = ROUTED
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    mock_client.async_get_info.assert_not_awaited()
    # The pre-existing device name also names the entity.
    assert hass.states.get("text.example_kettle_kettle_name").state == "Example Kettle"


async def test_unknown_segment_keeps_discovery(
    hass: HomeAssistant,
    mock_adapters: AsyncMock,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Without both addresses nothing is blocked."""
    mock_adapters.return_value = []
    mock_client.remote_address = ROUTED
    await setup(hass, mock_config_entry)
    assert hass.states.get(SEGMENT_ID).state == STATE_UNKNOWN
    mock_client.async_get_info.assert_awaited_once()
    assert hass.states.get(NAME_ID).state == "AK_Test"


async def test_routed_segment_blocks_calibration(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_client.remote_address = ROUTED
    await setup(hass, mock_config_entry)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "calibrate"}
    )
    assert result.get("type") is FlowResultType.ABORT
    assert result.get("reason") == "routed_segment"
    mock_client.async_get_info.assert_not_awaited()
