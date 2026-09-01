"""Zone HVAC action sync and cumulative runtime hour tracking (FR-004g–h)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant

from ..flair_bridge import sync_zone_hvac_action_from_climate
from ..models import HvacAction, HvacMode, RuntimeState, ThermostatZone

if TYPE_CHECKING:
    from ..coordinator import FlairZoningCoordinator

# Avoid importing thermostat_sync at module load (circular with history_sync).

_RUNTIME_FIELD_BY_ACTION: dict[HvacAction, str] = {
    HvacAction.HEATING: "runtime_heating_hours",
    HvacAction.COOLING: "runtime_cooling_hours",
    HvacAction.FAN: "runtime_fan_hours",
    HvacAction.IDLE: "runtime_idle_hours",
    HvacAction.OFF: "runtime_off_hours",
}

_RUNTIME_FIELD_BY_CHART_MODE: dict[str, str] = {
    "heating": "runtime_heating_hours",
    "cooling": "runtime_cooling_hours",
    "fan": "runtime_fan_hours",
    "eco": "runtime_eco_hours",
    "idle": "runtime_idle_hours",
    "off": "runtime_off_hours",
}

RUNTIME_SENSOR_MODES = ("heating", "cooling", "fan", "eco", "idle")

RUNTIME_HOUR_FIELDS = (
    "runtime_heating_hours",
    "runtime_cooling_hours",
    "runtime_fan_hours",
    "runtime_eco_hours",
    "runtime_idle_hours",
    "runtime_off_hours",
)


def merge_persisted_runtime_state(
    store: RuntimeState,
    incoming: RuntimeState,
) -> None:
    """Keep the highest accumulated runtime counters when reconciling sources."""
    for field in RUNTIME_HOUR_FIELDS:
        store_val = float(getattr(store, field, 0.0))
        incoming_val = float(getattr(incoming, field, 0.0))
        setattr(store, field, max(store_val, incoming_val))
    if store.hvac_action_tracked_at is None and incoming.hvac_action_tracked_at:
        store.hvac_action_tracked_at = incoming.hvac_action_tracked_at


def runtime_hours_field_for_action(action: HvacAction) -> str:
    """Return the Store-backed hours field for an HVAC action."""
    return _RUNTIME_FIELD_BY_ACTION.get(action, "runtime_idle_hours")


def runtime_hours_field_for_chart_mode(mode: str) -> str:
    """Return the Store-backed hours field for a chart runtime mode."""
    return _RUNTIME_FIELD_BY_CHART_MODE.get(
        str(mode).lower(), "runtime_idle_hours"
    )


def _climate_state_is_fan(raw: str | None) -> bool:
    return str(raw or "").strip().lower() in ("fan", "fan_only")


def chart_runtime_mode(
    zone: ThermostatZone,
    *,
    action: HvacAction | None = None,
    climate_state: str | None = None,
) -> str:
    """Map observed action (+ Eco zone mode) to a chart runtime series key.

    Fan recirculation while the zone HVAC mode is Eco counts as ``eco`` so
    charts show Eco separately from explicit Fan mode. Compressor escalate
    during Eco still counts as heating/cooling.
    """
    observed = action if action is not None else zone.runtime_state.hvac_action
    mode = str(observed).lower()
    if mode == "off":
        mode = "idle"
    if zone.hvac_mode == HvacMode.ECO:
        if mode == "fan":
            return "eco"
        # Some climates stay ``idle`` while HVAC mode is fan_only.
        if mode == "idle" and _climate_state_is_fan(climate_state):
            return "eco"
    return mode


def read_climate_state(hass: HomeAssistant, zone: ThermostatZone) -> str | None:
    """Return linked climate entity state string, or None if unavailable."""
    entity_id = zone.climate_entity_id
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return None
    return str(state.state)


def parse_tracked_at(value: str | None) -> datetime | None:
    """Parse an ISO timestamp from zone runtime state."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def ensure_runtime_tracking_initialized(
    zone: ThermostatZone,
    now: datetime,
) -> None:
    """Seed the runtime tick anchor without accruing on first observation."""
    if zone.runtime_state.hvac_action_tracked_at is None:
        zone.runtime_state.hvac_action_tracked_at = now.isoformat()


def accrue_zone_runtime_hours(
    zone: ThermostatZone,
    now: datetime,
    *,
    retention_days: int = 0,
    tz_name: str | None = None,
    climate_state: str | None = None,
) -> bool:
    """Add elapsed hours since the last tick to the current chart-mode counter."""
    state = zone.runtime_state
    tracked_at = parse_tracked_at(state.hvac_action_tracked_at)
    if tracked_at is None:
        state.hvac_action_tracked_at = now.isoformat()
        return False

    elapsed_hours = (now - tracked_at).total_seconds() / 3600.0
    if elapsed_hours <= 0:
        return False

    mode = chart_runtime_mode(zone, climate_state=climate_state)
    field = runtime_hours_field_for_chart_mode(mode)
    setattr(state, field, float(getattr(state, field, 0.0)) + elapsed_hours)
    state.hvac_action_tracked_at = now.isoformat()

    if retention_days > 0 and tz_name:
        from ..history_sync import accrue_live_daily_hours

        accrue_live_daily_hours(
            state,
            mode,
            elapsed_hours,
            now,
            retention_days=retention_days,
            tz_name=tz_name,
        )
    return True


def track_zone_hvac_runtime(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
    *,
    now: datetime,
) -> bool:
    """Accrue runtime, sync ``hvac_action`` from climate, and fire transition events."""
    from .thermostat_sync import is_pending_write

    if zone.climate_entity_id and is_pending_write(coordinator, zone.climate_entity_id):
        return False

    ensure_runtime_tracking_initialized(zone, now)
    retention_days = int(
        getattr(coordinator.config.global_options, "runtime_retention_days", 0) or 0
    )
    climate_state = read_climate_state(coordinator.hass, zone)
    dirty = accrue_zone_runtime_hours(
        zone,
        now,
        retention_days=retention_days,
        tz_name=coordinator.hass.config.time_zone,
        climate_state=climate_state,
    )
    previous = str(zone.runtime_state.hvac_action)
    if sync_zone_hvac_action_from_climate(coordinator.hass, zone):
        dirty = True
        coordinator.events.fire_zone_hvac_action_changed(
            zone,
            action=str(zone.runtime_state.hvac_action),
            previous_action=previous,
        )
    return dirty


def track_all_zones_hvac_runtime(
    coordinator: FlairZoningCoordinator,
    *,
    now: datetime | None = None,
) -> bool:
    """Track HVAC action and cumulative runtime for every configured zone."""
    stamped = now or datetime.now().astimezone()
    dirty = False
    for zone in coordinator.config.zones.values():
        if track_zone_hvac_runtime(coordinator, zone, now=stamped):
            dirty = True
    return dirty
