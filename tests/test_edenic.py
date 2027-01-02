"""Unit tests for Bluelab Edenic integration."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import re
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPONENT_DIR = REPO_ROOT / "custom_components" / "bluelab_edenic"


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
    assert isinstance(snap.last_reading, datetime)
    assert snap.last_reading.tzinfo is not None
    assert snap.last_reading == datetime.fromtimestamp(1797445436.237, tz=timezone.utc)

    assert snap.alarms["alarm.calibration_required"] is False
    assert snap.alarms["alarm.ph_high_alarm"] is True
    assert snap.alarms["alarm.ec_low_alarm"] is False

    assert snap.settings["setting.alarms"] is True
    assert snap.settings["setting.device_mode"] == "MONITOR"
    assert snap.settings["setting.ph_high_alarm"] == 6.8


def test_parse_alarm_attribute_variants() -> None:
    """Verify wrapped dicts and string booleans in alarm attributes parse accurately."""
    attrs = [
        {
            "key": "alarm.wrapped_false",
            "value": {"originator": "DEVICE", "status": "SUCCESS", "value": False},
        },
        {
            "key": "alarm.wrapped_true",
            "value": {"originator": "DEVICE", "status": "SUCCESS", "value": True},
        },
        {
            "key": "alarm.wrapped_str_false",
            "value": {"value": "false"},
        },
        {
            "key": "alarm.wrapped_str_true",
            "value": {"value": "true"},
        },
        {"key": "alarm.str_false", "value": "false"},
        {"key": "alarm.str_false_upper", "value": "FALSE"},
        {"key": "alarm.str_zero", "value": "0"},
        {"key": "alarm.str_true", "value": "true"},
        {"key": "alarm.str_one", "value": "1"},
        {"key": "alarm.json_wrapped_false", "value": '{"value": false}'},
        {"key": "alarm.none_val", "value": None},
        {"key": "alarm.int_zero", "value": 0},
        {"key": "alarm.int_one", "value": 1},
    ]
    snap = models.parse_device_snapshot(SAMPLE_GUARDIAN_DEVICE, {}, attrs)

    assert snap.alarms["alarm.wrapped_false"] is False
    assert snap.alarms["alarm.wrapped_true"] is True
    assert snap.alarms["alarm.wrapped_str_false"] is False
    assert snap.alarms["alarm.wrapped_str_true"] is True
    assert snap.alarms["alarm.str_false"] is False
    assert snap.alarms["alarm.str_false_upper"] is False
    assert snap.alarms["alarm.str_zero"] is False
    assert snap.alarms["alarm.str_true"] is True
    assert snap.alarms["alarm.str_one"] is True
    assert snap.alarms["alarm.json_wrapped_false"] is False
    assert snap.alarms["alarm.none_val"] is False
    assert snap.alarms["alarm.int_zero"] is False
    assert snap.alarms["alarm.int_one"] is True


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
    def __init__(
        self,
        status: int,
        payload: Any = None,
        text_body: str = "",
        json_error: Exception | None = None,
    ) -> None:
        self.status = status
        self._payload = payload
        self._text = text_body
        self._json_error = json_error

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def json(self, content_type=None):
        if self._json_error is not None:
            raise self._json_error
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


def test_api_client_invalid_json_raises_api_error() -> None:
    """Verify invalid JSON response is wrapped as EdenicApiError."""
    bad_json = json.JSONDecodeError("Expecting value", "<html>oops</html>", 0)
    session = _FakeSession(_FakeResponse(200, json_error=bad_json))
    client = api_mod.EdenicApiClient(session, "org-123", "ed_key")
    with pytest.raises(api_mod.EdenicApiError, match="Invalid JSON response"):
        asyncio.run(client.async_get_devices())


def test_parse_mac_and_model_id() -> None:
    """MAC comes from the device name suffix; a placeholder model is ignored."""
    snap = models.parse_device_snapshot(SAMPLE_GUARDIAN_DEVICE, SAMPLE_TELEMETRY, SAMPLE_ATTRIBUTES)
    assert snap.mac == "aa:bb:cc:dd:ee:ff"
    assert snap.model_id is None
    device = {**SAMPLE_GUARDIAN_DEVICE, "name": "no-mac", "additionalInfo": {"model": "P-000020-X"}}
    snap = models.parse_device_snapshot(device, SAMPLE_TELEMETRY, [])
    assert snap.mac is None
    assert snap.model_id == "P-000020-X"


def test_parse_runtime() -> None:
    """Runtime payloads become seconds, event counts and the last ON time."""
    payload = [
        {
            "metadata": {"eventName": "ph_dosing_active", "totalRuntime": "00:39:59", "totalEvents": 4},
            "events": [
                {"state": "ON", "time": "2026-02-25T22:15:33.919"},
                {"state": "OFF", "time": "2026-02-25T22:16:33.919"},
                {"state": "ON", "time": "2026-02-25T23:00:00.000"},
            ],
        },
        {"metadata": {}},
    ]
    result = models.parse_runtime(payload)
    assert list(result) == ["ph_dosing_active"]
    assert result["ph_dosing_active"]["seconds"] == 39 * 60 + 59
    assert result["ph_dosing_active"]["events"] == 4
    assert result["ph_dosing_active"]["last_on"] == datetime(2026, 2, 25, 23, 0, tzinfo=timezone.utc)


def test_rate_limiter_skips_or_waits() -> None:
    """A second call inside the window is skipped (wait=False) or delayed (wait=True)."""
    now = [1000.0]
    limiter = api_mod._RateLimiter(60, clock=lambda: now[0])

    async def run() -> None:
        await limiter.acquire(("dev", "telemetry"), False)
        with pytest.raises(api_mod.EdenicThrottledError):
            await limiter.acquire(("dev", "telemetry"), False)
        # Other devices and endpoints have their own slot.
        await limiter.acquire(("dev2", "telemetry"), False)
        await limiter.acquire(("dev", "automation"), False)
        now[0] += 61
        await limiter.acquire(("dev", "telemetry"), False)

    asyncio.run(run())
    assert limiter.wait_time(("dev", "telemetry")) == 60


def test_api_client_unsupported_endpoint() -> None:
    """A 400 from an endpoint the device does not support raises EdenicUnsupportedError."""
    session = _FakeSession(_FakeResponse(400, text_body="Bad Request"))
    client = api_mod.EdenicApiClient(session, "org-123", "ed_key")
    with pytest.raises(api_mod.EdenicUnsupportedError):
        asyncio.run(client.async_get_runtime("dev-1", 0, 1))


def test_config_flow_masks_api_key_as_password(monkeypatch: pytest.MonkeyPatch) -> None:
    """Initial setup and re-auth forms must use a password TextSelector for the API key."""
    selector = pytest.importorskip("homeassistant.helpers.selector")
    from custom_components.bluelab_edenic.config_flow import BluelabEdenicConfigFlow
    from custom_components.bluelab_edenic.const import CONF_API_KEY, CONF_ORG_ID

    flow = BluelabEdenicConfigFlow()
    monkeypatch.setattr(flow, "_get_reauth_entry", lambda: object())

    loop = asyncio.new_event_loop()
    try:
        user_result = loop.run_until_complete(flow.async_step_user())
        reauth_result = loop.run_until_complete(flow.async_step_reauth_confirm())
    finally:
        loop.close()

    for result in (user_result, reauth_result):
        assert result["type"] == "form"
        schema = result["data_schema"].schema
        api_key_validator = next(
            validator
            for key, validator in schema.items()
            if getattr(key, "schema", key) == CONF_API_KEY
        )
        assert isinstance(api_key_validator, selector.TextSelector)
        assert api_key_validator.config["type"] == selector.TextSelectorType.PASSWORD

    validated_user = user_result["data_schema"](
        {CONF_ORG_ID: "org-123", CONF_API_KEY: "ed_secret"}
    )
    assert validated_user[CONF_API_KEY] == "ed_secret"

    validated_reauth = reauth_result["data_schema"]({CONF_API_KEY: "ed_new_secret"})
    assert validated_reauth[CONF_API_KEY] == "ed_new_secret"


def test_card_version_matches_manifest() -> None:
    """Bundled card version constant stays in sync with manifest.json."""
    manifest_version = json.loads((COMPONENT_DIR / "manifest.json").read_text("utf-8"))["version"]
    card_source = (COMPONENT_DIR / "frontend" / "bluelab-edenic-card.js").read_text("utf-8")
    match = re.search(r'const\s+CARD_VERSION\s*=\s*"([^"]+)"', card_source)
    assert match is not None
    assert match.group(1) == manifest_version


def test_config_flow_does_not_log_org_id(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Setup info log must not include the full organization ID or API key."""
    pytest.importorskip("homeassistant.helpers.selector")
    from custom_components.bluelab_edenic import config_flow
    from custom_components.bluelab_edenic.const import CONF_API_KEY, CONF_ORG_ID

    org_id = "11111111-2222-3333-4444-555555555555"
    api_key = "ed_super_secret_key"

    class _FakeClient:
        def __init__(self, session, oid, key) -> None:
            pass

        async def async_validate_credentials(self) -> list[dict[str, Any]]:
            return [{"id": "dev-1"}]

    flow = config_flow.BluelabEdenicConfigFlow()
    flow.hass = object()

    async def _noop_unique_id(uid: str) -> None:
        return None

    monkeypatch.setattr(flow, "async_set_unique_id", _noop_unique_id)
    monkeypatch.setattr(flow, "_abort_if_unique_id_configured", lambda: None)
    monkeypatch.setattr(config_flow, "async_get_clientsession", lambda hass: object())
    monkeypatch.setattr(config_flow, "EdenicApiClient", _FakeClient)

    loop = asyncio.new_event_loop()
    try:
        with caplog.at_level("INFO", logger=config_flow.__name__):
            result = loop.run_until_complete(
                flow.async_step_user({CONF_ORG_ID: org_id, CONF_API_KEY: api_key})
            )
    finally:
        loop.close()

    assert result["type"] == "create_entry"
    assert org_id not in caplog.text
    assert api_key not in caplog.text
    assert "1 device(s)" in caplog.text
