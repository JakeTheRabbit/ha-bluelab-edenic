# Bluelab Edenic for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![Validate](https://github.com/JakeTheRabbit/ha-bluelab-edenic/actions/workflows/validate.yaml/badge.svg)](https://github.com/JakeTheRabbit/ha-bluelab-edenic/actions/workflows/validate.yaml)
[![GitHub Release](https://img.shields.io/github/release/JakeTheRabbit/ha-bluelab-edenic.svg)](https://github.com/JakeTheRabbit/ha-bluelab-edenic/releases)

A Home Assistant custom integration for Bluelab devices connected to [Edenic](https://edenic.io/) via the [Edenic v1 REST API](https://api-docs.edenic.io/).

Requires Home Assistant 2024.12.0 or newer.

---

## Supported Devices

- **Bluelab Guardian Monitor Wi-Fi**: tested on real hardware.
- **Bluelab Pro Controller**, **Bluelab pH Controller**, **Bluelab IntelliDose** (via IntelliLink), and other Edenic-connected devices: implemented from the Edenic API documentation; not yet tested on hardware. Issue reports and diagnostics snapshots are welcome.

Entities are discovered from each device's telemetry and attribute payloads returned by the API.

---

## Entities Created Per Device

### Measurements (`sensor`)

| Sensor | Unit / Device Class | Description |
|---|---|---|
| **pH** | `ph` (`measurement`) | Solution pH |
| **Temperature** | `°C` (`temperature`, `measurement`) | Solution temperature |
| **EC** | `mS/cm` (`conductivity`, `measurement`) | Electrical conductivity |
| **Firmware** | diagnostic | Device firmware version |
| **Last reading** | `timestamp` (diagnostic) | UTC timestamp of the most recent telemetry reading |

### Alarms and Lockouts (`binary_sensor`)

| Binary Sensor | Device Class | Description |
|---|---|---|
| **Calibration required** | `problem` (diagnostic) | Reported by the device when pH calibration is due |
| **pH high / low alarm** | `problem` | Active pH threshold alarm |
| **EC high / low alarm** | `problem` | Active EC threshold alarm |
| **Temperature high / low alarm** | `problem` | Active temperature threshold alarm |
| **Alarms enabled** | diagnostic | Whether alarms are enabled on the device |
| **Controller lockouts** | `problem` | Controller lockout flags (`pod_change_lockout`, `ineffective_control_lockout`, `low_ec_lockout`, `ec_range_lockout`, `ph_range_lockout`, `other_lockout`, `normally_closed_lockout`, `normally_open_lockout`) |

### Settings and Setpoints (`sensor`, diagnostic)

- **Mode** (`MONITOR` / `CONTROL`)
- **pH / EC / Temperature high and low alarm setpoints**
- **Alarm delay** (`duration`, seconds)
- **Controller setpoints and hourly dose limits** (when reported by the device)

Additional telemetry keys, alarms, and settings returned by the API are added dynamically.

---

## Installation

### Option 1: HACS

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=JakeTheRabbit&repository=ha-bluelab-edenic&category=integration)

Or manually in HACS:

1. Open **HACS -> Integrations**.
2. Open the three-dot menu in the top right and select **Custom repositories**.
3. Enter `https://github.com/JakeTheRabbit/ha-bluelab-edenic` and select category **Integration**.
4. Click **Add**, search for **Bluelab Edenic**, and click **Download**.
5. Restart Home Assistant.

### Option 2: Manual Installation

1. Download the latest release from [Releases](https://github.com/JakeTheRabbit/ha-bluelab-edenic/releases).
2. Copy `custom_components/bluelab_edenic` into your Home Assistant `/config/custom_components/` directory.
3. Restart Home Assistant.

---

## Configuration

### 1. Create an Edenic API Key

1. Sign in to the Edenic app or web portal ([app.edenic.io](https://app.edenic.io)).
2. Open your **account avatar -> Account settings -> API Keys**.
3. Create a new key (Edenic API keys expire after 1 year; the integration supports Home Assistant's re-authentication flow when a key expires).
4. Copy both the **Organization ID** (UUID) and the **API Key** (`ed_...`).

### 2. Add the Integration in Home Assistant

1. Go to **Settings -> Devices & services -> Add Integration**.
2. Search for **Bluelab Edenic**.
3. Enter your **Organization ID** and **API Key**, then click **Submit**.

### Options

Click **Configure** on the integration entry to adjust:

- **Polling interval**: default `70` seconds, minimum `65` seconds, maximum `3600` seconds (Edenic enforces a rate limit of 1 telemetry request per minute per device).
- **Include devices with no telemetry or attributes**: off by default; hides devices that return no telemetry or attribute data.

---

## Diagnostics and Troubleshooting

- Go to **Settings -> Devices & services -> Bluelab Edenic -> Download diagnostics** to export a redacted JSON snapshot of your config entry and device data. API keys, Organization IDs, config entry titles, and raw device names containing org UUIDs and MAC addresses are redacted.
- If HTTP 429 rate-limit warnings appear in the logs, check that no other client is polling the same Edenic devices or increase the polling interval in Options.

---

## License

MIT License — see [LICENSE](LICENSE).
