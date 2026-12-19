# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Tests for the AppKettle config and options flows.

Covers FR-INT-001, FR-INT-002, FR-INT-011, FR-INT-012, FR-INT-016, FR-INT-021,
FR-INT-022 and UI-006.
"""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest

from aioappkettle import (
    AppKettleConnectionError,
    AppKettleIdentityError,
    AppKettleTimeoutError,
    DiscoveryReply,
    KettleState,
)
from custom_components.appkettle.const import (
    CALIBRATION_VOLUMES_ML,
    CONF_ACK_ISOLATED_NETWORK,
    CONF_ACK_RISKS,
    CONF_IMEI,
    CONF_PROTOCOL_LOGGING,
    DISCOVERY_LISTEN_TIME,
    DOMAIN,
)
from tests.ha_common import MockConfigEntry

from .conftest import CALIBRATION_KEY, HOST, IMEI, INFO, STATUS, store_calibration

ACKNOWLEDGED = {CONF_ACK_ISOLATED_NETWORK: True, CONF_ACK_RISKS: True}
OTHER_IMEI = "GD0-00000-abcd"
COMPONENT = Path(__file__).parents[3] / "custom_components" / "appkettle"


def _translations(language: str) -> Any:
    """Load ``strings.json`` or a translation file."""
    name = "strings.json" if language == "strings" else f"translations/{language}.json"
    return json.loads((COMPONENT / name).read_text(encoding="utf-8"))


def _discovery(imei: str, host: str) -> DiscoveryReply:
    return DiscoveryReply(host, f"{imei}#123456##0.4.9#&&1#0000#{{}}".encode())


async def _start_acknowledged(hass: HomeAssistant) -> ConfigFlowResult:
    """Start a user flow and pass the acknowledgement step."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    guide = "https://github.com/narthexfire/appkettle-revival/blob/main/docs/re-pairing.md"
    assert (result.get("description_placeholders") or {})["pairing_guide_url"] == guide
    result = await hass.config_entries.flow.async_configure(result["flow_id"], ACKNOWLEDGED)
    assert result.get("type") is FlowResultType.FORM
    assert result.get("step_id") == "connection"
    assert (result.get("description_placeholders") or {})["pairing_guide_url"] == guide
    return result


async def test_acknowledgement_step_first_and_unticked(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    """The flow starts with both confirmations unticked (FR-INT-011, UI-001, UI-004)."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result.get("type") is FlowResultType.FORM
    assert result.get("step_id") == "user"
    schema = result.get("data_schema")
    assert schema is not None
    assert schema({}) == {CONF_ACK_ISOLATED_NETWORK: False, CONF_ACK_RISKS: False}


@pytest.mark.parametrize(
    "user_input",
    [
        {CONF_ACK_ISOLATED_NETWORK: False, CONF_ACK_RISKS: False},
        {CONF_ACK_ISOLATED_NETWORK: True, CONF_ACK_RISKS: False},
        {CONF_ACK_ISOLATED_NETWORK: False, CONF_ACK_RISKS: True},
    ],
)
async def test_acknowledgements_required(
    hass: HomeAssistant, mock_client: MagicMock, user_input: dict[str, bool]
) -> None:
    """Setup cannot continue or contact the kettle until both are confirmed (FR-INT-012, SR-010)."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    assert result.get("type") is FlowResultType.FORM
    assert result.get("step_id") == "user"
    assert result.get("errors") == {"base": "acknowledgement_required"}
    mock_client.async_read_imei.assert_not_called()

    result = await hass.config_entries.flow.async_configure(result["flow_id"], ACKNOWLEDGED)
    assert result.get("step_id") == "connection"


async def test_user_flow(hass: HomeAssistant, mock_client: MagicMock) -> None:
    result = await _start_acknowledged(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: f" {HOST} ", CONF_IMEI: f" {IMEI} "}
    )
    assert result.get("type") is FlowResultType.CREATE_ENTRY
    assert result.get("title") == "AppKettle 1234"
    assert result.get("data") == {CONF_HOST: HOST, CONF_IMEI: IMEI}
    entry = result.get("result")
    assert entry is not None
    assert entry.unique_id == IMEI
    mock_client.async_read_imei.assert_awaited()


async def test_user_flow_when_status_fails(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """Setup succeeds on reachability alone; the flow never reads the status."""
    mock_client.async_get_status.side_effect = AppKettleTimeoutError("no status")
    result = await _start_acknowledged(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_IMEI: IMEI}
    )
    assert result.get("type") is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    ("side_effect", "error"),
    [
        (AppKettleConnectionError, "cannot_connect"),
        (AppKettleIdentityError(None), "cannot_identify"),
        (RuntimeError, "unknown"),
    ],
)
async def test_user_flow_errors_recover(
    hass: HomeAssistant, mock_client: MagicMock, side_effect: object, error: str
) -> None:
    mock_client.async_read_imei.side_effect = side_effect
    result = await _start_acknowledged(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_IMEI: IMEI}
    )
    assert result.get("type") is FlowResultType.FORM
    assert result.get("errors") == {"base": error}

    mock_client.async_read_imei.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_IMEI: IMEI}
    )
    assert result.get("type") is FlowResultType.CREATE_ENTRY


async def test_user_flow_already_configured(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_config_entry.add_to_hass(hass)
    result = await _start_acknowledged(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_IMEI: IMEI}
    )
    assert result.get("type") is FlowResultType.ABORT
    assert result.get("reason") == "already_configured"


async def test_user_flow_accepts_dns_name(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """A host name is normalised and stored unresolved (FR-INT-001)."""
    result = await _start_acknowledged(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: " Kettle.Example. ", CONF_IMEI: IMEI}
    )
    assert result.get("type") is FlowResultType.CREATE_ENTRY
    assert result.get("data") == {CONF_HOST: "kettle.example", CONF_IMEI: IMEI}


@pytest.mark.parametrize("host", ["192.0.2.300", "http://kettle", "kettle_1", "2001:db8::1"])
async def test_user_flow_invalid_host(
    hass: HomeAssistant, mock_client: MagicMock, host: str
) -> None:
    result = await _start_acknowledged(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: host, CONF_IMEI: IMEI}
    )
    assert result.get("errors") == {CONF_HOST: "invalid_host"}
    mock_client.async_read_imei.assert_not_awaited()


async def test_user_flow_wrong_device(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """A kettle reporting another IMEI over TCP is refused (FR-INT-022, SR-013)."""
    mock_client.async_read_imei.return_value = OTHER_IMEI
    result = await _start_acknowledged(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_IMEI: IMEI}
    )
    assert result.get("errors") == {"base": "wrong_device"}

    mock_client.async_read_imei.return_value = IMEI
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_IMEI: IMEI}
    )
    assert result.get("type") is FlowResultType.CREATE_ENTRY


async def test_pick_discovered_kettle_prefills_connection(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Discovered kettles are offered once, configured ones are hidden (FR-INT-021)."""
    mock_config_entry.add_to_hass(hass)
    mock_client.discover.return_value = [
        _discovery(IMEI, HOST),
        _discovery(OTHER_IMEI, "192.0.2.30"),
        _discovery(OTHER_IMEI, "192.0.2.31"),
        DiscoveryReply("192.0.2.40", b"garbage"),
    ]
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], ACKNOWLEDGED)
    assert result.get("step_id") == "pick"
    mock_client.discover.assert_awaited_once()
    schema = result.get("data_schema")
    assert schema is not None
    selector = next(iter(schema.schema.values()))
    assert [option["value"] for option in selector.config["options"]] == [OTHER_IMEI]
    assert selector.config["options"][0]["label"] == f"{OTHER_IMEI} (192.0.2.30)"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"kettle": OTHER_IMEI}
    )
    assert result.get("step_id") == "connection"
    schema = result.get("data_schema")
    assert schema is not None
    suggested = {
        str(key): key.description["suggested_value"] for key in schema.schema if key.description
    }
    assert suggested == {CONF_HOST: "192.0.2.30", CONF_IMEI: OTHER_IMEI}

    mock_client.async_read_imei.return_value = OTHER_IMEI
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "kettle.example", CONF_IMEI: OTHER_IMEI}
    )
    assert result.get("type") is FlowResultType.CREATE_ENTRY
    assert result.get("data") == {CONF_HOST: "kettle.example", CONF_IMEI: OTHER_IMEI}


async def test_pick_empty_selection_is_manual_entry(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    mock_client.discover.return_value = [_discovery(OTHER_IMEI, "192.0.2.30")]
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], ACKNOWLEDGED)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result.get("step_id") == "connection"
    schema = result.get("data_schema")
    assert schema is not None
    assert not any(key.description for key in schema.schema)


async def test_reconfigure_flow(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Only the address is editable; the IMEI is immutable (FR-INT-002, FR-INT-022)."""
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reconfigure_flow(hass)
    assert result.get("type") is FlowResultType.FORM
    schema = result.get("data_schema")
    assert schema is not None
    assert [str(key) for key in schema.schema] == [CONF_HOST, "save_unreachable"]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "bad host"}
    )
    assert result.get("errors") == {CONF_HOST: "invalid_host"}

    mock_client.async_read_imei.return_value = OTHER_IMEI
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.0.2.21"}
    )
    assert result.get("errors") == {"base": "wrong_device"}

    mock_client.async_read_imei.return_value = IMEI
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "Kettle.Example"}
    )
    assert result.get("type") is FlowResultType.ABORT
    assert result.get("reason") == "reconfigure_successful"
    assert mock_config_entry.data[CONF_HOST] == "kettle.example"
    assert mock_config_entry.data[CONF_IMEI] == IMEI


async def test_reconfigure_uses_live_session_for_same_kettle(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """An address of the connected kettle is verified via its session (SR-005, SR-013)."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    mock_client.remote_address = "192.0.2.10"
    result = await mock_config_entry.start_reconfigure_flow(hass)
    with patch(
        "custom_components.appkettle.config_flow.AppKettleClient",
        side_effect=AssertionError("competing client"),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "192.0.2.10"}
        )
    assert result.get("reason") == "reconfigure_successful"
    mock_client.async_read_imei.assert_awaited_once()
    assert mock_config_entry.data[CONF_HOST] == "192.0.2.10"


async def test_reconfigure_unreachable_stays_on_form(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """An unreachable address is saved only when explicitly accepted (FR-INT-002)."""
    mock_config_entry.add_to_hass(hass)
    mock_client.async_read_imei.side_effect = AppKettleConnectionError
    result = await mock_config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "kettle.other.example"}
    )
    assert result.get("type") is FlowResultType.FORM
    assert result.get("step_id") == "reconfigure"
    assert result.get("errors") == {"base": "cannot_connect"}
    assert mock_config_entry.data[CONF_HOST] == HOST

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "kettle.other.example", "save_unreachable": True}
    )
    assert result.get("type") is FlowResultType.ABORT
    assert result.get("reason") == "reconfigure_successful"
    assert mock_config_entry.data[CONF_HOST] == "kettle.other.example"
    assert mock_config_entry.data[CONF_IMEI] == IMEI


async def test_reconfigure_never_saves_wrong_device(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Accepting an unreachable host does not accept another kettle (SR-013)."""
    mock_config_entry.add_to_hass(hass)
    mock_client.async_read_imei.return_value = OTHER_IMEI
    result = await mock_config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.0.2.21", "save_unreachable": True}
    )
    assert result.get("errors") == {"base": "wrong_device"}
    assert mock_config_entry.data[CONF_HOST] == HOST


def _reading(raw: int | None, on_base: bool | None = True) -> object:
    return replace(INFO, on_base=on_base, water_level_raw=raw)


async def _start_calibration(hass: HomeAssistant, entry: MockConfigEntry) -> ConfigFlowResult:
    """Open the options flow; choose Recalibrate when a calibration is stored."""
    if entry.state is ConfigEntryState.NOT_LOADED:
        entry.add_to_hass(hass)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    if result.get("type") is FlowResultType.MENU:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "calibrate"}
        )
    assert result.get("step_id") == "calibrate"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result.get("step_id") == "empty"
    return result


async def test_recalibration_all_points(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Every volume is confirmed in order and stored per kettle; the entry reloads."""
    result = await _start_calibration(hass, mock_config_entry)
    hass.config_entries.async_update_entry(
        mock_config_entry, options={CONF_PROTOCOL_LOGGING: False}
    )
    await hass.async_block_till_done()
    connects = mock_client.async_connect.await_count
    raws = [400 + index * 100 for index in range(len(CALIBRATION_VOLUMES_ML))]
    for index, raw in enumerate(raws):
        if index:
            assert result.get("step_id") == "fill"
            placeholders = result.get("description_placeholders") or {}
            assert placeholders["volume"] == str(CALIBRATION_VOLUMES_ML[index])
            assert placeholders["step"] == str(index + 1)
        mock_client.async_get_info.return_value = _reading(raw)
        result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result.get("type") is FlowResultType.CREATE_ENTRY
    expected = [[raw, ml] for raw, ml in zip(raws, CALIBRATION_VOLUMES_ML, strict=True)]
    stored = hass_storage[CALIBRATION_KEY]["data"]
    assert stored["imei"] == IMEI
    assert stored["points"] == expected
    assert mock_config_entry.options == {CONF_PROTOCOL_LOGGING: False}
    await hass.async_block_till_done()
    assert mock_client.async_connect.await_count == connects + 1
    assert mock_config_entry.runtime_data.calibration is not None


async def test_reset_calibration(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """A stored calibration can be deleted after confirmation (FR-INT-027)."""
    store_calibration(hass_storage, [[1, 0], [2, 1700]])
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.runtime_data.calibration is not None
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    assert result.get("type") is FlowResultType.MENU
    assert result.get("menu_options") == ["calibrate", "reset", "boil_limit"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "reset"}
    )
    assert result.get("step_id") == "reset"
    before = len(mock_client.method_calls)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result.get("type") is FlowResultType.CREATE_ENTRY
    assert CALIBRATION_KEY not in hass_storage
    await hass.async_block_till_done()
    called = {call[0] for call in mock_client.method_calls[before:]}
    assert called <= {
        "async_connect",
        "async_disconnect",
        "async_get_device_info",
        "async_get_info",
        "async_get_status",
        "set_protocol_queue",
    }
    assert mock_config_entry.runtime_data.calibration is None


async def test_recalibration_rejects_needs_reseat(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Do not save an unreliable discovery level before the kettle is reseated."""
    result = await _start_calibration(hass, mock_config_entry)
    on_status, _ = mock_client.async_connect.call_args.args
    on_status(replace(STATUS, state=KettleState.NEEDS_RESEAT))
    await hass.async_block_till_done()
    mock_client.async_get_info.reset_mock()
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result.get("step_id") == "empty"
    assert result.get("errors") == {"base": "no_reading"}
    mock_client.async_get_info.assert_not_awaited()


async def test_recalibration_rejects_needs_reseat_during_probe(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """A state change while waiting for discovery must not save the point."""
    result = await _start_calibration(hass, mock_config_entry)
    on_status, _ = mock_client.async_connect.call_args.args

    async def probe() -> object:
        on_status(replace(STATUS, state=KettleState.NEEDS_RESEAT))
        return _reading(400)

    mock_client.async_get_info.side_effect = probe
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result.get("step_id") == "empty"
    assert result.get("errors") == {"base": "no_reading"}


@pytest.mark.parametrize(
    ("side_effect", "reading", "error"),
    [
        (AppKettleTimeoutError("no reply"), None, "no_reading"),
        (None, _reading(None, on_base=None), "no_reading"),
        (None, _reading(None, on_base=False), "off_base"),
        (None, _reading(400), "not_increasing"),
    ],
)
async def test_recalibration_errors_repeat_the_point(  # noqa: PLR0917
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    side_effect: Exception | None,
    reading: object,
    error: str,
) -> None:
    """An unusable reading keeps the step and the earlier calibration."""
    previous = [[1, 0], [2, 1700]]
    store_calibration(hass_storage, previous)
    result = await _start_calibration(hass, mock_config_entry)
    mock_client.async_get_info.return_value = _reading(400)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result.get("step_id") == "fill"

    mock_client.async_get_info.side_effect = side_effect
    if reading is not None:
        mock_client.async_get_info.return_value = reading
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result.get("step_id") == "fill"
    assert result.get("errors") == {"base": error}
    assert (result.get("description_placeholders") or {})["volume"] == "250"

    hass.config_entries.options.async_abort(result["flow_id"])
    assert hass_storage[CALIBRATION_KEY]["data"]["points"] == previous


async def test_recalibration_needs_loaded_entry(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    assert result.get("menu_options") == ["calibrate", "boil_limit"]
    for step in ("calibrate", "boil_limit"):
        menu = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            menu["flow_id"], {"next_step_id": step}
        )
        assert result.get("type") is FlowResultType.ABORT
        assert result.get("reason") == "not_loaded"


async def test_discovery_listens_five_seconds_and_empty_result_continues_to_connection(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    """FR-INT-021: one probe listening 5 s; nothing found skips the pick step."""
    assert DISCOVERY_LISTEN_TIME == 5
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], ACKNOWLEDGED)
    mock_client.discover.assert_awaited_once_with(DISCOVERY_LISTEN_TIME)
    assert result.get("type") is FlowResultType.FORM
    assert result.get("step_id") == "connection"
    schema = result.get("data_schema")
    assert schema is not None
    assert [str(key) for key in schema.schema] == [CONF_HOST, CONF_IMEI]
    assert not any(key.description for key in schema.schema)


@pytest.mark.parametrize(
    ("side_effect", "reported", "error"),
    [
        (AppKettleIdentityError(None), IMEI, "cannot_identify"),
        (None, OTHER_IMEI, "wrong_device"),
    ],
    ids=["no_imei", "other_imei"],
)
async def test_reconfigure_checks_identity_in_routed_segment(  # noqa: PLR0917
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
    side_effect: Exception | None,
    reported: str,
    error: str,
) -> None:
    """FR-INT-022: the TCP IMEI check also applies to a routed address."""
    mock_config_entry.add_to_hass(hass)
    mock_client.async_read_imei.side_effect = side_effect
    mock_client.async_read_imei.return_value = reported
    result = await mock_config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "198.51.100.20", "save_unreachable": True}
    )
    assert result.get("type") is FlowResultType.FORM
    assert result.get("errors") == {"base": error}
    mock_client.async_read_imei.assert_awaited_once()
    mock_client.discover.assert_not_awaited()
    mock_client.async_get_info.assert_not_awaited()
    assert mock_config_entry.data[CONF_HOST] == HOST


async def test_recalibration_one_probe_per_confirmation_and_close_keeps_calibration(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    mock_client: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """FR-INT-016: each confirmation sends one probe; closing early keeps the old data."""
    previous = [[1, 0], [2, 1700]]
    store_calibration(hass_storage, previous)
    result = await _start_calibration(hass, mock_config_entry)
    calibration = mock_config_entry.runtime_data.calibration
    assert calibration is not None
    mock_client.async_get_info.reset_mock()
    before = len(mock_client.method_calls)
    for index in range(3):
        mock_client.async_get_info.return_value = _reading(400 + index * 100)
        result = await hass.config_entries.options.async_configure(result["flow_id"], {})
        assert result.get("step_id") == "fill"
        assert mock_client.async_get_info.await_count == index + 1
    assert [call[0] for call in mock_client.method_calls[before:]] == ["async_get_info"] * 3

    hass.config_entries.options.async_abort(result["flow_id"])
    await hass.async_block_till_done()
    assert hass_storage[CALIBRATION_KEY]["data"]["points"] == previous
    assert mock_config_entry.runtime_data.calibration is calibration


async def test_recalibration_points_titled_point_n_of_8_with_single_submit(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """UI-006: every point shows "Point N of 8" and only a submit button."""
    titles = {
        language: _translations(language)["options"]["step"] for language in ("strings", "en", "de")
    }
    result = await _start_calibration(hass, mock_config_entry)
    for index, volume in enumerate(CALIBRATION_VOLUMES_ML):
        step_id = "empty" if index == 0 else "fill"
        assert result.get("type") is FlowResultType.FORM
        assert result.get("step_id") == step_id
        placeholders = result.get("description_placeholders") or {}
        assert placeholders == {
            "step": str(index + 1),
            "count": str(len(CALIBRATION_VOLUMES_ML)),
            "volume": str(volume),
        }
        assert placeholders["count"] == "8"
        schema = result.get("data_schema")
        assert schema is not None
        assert schema.schema == {}
        title = titles["en"][step_id]["title"].format(**placeholders)
        assert title.startswith(f"Point {index + 1} of 8")
        assert titles["strings"][step_id]["title"] == titles["en"][step_id]["title"]
        assert (
            titles["de"][step_id]["title"]
            .format(**placeholders)
            .startswith(f"Punkt {index + 1} von 8")
        )
        mock_client.async_get_info.return_value = _reading(400 + index * 100)
        result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result.get("type") is FlowResultType.CREATE_ENTRY
