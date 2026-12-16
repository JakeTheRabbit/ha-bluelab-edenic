"""Constants for the Bluelab Edenic integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "bluelab_edenic"
MANUFACTURER = "Bluelab"

API_BASE_URL = "https://api.edenic.io/api/v1"
API_TIMEOUT = 20

CONF_ORG_ID = "organization_id"
CONF_API_KEY = "api_key"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_INCLUDE_EMPTY_DEVICES = "include_empty_devices"

# Edenic enforces a rate limit of 1 request/minute per device on /telemetry.
DEFAULT_SCAN_INTERVAL = 70
MIN_SCAN_INTERVAL = 65
MAX_SCAN_INTERVAL = 3600

# Refresh the organization device list every N coordinator updates.
DEVICE_LIST_REFRESH_INTERVAL = 10

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
]
