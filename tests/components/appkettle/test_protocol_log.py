# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Opt-in journal tests (FR-INT-025, FR-LIB-018); no real kettle or network."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
import pytest

from aioappkettle import ProtocolEvent
from custom_components.appkettle.const import CONF_PROTOCOL_LOGGING, DOMAIN
from tests.ha_common import MockConfigEntry

from .conftest import IMEI


@pytest.fixture(autouse=True)
def isolated_journal_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        "custom_components.appkettle.coordinator.Path", lambda _: tmp_path / "protocol.jsonl"
    )


async def setup_switch(hass: HomeAssistant, entry: MockConfigEntry) -> str:
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    entity = registry.async_get_or_create(
        "switch",
        DOMAIN,
        f"{IMEI}_protocol_logging",
        config_entry=entry,
        disabled_by=None,
    )
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entity.entity_id


async def toggle(hass: HomeAssistant, entity_id: str, on: bool) -> None:
    await hass.services.async_call(
        "switch", "turn_on" if on else "turn_off", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()


def records(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


async def test_protocol_logging_disabled_by_default(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("switch", DOMAIN, f"{IMEI}_protocol_logging")
    assert entity_id is not None
    assert registry.async_get(entity_id).disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert hass.states.get(entity_id) is None
    mock_client.set_protocol_queue.assert_not_called()
    assert not await hass.async_add_executor_job(
        mock_config_entry.runtime_data.protocol_journal.path.exists
    )


async def test_protocol_logging_switch_flushes_and_preserves_options(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    other = {"unrelated_option": [[0, 0], [100, 100]]}
    entity_id = await setup_switch(hass, mock_config_entry)
    hass.config_entries.async_update_entry(mock_config_entry, options=other)
    connects = mock_client.async_connect.call_count
    mock_client.connected = False
    await toggle(hass, entity_id, True)
    queue: asyncio.Queue[ProtocolEvent] = mock_client.set_protocol_queue.call_args.args[0]
    queue.put_nowait(
        ProtocolEvent("status", "2026-01-01T00:00:00+00:00", 10.0, 1, {"state": "standby"})
    )
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "on"
    path = Path(state.attributes["log_file"])
    await toggle(hass, entity_id, False)
    result = records(path)
    assert [record["event"] for record in result] == [
        "capture_started",
        "status",
        "capture_stopped",
    ]
    assert result[0]["data"]["heartbeat_enabled"] is False
    assert result[-1]["data"]["reason"] == "user"
    assert mock_config_entry.options == {
        **other,
        CONF_PROTOCOL_LOGGING: False,
    }
    assert mock_client.async_connect.call_count == connects
    assert IMEI not in await hass.async_add_executor_job(path.read_text)
    mock_client.set_protocol_queue.assert_called_with(None)


async def test_protocol_logging_resumes_and_closes_on_unload(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    entity_id = await setup_switch(hass, mock_config_entry)
    await toggle(hass, entity_id, True)
    path = Path(hass.states.get(entity_id).attributes["log_file"])
    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    assert records(path)[-1]["data"]["reason"] == "integration_shutdown"
    assert mock_config_entry.options[CONF_PROTOCOL_LOGGING] is True
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == "on"
    await toggle(hass, entity_id, False)
    starts = [record for record in records(path) if record["event"] == "capture_started"]
    assert len(starts) == 2
    assert starts[0]["capture_id"] != starts[1]["capture_id"]


async def test_protocol_logging_open_error_is_translated(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    entity_id = await setup_switch(hass, mock_config_entry)
    with (
        patch(
            "custom_components.appkettle.protocol_log.ProtocolJournal._open",
            side_effect=OSError("no space"),
        ),
        pytest.raises(HomeAssistantError),
    ):
        await toggle(hass, entity_id, True)
    assert mock_config_entry.options.get(CONF_PROTOCOL_LOGGING) is not True
    mock_client.set_protocol_queue.assert_not_called()


async def test_protocol_logging_resume_error_does_not_disable_integration(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    entity_id = await setup_switch(hass, mock_config_entry)
    await toggle(hass, entity_id, True)
    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    with patch(
        "custom_components.appkettle.protocol_log.ProtocolJournal._open",
        side_effect=OSError("no space"),
    ):
        assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "off"
    assert state.attributes["error"] == "no space"
    assert "Could not resume AppKettle protocol logging" in caplog.text
    assert hass.states.get("binary_sensor.appkettle_1234_connected").state == "on"


async def test_protocol_logging_write_error_stops_recording(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    entity_id = await setup_switch(hass, mock_config_entry)
    stopped = asyncio.Event()

    @callback
    def journal_stopped(event: Event[EventStateChangedData]) -> None:
        state = event.data["new_state"]
        if state is not None and state.state == "off" and state.attributes.get("error"):
            stopped.set()

    unsubscribe = async_track_state_change_event(hass, entity_id, journal_stopped)
    try:
        with patch(
            "custom_components.appkettle.protocol_log.ProtocolJournal._write",
            side_effect=OSError("disk full"),
        ):
            await toggle(hass, entity_id, True)
            await asyncio.wait_for(stopped.wait(), 5)
    finally:
        unsubscribe()
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "off"
    assert state.attributes["error"] == "disk full"
    assert "journal stopped after a file error" in caplog.text
    await asyncio.wait_for(toggle(hass, entity_id, False), 1)
    mock_client.set_protocol_queue.assert_called_with(None)


async def test_protocol_logging_rotates_files(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    entity_id = await setup_switch(hass, mock_config_entry)
    with (
        patch("custom_components.appkettle.protocol_log.MAX_BYTES", 800),
        patch("custom_components.appkettle.protocol_log.BACKUP_COUNT", 2),
    ):
        await toggle(hass, entity_id, True)
    queue: asyncio.Queue[ProtocolEvent] = mock_client.set_protocol_queue.call_args.args[0]
    for index in range(30):
        queue.put_nowait(
            ProtocolEvent(
                "status", "2026-01-01T00:00:00+00:00", float(index), 1, {"state": "ready"}
            )
        )
    path = Path(hass.states.get(entity_id).attributes["log_file"])
    await toggle(hass, entity_id, False)
    files = list(path.parent.glob("protocol.jsonl*"))
    assert len(files) == 3
    assert all(file.stat().st_size <= 800 for file in files)
    assert records(path)[-1]["event"] == "capture_stopped"
