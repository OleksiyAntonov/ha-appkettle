# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Config flow for AppKettle."""

from __future__ import annotations

import asyncio
import socket
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

if TYPE_CHECKING:
    import probatio as schema
else:
    try:
        import probatio as schema
    except ImportError:  # pragma: no cover - HA before 2026.9 ships voluptuous (NFR-CMP-001)
        import voluptuous as schema

from aioappkettle import (
    AppKettleClient,
    AppKettleConnectionError,
    AppKettleError,
    AppKettleProtocolError,
    CalibrationPoint,
    KettleState,
    VolumeCalibration,
    async_discover,
    normalize_host,
    parse_discovery_reply,
)

from .calibration_store import (
    async_load_boil_limit,
    async_load_calibration,
    async_remove_boil_limit,
    async_remove_calibration,
    async_save_boil_limit,
    async_save_calibration,
)
from .const import (
    CALIBRATION_VOLUMES_ML,
    CONF_ACK_ISOLATED_NETWORK,
    CONF_ACK_RISKS,
    CONF_IMEI,
    DISCOVERY_LISTEN_TIME,
    DOMAIN,
    LOGGER,
)

CONF_KETTLE = "kettle"
CONF_SAVE_UNREACHABLE = "save_unreachable"
PAIRING_GUIDE_URL = "https://github.com/narthexfire/appkettle-revival/blob/main/docs/re-pairing.md"

ACKNOWLEDGEMENTS = (CONF_ACK_ISOLATED_NETWORK, CONF_ACK_RISKS)
# Never pre-ticked (UI-001); a plain bool renders as a checkbox.
ACKNOWLEDGE_SCHEMA = schema.Schema(
    {schema.Required(key, default=False): bool for key in ACKNOWLEDGEMENTS}
)
CONNECTION_SCHEMA = schema.Schema(
    {schema.Required(CONF_HOST): str, schema.Required(CONF_IMEI): str}
)
RECONFIGURE_SCHEMA = schema.Schema(
    {
        schema.Required(CONF_HOST): str,
        schema.Optional(CONF_SAVE_UNREACHABLE, default=False): bool,
    }
)
# Calibration steps only ask for a confirmation (FR-INT-016).
CONFIRM_SCHEMA = schema.Schema({})


async def _async_validate(
    host: str, imei: str, client: AppKettleClient | None = None
) -> str | None:
    """Check reachability and identity over TCP; return an error key or ``None``.

    The IMEI is read from the kettle's answer to ``KeepConnect`` (FR-INT-022,
    SR-013), so the check also works across routed network segments. Only
    ``KeepConnect`` is sent (SR-002). ``client`` is the entry's own connected
    client; it answers from its live session instead of a competing socket.
    """
    try:
        reported = await (client or AppKettleClient(host, imei)).async_read_imei()
    except AppKettleConnectionError:
        return "cannot_connect"
    except AppKettleProtocolError:
        return "cannot_identify"
    except Exception:  # noqa: BLE001
        LOGGER.exception("Unexpected error while validating %s", host)
        return "unknown"
    return "wrong_device" if reported != imei else None


async def _async_resolves_to(host: str, address: str) -> bool:
    """Return whether ``host`` currently resolves to ``address``."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            host, None, family=socket.AF_INET, type=socket.SOCK_STREAM
        )
    except OSError:
        return False
    return any(info[4][0] == address for info in infos)


async def _async_live_client(entry: ConfigEntry, host: str) -> AppKettleClient | None:
    """Return the entry's connected client if ``host`` points to its live session."""
    if entry.state is not ConfigEntryState.LOADED:
        return None
    client: AppKettleClient = entry.runtime_data.client
    if not client.connected:
        return None
    if host == client.host:
        return client
    address = client.remote_address
    return client if address is not None and await _async_resolves_to(host, address) else None


async def _async_discover_kettles(configured: set[str]) -> dict[str, str]:
    """Return ``{IMEI: address}`` of new kettles answering one broadcast probe (FR-INT-008)."""
    found: dict[str, str] = {}
    for reply in await async_discover(DISCOVERY_LISTEN_TIME):
        try:
            info = parse_discovery_reply(reply)
        except AppKettleProtocolError:
            continue
        if info.imei not in configured:
            found.setdefault(info.imei, info.host)
    return found


class AppKettleConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for AppKettle."""

    VERSION = 1
    MINOR_VERSION = 1

    def __init__(self) -> None:
        """Start without discovery results or a pending address."""
        self._discovered: dict[str, str] = {}
        self._suggested: dict[str, str] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> AppKettleOptionsFlow:
        """Return the recalibration wizard."""
        return AppKettleOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Require both acknowledgements before anything else (FR-INT-011, SR-010)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if all(user_input.get(key) is True for key in ACKNOWLEDGEMENTS):
                return await self.async_step_pick()
            errors["base"] = "acknowledgement_required"
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(ACKNOWLEDGE_SCHEMA, user_input),
            errors=errors,
            description_placeholders={"pairing_guide_url": PAIRING_GUIDE_URL},
        )

    async def async_step_pick(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Offer kettles found by one broadcast probe; empty means manual entry (FR-INT-021)."""
        if user_input is None:
            self._discovered = await _async_discover_kettles(
                {entry.unique_id for entry in self._async_current_entries() if entry.unique_id}
            )
            if not self._discovered:
                return await self.async_step_connection()
            options = [
                SelectOptionDict(value=imei, label=f"{imei} ({host})")
                for imei, host in sorted(self._discovered.items())
            ]
            return self.async_show_form(
                step_id="pick",
                data_schema=schema.Schema(
                    {
                        schema.Optional(CONF_KETTLE): SelectSelector(
                            SelectSelectorConfig(options=options, mode=SelectSelectorMode.LIST)
                        )
                    }
                ),
            )
        if (imei := user_input.get(CONF_KETTLE)) in self._discovered:
            self._suggested = {CONF_HOST: self._discovered[imei], CONF_IMEI: imei}
        return await self.async_step_connection()

    async def async_step_connection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for host and IMEI and test the connection."""
        errors: dict[str, str] = {}
        if user_input is not None:
            imei = user_input[CONF_IMEI].strip()
            try:
                host = normalize_host(user_input[CONF_HOST])
            except ValueError:
                errors[CONF_HOST] = "invalid_host"
            else:
                await self.async_set_unique_id(imei)
                self._abort_if_unique_id_configured()
                if not (error := await _async_validate(host, imei)):
                    return self.async_create_entry(
                        title=f"AppKettle {imei[-4:]}",
                        data={CONF_HOST: host, CONF_IMEI: imei},
                    )
                errors["base"] = error
        return self.async_show_form(
            step_id="connection",
            data_schema=self.add_suggested_values_to_schema(
                CONNECTION_SCHEMA, user_input or self._suggested
            ),
            errors=errors,
            description_placeholders={"pairing_guide_url": PAIRING_GUIDE_URL},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the host at any time; the IMEI is never offered (FR-INT-002, FR-INT-022)."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                host = normalize_host(user_input[CONF_HOST])
            except ValueError:
                errors[CONF_HOST] = "invalid_host"
            else:
                error = await _async_validate(
                    host, entry.data[CONF_IMEI], await _async_live_client(entry, host)
                )
                # Only an explicitly accepted unreachable host is saved (FR-INT-002).
                if error is None or (
                    error == "cannot_connect" and user_input.get(CONF_SAVE_UNREACHABLE)
                ):
                    return self.async_update_reload_and_abort(entry, data_updates={CONF_HOST: host})
                errors["base"] = error
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                RECONFIGURE_SCHEMA, user_input or {CONF_HOST: entry.data[CONF_HOST]}
            ),
            errors=errors,
        )


class AppKettleOptionsFlow(OptionsFlow):
    """Calibrate the water level or measure the boil water limit.

    Calibration takes one confirmed volume at a time (FR-INT-016); each
    confirmation triggers one read-only discovery probe (SR-012). Points are
    kept in the flow until the last one is confirmed; closing the dialog keeps
    the previous calibration. The boil water limit is a separate measurement
    of the settled level with the largest safe amount of water (FR-INT-031).
    Both are stored per kettle outside the entry and can be reset separately
    (FR-INT-027).
    """

    def __init__(self) -> None:
        """Start without measured points."""
        self._points: list[CalibrationPoint] = []

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Offer each reset only when its measurement is stored."""
        imei = self.config_entry.data[CONF_IMEI]
        options = ["calibrate"]
        if await async_load_calibration(self.hass, imei) is not None:
            options.append("reset")
        options.append("boil_limit")
        if await async_load_boil_limit(self.hass, imei) is not None:
            options.append("boil_limit_reset")
        return self.async_show_menu(step_id="init", menu_options=options)

    async def async_step_boil_limit(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Store the settled level of the largest safe amount of water."""
        if self.config_entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")
        coordinator = self.config_entry.runtime_data
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                level = await coordinator.async_measure_water_limit()
            except ValueError as err:
                if str(err) == "off_base":
                    errors["base"] = "off_base"
                elif str(err) == "not_connected":
                    errors["base"] = "not_connected"
                else:
                    errors["base"] = "not_settled"
            else:
                await async_save_boil_limit(self.hass, self.config_entry.data[CONF_IMEI], level)
                coordinator.async_set_water_limit(level)
                return self.async_create_entry(data=dict(self.config_entry.options))
        return self.async_show_form(step_id="boil_limit", data_schema=CONFIRM_SCHEMA, errors=errors)

    async def async_step_boil_limit_reset(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Delete the measured limit after confirmation; the limit is then inactive."""
        if user_input is None:
            return self.async_show_form(step_id="boil_limit_reset", data_schema=CONFIRM_SCHEMA)
        await async_remove_boil_limit(self.hass, self.config_entry.data[CONF_IMEI])
        if self.config_entry.state is ConfigEntryState.LOADED:
            self.config_entry.runtime_data.async_set_water_limit(None)
        return self.async_create_entry(data=dict(self.config_entry.options))

    async def async_step_calibrate(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Explain the procedure; require a loaded entry to reach the kettle."""
        if self.config_entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")
        if not self.config_entry.runtime_data.discovery_available:
            # Readings come from the broadcast discovery reply (FR-INT-028).
            return self.async_abort(reason="routed_segment")
        if user_input is not None:
            return await self.async_step_empty()
        return self.async_show_form(
            step_id="calibrate",
            data_schema=CONFIRM_SCHEMA,
            description_placeholders={
                "count": str(len(CALIBRATION_VOLUMES_ML)),
                "max": str(CALIBRATION_VOLUMES_ML[-1]),
            },
        )

    async def async_step_reset(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Delete the stored calibration after confirmation; no kettle traffic."""
        if user_input is None:
            return self.async_show_form(step_id="reset", data_schema=CONFIRM_SCHEMA)
        await async_remove_calibration(self.hass, self.config_entry.data[CONF_IMEI])
        return self._async_finish()

    def _async_finish(self) -> ConfigFlowResult:
        """Reload a loaded entry so the volume uses the stored calibration."""
        if self.config_entry.state is ConfigEntryState.LOADED:
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
        return self.async_create_entry(data=dict(self.config_entry.options))

    async def async_step_empty(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Measure the empty kettle."""
        return await self._async_measure("empty", user_input)

    async def async_step_fill(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Measure the next filled volume."""
        return await self._async_measure("fill", user_input)

    async def _async_measure(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Read the raw level after the user confirmed the current volume."""
        volume = CALIBRATION_VOLUMES_ML[len(self._points)]
        errors: dict[str, str] = {}
        if user_input is not None:
            if not (error := await self._async_read_point(volume)):
                if len(self._points) < len(CALIBRATION_VOLUMES_ML):
                    return await self.async_step_fill()
                await async_save_calibration(
                    self.hass,
                    self.config_entry.data[CONF_IMEI],
                    VolumeCalibration(self._points),
                )
                return self._async_finish()
            errors["base"] = error
        return self.async_show_form(
            step_id=step_id,
            data_schema=CONFIRM_SCHEMA,
            errors=errors,
            description_placeholders={
                "step": str(len(self._points) + 1),
                "count": str(len(CALIBRATION_VOLUMES_ML)),
                "volume": str(volume),
            },
        )

    async def _async_read_point(self, volume: int) -> str | None:
        """Store one point; return an error key if the reading is unusable."""
        coordinator = self.config_entry.runtime_data
        if coordinator.data.status.state is KettleState.NEEDS_RESEAT:
            return "no_reading"
        try:
            info = await coordinator.client.async_get_info()
        except AppKettleError as err:
            LOGGER.debug("Calibration reading failed: %s", err)
            return "no_reading"
        if info.on_base is False:
            return "off_base"
        if (
            coordinator.data.status.state is KettleState.NEEDS_RESEAT
            or info.water_level_raw is None
        ):
            return "no_reading"
        if self._points and info.water_level_raw <= self._points[-1].raw:
            return "not_increasing"
        self._points.append(CalibrationPoint(raw=info.water_level_raw, volume_ml=volume))
        return None
