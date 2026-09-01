"""Build chart series payloads from Recorder history."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util

from .chart_periods import ChartBucket, ChartRangeContext, resolve_chart_range
from .const import DEFAULT_RUNTIME_RETENTION_DAYS, INTEGRATION_VERSION
from .history_sync import (
    async_build_zone_action_timeline,
    build_chart_mode_transitions,
    find_zone_for_runtime_entity,
    runtime_mode_bucket_series_hybrid,
)
from .models import ThermostatZone

HVAC_ACTION_VALUES = {
    "idle": 0.0,
    "off": 0.0,
    "heating": 1.0,
    "cooling": 2.0,
    "fan": 3.0,
}


@dataclass(frozen=True)
class ChartEntityRequest:
    """One entity to include in a chart response."""

    entity_id: str
    name: str
    kind: str


def _parse_numeric(state: str | None) -> float | None:
    if state in (None, "unknown", "unavailable", ""):
        return None
    try:
        return float(state)
    except (TypeError, ValueError):
        return None


def _state_timestamp_and_value(
    item: State | dict[str, Any],
) -> tuple[datetime | None, str | None]:
    """Extract timestamp and state string from Recorder history rows."""
    if isinstance(item, dict):
        when = item.get("last_changed") or item.get("last_updated")
        if isinstance(when, str):
            when = dt_util.parse_datetime(when)
        return when, item.get("state")
    when = item.last_changed or item.last_updated
    return when, item.state


def _history_points(
    states: list[State | dict[str, Any]],
    *,
    kind: str,
) -> list[tuple[datetime, float]]:
    points: list[tuple[datetime, float]] = []
    for item in states:
        when, state = _state_timestamp_and_value(item)
        if when is None:
            continue
        when = dt_util.as_utc(when)
        if kind == "runtime":
            value = _parse_numeric(state)
        else:
            value = HVAC_ACTION_VALUES.get(str(state or "").lower())
        if value is None:
            continue
        points.append((when, value))
    points.sort(key=lambda row: row[0])
    return points


def _value_at_or_before(
    points: list[tuple[datetime, float]],
    moment: datetime,
) -> float | None:
    target = dt_util.as_utc(moment)
    chosen: float | None = None
    for when, value in points:
        if when <= target:
            chosen = value
        else:
            break
    return chosen


def _series_for_period(
    points: list[tuple[datetime, float]],
    *,
    period_start: datetime,
    buckets: tuple[ChartBucket, ...],
    end_attr: str,
    kind: str,
    has_history: bool,
) -> list[float]:
    if not has_history:
        return [0.0 for _ in buckets]
    baseline = _value_at_or_before(points, period_start)
    if baseline is None:
        baseline = 0.0
    values: list[float] = []
    for bucket in buckets:
        moment = getattr(bucket, end_attr)
        if moment is None:
            values.append(0.0)
            continue
        current = _value_at_or_before(points, moment)
        if current is None:
            values.append(0.0)
            continue
        if kind == "runtime":
            values.append(max(0.0, current - baseline))
        else:
            values.append(current)
    return values


async def _fetch_history(
    hass: HomeAssistant,
    entity_ids: list[str],
    start: datetime,
    end: datetime,
) -> dict[str, list[State | dict[str, Any]]]:
    if not entity_ids:
        return {}
    from homeassistant.components.recorder import history

    start_utc = dt_util.as_utc(start)
    end_utc = dt_util.as_utc(end)

    def _load() -> dict[str, list[State | dict[str, Any]]]:
        return history.get_significant_states(
            hass,
            start_utc,
            end_utc,
            entity_ids,
            include_start_time_state=True,
            significant_changes_only=False,
        )

    result = await hass.async_add_executor_job(_load)
    return result or {}


async def _runtime_series_for_entity(
    hass: HomeAssistant,
    *,
    item: ChartEntityRequest,
    zone: ThermostatZone,
    mode: str,
    context: ChartRangeContext,
    fetch_start: datetime,
    fetch_end: datetime,
    timeline_cache: dict[str, list[tuple[datetime, str]]],
    tz_name: str,
) -> dict[str, Any]:
    """Build runtime chart buckets from thermostat HVAC action history."""
    cache_key = zone.zone_id
    points = timeline_cache.get(cache_key, [])
    daily_hours = zone.runtime_state.history_daily_hours

    primary = runtime_mode_bucket_series_hybrid(
        points,
        daily_hours,
        period_start=context.primary.start,
        buckets=context.buckets,
        end_attr="primary_end",
        mode=mode,
        cap_at=context.primary.end,
        tz_name=tz_name,
    )
    compare: list[float] = []
    if context.compare is not None:
        compare = runtime_mode_bucket_series_hybrid(
            points,
            daily_hours,
            period_start=context.compare.start,
            buckets=context.buckets,
            end_attr="compare_end",
            mode=mode,
            cap_at=context.compare.end,
            tz_name=tz_name,
        )
    return {
        "entity_id": item.entity_id,
        "name": item.name,
        "kind": item.kind,
        "unit": "h",
        "primary": primary,
        "compare": compare,
    }


async def async_build_chart_series(
    hass: HomeAssistant,
    *,
    entities: list[ChartEntityRequest],
    range_id: str,
    compare_mode: str,
    now: datetime | None = None,
    zones: dict[str, ThermostatZone] | None = None,
    runtime_retention_days: int | None = None,
) -> dict[str, Any]:
    """Return aligned primary/compare chart series for the requested entities."""
    if now is None:
        now = dt_util.now()
    tz_name = hass.config.time_zone
    retention_days = runtime_retention_days or DEFAULT_RUNTIME_RETENTION_DAYS
    context = resolve_chart_range(range_id, compare_mode, now, tz_name)

    fetch_start = context.primary.start
    fetch_end = context.primary.end
    if context.compare is not None:
        fetch_start = min(fetch_start, context.compare.start)
        fetch_end = max(fetch_end, context.compare.end)

    history_cap_start = dt_util.as_utc(now) - timedelta(days=max(1, retention_days))
    fetch_start = max(dt_util.as_utc(fetch_start), history_cap_start)

    state_entities = [item for item in entities if item.kind != "runtime"]
    runtime_entities = [item for item in entities if item.kind == "runtime"]

    history_map: dict[str, list[State | dict[str, Any]]] = {}
    if state_entities:
        history_map = await _fetch_history(
            hass,
            [item.entity_id for item in state_entities],
            fetch_start,
            fetch_end,
        )

    zone_map = zones or {}

    timeline_cache: dict[str, list[tuple[datetime, str]]] = {}
    for zone_id, zone in zone_map.items():
        timeline_cache[zone_id] = await async_build_zone_action_timeline(
            hass, zone, fetch_start, fetch_end
        )
    series_payload: list[dict[str, Any]] = []

    for item in state_entities:
        states = history_map.get(item.entity_id) or []
        points = _history_points(states, kind=item.kind)
        primary_has = any(
            dt_util.as_utc(when) >= dt_util.as_utc(context.primary.start)
            and dt_util.as_utc(when) <= dt_util.as_utc(context.primary.end)
            for when, _value in points
        ) or bool(points)
        compare_has = False
        if context.compare is not None:
            compare_has = any(
                dt_util.as_utc(when) >= dt_util.as_utc(context.compare.start)
                and dt_util.as_utc(when) <= dt_util.as_utc(context.compare.end)
                for when, _value in points
            )

        primary = _series_for_period(
            points,
            period_start=context.primary.start,
            buckets=context.buckets,
            end_attr="primary_end",
            kind=item.kind,
            has_history=primary_has,
        )
        compare = (
            _series_for_period(
                points,
                period_start=context.compare.start,
                buckets=context.buckets,
                end_attr="compare_end",
                kind=item.kind,
                has_history=compare_has,
            )
            if context.compare is not None
            else []
        )
        series_payload.append(
            {
                "entity_id": item.entity_id,
                "name": item.name,
                "kind": item.kind,
                "unit": "",
                "primary": primary,
                "compare": compare,
            }
        )

    for item in runtime_entities:
        resolved = find_zone_for_runtime_entity(zone_map, item.entity_id)
        if resolved is None:
            series_payload.append(
                {
                    "entity_id": item.entity_id,
                    "name": item.name,
                    "kind": item.kind,
                    "unit": "h",
                    "primary": [0.0] * len(context.buckets),
                    "compare": (
                        [0.0] * len(context.buckets)
                        if context.compare is not None
                        else []
                    ),
                }
            )
            continue
        zone, mode = resolved
        series_payload.append(
            await _runtime_series_for_entity(
                hass,
                item=item,
                zone=zone,
                mode=mode,
                context=context,
                fetch_start=fetch_start,
                fetch_end=fetch_end,
                timeline_cache=timeline_cache,
                tz_name=tz_name,
            )
        )

    mode_transitions: dict[str, list[dict[str, Any]]] = {}
    zone_timeline: list[tuple[datetime, str]] | None = None
    zone_daily_hours: dict[str, dict[str, float]] = {}
    if runtime_entities and zone_map:
        resolved_zone = find_zone_for_runtime_entity(
            zone_map, runtime_entities[0].entity_id
        )
        if resolved_zone is not None:
            zone, _mode = resolved_zone
            zone_timeline = timeline_cache.get(zone.zone_id, [])
            zone_daily_hours = zone.runtime_state.history_daily_hours
    if zone_timeline:
        mode_transitions["primary"] = build_chart_mode_transitions(
            zone_timeline,
            context.primary.start,
            context.primary.end,
            range_id=context.range_id,
            tz_name=tz_name,
            daily_hours=zone_daily_hours,
        )
        if context.compare is not None:
            mode_transitions["compare"] = build_chart_mode_transitions(
                zone_timeline,
                context.compare.start,
                context.compare.end,
                range_id=context.range_id,
                tz_name=tz_name,
                daily_hours=zone_daily_hours,
            )

    return {
        "range": context.range_id,
        "compare": context.compare_mode,
        "primary_label": context.primary.label,
        "compare_label": context.compare.label if context.compare else None,
        "primary_period": {
            "start": dt_util.as_utc(context.primary.start).isoformat(),
            "end": dt_util.as_utc(context.primary.end).isoformat(),
        },
        "compare_period": (
            {
                "start": dt_util.as_utc(context.compare.start).isoformat(),
                "end": dt_util.as_utc(context.compare.end).isoformat(),
            }
            if context.compare is not None
            else None
        ),
        "bucket_labels": [bucket.label for bucket in context.buckets],
        "primary_active_buckets": context.primary_active_buckets,
        "chart_engine": INTEGRATION_VERSION,
        "runtime_retention_days": retention_days,
        "mode_transitions": mode_transitions,
        "series": series_payload,
    }
