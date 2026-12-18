"""Constants for the Bluelab Edenic integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "bluelab_edenic"
MANUFACTURER = "Bluelab"
EDENIC_APP_URL = "https://app.edenic.io"

CONF_ORG_ID = "organization_id"
CONF_API_KEY = "api_key"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_INCLUDE_EMPTY_DEVICES = "include_empty_devices"
CONF_STALE_MINUTES = "stale_minutes"

# Edenic enforces a rate limit of 1 request/minute per device on /telemetry.
DEFAULT_SCAN_INTERVAL = 70
MIN_SCAN_INTERVAL = 65
MAX_SCAN_INTERVAL = 3600

# A device is reported offline when its newest reading is older than this.
DEFAULT_STALE_MINUTES = 15
MIN_STALE_MINUTES = 5
MAX_STALE_MINUTES = 1440

# Refresh the organization device list every N coordinator updates.
DEVICE_LIST_REFRESH_INTERVAL = 10

# Dosing runtime (Pro Controller, pH Controller, IntelliDose) is polled at most this often.
DOSING_REFRESH_SECONDS = 300

# The three measurements every Bluelab Edenic device reports.
MEASUREMENTS = ("ph", "electrical_conductivity", "temperature")

# Default target ranges used for the local out-of-range checks.
DEFAULT_TARGETS: dict[str, tuple[float, float]] = {
    "ph": (5.5, 6.5),
    "electrical_conductivity": (0.8, 2.5),
    "temperature": (18.0, 24.0),
}

# Automation event names reported by the runtime endpoint.
DOSING_EVENTS = (
    "ph_dosing_active",
    "ec_dosing_active",
    "temp_dosing_active",
    "irrigation_active",
    "watering_active",
    "station1_active",
    "station2_active",
    "station3_active",
    "station4_active",
)

# Event fired on the bus for device triggers.
EVENT_DEVICE_TRIGGER = f"{DOMAIN}_event"

# Subscription types for device triggers.
TRIGGER_ALARM_ON = "alarm_on"
TRIGGER_ALARM_OFF = "alarm_off"
TRIGGER_OUT_OF_RANGE = "out_of_range"
TRIGGER_BACK_IN_RANGE = "back_in_range"
TRIGGER_OFFLINE = "offline"
TRIGGER_ONLINE = "online"

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SENSOR,
]

CARD_URL_BASE = f"/{DOMAIN}_static"
CARD_FILENAME = "bluelab-edenic-card.js"
