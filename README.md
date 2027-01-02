# Bluelab Edenic for Home Assistant

[![HACS](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![Validate](https://github.com/JakeTheRabbit/ha-bluelab-edenic/actions/workflows/validate.yaml/badge.svg)](https://github.com/JakeTheRabbit/ha-bluelab-edenic/actions/workflows/validate.yaml)
[![GitHub Release](https://img.shields.io/github/release/JakeTheRabbit/ha-bluelab-edenic.svg)](https://github.com/JakeTheRabbit/ha-bluelab-edenic/releases)

Brings Bluelab devices on the [Edenic](https://edenic.io/) cloud into Home Assistant: live pH, EC and temperature, device alarms, your own target ranges, trends, automations and history going back up to six months.

Setup is two fields in the UI (Organization ID and API key). Every device on the account is discovered automatically.

## What you get

**A dashboard card, installed with the integration.** Add the *Bluelab* card from the card picker and pick a device. It shows pH, EC and temperature as tiles with a coloured status, your target range as a band with a live marker, a trend line for the last 24 hours (configurable), active alarms as chips, and an overall *All good / Needs attention / Offline* badge. Tapping anything opens its history. No extra download or resource setup is needed.

![Bluelab Edenic dashboard card](images/card.png)

```yaml
type: custom:bluelab-edenic-card
device_id: <your Bluelab device>   # picked from a list in the visual editor
hours: 24                          # trend window, 1-168
show_alarms: true
```

**Your own target ranges.** Each device gets *pH / EC / Temperature target low and high* settings on its device page (stored in Home Assistant, kept across restarts). They drive:

- *pH status*, *EC status* and *Temperature status* sensors (`Low`, `In range`, `High`). Probe over-range and under-range readings count too.
- A *Needs attention* sensor that turns on for any active device alarm, out-of-range reading or lost connection, with the reasons listed as an attribute.

These work even when the alarms on the device itself are switched off.

![Bluelab Guardian device page in Home Assistant](images/device.png)

**Automations without templates.** Each device offers device triggers in the automation editor:

| Trigger | Fires when |
|---|---|
| pH / EC / Temperature out of range | A reading leaves its target range (the event says whether it went low or high) |
| pH / EC / Temperature back in range | It returns |
| Alarm raised / Alarm cleared | Any alarm on the device changes |
| Went offline / Came back online | No reading for the configured time, and when readings resume |

The same transitions appear in the logbook. A ready-made notification blueprint is included:

[![Import blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FJakeTheRabbit%2Fha-bluelab-edenic%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fbluelab_edenic%2Fnotify_out_of_range.yaml)

**History from the Edenic cloud.**

- **Import history** (`bluelab_edenic.import_history`) backfills Home Assistant's long-term statistics with hourly average, minimum and maximum values for up to 180 days. Hours Home Assistant already recorded are left alone. It runs in the background within the API rate limit and posts a notification when finished. Afterwards your history graphs and statistics cards reach back to before the integration was installed.
- **Get history** (`bluelab_edenic.get_history`) returns readings for any period with average, minimum, maximum, sum or count aggregation, for use in scripts and templates.

**Grower units.** EC is reported in mS/cm and can be shown in µS/cm or S/cm from the entity settings. *CF*, *TDS (500 scale)* and *TDS (700 scale)* sensors are included and disabled by default; enable the one you use.

**Controller dosing (Pro Controller, pH Controller, IntelliDose).** Today's runtime and the last run time for each automation the controller reports (pH dosing, EC dosing, temperature control, irrigation and watering stations). Runtime sensors reset at midnight.

**Everything else the API reports.**

- Device alarms and controller lockouts.
- Alarm setpoints, dose limits and the device mode (*Monitor* or *Control*).
- Firmware version, last reading time, probe status and an *Online* connectivity sensor.
- New keys Bluelab adds later appear automatically.

**Diagnostics** can be downloaded from the integration page for bug reports. The API key, Organization ID, device serial name and entry title are redacted.

## Supported devices

| Device | Status |
|---|---|
| Bluelab Guardian Monitor Wi-Fi | Tested on real hardware |
| Bluelab Pro Controller Wi-Fi | Implemented from the Edenic API documentation; reports welcome |
| Bluelab pH Controller Wi-Fi | Implemented from the Edenic API documentation; reports welcome |
| Bluelab IntelliDose | Implemented from the Edenic API documentation; reports welcome |

The Edenic API is read-only (Bluelab has deprecated the write endpoint), so settings are shown but cannot be changed from Home Assistant.

## Installation

### HACS

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=JakeTheRabbit&repository=ha-bluelab-edenic&category=integration)

Or in HACS: **⋮ → Custom repositories**, add `https://github.com/JakeTheRabbit/ha-bluelab-edenic` as an **Integration**, download **Bluelab Edenic**, then restart Home Assistant.

### Manual

Copy `custom_components/bluelab_edenic` from the [latest release](https://github.com/JakeTheRabbit/ha-bluelab-edenic/releases) into `/config/custom_components/` and restart Home Assistant.

## Configuration

1. In the Edenic app or [app.edenic.io](https://app.edenic.io), open your account avatar → **Account settings → API Keys**, create a key and copy the **Organization ID** and **API key** (`ed_...`). Keys expire after a year; Home Assistant will ask for a new one when that happens.
2. In Home Assistant go to **Settings → Devices & services → Add integration → Bluelab Edenic** and paste both values.
3. Open each device page and set its target ranges.

### Options

| Option | Default | Notes |
|---|---|---|
| Polling interval | 70 s | Edenic allows one reading per minute per device; the minimum is 65 s. |
| Offline after | 15 min | The *Online* sensor turns off when the newest reading is older than this. |
| Include empty devices | Off | Show devices on the account that have never reported data. |

## Rate limits

Edenic allows one telemetry call per minute per device. The integration tracks this per device, so polling, history requests and imports never collide; a history import simply takes about three minutes per 500 hours imported. If other tools poll the same devices, raise the polling interval.

## Troubleshooting

- **Entities unavailable:** check the *Online* sensor and the device in the Edenic app. The integration reports what the cloud has; a device that is offline in Edenic is offline here.
- **Card not in the picker:** hard-refresh the browser after installing or updating.
- **Bug reports:** download diagnostics from the integration page and attach them to an [issue](https://github.com/JakeTheRabbit/ha-bluelab-edenic/issues).

## License

MIT, see [LICENSE](LICENSE). Not affiliated with or endorsed by Bluelab.
