# Bluelab Edenic for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![Validate](https://github.com/JakeTheRabbit/ha-bluelab-edenic/actions/workflows/validate.yaml/badge.svg)](https://github.com/JakeTheRabbit/ha-bluelab-edenic/actions/workflows/validate.yaml)
[![GitHub Release](https://img.shields.io/github/release/JakeTheRabbit/ha-bluelab-edenic.svg)](https://github.com/JakeTheRabbit/ha-bluelab-edenic/releases)

A Home Assistant custom integration for **Bluelab** hydroponic monitors and controllers using the official [Edenic v1 REST API](https://api-docs.edenic.io/).

Enter your Edenic **Organization ID** and **API Key** in the Home Assistant UI and every Bluelab device on your account is discovered automatically with all its telemetry sensors, alarm binary sensors, and configuration setpoints.

---

## Supported Devices

Works with any Bluelab device connected to [Edenic](https://edenic.io/):

- **Bluelab Guardian Monitor Wi-Fi** / Guardian Connect
- **Bluelab Pro Controller Wi-Fi** / Connect
- **Bluelab pH Controller Wi-Fi** / Connect
- **Bluelab IntelliDose** (via IntelliLink)

Entities are discovered dynamically from each device's live telemetry and attributes, so new metrics, alarms, and controller lockouts appear automatically.

---

## Entities Created Per Device

### Measurements (`sensor`)
| Sensor | Unit / Device Class | Description |
|---|---|---|
| **pH** | `ph` (`measurement`) | Live solution pH |
| **Temperature** | `°C` (`temperature`, `measurement`) | Live solution temperature |
| **EC** | `mS/cm` (`measurement`) | Live electrical conductivity |
| **Firmware** | diagnostic | Current device firmware version |
| **Last reading** | `timestamp` (diagnostic) | Timestamp of the most recent telemetry reading |

### Alarms & Lockouts (`binary_sensor`)
| Binary Sensor | Device Class | Description |
|---|---|---|
| **Calibration required** | `problem` (diagnostic) | Activated when >30 days since last pH calibration |
| **pH high / low alarm** | `problem` | Active pH threshold alarm |
| **EC high / low alarm** | `problem` | Active EC threshold alarm |
| **Temperature high / low alarm** | `problem` | Active temperature threshold alarm |
| **Alarms enabled** | diagnostic | Whether alarms are enabled on the device |
| **Controller lockouts** | `problem` | Pro/pH Controller & IntelliDose lockouts (`pod_change_lockout`, `ineffective_control_lockout`, `low_ec_lockout`, `ec_range_lockout`, `ph_range_lockout`, external NC/NO lockouts, etc.) |

### Settings & Setpoints (`sensor`, diagnostic)
- **Mode** (`MONITOR` / `CONTROL`)
- **pH / EC / Temperature high & low alarm setpoints**
- **Controller setpoints & dose limits** (for Pro Controller, pH Controller, and IntelliDose)

---

## Installation

### Option 1: HACS (Recommended)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=JakeTheRabbit&repository=ha-bluelab-edenic&category=integration)

Or manually in HACS:
1. Open **HACS → Integrations**.
2. Click the three-dot menu (**⋮**) in the top right → **Custom repositories**.
3. Paste `https://github.com/JakeTheRabbit/ha-bluelab-edenic` and select category **Integration**.
4. Click **Add**, then search for **Bluelab Edenic** and click **Download**.
5. Restart Home Assistant.

### Option 2: Manual Installation

1. Download the latest release from [Releases](https://github.com/JakeTheRabbit/ha-bluelab-edenic/releases).
2. Copy `custom_components/bluelab_edenic` into your Home Assistant `/config/custom_components/` directory.
3. Restart Home Assistant.

---

## Configuration

### 1. Get your Organization ID and API Key from Edenic

1. Open the **Edenic** app or web portal ([app.edenic.io](https://app.edenic.io)) and sign in.
2. Click your **account avatar** (top right) → **Account settings → API Keys**.
3. Click **Create new key** and give it a name *(note: Edenic API keys expire after 1 year — this integration supports Home Assistant's built-in re-authentication flow when a key expires)*.
4. Copy both the **Organization ID** (UUID) and the **API Key** (`ed_...`).

### 2. Add the Integration in Home Assistant

1. Go to **Settings → Devices & services → Add Integration**.
2. Search for **Bluelab Edenic**.
3. Paste your **Organization ID** and **API Key**, then click **Submit**.

### Options

Click **Configure** on the integration card to adjust:
- **Polling interval** (default `70` seconds; minimum `65` seconds to respect Edenic's 1 request/minute per-device telemetry rate limit).
- **Include devices with no telemetry or attributes** (default off — hides unconfigured or empty placeholder devices).

---

## Diagnostics & Troubleshooting

- Go to **Settings → Devices & services → Bluelab Edenic → ⋮ → Download diagnostics** to export a redacted JSON snapshot of your devices, telemetry, and attributes for bug reports (API keys and Organization IDs are automatically redacted).
- If you hit HTTP 429 rate-limit warnings, ensure no other scripts or REST sensors are polling the same devices simultaneously, or increase the polling interval in Options.

---

## License

MIT License — see [LICENSE](LICENSE).
