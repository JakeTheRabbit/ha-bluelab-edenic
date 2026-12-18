"""Integration tests that run the component inside Home Assistant."""

from __future__ import annotations

import time

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from homeassistant.components.device_automation import DeviceAutomationType
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC

from custom_components.bluelab_edenic.const import DOMAIN, EVENT_DEVICE_TRIGGER
from custom_components.bluelab_edenic.coordinator import find_device

pytest.importorskip("pytest_homeassistant_custom_component")

API = "https://api.edenic.io/api/v1"
ORG = "11111111-2222-3333-4444-555555555555"
DEV = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def _device() -> dict:
    return {
        "id": DEV,
        "name": f"{ORG}__aabbccddeeff",
        "label": "Bluelab Guardian F2",
        "organisationId": ORG,
        "deleted": False,
        "additionalInfo": {"model": "model", "deviceSubType": "Guardian Wi-Fi"},
    }


def _telemetry(ph: str = "6.15") -> dict:
    ts = int(time.time() * 1000)
    return {
        "ph": [{"ts": ts, "value": ph}],
        "temperature": [{"ts": ts, "value": "20.15"}],
        "electrical_conductivity": [{"ts": ts, "value": "1.85"}],
        "current_sw_version": [{"ts": ts, "value": "1.0.18"}],
    }


ATTRIBUTES = [
    {"key": "alarm.ph_high_alarm", "value": False, "lastUpdateTs": 1},
    {"key": "alarm.calibration_required", "value": False, "lastUpdateTs": 1},
    {"key": "setting.device_mode", "value": {"value": "MONITOR"}, "lastUpdateTs": 1},
    {"key": "setting.ph_high_alarm", "value": {"value": 7.0}, "lastUpdateTs": 1},
    {"key": "setting.alarms", "value": {"value": True}, "lastUpdateTs": 1},
]


@pytest.fixture(autouse=True)
def _setup(recorder_mock, enable_custom_integrations):
    """Start the recorder before Home Assistant and allow custom integrations."""


@pytest.fixture
async def entry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> MockConfigEntry:
    """Set up the integration against a mocked Edenic API."""
    aioclient_mock.get(f"{API}/device/{ORG}", json=[_device()])
    aioclient_mock.get(f"{API}/telemetry/{DEV}", json=_telemetry())
    aioclient_mock.get(f"{API}/device-attribute/{DEV}", json=ATTRIBUTES)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Bluelab Edenic",
        unique_id=ORG,
        data={"organization_id": ORG, "api_key": "ed_test"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    entry.runtime_data.client.limiter._window = 0
    return entry


async def test_entities_and_device(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Measurements, derived states and the device are created with friendly names."""
    ph = hass.states.get("sensor.bluelab_guardian_f2_ph")
    assert ph is not None and ph.state == "6.15"
    assert hass.states.get("sensor.bluelab_guardian_f2_ec").state == "1.85"
    status = hass.states.get("sensor.bluelab_guardian_f2_ph_status")
    assert status.state == "ok"
    assert status.attributes["target_low"] == 5.5
    assert hass.states.get("sensor.bluelab_guardian_f2_ph_probe").state == "ok"
    assert hass.states.get("sensor.bluelab_guardian_f2_mode").state == "monitor"
    assert hass.states.get("binary_sensor.bluelab_guardian_f2_online").state == "on"
    assert hass.states.get("binary_sensor.bluelab_guardian_f2_needs_attention").state == "off"
    assert hass.states.get("number.bluelab_guardian_f2_ph_target_high").state == "6.5"

    device = find_device(dr.async_get(hass), DEV, entry.entry_id)
    assert device.name == "Bluelab Guardian F2"
    assert device.model == "Guardian Wi-Fi"
    assert device.sw_version == "1.0.18"
    assert (CONNECTION_NETWORK_MAC, "aa:bb:cc:dd:ee:ff") in device.connections


async def test_target_change_fires_trigger(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Lowering the high target below the reading flags it and fires a device trigger."""
    events = async_capture_events(hass, EVENT_DEVICE_TRIGGER)
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.bluelab_guardian_f2_ph_target_high", "value": 6.0},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.bluelab_guardian_f2_ph_status").state == "high"
    attention = hass.states.get("binary_sensor.bluelab_guardian_f2_needs_attention")
    assert attention.state == "on"
    assert attention.attributes["reasons"] == ["ph_high"]
    assert [e.data["type"] for e in events] == ["ph_out_of_range"]
    assert events[0].data["direction"] == "high"


async def test_invalid_target_rejected(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The low target cannot be set above the high target."""
    with pytest.raises(Exception, match="low target"):
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": "number.bluelab_guardian_f2_ph_target_low", "value": 9.0},
            blocking=True,
        )


async def test_device_triggers_listed(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The device offers range, alarm and connectivity triggers."""
    from homeassistant.components.device_automation import async_get_device_automations

    device = find_device(dr.async_get(hass), DEV, entry.entry_id)
    triggers = await async_get_device_automations(
        hass, DeviceAutomationType.TRIGGER, [device.id]
    )
    types = {t["type"] for t in triggers[device.id] if t.get("domain") == DOMAIN}
    assert {"ph_out_of_range", "alarm_raised", "offline"} <= types


async def test_get_history_action(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    """get_history returns parsed points for the requested measurements."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(
        f"{API}/telemetry/{DEV}",
        json={"ph": [{"ts": 1797515109000, "value": "6.13"}, {"ts": 1797518709000, "value": "bad"}]},
    )
    device = find_device(dr.async_get(hass), DEV, entry.entry_id)
    response = await hass.services.async_call(
        DOMAIN,
        "get_history",
        {"device_id": device.id, "measurements": ["ph"]},
        blocking=True,
        return_response=True,
    )
    assert response["aggregation"] == "avg"
    assert response["interval_seconds"] >= 60
    assert len(response["ph"]) == 1
    assert response["ph"][0]["value"] == 6.13


async def test_card_registered(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The bundled card is added to the frontend's extra modules."""
    from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL

    urls = hass.data[DATA_EXTRA_MODULE_URL].urls
    assert any("bluelab-edenic-card.js" in url for url in urls)


async def test_diagnostics_redacted(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Diagnostics hide credentials and include local targets."""
    from custom_components.bluelab_edenic.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["config_entry"]["data"]["api_key"] == "**REDACTED**"
    assert diag["devices"][DEV]["raw_device"]["name"] == "**REDACTED**"
    assert diag["devices"][DEV]["targets"]["ph"] == [5.5, 6.5]


async def test_unload(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The entry unloads cleanly."""
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_import_history_backfills_statistics(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    """import_history writes hourly mean/min/max statistics for hours HA never recorded."""
    from homeassistant.components.recorder.statistics import statistics_during_period
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.components.recorder.common import (
        async_wait_recording_done,
    )

    hour_ms = 3_600_000
    now = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    base = int(now.timestamp() * 1000) - 48 * hour_ms
    points = [{"ts": base + i * hour_ms, "value": str(6.0 + i / 100)} for i in range(3)]
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{API}/telemetry/{DEV}", json={"ph": points})

    device = find_device(dr.async_get(hass), DEV, entry.entry_id)
    await hass.services.async_call(
        DOMAIN, "import_history", {"device_id": device.id, "days": 3}, blocking=True
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    await async_wait_recording_done(hass)

    start = dt_util.utc_from_timestamp(base / 1000)
    stats = await hass.async_add_executor_job(
        statistics_during_period,
        hass,
        start,
        None,
        {"sensor.bluelab_guardian_f2_ph"},
        "hour",
        None,
        {"mean", "min", "max"},
    )
    rows = stats["sensor.bluelab_guardian_f2_ph"]
    assert [round(r["mean"], 2) for r in rows[:3]] == [6.0, 6.01, 6.02]
