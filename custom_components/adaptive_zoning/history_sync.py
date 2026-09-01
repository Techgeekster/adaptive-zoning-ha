"""Rebuild HVAC runtime from climate Recorder history."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util

from .const import DEFAULT_RUNTIME_RETENTION_DAYS
from .chart_periods import transition_bucket_index
from .control.runtime_tracker import (
    RUNTIME_SENSOR_MODES,
    chart_runtime_mode,
    merge_persisted_runtime_state,
)
from .device_registry import (
    zone_hvac_action_unique_id,
    zone_runtime_unique_id,
    zone_status_unique_id,
)
from .flair_bridge import map_climate_hvac_action
from .models.enums import HvacAction, HvacMode

VALID_HISTORY_SYNC_RANGES = ("week", "month", "year", "two_years")

from .models import RuntimeState, ThermostatZone

_MODE_BY_ACTION: dict[HvacAction, str] = {
    HvacAction.HEATING: "heating",
    HvacAction.COOLING: "cooling",
    HvacAction.FAN: "fan",
    HvacAction.IDLE: "idle",
    HvacAction.OFF: "idle",
}


def runtime_mode_from_entity_id(entity_id: str) -> str | None:
    """Return heating/cooling/fan/idle from a runtime sensor entity id."""
    lowered = entity_id.lower()
    for mode in RUNTIME_SENSOR_MODES:
        if f"_runtime_{mode}" in lowered:
            return mode
    return None


def find_zone_for_runtime_entity(
    zones: dict[str, ThermostatZone],
    entity_id: str,
) -> tuple[ThermostatZone, str] | None:
    """Map a runtime sensor entity to its zone and mode."""
    mode = runtime_mode_from_entity_id(entity_id)
    if mode is None:
        return None
    for zone in zones.values():
        unique_id = zone_runtime_unique_id(zone, mode)
        if entity_id == f"sensor.{unique_id}" or unique_id in entity_id:
            return zone, mode
    return None


def zone_hvac_action_entity_id(zone: ThermostatZone) -> str:
    """Entity id for the zone HVAC action sensor."""
    return f"sensor.{zone_hvac_action_unique_id(zone)}"


def zone_status_entity_id(zone: ThermostatZone) -> str:
    """Entity id for the zone status sensor (state = HVAC mode including eco)."""
    return f"sensor.{zone_status_unique_id(zone)}"


def zone_history_entity_ids(zone: ThermostatZone) -> list[str]:
    """Recorder entity ids used to replay one zone's HVAC runtime."""
    ids = [zone_hvac_action_entity_id(zone), zone_status_entity_id(zone)]
    if zone.climate_entity_id:
        ids.append(zone.climate_entity_id)
    return ids


async def async_recorder_earliest_for_entities(
    hass: HomeAssistant,
    entity_ids: list[str],
) -> datetime | None:
    """Return the oldest Recorder row timestamp for any of ``entity_ids``."""
    if not entity_ids:
        return None
    end = dt_util.utcnow()
    start = end - timedelta(days=730)
    earliest: datetime | None = None
    for entity_id in entity_ids:
        states = await async_fetch_action_history(hass, entity_id, start, end)
        for item in states:
            when = _state_timestamp(item)
            if when is None:
                continue
            when = dt_util.as_utc(when)
            if earliest is None or when < earliest:
                earliest = when
    return earliest


async def async_resolve_ha_history_window(
    hass: HomeAssistant,
    zones: dict[str, ThermostatZone],
    *,
    now: datetime | None = None,
) -> tuple[datetime, datetime]:
    """Return [start, end] covering all Recorder history for configured zones."""
    if now is None:
        now = dt_util.now()
    end = dt_util.as_utc(now)
    entity_ids: list[str] = []
    for zone in zones.values():
        entity_ids.extend(zone_history_entity_ids(zone))
    earliest = await async_recorder_earliest_for_entities(hass, entity_ids)
    if earliest is None:
        earliest = end - timedelta(days=DEFAULT_RUNTIME_RETENTION_DAYS)
    return dt_util.as_utc(earliest), end


def prune_history_daily_hours(
    daily_hours: dict[str, dict[str, float]],
    *,
    retention_days: int,
    now: datetime,
    tz_name: str,
) -> dict[str, dict[str, float]]:
    """Drop daily aggregates older than ``retention_days``."""
    if retention_days <= 0:
        return {}
    tz = ZoneInfo(tz_name)
    cutoff = (dt_util.as_local(now).astimezone(tz) - timedelta(days=retention_days)).date()
    cutoff_key = cutoff.isoformat()
    return {
        day: {str(mode): float(hours) for mode, hours in values.items()}
        for day, values in daily_hours.items()
        if day >= cutoff_key
    }


def merge_daily_hours_into_store(
    runtime_state: RuntimeState,
    daily_hours: dict[str, dict[str, float]],
    *,
    retention_days: int,
    tz_name: str,
    now: datetime,
) -> None:
    """Replace synced days in Store and prune to the configured retention window."""
    merged = dict(runtime_state.history_daily_hours)
    for day, values in daily_hours.items():
        merged[str(day)] = {
            str(mode): float(values.get(mode, 0.0)) for mode in RUNTIME_SENSOR_MODES
        }
    runtime_state.history_daily_hours = prune_history_daily_hours(
        merged,
        retention_days=retention_days,
        now=now,
        tz_name=tz_name,
    )


def accrue_live_daily_hours(
    runtime_state: RuntimeState,
    mode: str,
    hours: float,
    moment: datetime,
    *,
    retention_days: int,
    tz_name: str,
) -> None:
    """Increment today's persisted mode hours during live runtime tracking."""
    if hours <= 0 or retention_days <= 0 or mode not in RUNTIME_SENSOR_MODES:
        return
    tz = ZoneInfo(tz_name)
    day_key = dt_util.as_local(moment).astimezone(tz).date().isoformat()
    merged = dict(runtime_state.history_daily_hours)
    day_values = dict(merged.get(day_key, {}))
    day_values[mode] = float(day_values.get(mode, 0.0)) + hours
    merged[day_key] = day_values
    runtime_state.history_daily_hours = prune_history_daily_hours(
        merged,
        retention_days=retention_days,
        now=moment,
        tz_name=tz_name,
    )


def cumulative_mode_hours_from_daily(
    daily_hours: dict[str, dict[str, float]],
    period_start: datetime,
    moment: datetime,
    mode: str,
    tz_name: str,
) -> float:
    """Sum persisted daily mode hours from ``period_start`` through ``moment``."""
    if moment <= period_start:
        return 0.0
    tz = ZoneInfo(tz_name)
    start_day = dt_util.as_local(period_start).astimezone(tz).date()
    end_day = dt_util.as_local(moment).astimezone(tz).date()
    total = 0.0
    day = start_day
    while day <= end_day:
        values = daily_hours.get(day.isoformat()) or {}
        total += float(values.get(mode, 0.0))
        day += timedelta(days=1)
    return max(0.0, total)


def cumulative_mode_hours_hybrid_at_moment(
    points: list[tuple[datetime, str]],
    daily_hours: dict[str, dict[str, float]],
    period_start: datetime,
    moment: datetime,
    mode: str,
    tz_name: str,
) -> float:
    """Return cumulative mode hours at ``moment`` using the chart hybrid path."""
    moment = dt_util.as_utc(moment)
    period_start_utc = dt_util.as_utc(period_start)
    if moment <= period_start_utc:
        return 0.0
    if not points and daily_hours:
        return cumulative_mode_hours_from_daily(
            daily_hours, period_start, moment, mode, tz_name
        )
    tz = ZoneInfo(tz_name)
    timeline_start = points[0][0] if points else None
    timeline_day = (
        dt_util.as_local(timeline_start).astimezone(tz).date()
        if timeline_start is not None
        else None
    )
    pre_timeline_daily = 0.0
    if daily_hours and timeline_day is not None:
        period_day = dt_util.as_local(period_start).astimezone(tz).date()
        if timeline_day > period_day:
            day_before = datetime.combine(
                timeline_day, datetime.min.time(), tzinfo=tz
            ) - timedelta(microseconds=1)
            pre_timeline_daily = cumulative_mode_hours_from_daily(
                daily_hours,
                period_start,
                min(moment, day_before),
                mode,
                tz_name,
            )
    timeline_part = cumulative_mode_hours_to_moment(
        points,
        max(period_start, timeline_start or period_start),
        moment,
        mode,
    )
    return pre_timeline_daily + timeline_part


def runtime_mode_bucket_series_hybrid(
    points: list[tuple[datetime, str]],
    daily_hours: dict[str, dict[str, float]],
    *,
    period_start: datetime,
    buckets: tuple[Any, ...],
    end_attr: str,
    mode: str,
    cap_at: datetime | None = None,
    tz_name: str,
) -> list[float]:
    """Build cumulative runtime buckets from Recorder points and stored daily hours."""
    cap_utc = dt_util.as_utc(cap_at) if cap_at is not None else None
    values: list[float] = []
    for bucket in buckets:
        moment = getattr(bucket, end_attr)
        if moment is None:
            values.append(0.0)
            continue
        moment = dt_util.as_utc(moment)
        if cap_utc is not None:
            moment = min(moment, cap_utc)
        if moment <= dt_util.as_utc(period_start):
            values.append(0.0)
            continue
        values.append(
            cumulative_mode_hours_hybrid_at_moment(
                points,
                daily_hours,
                period_start,
                moment,
                mode,
                tz_name,
            )
        )
    return values


def climate_source_entity_id(zone: ThermostatZone) -> str | None:
    """Prefer linked climate; fall back to the zone HVAC action sensor."""
    if zone.climate_entity_id:
        return zone.climate_entity_id
    return zone_hvac_action_entity_id(zone)


def _is_hvac_action_sensor(entity_id: str | None) -> bool:
    return bool(entity_id and "_hvac_action" in entity_id)


def resolve_sync_window(
    range_id: str,
    now: datetime,
    tz_name: str,
) -> tuple[datetime, datetime]:
    """Return local [start, end] for a history sync range (legacy helper)."""
    if range_id not in VALID_HISTORY_SYNC_RANGES:
        raise ValueError(f"Invalid history sync range: {range_id}")
    tz = ZoneInfo(tz_name)
    end = dt_util.as_local(now).astimezone(tz)
    days = {"week": 7, "month": 30, "year": 365, "two_years": 730}[range_id]
    start = end - timedelta(days=days)
    return start, end


def _action_mode_from_raw(raw: str | None) -> str | None:
    mapped = map_climate_hvac_action(raw)
    if mapped is None:
        return None
    return _MODE_BY_ACTION.get(mapped)


def action_from_live_state(
    hass: HomeAssistant,
    entity_id: str,
) -> str | None:
    """Read the current HVAC action mode from a live entity state."""
    state = hass.states.get(entity_id)
    if state is None or state.state in ("unknown", "unavailable"):
        return None
    mode, _tracked, _sensor = _action_from_history_row(state, entity_id=entity_id)
    return mode


def live_action_mode_for_zone(
    hass: HomeAssistant,
    zone: ThermostatZone,
) -> tuple[str | None, str | None]:
    """Return merged live mode and the entity that most recently changed it."""
    climate_mode: str | None = None
    sensor_mode: str | None = None
    climate_id = zone.climate_entity_id
    sensor_id = zone_hvac_action_entity_id(zone)
    if climate_id:
        climate_mode = action_from_live_state(hass, climate_id)
    sensor_mode = action_from_live_state(hass, sensor_id)
    merged = _resolve_merged_action(sensor_mode or "idle", climate_mode or "idle")
    source_id = sensor_id
    if climate_mode == merged and climate_id:
        source_id = climate_id
    elif climate_mode != merged and sensor_mode == merged:
        source_id = sensor_id
    elif climate_id and climate_mode not in (None, "idle"):
        source_id = climate_id
    return merged, source_id


def merge_action_timelines(
    *timelines: list[tuple[datetime, str]],
) -> list[tuple[datetime, str]]:
    """Merge HVAC action timelines; later timelines override same timestamps."""
    by_time: dict[datetime, str] = {}
    for points in timelines:
        for when, mode in points:
            by_time[when] = mode
    merged = sorted(by_time.items(), key=lambda row: row[0])
    deduped: list[tuple[datetime, str]] = []
    for when, mode in merged:
        if deduped and deduped[-1][1] == mode:
            continue
        deduped.append((when, mode))
    return deduped


def append_live_action_tail(
    hass: HomeAssistant,
    entity_id: str,
    points: list[tuple[datetime, str]],
    end: datetime,
) -> list[tuple[datetime, str]]:
    """Extend a timeline through ``end`` using live entity state when Recorder lags."""
    live_mode = action_from_live_state(hass, entity_id)
    if live_mode is None:
        return points
    end_utc = dt_util.as_utc(end)
    now_utc = dt_util.as_utc(dt_util.now())
    effective_end = min(end_utc, now_utc)
    state = hass.states.get(entity_id)
    extended = list(points)
    if not extended:
        extended.append((effective_end, live_mode))
        return extended
    last_when, last_mode = extended[-1]
    if live_mode == last_mode:
        return extended
    changed = effective_end
    if state is not None and state.last_changed is not None:
        changed = min(dt_util.as_utc(state.last_changed), effective_end)
    if changed <= last_when:
        changed = effective_end
    extended.append((changed, live_mode))
    return extended


def append_live_zone_action_tail(
    hass: HomeAssistant,
    zone: ThermostatZone,
    points: list[tuple[datetime, str]],
    end: datetime,
) -> list[tuple[datetime, str]]:
    """Extend a zone timeline using merged live climate + action sensor state."""
    live_mode = live_chart_mode_for_zone(hass, zone)
    if live_mode is None:
        return points
    end_utc = dt_util.as_utc(end)
    now_utc = dt_util.as_utc(dt_util.now())
    effective_end = min(end_utc, now_utc)
    extended = list(points)
    if not extended:
        extended.append((effective_end, live_mode))
        return extended
    last_when, last_mode = extended[-1]
    if live_mode == last_mode:
        return extended
    changed = effective_end
    for entity_id in zone_history_entity_ids(zone):
        state = hass.states.get(entity_id)
        if state is None or state.last_changed is None:
            continue
        entity_mode = action_from_live_state(hass, entity_id)
        if entity_mode is None:
            continue
        # Status sensor carries HVAC mode (eco), not action — skip for action match.
        if entity_id == zone_status_entity_id(zone):
            continue
        chart_entity = entity_mode
        if zone.hvac_mode == HvacMode.ECO and chart_entity == "fan":
            chart_entity = "eco"
        if chart_entity != live_mode:
            continue
        ts = min(dt_util.as_utc(state.last_changed), effective_end)
        if ts > last_when and ts <= changed:
            changed = ts
    if changed <= last_when:
        changed = effective_end
    extended.append((changed, live_mode))
    return extended


def _row_attributes(item: State | dict[str, Any]) -> dict[str, Any]:
    if isinstance(item, dict):
        return item.get("attributes") or {}
    return item.attributes or {}


def _row_state(item: State | dict[str, Any]) -> str | None:
    if isinstance(item, dict):
        return item.get("state")
    return item.state


def _action_from_history_row(
    item: State | dict[str, Any],
    *,
    entity_id: str | None = None,
    last_hvac_action: str | None = None,
    last_sensor_action: str | None = None,
) -> tuple[str | None, str | None, str | None]:
    """Return (mode, updated_last_hvac_action, updated_last_sensor_action)."""
    attrs = _row_attributes(item)
    state = _row_state(item)
    tracked_action = last_hvac_action
    sensor_action = last_sensor_action
    if _is_hvac_action_sensor(entity_id):
        raw = state
        if raw in (None, "unknown", "unavailable", ""):
            if sensor_action:
                return (
                    _action_mode_from_raw(sensor_action),
                    tracked_action,
                    sensor_action,
                )
            return None, tracked_action, sensor_action
        mode = _action_mode_from_raw(str(raw))
        if mode is not None:
            sensor_action = str(raw).lower()
        return mode, tracked_action, sensor_action
    attr_action = attrs.get("hvac_action")
    if attr_action not in (None, ""):
        tracked_action = str(attr_action)
    raw = tracked_action
    # Climates in fan_only often report idle; treat as fan for runtime charts.
    if (
        str(state or "").strip().lower() in ("fan", "fan_only")
        and str(raw or "").strip().lower() in ("", "idle", "off", "unknown", "unavailable")
    ):
        return "fan", tracked_action or "fan", sensor_action
    if raw in (None, "unknown", "unavailable", ""):
        return None, tracked_action, sensor_action
    return _action_mode_from_raw(str(raw)), tracked_action, sensor_action


def build_zone_mode_change_points(
    states: list[State | dict[str, Any]],
) -> list[tuple[datetime, str]]:
    """Build zone HVAC mode timeline from status sensor history (state = mode)."""
    points: list[tuple[datetime, str]] = []
    for item in states:
        when = _state_timestamp(item)
        if when is None:
            continue
        raw = _row_state(item)
        if raw in (None, "unknown", "unavailable", ""):
            continue
        points.append((when, str(raw).strip().lower()))
    points.sort(key=lambda row: row[0])
    deduped: list[tuple[datetime, str]] = []
    for when, mode in points:
        if deduped and deduped[-1][1] == mode:
            continue
        deduped.append((when, mode))
    return deduped


def overlay_eco_on_action_timeline(
    action_points: list[tuple[datetime, str]],
    zone_mode_points: list[tuple[datetime, str]],
) -> list[tuple[datetime, str]]:
    """Relabel fan segments as eco while the zone HVAC mode was Eco."""
    if not action_points:
        return action_points
    if not zone_mode_points:
        return action_points
    boundaries = sorted(
        {
            dt_util.as_utc(when)
            for when, _mode in action_points + zone_mode_points
        }
    )
    merged: list[tuple[datetime, str]] = []
    for moment in boundaries:
        action = action_at(action_points, moment)
        zone_mode = action_at(zone_mode_points, moment, default="")
        chosen = "eco" if zone_mode == "eco" and action == "fan" else action
        if merged and merged[-1][1] == chosen:
            continue
        merged.append((moment, chosen))
    return merged


def live_chart_mode_for_zone(hass: HomeAssistant, zone: ThermostatZone) -> str | None:
    """Return the live chart mode for a zone (Eco fan → eco)."""
    action_mode, _source = live_action_mode_for_zone(hass, zone)
    if action_mode is None:
        return None
    climate_state = None
    if zone.climate_entity_id:
        state = hass.states.get(zone.climate_entity_id)
        if state is not None and state.state not in ("unknown", "unavailable"):
            climate_state = str(state.state)
            if action_mode == "idle" and climate_state.lower() in ("fan", "fan_only"):
                action_mode = "fan"
    try:
        action = HvacAction(action_mode)
    except ValueError:
        action = HvacAction.IDLE
    return chart_runtime_mode(zone, action=action, climate_state=climate_state)


def _state_timestamp(item: State | dict[str, Any]) -> datetime | None:
    if isinstance(item, dict):
        when = item.get("last_changed") or item.get("last_updated")
        if isinstance(when, str):
            when = dt_util.parse_datetime(when)
    else:
        when = item.last_changed or item.last_updated
    if when is None:
        return None
    return dt_util.as_utc(when)


def build_action_change_points(
    states: list[State | dict[str, Any]],
    *,
    entity_id: str | None = None,
) -> list[tuple[datetime, str]]:
    """Build sorted HVAC action change points from Recorder rows."""
    points: list[tuple[datetime, str]] = []
    last_hvac_action: str | None = None
    last_sensor_action: str | None = None
    for item in states:
        when = _state_timestamp(item)
        if when is None:
            continue
        mode, last_hvac_action, last_sensor_action = _action_from_history_row(
            item,
            entity_id=entity_id,
            last_hvac_action=last_hvac_action,
            last_sensor_action=last_sensor_action,
        )
        if mode is None:
            continue
        points.append((when, mode))
    points.sort(key=lambda row: row[0])
    deduped: list[tuple[datetime, str]] = []
    for when, mode in points:
        if deduped and deduped[-1][1] == mode:
            continue
        deduped.append((when, mode))
    return deduped


def action_at(points: list[tuple[datetime, str]], moment: datetime, default: str = "idle") -> str:
    """Return the active mode at ``moment``."""
    target = dt_util.as_utc(moment)
    chosen = default
    for when, mode in points:
        if when <= target:
            chosen = mode
        else:
            break
    return chosen


def _resolve_merged_action(sensor: str, climate: str) -> str:
    """Merge one zone's sensor + climate actions (independent HVAC systems)."""
    if climate != "idle" and sensor != "idle":
        return climate
    if climate != "idle":
        return climate
    if sensor != "idle":
        return sensor
    return "idle"


def merge_zone_action_timelines(
    sensor_points: list[tuple[datetime, str]],
    climate_points: list[tuple[datetime, str]],
) -> list[tuple[datetime, str]]:
    """Combine this zone's sensor and thermostat histories; non-idle wins."""
    boundaries = sorted(
        {dt_util.as_utc(when) for when, _mode in sensor_points + climate_points}
    )
    if not boundaries:
        return []
    merged: list[tuple[datetime, str]] = []
    for moment in boundaries:
        chosen = _resolve_merged_action(
            action_at(sensor_points, moment),
            action_at(climate_points, moment),
        )
        if merged and merged[-1][1] == chosen:
            continue
        merged.append((moment, chosen))
    return merged


def iter_action_segments(
    points: list[tuple[datetime, str]],
    start: datetime,
    end: datetime,
) -> list[tuple[datetime, datetime, str]]:
    """Split [start, end) into segments with a constant HVAC action."""
    if start >= end:
        return []
    start_utc = dt_util.as_utc(start)
    end_utc = dt_util.as_utc(end)
    boundaries = {start_utc, end_utc}
    for when, _mode in points:
        if start_utc < when < end_utc:
            boundaries.add(when)
    ordered = sorted(boundaries)
    segments: list[tuple[datetime, datetime, str]] = []
    for index in range(len(ordered) - 1):
        seg_start = ordered[index]
        seg_end = ordered[index + 1]
        segments.append((seg_start, seg_end, action_at(points, seg_start)))
    return segments


def mode_hours_between(
    points: list[tuple[datetime, str]],
    start: datetime,
    end: datetime,
    mode: str,
) -> float:
    """Return hours spent in ``mode`` during [start, end)."""
    total = 0.0
    for seg_start, seg_end, action in iter_action_segments(points, start, end):
        if action != mode:
            continue
        total += (seg_end - seg_start).total_seconds() / 3600.0
    return max(0.0, total)


def cumulative_mode_hours_to_moment(
    points: list[tuple[datetime, str]],
    period_start: datetime,
    moment: datetime,
    mode: str,
) -> float:
    """Return cumulative mode hours from ``period_start`` through ``moment``."""
    if moment <= period_start:
        return 0.0
    return mode_hours_between(points, period_start, moment, mode)


def build_chart_mode_transitions(
    points: list[tuple[datetime, str]],
    period_start: datetime,
    period_end: datetime,
    *,
    range_id: str,
    tz_name: str,
    daily_hours: dict[str, dict[str, float]] | None = None,
) -> list[dict[str, Any]]:
    """Return HVAC mode changes within a chart period for marker rendering."""
    start_utc = dt_util.as_utc(period_start)
    end_utc = dt_util.as_utc(period_end)
    stored_daily = daily_hours or {}
    transitions: list[dict[str, Any]] = []
    previous: str | None = None
    for when, mode in points:
        when_utc = dt_util.as_utc(when)
        if when_utc <= start_utc:
            previous = mode
            continue
        if when_utc > end_utc:
            break
        if previous is None or mode != previous:
            transitions.append(
                {
                    "at": when_utc.isoformat(),
                    "mode": mode,
                    "value": cumulative_mode_hours_hybrid_at_moment(
                        points,
                        stored_daily,
                        period_start,
                        when_utc,
                        mode,
                        tz_name,
                    ),
                    "bucket_index": transition_bucket_index(
                        when_utc, period_start, range_id, tz_name
                    ),
                }
            )
        previous = mode
    return transitions


def runtime_mode_bucket_series(
    points: list[tuple[datetime, str]],
    *,
    period_start: datetime,
    buckets: tuple[Any, ...],
    end_attr: str,
    mode: str,
    cap_at: datetime | None = None,
) -> list[float]:
    """Build cumulative in-period hours per chart bucket for one mode."""
    cap_utc = dt_util.as_utc(cap_at) if cap_at is not None else None
    values: list[float] = []
    for bucket in buckets:
        moment = getattr(bucket, end_attr)
        if moment is None:
            values.append(0.0)
            continue
        if cap_utc is not None:
            moment = min(dt_util.as_utc(moment), cap_utc)
        values.append(
            cumulative_mode_hours_to_moment(points, period_start, moment, mode)
        )
    return values


def compute_daily_mode_hours(
    points: list[tuple[datetime, str]],
    start: datetime,
    end: datetime,
    tz_name: str,
) -> dict[str, dict[str, float]]:
    """Aggregate mode hours by local calendar day."""
    tz = ZoneInfo(tz_name)
    daily: dict[str, dict[str, float]] = {}
    local_start = dt_util.as_local(start).astimezone(tz)
    local_end = dt_util.as_local(end).astimezone(tz)
    day = local_start.replace(hour=0, minute=0, second=0, microsecond=0)
    while day < local_end:
        next_day = day + timedelta(days=1)
        key = day.date().isoformat()
        daily[key] = {
            mode: mode_hours_between(points, day, min(next_day, local_end), mode)
            for mode in RUNTIME_SENSOR_MODES
        }
        day = next_day
    return daily


async def async_fetch_action_history(
    hass: HomeAssistant,
    entity_id: str,
    start: datetime,
    end: datetime,
) -> list[State | dict[str, Any]]:
    """Load Recorder rows for a climate or HVAC action entity."""
    from homeassistant.components.recorder import history

    start_utc = dt_util.as_utc(start)
    end_utc = dt_util.as_utc(end)

    def _load() -> list[State | dict[str, Any]]:
        # Attribute-only hvac_action changes are easy to miss in significant_states.
        changes = history.state_changes_during_period(
            hass,
            start_utc,
            end_utc,
            entity_id,
            include_start_time_state=True,
        )
        rows = list((changes or {}).get(entity_id) or [])
        if rows:
            return rows
        result = history.get_significant_states(
            hass,
            start_utc,
            end_utc,
            [entity_id],
            include_start_time_state=True,
            significant_changes_only=False,
        )
        return list((result or {}).get(entity_id) or [])

    return await hass.async_add_executor_job(_load)


async def async_build_action_timeline(
    hass: HomeAssistant,
    entity_id: str,
    start: datetime,
    end: datetime,
) -> list[tuple[datetime, str]]:
    """Fetch Recorder history and convert it to HVAC action change points."""
    states = await async_fetch_action_history(hass, entity_id, start, end)
    return build_action_change_points(states, entity_id=entity_id)


async def async_build_raw_zone_action_timeline(
    hass: HomeAssistant,
    zone: ThermostatZone,
    start: datetime,
    end: datetime,
) -> list[tuple[datetime, str]]:
    """Replay one zone from its action sensor and linked climate entity."""
    sensor_id = zone_hvac_action_entity_id(zone)
    sensor_points = await async_build_action_timeline(hass, sensor_id, start, end)
    climate_points: list[tuple[datetime, str]] = []
    if zone.climate_entity_id:
        climate_points = await async_build_action_timeline(
            hass, zone.climate_entity_id, start, end
        )
    # Each zone uses its own thermostat + action sensor; non-idle wins on merge.
    action_points = merge_zone_action_timelines(sensor_points, climate_points)
    status_states = await async_fetch_action_history(
        hass, zone_status_entity_id(zone), start, end
    )
    mode_points = build_zone_mode_change_points(status_states)
    return overlay_eco_on_action_timeline(action_points, mode_points)


async def async_build_zone_action_timeline(
    hass: HomeAssistant,
    zone: ThermostatZone,
    start: datetime,
    end: datetime,
) -> list[tuple[datetime, str]]:
    """Replay zone runtime from this zone's thermostat and action sensor only."""
    points = await async_build_raw_zone_action_timeline(hass, zone, start, end)
    return append_live_zone_action_tail(hass, zone, points, end)


def apply_daily_hours_to_runtime_state(
    runtime_state: RuntimeState,
    daily_hours: dict[str, dict[str, float]],
) -> None:
    """Merge daily aggregates into Store-backed cumulative counters."""
    totals = {mode: 0.0 for mode in RUNTIME_SENSOR_MODES}
    for day_values in daily_hours.values():
        for mode in RUNTIME_SENSOR_MODES:
            totals[mode] += float(day_values.get(mode, 0.0))
    incoming = RuntimeState(
        runtime_heating_hours=totals["heating"],
        runtime_cooling_hours=totals["cooling"],
        runtime_fan_hours=totals["fan"],
        runtime_eco_hours=totals.get("eco", 0.0),
        runtime_idle_hours=totals["idle"],
    )
    merge_persisted_runtime_state(runtime_state, incoming)


@dataclass(frozen=True)
class HistorySyncProgress:
    """In-memory status for an async history sync job."""

    status: str
    range_id: str | None = None
    progress: int = 0
    message: str = ""
    error: str | None = None
    finished_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "range_id": self.range_id,
            "progress": self.progress,
            "message": self.message,
            "error": self.error,
            "finished_at": self.finished_at,
        }


async def async_sync_zone_history(
    hass: HomeAssistant,
    zone: ThermostatZone,
    *,
    start: datetime,
    end: datetime,
    retention_days: int,
    now: datetime | None = None,
) -> dict[str, dict[str, float]]:
    """Replay climate history for one zone and persist daily aggregates."""
    if now is None:
        now = end
    tz_name = hass.config.time_zone
    points = await async_build_zone_action_timeline(hass, zone, start, end)
    daily_hours = compute_daily_mode_hours(points, start, end, tz_name)
    runtime_state = zone.runtime_state
    runtime_state.history_sync_at = dt_util.utcnow().isoformat()
    span_days = max(1, int((dt_util.as_utc(end) - dt_util.as_utc(start)).total_seconds() // 86400))
    runtime_state.history_sync_range = f"recorder_{span_days}d"
    merge_daily_hours_into_store(
        runtime_state,
        daily_hours,
        retention_days=retention_days,
        tz_name=tz_name,
        now=now,
    )
    apply_daily_hours_to_runtime_state(runtime_state, daily_hours)
    return daily_hours
