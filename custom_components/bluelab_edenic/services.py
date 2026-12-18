"""Actions (services) for Bluelab Edenic."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
import math
from typing import Any

import voluptuous as vol

from homeassistant.components import persistent_notification
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_import_statistics,
    statistics_during_period,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import ConductivityConverter, TemperatureConverter

from .api import EdenicApiError
from .const import DOMAIN, MEASUREMENTS
from .coordinator import EdenicDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

SERVICE_GET_HISTORY = "get_history"
SERVICE_IMPORT_HISTORY = "import_history"

ATTR_DEVICE_ID = "device_id"
ATTR_START = "start"
ATTR_END = "end"
ATTR_INTERVAL = "interval"
ATTR_AGGREGATION = "aggregation"
ATTR_MEASUREMENTS = "measurements"
ATTR_DAYS = "days"

MAX_POINTS = 500
MIN_INTERVAL_MS = 60_000
HOUR_MS = 3_600_000
AGGREGATIONS = ["avg", "min", "max", "sum", "count", "none"]

GET_HISTORY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): cv.string,
        vol.Optional(ATTR_START): cv.datetime,
        vol.Optional(ATTR_END): cv.datetime,
        vol.Optional(ATTR_INTERVAL): vol.All(vol.Coerce(int), vol.Range(min=1)),
        vol.Optional(ATTR_AGGREGATION, default="avg"): vol.All(
            vol.Lower, vol.In(AGGREGATIONS)
        ),
        vol.Optional(ATTR_MEASUREMENTS, default=list(MEASUREMENTS)): vol.All(
            cv.ensure_list, [vol.In(MEASUREMENTS)]
        ),
    }
)

IMPORT_HISTORY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): cv.string,
        vol.Optional(ATTR_DAYS, default=30): vol.All(vol.Coerce(int), vol.Range(min=1, max=180)),
    }
)

_CONVERTERS = {
    "electrical_conductivity": (ConductivityConverter, "mS/cm"),
    "temperature": (TemperatureConverter, "°C"),
}


def _resolve(hass: HomeAssistant, ha_device_id: str) -> tuple[EdenicDataUpdateCoordinator, str]:
    """Map a Home Assistant device id to its coordinator and Edenic device id."""
    device = dr.async_get(hass).async_get(ha_device_id)
    if device is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="device_not_found"
        )
    edenic_id = next((ident for domain, ident in device.identifiers if domain == DOMAIN), None)
    entry_ids = (
        [device.config_entry_id]
        if getattr(device, "config_entry_id", None)
        else list(device.config_entries)
    )
    for entry_id in entry_ids:
        entry = hass.config_entries.async_get_entry(entry_id)
        if (
            edenic_id is not None
            and entry is not None
            and entry.domain == DOMAIN
            and entry.state is ConfigEntryState.LOADED
        ):
            return entry.runtime_data, edenic_id
    raise ServiceValidationError(translation_domain=DOMAIN, translation_key="device_not_found")


def _to_ms(value: datetime) -> int:
    return int(dt_util.as_utc(value).timestamp() * 1000)


def _floats(points: list[dict[str, Any]]) -> list[tuple[int, float]]:
    """Return (ts_ms, value) pairs, skipping non-numeric values."""
    result: list[tuple[int, float]] = []
    for point in points or []:
        try:
            result.append((int(point["ts"]), float(point["value"])))
        except (KeyError, TypeError, ValueError):
            continue
    return result


async def _async_get_history(call: ServiceCall) -> ServiceResponse:
    """Return Edenic telemetry history for a device."""
    coordinator, edenic_id = _resolve(call.hass, call.data[ATTR_DEVICE_ID])
    end = call.data.get(ATTR_END) or dt_util.utcnow()
    start = call.data.get(ATTR_START) or end - timedelta(hours=24)
    start_ms, end_ms = _to_ms(start), _to_ms(end)
    if start_ms >= end_ms:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="invalid_period")

    smallest = max(MIN_INTERVAL_MS, math.ceil((end_ms - start_ms) / MAX_POINTS))
    interval_ms = max(smallest, call.data.get(ATTR_INTERVAL, 0) * 1000)
    try:
        raw = await coordinator.client.async_get_telemetry_history(
            edenic_id,
            call.data[ATTR_MEASUREMENTS],
            start_ms,
            end_ms,
            interval_ms,
            call.data[ATTR_AGGREGATION].upper(),
        )
    except EdenicApiError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="api_error",
            translation_placeholders={"error": str(err)},
        ) from err

    return {
        "interval_seconds": interval_ms // 1000,
        "aggregation": call.data[ATTR_AGGREGATION],
        **{
            key: [
                {"time": dt_util.utc_from_timestamp(ts / 1000).isoformat(), "value": round(value, 3)}
                for ts, value in _floats(raw.get(key, []))
            ]
            for key in call.data[ATTR_MEASUREMENTS]
        },
    }


async def _async_import_history(call: ServiceCall) -> None:
    """Start a background backfill of long-term statistics."""
    hass = call.hass
    coordinator, edenic_id = _resolve(hass, call.data[ATTR_DEVICE_ID])
    registry = er.async_get(hass)
    entity_ids = {
        key: entity_id
        for key in MEASUREMENTS
        if (entity_id := registry.async_get_entity_id("sensor", DOMAIN, f"{edenic_id}_{key}"))
    }
    if not entity_ids:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_sensors")
    hass.async_create_background_task(
        _async_backfill(hass, coordinator, edenic_id, entity_ids, call.data[ATTR_DAYS]),
        f"{DOMAIN}_import_history_{edenic_id}",
    )


async def _async_backfill(
    hass: HomeAssistant,
    coordinator: EdenicDataUpdateCoordinator,
    edenic_id: str,
    entity_ids: dict[str, str],
    days: int,
) -> None:
    """Fetch hourly mean/min/max from Edenic and import them as statistics.

    Only hours before Home Assistant's own first statistic are imported, so
    nothing recorded locally is overwritten.
    """
    now = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(days=days)
    earliest = await get_instance(hass).async_add_executor_job(
        _earliest_statistics, hass, start, set(entity_ids.values())
    )

    imported = 0
    try:
        buckets: dict[str, dict[int, dict[str, float]]] = {key: {} for key in entity_ids}
        chunk_start = start
        while chunk_start < now:
            chunk_end = min(now, chunk_start + timedelta(hours=MAX_POINTS))
            for agg in ("AVG", "MIN", "MAX"):
                raw = await coordinator.client.async_get_telemetry_history(
                    edenic_id,
                    list(entity_ids),
                    _to_ms(chunk_start),
                    _to_ms(chunk_end),
                    HOUR_MS,
                    agg,
                )
                for key in entity_ids:
                    for ts, value in _floats(raw.get(key, [])):
                        hour_ts = ts - ts % HOUR_MS
                        buckets[key].setdefault(hour_ts, {})[agg] = value
            chunk_start = chunk_end

        for key, entity_id in entity_ids.items():
            state = hass.states.get(entity_id)
            unit = state.attributes.get("unit_of_measurement") if state else None
            converter, source_unit = _CONVERTERS.get(key, (None, None))
            cutoff = earliest.get(entity_id)
            rows: list[StatisticData] = []
            for hour_ts in sorted(buckets[key]):
                values = buckets[key][hour_ts]
                if "AVG" not in values:
                    continue
                hour = dt_util.utc_from_timestamp(hour_ts / 1000)
                if cutoff is not None and hour >= cutoff:
                    continue
                mean = values["AVG"]
                low = values.get("MIN", mean)
                high = values.get("MAX", mean)
                if converter is not None and unit and unit != source_unit:
                    mean, low, high = (
                        converter.convert(v, source_unit, unit) for v in (mean, low, high)
                    )
                rows.append(StatisticData(start=hour, mean=mean, min=low, max=high))
            if not rows:
                continue
            metadata = StatisticMetaData(
                mean_type=StatisticMeanType.ARITHMETIC,
                has_sum=False,
                name=None,
                source="recorder",
                statistic_id=entity_id,
                unit_class=converter.UNIT_CLASS if converter and unit else None,
                unit_of_measurement=unit,
            )
            async_import_statistics(hass, metadata, rows)
            imported += len(rows)
    except EdenicApiError as err:
        _LOGGER.error("History import for %s failed: %s", edenic_id, err)
        persistent_notification.async_create(
            hass,
            f"Importing Bluelab history failed: {err}",
            title="Bluelab Edenic",
            notification_id=f"{DOMAIN}_import_{edenic_id}",
        )
        return

    message = (
        f"Imported {imported} hourly statistics from the last {days} days. "
        "They appear in history graphs and statistics cards."
        if imported
        else f"Nothing to import: Home Assistant already has every hour that Edenic "
        f"holds for the last {days} days."
    )
    persistent_notification.async_create(
        hass,
        message,
        title="Bluelab Edenic",
        notification_id=f"{DOMAIN}_import_{edenic_id}",
    )


def _earliest_statistics(
    hass: HomeAssistant, start: datetime, statistic_ids: set[str]
) -> dict[str, datetime]:
    """Return the start of the first hourly statistic for each id (runs in the recorder)."""
    stats = statistics_during_period(hass, start, None, statistic_ids, "hour", None, {"mean"})
    return {
        statistic_id: dt_util.utc_from_timestamp(rows[0]["start"])
        for statistic_id, rows in stats.items()
        if rows
    }


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register Bluelab Edenic actions."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_HISTORY,
        _async_get_history,
        schema=GET_HISTORY_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_IMPORT_HISTORY,
        _async_import_history,
        schema=IMPORT_HISTORY_SCHEMA,
    )
