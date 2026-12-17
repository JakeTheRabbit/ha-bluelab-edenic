"""Unit tests for Bluelab Edenic API client and payload parser."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import importlib.util
from pathlib import Path
import sys
from typing import Any

import pytest

COMPONENT_DIR = Path(__file__).resolve().parent.parent / "custom_components" / "bluelab_edenic"


def _load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, COMPONENT_DIR / filename)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


models = _load_module("edenic_models", "models.py")
api_mod = _load_module("edenic_api", "api.py")


SAMPLE_GUARDIAN_DEVICE = {
    "id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
    "name": "11111111-2222-3333-4444-555555555555__aabbccddeeff",
    "label": "Bluelab Guardian F2",
    "gateway": False,
    "sortOrder": 0,
    "deviceTypeId": "95749801-31e7-43f5-8a02-1a853ea312c7",
    "organisationId": "11111111-2222-3333-4444-555555555555",
    "deleted": False,
    "additionalInfo": {
        "model": "model",
        "gateway": False,
        "deviceSubType": "Guardian Wi-Fi",
        "deviceIdentifier": "Bluelab Guardian F2",
    },
}

SAMPLE_TELEMETRY = {
    "ph": [{"ts": 1797445436237, "value": "6.15"}],
    "temperature": [{"ts": 1797445436237, "value": "20.15"}],
    "electrical_conductivity": [{"ts": 1797445436237, "value": "1.85"}],
    "current_sw_version": [{"ts": 1797441800942, "value": "1.0.18"}],
}

SAMPLE_ATTRIBUTES = [
    {
        "lastUpdateTs": 1797441803800,
        "key": "setting.ph_high_alarm",
        "value": {"originator": "DEVICE", "status": "SUCCESS", "value": 6.8},
    },
    {
        "lastUpdateTs": 1797441803800,
        "key": "setting.alarms",
        "value": {"originator": "DEVICE", "status": "SUCCESS", "value": True},
    },
    {
        "lastUpdateTs": 1797441801622,
        "key": "setting.device_name",
        "value": {"originator": "DEVICE", "status": "SUCCESS", "value": "Bluelab Guardian F2"},
    },
    {
        "lastUpdateTs": 1797441800694,
        "key": "setting.device_mode",
        "value": {"originator": "DEVICE", "status": "SUCCESS", "value": "MONITOR"},
    },
    {"lastUpdateTs": 1797441800694, "key": "alarm.calibration_required", "value": False},
    {"lastUpdateTs": 1797441800694, "key": "alarm.ph_high_alarm", "value": True},
    {"lastUpdateTs": 1797441800694, "key": "alarm.ec_low_alarm", "value": False},
]


def test_parse_guardian_snapshot() -> None:
    """Verify full Guardian Wi-Fi telemetry and attributes parsing."""
    snap = models.parse_device_snapshot(
        SAMPLE_GUARDIAN_DEVICE,
        SAMPLE_TELEMETRY,
        SAMPLE_ATTRIBUTES,
    )

    assert snap.device_id == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    assert snap.name == "Bluelab Guardian F2"
    assert snap.model == "Guardian Wi-Fi"
    assert snap.sw_version == "1.0.18"
    assert snap.has_data is True

    assert snap.telemetry["ph"] == "6.15"
    assert snap.telemetry["temperature"] == "20.15"
    assert snap.telemetry["electrical_conductivity"] == "1.85"
    assert snap.last_reading == datetime.fromtimestamp(1797445436.237, tz=timezone.utc)

    assert snap.alarms["alarm.calibration_required"] is False
    assert snap.alarms["alarm.ph_high_alarm"] is True
    assert snap.alarms["alarm.ec_low_alarm"] is False

    assert snap.settings["setting.alarms"] is True
    assert snap.settings["setting.device_mode"] == "MONITOR"
    assert snap.settings["setting.ph_high_alarm"] == 6.8


def test_parse_over_range_telemetry() -> None:
    """Verify JSON-encoded probe range status payloads like '{"s":"over_range","v":14.0}'."""
    tel = {
        "ph": [{"ts": 1797445436237, "value": '{"s":"over_range","v":14.0}'}],
        "temperature": [{"ts": 1797445436237, "value": "20.65"}],
    }
    snap = models.parse_device_snapshot(SAMPLE_GUARDIAN_DEVICE, tel, [])
    assert snap.telemetry["ph"] == 14.0
    assert snap.telemetry_status["ph"] == "over_range"
    assert snap.telemetry["temperature"] == "20.65"
    assert "temperature" not in snap.telemetry_status


def test_parse_empty_device() -> None:
    """Verify empty placeholder devices report has_data=False."""
    empty_device = {
        "id": "99999999-8888-7777-6666-555555555555",
        "label": None,
        "deleted": False,
        "additionalInfo": {"gateway": False},
    }
    snap = models.parse_device_snapshot(empty_device, {}, [])
    assert snap.has_data is False
    assert snap.name == "Bluelab 99999999"
    assert snap.model == "Bluelab Edenic Device"
    assert snap.last_reading is None


class _FakeResponse:
    def __init__(self, status: int, payload: Any = None, text_body: str = "") -> None:
        self.status = status
        self._payload = payload
        self._text = text_body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def json(self, content_type=None):
        return self._payload

    async def text(self):
        return self._text


class _FakeSession:
    def __init__(self, response: _FakeResponse) -> None:
        self._response = response
        self.last_url: str | None = None
        self.last_headers: dict[str, str] | None = None

    def get(self, url: str, headers: dict[str, str] | None = None, params=None):
        self.last_url = url
        self.last_headers = headers
        return self._response


def test_api_client_get_devices_filters_deleted() -> None:
    """Verify raw Authorization header (no Bearer) and deleted device filtering."""
    resp = _FakeResponse(
        200,
        payload=[
            SAMPLE_GUARDIAN_DEVICE,
            {"id": "deleted-1", "deleted": True},
        ],
    )
    session = _FakeSession(resp)
    client = api_mod.EdenicApiClient(session, "org-123", "ed_testkey")
    devices = asyncio.run(client.async_get_devices())

    assert len(devices) == 1
    assert devices[0]["id"] == SAMPLE_GUARDIAN_DEVICE["id"]
    assert session.last_url == "https://api.edenic.io/api/v1/device/org-123"
    assert session.last_headers is not None
    assert session.last_headers["Authorization"] == "ed_testkey"


def test_api_client_auth_error() -> None:
    """Verify 401 raises EdenicAuthError."""
    session = _FakeSession(_FakeResponse(401, text_body="Unauthorized"))
    client = api_mod.EdenicApiClient(session, "org-123", "ed_bad")
    with pytest.raises(api_mod.EdenicAuthError):
        asyncio.run(client.async_get_devices())


def test_api_client_rate_limit_error() -> None:
    """Verify 429 raises EdenicRateLimitError."""
    session = _FakeSession(_FakeResponse(429, text_body="Too Many Requests"))
    client = api_mod.EdenicApiClient(session, "org-123", "ed_key")
    with pytest.raises(api_mod.EdenicRateLimitError):
        asyncio.run(client.async_get_telemetry("dev-1"))
