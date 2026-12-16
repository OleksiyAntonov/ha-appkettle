# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Fixtures for the AppKettle integration tests."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.const import CONF_HOST
import pytest

from aioappkettle import KettleDeviceInfo, KettleInfo, KettleState, KettleStatus

# Import the flow module so patch targets exist on every HA version.
from custom_components.appkettle import config_flow  # noqa: F401
from custom_components.appkettle.const import CONF_IMEI, DOMAIN
from tests.ha_common import LEGACY_TEST_PACKAGE, MockConfigEntry

HOST = "192.0.2.20"
IMEI = "000000000001234"

STATUS = KettleStatus(
    state=KettleState.READY,
    temperature_c=21,
    target_temperature_c=100,
    water_level_raw=None,
    keep_warm_remaining_min=None,
)

INFO = KettleInfo(
    imei=IMEI,
    host=HOST,
    firmware_version="V3.1",
    wifi_ssid="example-net",
    details={"AP_ssid": "AK_Test", "devRouter": "router-secret", "deviceStatus": "00"},
    name="AK_Test",
)
DEVICE_INFO = KettleDeviceInfo(wifi_ssid="example-net", mcu_version="1.7", rated_power_w=1500)
CALIBRATION_KEY = f"{DOMAIN}_{IMEI}"


def store_calibration(hass_storage: dict[str, Any], points: Any, imei: str = IMEI) -> None:
    """Pre-populate the per-kettle calibration file (FR-INT-027)."""
    hass_storage[CALIBRATION_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": CALIBRATION_KEY,
        "data": {"imei": imei, "points": points, "updated_at": "2026-12-13T00:00:00+00:00"},
    }


if LEGACY_TEST_PACKAGE:  # pragma: no cover - legacy CI matrix only

    @pytest.fixture(autouse=True)
    def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
        """Load the custom integration in every test (HA before 2026.11)."""


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a configured kettle entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="AppKettle 1234",
        unique_id=IMEI,
        data={CONF_HOST: HOST, CONF_IMEI: IMEI},
    )


@pytest.fixture(autouse=True)
def mock_adapters() -> Generator[AsyncMock]:
    """Give HA one IPv4 subnet that contains ``HOST`` instead of the real adapters."""
    adapters = [
        {
            "name": "eth0",
            "enabled": True,
            "auto": True,
            "default": True,
            "index": 1,
            "ipv4": [{"address": "192.0.2.5", "network_prefix": 24}],
            "ipv6": [],
        }
    ]
    with patch(
        "custom_components.appkettle.coordinator.async_get_adapters",
        AsyncMock(return_value=adapters),
    ) as mock:
        yield mock


@pytest.fixture
def mock_client() -> Generator[MagicMock]:
    """Patch the library client everywhere the integration creates it."""
    client = MagicMock()
    client.imei = IMEI
    client.host = HOST
    client.remote_address = None
    client.async_check_connection = AsyncMock(return_value=0.0123)
    client.async_read_imei = AsyncMock(return_value=IMEI)
    client.async_connect = AsyncMock(return_value=0.0123)
    client.async_disconnect = AsyncMock()
    client.connected = True
    client.push_timeout = 45.0
    client.async_get_info = AsyncMock(return_value=INFO)
    client.async_get_device_info = AsyncMock(return_value=DEVICE_INFO)
    client.async_get_status = AsyncMock(return_value=STATUS)
    client.async_set_name = AsyncMock(return_value=INFO)
    for command in (
        "async_boil",
        "async_stop",
        "async_keep_warm_start",
        "async_standby",
    ):
        setattr(client, command, AsyncMock(return_value=None))
    with (
        patch("custom_components.appkettle.AppKettleClient", return_value=client),
        patch("custom_components.appkettle.config_flow.AppKettleClient", return_value=client),
        patch(
            "custom_components.appkettle.config_flow.async_discover",
            AsyncMock(return_value=[]),
        ) as client.discover,
    ):
        yield client
