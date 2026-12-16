# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Constants for the AppKettle integration."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Final

DOMAIN: Final = "appkettle"
LOGGER = logging.getLogger(__package__)

CONF_IMEI: Final = "imei"
# Setup acknowledgements (FR-INT-011); asked once per flow, never stored.
CONF_ACK_ISOLATED_NETWORK: Final = "isolated_network"
CONF_ACK_RISKS: Final = "accept_risks"
CONF_PROTOCOL_LOGGING: Final = "protocol_logging"
# Last verified kettle name, shown while discovery cannot reach HA (FR-INT-028).
CONF_KETTLE_NAME: Final = "kettle_name"
DISCOVERY_LISTEN_TIME: Final = 5.0

# Network position of the kettle relative to HA's own IPv4 subnets (FR-INT-028).
SEGMENT_LOCAL: Final = "local"
SEGMENT_ROUTED: Final = "routed"

# A base position stored before a restart is reused only within this window,
# shorter than the about 180 s after which the base reports standby following
# removal (FR-INT-030); otherwise the kettle may have been lifted meanwhile.
ON_BASE_RESTORE_MAX_AGE: Final = timedelta(seconds=120)

MANUFACTURER: Final = "AppKettle"
MODEL: Final = "Wi-Fi kettle"

# Volumes confirmed one by one during recalibration (FR-INT-016); 1700 ml is
# the official maximum. All points are required.
CALIBRATION_VOLUMES_ML: Final = (0, 250, 500, 750, 1000, 1250, 1500, 1700)
# Heating estimates use extrapolated volumes above 1700 ml up to this
# plausibility limit (FR-INT-029); larger readings are treated as invalid.
MAX_ESTIMATE_VOLUME_ML: Final = 2500

# Defaults of the local boil settings (FR-INT-018). The accepted ranges are
# the library limits MIN/MAX_TARGET_TEMPERATURE_C and MIN/MAX_KEEP_WARM_MIN.
DEFAULT_TARGET_TEMPERATURE_C: Final = 100
DEFAULT_KEEP_WARM_MIN: Final = 0
MIN_KEEP_WARM_TEMPERATURE_C: Final = 60

SERVICE_BOIL: Final = "boil"
ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"
ATTR_TARGET_TEMPERATURE: Final = "target_temperature"
ATTR_KEEP_WARM: Final = "keep_warm"
