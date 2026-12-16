# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Diagnostics support for AppKettle."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from .const import CONF_IMEI
from .coordinator import AppKettleConfigEntry

# Identity, addresses and Wi-Fi details of the kettle and its router (NFR-SEC-002).
TO_REDACT = {
    CONF_HOST,
    CONF_IMEI,
    "unique_id",
    "title",
    "wifi_ssid",
    "AP_ssid",
    "devRouter",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: AppKettleConfigEntry
) -> dict[str, Any]:
    """Return redacted diagnostics for a config entry."""
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "status": asdict(coordinator.data.status) if coordinator.data else None,
        "response_time_ms": coordinator.data.response_time_ms if coordinator.data else None,
        "device_info": (
            async_redact_data(asdict(coordinator.info), TO_REDACT) if coordinator.info else None
        ),
        "status_ok": coordinator.status_ok,
        "connected": coordinator.connected,
        "network_segment": coordinator.network_segment,
        "last_update_success": coordinator.last_update_success,
    }
