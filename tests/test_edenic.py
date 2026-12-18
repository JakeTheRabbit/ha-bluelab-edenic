"""Unit tests for Bluelab Edenic integration."""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys
import types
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


def _extract_static_description_calls(filename: str, cls_name: str) -> list[dict[str, str]]:
    """Parse static entity description constructor calls via AST."""
    tree = ast.parse((COMPONENT_DIR / filename).read_text(encoding="utf-8"))
    found: list[dict[str, str]] = []
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            value = node.value
            if value is None:
                continue
            for sub in ast.walk(value):
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Name)
                    and sub.func.id == cls_name
                ):
                    kwargs: dict[str, str] = {}
                    for kw in sub.keywords:
                        if kw.arg is None:
                            continue
                        if isinstance(kw.value, ast.Constant):
                            kwargs[kw.arg] = str(kw.value.value)
                        else:
                            kwargs[kw.arg] = ast.unparse(kw.value)
                    found.append(kwargs)
    return found


def test_translations_and_entity_descriptions_aligned() -> None:
    """Verify strings.json and en.json match and cover all static translation keys."""
    strings_text = (COMPONENT_DIR / "strings.json").read_text(encoding="utf-8")
    en_text = (COMPONENT_DIR / "translations" / "en.json").read_text(encoding="utf-8")
    assert strings_text == en_text

    strings = json.loads(strings_text)
    sensor_translations = strings["entity"]["sensor"]
    binary_translations = strings["entity"]["binary_sensor"]

    ec_keys = {
        "electrical_conductivity",
        "setting_ec_high_alarm",
        "setting_ec_low_alarm",
        "setting_ec_setpoint",
    }
    sensor_descs = _extract_static_description_calls("sensor.py", "EdenicSensorDescription")
    assert len(sensor_descs) == 18
    for desc in sensor_descs:
        assert "name" not in desc, f"Hardcoded name in sensor {desc.get('key')}"
        tkey = desc.get("translation_key")
        assert tkey and tkey in sensor_translations
        if desc["key"] in ec_keys:
            assert desc.get("device_class") == "SensorDeviceClass.CONDUCTIVITY"
            assert desc.get("native_unit_of_measurement") == "UnitOfConductivity.MILLISIEMENS_PER_CM"

    binary_descs = _extract_static_description_calls(
        "binary_sensor.py", "EdenicBinarySensorDescription"
    )
    assert len(binary_descs) == 18
    for desc in binary_descs:
        assert "name" not in desc, f"Hardcoded name in binary_sensor {desc.get('key')}"
        tkey = desc.get("translation_key")
        assert tkey and tkey in binary_translations


def test_metadata_files() -> None:
    """Verify manifest.json and hacs.json metadata."""
    manifest = json.loads((COMPONENT_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["integration_type"] == "hub"
    assert manifest["version"] == "1.1.0"

    hacs = json.loads((REPO_ROOT / "hacs.json").read_text(encoding="utf-8"))
    assert "render_readme" not in hacs
    assert hacs["homeassistant"] == "2024.12.0"


def _install_ha_stubs(monkeypatch: pytest.MonkeyPatch):
    """Install lightweight Home Assistant module stubs for coordinator/diagnostics tests."""
    ha = types.ModuleType("homeassistant")
    ha_const = types.ModuleType("homeassistant.const")
    ha_core = types.ModuleType("homeassistant.core")
    ha_ce = types.ModuleType("homeassistant.config_entries")
    ha_exc = types.ModuleType("homeassistant.exceptions")
    ha_helpers = types.ModuleType("homeassistant.helpers")
    ha_uc = types.ModuleType("homeassistant.helpers.update_coordinator")
    ha_aio = types.ModuleType("homeassistant.helpers.aiohttp_client")
    ha_comp = types.ModuleType("homeassistant.components")
    ha_diag = types.ModuleType("homeassistant.components.diagnostics")

    class Platform:
        SENSOR = "sensor"
        BINARY_SENSOR = "binary_sensor"

    class ConfigEntry:
        def __class_getitem__(cls, item):
            return cls

    class ConfigEntryAuthFailed(Exception):
        pass

    class UpdateFailed(Exception):
        pass

    class DataUpdateCoordinator:
        def __class_getitem__(cls, item):
            return cls

        def __init__(self, hass, logger, *, config_entry=None, name="", update_interval=None):
            self.hass = hass
            self.logger = logger
            self.config_entry = config_entry
            self.name = name
            self.update_interval = update_interval
            self.data = None

    def async_redact_data(data: Any, to_redact: set[str]) -> Any:
        if isinstance(data, dict):
            return {
                k: "**REDACTED**" if k in to_redact else async_redact_data(v, to_redact)
                for k, v in data.items()
            }
        if isinstance(data, list):
            return [async_redact_data(item, to_redact) for item in data]
        return data

    ha_const.Platform = Platform
    ha_core.HomeAssistant = object
    ha_ce.ConfigEntry = ConfigEntry
    ha_exc.ConfigEntryAuthFailed = ConfigEntryAuthFailed
    ha_uc.DataUpdateCoordinator = DataUpdateCoordinator
    ha_uc.UpdateFailed = UpdateFailed
    ha_aio.async_get_clientsession = lambda hass: None
    ha_diag.async_redact_data = async_redact_data

    for mod_name, mod in {
        "homeassistant": ha,
        "homeassistant.const": ha_const,
        "homeassistant.core": ha_core,
        "homeassistant.config_entries": ha_ce,
        "homeassistant.exceptions": ha_exc,
        "homeassistant.helpers": ha_helpers,
        "homeassistant.helpers.update_coordinator": ha_uc,
        "homeassistant.helpers.aiohttp_client": ha_aio,
        "homeassistant.components": ha_comp,
        "homeassistant.components.diagnostics": ha_diag,
    }.items():
        monkeypatch.setitem(sys.modules, mod_name, mod)

    # Create package wrapper so relative imports inside custom_components.bluelab_edenic work.
    pkg_parent = types.ModuleType("custom_components")
    pkg_parent.__path__ = [str(REPO_ROOT / "custom_components")]
    pkg = types.ModuleType("custom_components.bluelab_edenic")
    pkg.__path__ = [str(COMPONENT_DIR)]
    monkeypatch.setitem(sys.modules, "custom_components", pkg_parent)
    monkeypatch.setitem(sys.modules, "custom_components.bluelab_edenic", pkg)

    for sub in ("const", "models", "api", "coordinator", "__init__", "diagnostics"):
        full = f"custom_components.bluelab_edenic.{sub}" if sub != "__init__" else "custom_components.bluelab_edenic"
        spec = importlib.util.spec_from_file_location(full, COMPONENT_DIR / f"{sub}.py")
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        if sub == "__init__":
            mod.__path__ = [str(COMPONENT_DIR)]
        monkeypatch.setitem(sys.modules, full, mod)
        spec.loader.exec_module(mod)

    return UpdateFailed


def test_coordinator_raises_update_failed_when_all_devices_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify coordinator raises UpdateFailed instead of returning stale data when all devices fail."""
    UpdateFailed = _install_ha_stubs(monkeypatch)
    coord_mod = sys.modules["custom_components.bluelab_edenic.coordinator"]
    api_pkg = sys.modules["custom_components.bluelab_edenic.api"]

    class _FailingClient:
        async def async_get_devices(self):
            return [SAMPLE_GUARDIAN_DEVICE]

        async def async_get_telemetry(self, device_id: str):
            raise api_pkg.EdenicConnectionError("network down")

        async def async_get_device_attributes(self, device_id: str):
            return []

    entry = types.SimpleNamespace(options={})
    coord = coord_mod.EdenicDataUpdateCoordinator(object(), _FailingClient(), entry)
    assert coord.config_entry is entry

    # Even with previous cached data, all devices failing must raise UpdateFailed.
    coord.data = {
        SAMPLE_GUARDIAN_DEVICE["id"]: models.parse_device_snapshot(
            SAMPLE_GUARDIAN_DEVICE, SAMPLE_TELEMETRY, SAMPLE_ATTRIBUTES
        )
    }
    with pytest.raises(UpdateFailed):
        asyncio.run(coord._async_update_data())


def test_diagnostics_redacts_org_id_title_and_raw_device_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify diagnostics redacts API key, org ID, entry title, and raw_device name."""
    _install_ha_stubs(monkeypatch)
    diag_mod = sys.modules["custom_components.bluelab_edenic.diagnostics"]
    models_pkg = sys.modules["custom_components.bluelab_edenic.models"]

    snap = models_pkg.parse_device_snapshot(
        SAMPLE_GUARDIAN_DEVICE, SAMPLE_TELEMETRY, SAMPLE_ATTRIBUTES
    )
    coordinator = types.SimpleNamespace(data={snap.device_id: snap})
    entry = types.SimpleNamespace(
        entry_id="entry-1",
        title="Bluelab Edenic (11111111)",
        data={
            "organization_id": "11111111-2222-3333-4444-555555555555",
            "api_key": "ed_secret_token",
        },
        options={"scan_interval": 70},
        runtime_data=coordinator,
    )

    result = asyncio.run(diag_mod.async_get_config_entry_diagnostics(object(), entry))
    serialized = json.dumps(result)

    assert result["config_entry"]["title"] == "**REDACTED**"
    assert result["config_entry"]["data"]["organization_id"] == "**REDACTED**"
    assert result["config_entry"]["data"]["api_key"] == "**REDACTED**"
    assert result["devices"][snap.device_id]["name"] == "Bluelab Guardian F2"
    assert result["devices"][snap.device_id]["raw_device"]["name"] == "**REDACTED**"
    assert result["devices"][snap.device_id]["raw_device"]["organisationId"] == "**REDACTED**"
    assert "11111111" not in serialized
    assert "aabbccddeeff" not in serialized
    assert "ed_secret_token" not in serialized
