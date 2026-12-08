"""Pending thermostat writes, user attribution, and demand-call nudges."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
import asyncio
from typing import TYPE_CHECKING, Any, Literal

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import State
from homeassistant.exceptions import HomeAssistantError

from ..const import (
    DEMAND_CALL_OFFSET_EXTRA,
    EXTENSION_CLIMATE_ECHO_SUPPRESS_SECONDS,
    PENDING_THERMOSTAT_WRITE_TTL_SECONDS,
)
from ..device_registry import zone_select_unique_id
from ..flair_bridge import map_climate_hvac_mode, sync_zone_hvac_mode_from_climate
from ..models import ComfortState, EcoStatus, HvacMode, UserThermostatOverrideTrigger
from ..models.room_runtime import RoomRuntimeState
from ..util.comfort import effective_comfort_targets
from .comfort import (
    comfort_demands_conditioning,
)

if TYPE_CHECKING:
    from ..coordinator import FlairZoningCoordinator
    from ..models.zone import ThermostatZone

_LOGGER = logging.getLogger(__name__)

DemandSide = Literal["cool", "heat"]


@dataclass
class PendingWrite:
    """Tracks an extension-owned climate write for attribution."""

    entity_id: str
    attr: str
    value: Any
    expires_at: datetime


def mark_pending_write(
    coordinator: FlairZoningCoordinator,
    entity_id: str,
    attr: str,
    value: Any,
    *,
    now: datetime | None = None,
) -> None:
    """Record a pending write so matching climate events are ignored briefly."""
    stamped = now or datetime.now().astimezone()
    coordinator.pending_thermostat_writes[entity_id] = PendingWrite(
        entity_id=entity_id,
        attr=attr,
        value=value,
        expires_at=stamped + timedelta(seconds=PENDING_THERMOSTAT_WRITE_TTL_SECONDS),
    )
    coordinator.climate_last_extension_writes[entity_id] = PendingWrite(
        entity_id=entity_id,
        attr=attr,
        value=value,
        expires_at=stamped + timedelta(seconds=EXTENSION_CLIMATE_ECHO_SUPPRESS_SECONDS),
    )


def is_pending_write(
    coordinator: FlairZoningCoordinator,
    entity_id: str,
    *,
    now: datetime | None = None,
) -> bool:
    """Return True if entity has an unexpired pending extension write."""
    stamped = now or datetime.now().astimezone()
    pending = coordinator.pending_thermostat_writes.get(entity_id)
    if pending is None:
        return False
    if stamped >= pending.expires_at:
        coordinator.pending_thermostat_writes.pop(entity_id, None)
        return False
    return True


def _climate_temperature_targets(
    state: State | None,
) -> tuple[Any, Any, Any] | None:
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return None
    attrs = state.attributes
    return (
        attrs.get("temperature"),
        attrs.get("target_temp_high"),
        attrs.get("target_temp_low"),
    )


def _climate_mode(state: State | None) -> HvacMode | None:
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return None
    mapped = map_climate_hvac_mode(state.state)
    if mapped is not None:
        return mapped
    return map_climate_hvac_mode(state.attributes.get("hvac_mode"))


# Nest/Google climates often reshape single ↔ dual setpoints on mode change
# without a meaningful user temperature adjustment.
_PRIMARY_SETPOINT_EPSILON = 0.05


def climate_temperature_changed(
    old_state: State | None, new_state: State | None
) -> bool:
    """True when climate temperature targets differ between states."""
    return _climate_temperature_targets(old_state) != _climate_temperature_targets(
        new_state
    )


def climate_mode_changed(old_state: State | None, new_state: State | None) -> bool:
    """True when mapped HVAC mode differs between states."""
    return _climate_mode(old_state) != _climate_mode(new_state)


def climate_fan_mode_changed(old_state: State | None, new_state: State | None) -> bool:
    """True when climate fan_mode differs between states."""
    old_fan = None if old_state is None else old_state.attributes.get("fan_mode")
    new_fan = None if new_state is None else new_state.attributes.get("fan_mode")
    if old_fan is None and new_fan is None:
        return False
    return str(old_fan).lower() != str(new_fan).lower()


def set_user_fan_override(zone: ThermostatZone) -> bool:
    """Mark a user fan change that blocks schedule fan writes until next event."""
    runtime = zone.runtime_state
    if runtime.user_fan_override_active:
        return False
    runtime.user_fan_override_active = True
    return True


def clear_user_fan_override(zone: ThermostatZone) -> bool:
    """Clear user fan override (next schedule change event)."""
    runtime = zone.runtime_state
    dirty = False
    if runtime.user_fan_override_active:
        runtime.user_fan_override_active = False
        dirty = True
    if runtime.fan_hold_until is not None or runtime.fan_hold_previous_mode is not None:
        runtime.fan_hold_until = None
        runtime.fan_hold_previous_mode = None
        dirty = True
    return dirty


def _is_single_setpoint_schema(targets: tuple[Any, Any, Any] | None) -> bool:
    if targets is None:
        return False
    temperature, high, low = targets
    return temperature is not None and high is None and low is None


def _is_dual_setpoint_schema(targets: tuple[Any, Any, Any] | None) -> bool:
    if targets is None:
        return False
    temperature, high, low = targets
    return temperature is None and (high is not None or low is not None)


def is_setpoint_schema_reshape(
    old_state: State | None, new_state: State | None
) -> bool:
    """True when targets flip between single temperature and dual high/low."""
    old_targets = _climate_temperature_targets(old_state)
    new_targets = _climate_temperature_targets(new_state)
    old_single = _is_single_setpoint_schema(old_targets)
    new_single = _is_single_setpoint_schema(new_targets)
    old_dual = _is_dual_setpoint_schema(old_targets)
    new_dual = _is_dual_setpoint_schema(new_targets)
    return (old_single and new_dual) or (old_dual and new_single)


def primary_setpoint_meaningfully_changed(
    old_state: State | None,
    new_state: State | None,
    *,
    epsilon: float = _PRIMARY_SETPOINT_EPSILON,
) -> bool:
    """True when derived primary setpoint changes beyond epsilon."""
    old_primary = _primary_climate_temperature(old_state)
    new_primary = _primary_climate_temperature(new_state)
    if old_primary is None and new_primary is None:
        return False
    if old_primary is None or new_primary is None:
        return True
    return abs(old_primary - new_primary) > epsilon


def _zone_for_climate_entity(
    coordinator: FlairZoningCoordinator, entity_id: str
) -> ThermostatZone | None:
    """Return the configured zone that owns this climate entity, if any."""
    config = getattr(coordinator, "config", None)
    zones = getattr(config, "zones", None) if config is not None else None
    if not isinstance(zones, dict):
        return None
    for zone in zones.values():
        if getattr(zone, "climate_entity_id", None) == entity_id:
            return zone
    return None


def _extension_write_echo_active(
    coordinator: FlairZoningCoordinator,
    entity_id: str,
    *,
    now: datetime | None = None,
) -> bool:
    """True while a recent extension climate write may still be echoing."""
    stamped = now or datetime.now().astimezone()
    record = coordinator.climate_last_extension_writes.get(entity_id)
    if record is None:
        return False
    if stamped >= record.expires_at:
        coordinator.climate_last_extension_writes.pop(entity_id, None)
        return False
    return True


def classify_climate_user_change(
    coordinator: FlairZoningCoordinator,
    entity_id: str,
    old_state: State | None,
    new_state: State | None,
    *,
    now: datetime | None = None,
) -> UserThermostatOverrideTrigger | None:
    """Classify a climate change as user-initiated, or None if ignored.

    Pending extension writes within TTL are treated as non-user (FR-004k-a /
    FR-004l-a / research.md R3). Demand-call target nudges are also ignored
    until the call ends — Nest often echoes them after the pending TTL.

    When HVAC mode changes, Nest-style single↔dual setpoint reshape is treated
    as mode-only (no room activate / temperature override).
    """
    if old_state is None or new_state is None:
        return None
    if new_state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return None
    if is_pending_write(coordinator, entity_id, now=now):
        return None
    zone = _zone_for_climate_entity(coordinator, entity_id)
    demand_call_active = bool(
        zone is not None and zone.runtime_state.demand_call_active
    )
    mode_changed = climate_mode_changed(old_state, new_state)
    raw_temp_changed = climate_temperature_changed(old_state, new_state)
    if demand_call_active and raw_temp_changed and not mode_changed:
        return None
    if (
        raw_temp_changed
        and not mode_changed
        and _extension_write_echo_active(coordinator, entity_id, now=now)
    ):
        return None
    if mode_changed:
        # cool↔heat_cool often rewrites attrs; do not treat as user temp change.
        if is_setpoint_schema_reshape(old_state, new_state):
            return UserThermostatOverrideTrigger.MODE
        if raw_temp_changed and primary_setpoint_meaningfully_changed(
            old_state, new_state
        ):
            return UserThermostatOverrideTrigger.BOTH
        return UserThermostatOverrideTrigger.MODE
    if raw_temp_changed:
        return UserThermostatOverrideTrigger.TEMPERATURE
    return None


def set_user_thermostat_override(
    zone: ThermostatZone,
    trigger: UserThermostatOverrideTrigger,
) -> bool:
    """Start or update user thermostat override for a zone (FR-004k–l)."""
    runtime = zone.runtime_state
    previous_active = runtime.user_thermostat_override_active
    previous_trigger = runtime.user_thermostat_override_trigger
    if previous_active and previous_trigger != str(trigger):
        # Promote temperature|mode → both when the other side arrives.
        if (
            previous_trigger
            in (
                UserThermostatOverrideTrigger.TEMPERATURE,
                UserThermostatOverrideTrigger.MODE,
            )
            and trigger
            in (
                UserThermostatOverrideTrigger.TEMPERATURE,
                UserThermostatOverrideTrigger.MODE,
            )
            and previous_trigger != str(trigger)
        ):
            runtime.user_thermostat_override_trigger = str(
                UserThermostatOverrideTrigger.BOTH
            )
        else:
            runtime.user_thermostat_override_trigger = str(trigger)
    else:
        runtime.user_thermostat_override_trigger = str(trigger)
    runtime.user_thermostat_override_active = True
    runtime.user_thermostat_override_at = datetime.now().astimezone().isoformat()
    return (not previous_active) or (
        previous_trigger != runtime.user_thermostat_override_trigger
    )


def clear_user_thermostat_override(zone: ThermostatZone) -> bool:
    """Clear user thermostat override (next schedule change event)."""
    runtime = zone.runtime_state
    if not runtime.user_thermostat_override_active:
        return False
    _LOGGER.info(
        "Zone %s: thermostat override cleared (was %s)",
        zone.name,
        runtime.user_thermostat_override_trigger,
    )
    runtime.user_thermostat_override_active = False
    runtime.user_thermostat_override_trigger = None
    runtime.user_thermostat_override_at = None
    return True


def clear_user_thermostat_override_for_zone(
    coordinator: FlairZoningCoordinator,
    zone_id: str,
) -> bool:
    """Clear zone thermostat override and emit ``user_thermostat_override_changed``."""
    zone = coordinator.config.zones.get(zone_id)
    if zone is None:
        return False
    if not clear_user_thermostat_override(zone):
        return False
    coordinator.events.fire_if_changed(
        "user_thermostat_override_changed",
        ("user_thermostat_override", zone_id),
        False,
        {
            "zone_id": zone_id,
            "active": False,
            "trigger": None,
        },
    )
    return True


def repair_stale_zone_thermostat_overrides(
    coordinator: FlairZoningCoordinator,
) -> bool:
    """Clear legacy zone Nest holds missing ``user_thermostat_override_at``.

    Before 0.3.222 the flag was store-persisted with no clock and was stamped
    onto every room status sensor, lighting Override on all rooms.
    """
    dirty = False
    for zone_id, zone in coordinator.config.zones.items():
        runtime = zone.runtime_state
        if not runtime.user_thermostat_override_active:
            continue
        if runtime.user_thermostat_override_at:
            continue
        if clear_user_thermostat_override_for_zone(coordinator, zone_id):
            dirty = True
            _LOGGER.warning(
                "Cleared legacy user thermostat override on zone %s (no timestamp)",
                zone_id,
            )
    return dirty


def _primary_climate_temperature(state: State | None) -> float | None:
    targets = _climate_temperature_targets(state)
    if targets is None:
        return None
    temperature, high, low = targets
    if temperature is not None:
        try:
            return float(temperature)
        except (TypeError, ValueError):
            return None
    # Prefer mid-point of dual setpoints when present.
    try:
        if high is not None and low is not None:
            return (float(high) + float(low)) / 2.0
        if high is not None:
            return float(high)
        if low is not None:
            return float(low)
    except (TypeError, ValueError):
        return None
    return None


def room_uses_set_point_climate(
    room: Any,
    climate_id: str,
) -> bool:
    """True when room assigns this climate as its set-point source."""
    if not climate_id:
        return False
    return room.set_point_source_entity_id == climate_id


def sync_rooms_from_set_point_climate(
    coordinator: FlairZoningCoordinator,
    climate_id: str,
    new_state: State | None,
) -> list[str]:
    """Sync/activate rooms that assign ``climate_id`` as set-point source (FR-004l)."""
    temperature = _primary_climate_temperature(new_state)
    if temperature is None:
        return []
    synced: list[str] = []
    for room in coordinator.config.rooms.values():
        if not room_uses_set_point_climate(room, climate_id):
            continue
        zone = coordinator.config.zones.get(room.zone_id)
        runtime = coordinator.room_runtime.setdefault(room.room_id, RoomRuntimeState())
        targets = effective_comfort_targets(
            room, coordinator.config.global_options, zone=zone
        )
        previous = targets["set_point"]
        # Thermostat writes cannot be rejected; clamp into the comfort band.
        clamped = max(targets["min"], min(targets["max"], temperature))
        if clamped != temperature:
            _LOGGER.info(
                "Clamped set-point sync for room %s from climate %s: %s → %s "
                "(band %s–%s)",
                room.room_id,
                climate_id,
                temperature,
                clamped,
                targets["min"],
                targets["max"],
            )
        # Ignore thermostat echoes that do not change the room set-point
        # (prevents extension demand-call writes from re-activating rooms).
        if abs(float(clamped) - float(previous)) < 0.05:
            continue
        from .comfort import apply_user_set_point_change

        apply_user_set_point_change(
            room,
            runtime,
            clamped,
            coordinator=coordinator,
            set_point_source="user_thermostat",
        )
        synced.append(room.room_id)
        coordinator.events.fire_if_changed(
            "room_set_point_changed",
            ("room_set_point", room.room_id),
            clamped,
            {
                "room_id": room.room_id,
                "source": "user_thermostat",
                "set_point": clamped,
                "previous_set_point": previous,
            },
        )
        coordinator.events.fire_if_changed(
            "room_active_changed",
            ("room_active", room.room_id),
            True,
            {
                "room_id": room.room_id,
                "zone_id": room.zone_id,
                "area_id": room.area_id,
                "active": True,
                "reason": str(room.active_reason),
            },
        )
    if synced:
        _LOGGER.debug(
            "Climate %s synced set-point/activate for rooms: %s",
            climate_id,
            synced,
        )
    return synced


def sync_set_point_source_rooms_from_climate(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
    new_state: State | None,
) -> list[str]:
    """Sync rooms for the zone thermostat climate entity (FR-004l)."""
    return sync_rooms_from_set_point_climate(
        coordinator, zone.climate_entity_id, new_state
    )


def apply_user_climate_change(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
    trigger: UserThermostatOverrideTrigger,
    new_state: State | None,
) -> bool:
    """Apply FR-004k–l / FR-014d for a classified user climate change.

    Mode-only: sync zone HVAC mode (sticks) unless zone is Eco; no override;
    no room Active change. Temperature / both: start temperature-driven user
    thermostat override and sync set-point-source rooms for this zone climate.
    """
    dirty = False

    attrs = new_state.attributes if new_state is not None else {}
    _LOGGER.info(
        "Zone %s: thermostat change classified as user %s (climate=%s state=%s "
        "target=%s preset=%s hvac_action=%s, zone mode=%s)",
        zone.name,
        trigger,
        zone.climate_entity_id,
        new_state.state if new_state is not None else None,
        attrs.get("temperature"),
        attrs.get("preset_mode"),
        attrs.get("hvac_action"),
        zone.hvac_mode,
    )

    if trigger in (
        UserThermostatOverrideTrigger.MODE,
        UserThermostatOverrideTrigger.BOTH,
    ):
        if zone.hvac_mode != HvacMode.ECO:
            previous_mode = zone.hvac_mode
            if sync_zone_hvac_mode_from_climate(coordinator.hass, zone):
                dirty = True
                coordinator.events.fire_if_changed(
                    "zone_hvac_mode_changed",
                    ("zone_hvac_mode", zone.zone_id),
                    str(zone.hvac_mode),
                    {
                        "zone_id": zone.zone_id,
                        "mode": str(zone.hvac_mode),
                        "previous_mode": str(previous_mode),
                        "source": "user",
                    },
                )

    if trigger == UserThermostatOverrideTrigger.MODE:
        return dirty

    # Temperature or both → temporary override + set-point-source room sync.
    override_trigger = (
        UserThermostatOverrideTrigger.BOTH
        if trigger == UserThermostatOverrideTrigger.BOTH
        else UserThermostatOverrideTrigger.TEMPERATURE
    )
    if set_user_thermostat_override(zone, override_trigger):
        dirty = True
    if sync_set_point_source_rooms_from_climate(coordinator, zone, new_state):
        dirty = True

    coordinator.events.fire_if_changed(
        "user_thermostat_override_changed",
        ("user_thermostat_override", zone.zone_id),
        True,
        {
            "zone_id": zone.zone_id,
            "active": True,
            "trigger": str(zone.runtime_state.user_thermostat_override_trigger),
        },
    )
    return dirty


async def apply_zone_hvac_mode_selection(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
    mode: HvacMode,
) -> None:
    """Persist zone HVAC mode and write through to climate when not Eco."""
    previous = zone.hvac_mode
    zone.hvac_mode = mode
    # An explicit mode selection is no longer schedule-attributed; a later
    # manual set-point change should not auto-resume a mode the user picked.
    zone.runtime_state.schedule_off_active = False
    zone.runtime_state.schedule_off_previous_mode = None
    if mode != HvacMode.ECO:
        climate_mode = {
            HvacMode.HEAT: "heat",
            HvacMode.COOL: "cool",
            HvacMode.HEAT_COOL: "heat_cool",
            HvacMode.FAN: "fan_only",
            HvacMode.OFF: "off",
        }.get(mode)
        if climate_mode and zone.climate_entity_id:
            ok = await coordinator.bridge.async_set_climate_hvac_mode(
                zone.climate_entity_id, mode
            )
            if ok:
                mark_pending_write(
                    coordinator,
                    zone.climate_entity_id,
                    "hvac_mode",
                    climate_mode,
                )
    coordinator.events.fire_if_changed(
        "zone_hvac_mode_changed",
        ("zone_hvac_mode", zone.zone_id),
        str(mode),
        {
            "zone_id": zone.zone_id,
            "mode": str(mode),
            "previous_mode": str(previous),
            "source": "zone_select",
        },
    )
    await coordinator.async_save_config()
    coordinator.async_notify_zone_hvac_mode_changed(zone.zone_id)


async def resume_zone_from_scheduled_off(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
) -> bool:
    """Turn a zone back on when a manual adjustment/override arrives while
    the schedule had turned it off. Restores whatever mode was active right
    before the schedule turned it off, or heat_cool if none was recorded.
    """
    if zone.hvac_mode != HvacMode.OFF or not zone.runtime_state.schedule_off_active:
        return False
    runtime = zone.runtime_state
    saved = runtime.schedule_off_previous_mode
    runtime.schedule_off_previous_mode = None
    runtime.schedule_off_active = False
    try:
        restore_mode = HvacMode(saved) if saved else HvacMode.HEAT_COOL
    except ValueError:
        restore_mode = HvacMode.HEAT_COOL
    if restore_mode == HvacMode.OFF:
        restore_mode = HvacMode.HEAT_COOL
    _LOGGER.info(
        "Zone %s: manual adjustment while scheduled off; resuming to %s",
        zone.name,
        restore_mode,
    )
    await apply_zone_hvac_mode_selection(coordinator, zone, restore_mode)
    return True


def _parse_iso_timestamp(value: str | None) -> datetime | None:
    """Parse an ISO datetime string from runtime state."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _fan_on_candidates(fan_modes: list[str]) -> list[str]:
    """Preferred thermostat fan modes that actually run the fan."""
    lower_to_original = {mode.lower(): mode for mode in fan_modes}
    ordered: list[str] = []
    for preferred in ("on", "circulate", "high", "medium", "low"):
        if preferred in lower_to_original:
            ordered.append(lower_to_original[preferred])
    for mode in fan_modes:
        key = mode.lower()
        if key in ("off", "auto"):
            continue
        if "on" in key or "circulate" in key:
            if mode not in ordered:
                ordered.append(mode)
    for mode in fan_modes:
        key = mode.lower()
        if key in ("off", "auto"):
            continue
        if mode not in ordered:
            ordered.append(mode)
    return ordered


def _fan_mode_is_on(mode: Any, on_modes: list[str]) -> bool:
    if mode is None:
        return False
    key = str(mode).lower()
    return key in {item.lower() for item in on_modes}


def _fan_hold_is_active(runtime: Any, *, now: datetime | None = None) -> bool:
    until = _parse_iso_timestamp(getattr(runtime, "fan_hold_until", None))
    if until is None:
        return False
    stamped = now or datetime.now().astimezone()
    return stamped < until


def _schedule_fan_blocked_by_user(runtime: Any, *, now: datetime | None = None) -> bool:
    """True when timed fan hold or user fan override should win over schedule."""
    if _fan_hold_is_active(runtime, now=now):
        return True
    return bool(getattr(runtime, "user_fan_override_active", False))


async def _async_write_zone_fan_mode(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
    fan_mode: str,
) -> bool:
    """Write climate fan mode without the long fan-hold verify loop."""
    if not zone.climate_entity_id:
        return False
    await coordinator.hass.services.async_call(
        "climate",
        "set_fan_mode",
        {"entity_id": zone.climate_entity_id, "fan_mode": fan_mode},
        blocking=True,
    )
    mark_pending_write(
        coordinator,
        zone.climate_entity_id,
        "fan_mode",
        fan_mode,
    )
    return True


async def async_sync_schedule_fan(
    coordinator: FlairZoningCoordinator,
) -> bool:
    """Turn zone fans on while any room in the zone has schedule fan preference."""
    wanted: set[str] = set()
    for room in coordinator.config.rooms.values():
        runtime = coordinator.room_runtime.get(room.room_id)
        if runtime is not None and runtime.schedule_fan_preference:
            wanted.add(room.zone_id)

    dirty = False
    now = datetime.now().astimezone()
    for zone_id, zone in coordinator.config.zones.items():
        if await _async_sync_zone_schedule_fan(
            coordinator, zone, zone_id in wanted, now=now
        ):
            dirty = True
    return dirty


async def _async_sync_zone_schedule_fan(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
    want_on: bool,
    *,
    now: datetime,
) -> bool:
    runtime = zone.runtime_state
    if _schedule_fan_blocked_by_user(runtime, now=now):
        dirty = False
        if want_on and not runtime.schedule_fan_active:
            runtime.schedule_fan_active = True
            dirty = True
        elif not want_on and runtime.schedule_fan_active:
            runtime.schedule_fan_active = False
            runtime.schedule_fan_previous_mode = None
            dirty = True
        return dirty
    if not zone.climate_entity_id:
        if runtime.schedule_fan_active:
            runtime.schedule_fan_active = False
            runtime.schedule_fan_previous_mode = None
            return True
        return False
    state = coordinator.hass.states.get(zone.climate_entity_id)
    if state is None:
        return False
    fan_modes = [str(v) for v in (state.attributes.get("fan_modes") or [])]
    if not fan_modes:
        return False
    current = state.attributes.get("fan_mode")
    on_modes = _fan_on_candidates(fan_modes)
    if want_on:
        if not on_modes:
            return False
        target = on_modes[0]
        newly_marked = False
        if not runtime.schedule_fan_active:
            runtime.schedule_fan_previous_mode = (
                str(current) if current is not None else None
            )
            runtime.schedule_fan_active = True
            newly_marked = True
        if _fan_mode_is_on(current, on_modes):
            return newly_marked
        await _async_write_zone_fan_mode(coordinator, zone, target)
        _LOGGER.info("Zone %s schedule fan on (%s)", zone.zone_id, target)
        return True
    if not runtime.schedule_fan_active:
        return False
    restore = runtime.schedule_fan_previous_mode
    if restore not in fan_modes:
        restore = next(
            (mode for mode in fan_modes if mode.lower() in ("auto", "off")),
            fan_modes[0] if fan_modes else None,
        )
    if restore is not None and str(current) != str(restore):
        await _async_write_zone_fan_mode(coordinator, zone, restore)
        _LOGGER.info("Zone %s schedule fan restored (%s)", zone.zone_id, restore)
    runtime.schedule_fan_active = False
    runtime.schedule_fan_previous_mode = None
    return True


async def async_set_zone_fan_hold(
    coordinator: FlairZoningCoordinator,
    zone_id: str,
    *,
    minutes: int,
) -> None:
    """Turn zone fan on for ``minutes`` then auto-restore previous mode."""
    if minutes <= 0:
        raise ValueError("minutes must be greater than zero")
    zone = coordinator.config.zones.get(zone_id)
    if zone is None or not zone.climate_entity_id:
        raise ValueError("Unknown zone or missing linked thermostat")
    state = coordinator.hass.states.get(zone.climate_entity_id)
    if state is None:
        raise ValueError("Linked thermostat is unavailable")
    fan_modes = [str(v) for v in (state.attributes.get("fan_modes") or [])]
    if not fan_modes:
        raise ValueError("Thermostat does not expose fan controls")
    lower_to_original = {mode.lower(): mode for mode in fan_modes}
    ordered_candidates: list[str] = []
    for preferred in ("on", "circulate", "high", "medium", "low"):
        if preferred in lower_to_original:
            ordered_candidates.append(lower_to_original[preferred])
    for mode in fan_modes:
        key = mode.lower()
        if key in ("off", "auto"):
            continue
        if "on" in key or "circulate" in key:
            if mode not in ordered_candidates:
                ordered_candidates.append(mode)
    for mode in fan_modes:
        key = mode.lower()
        if key in ("off", "auto"):
            continue
        if mode not in ordered_candidates:
            ordered_candidates.append(mode)
    if not ordered_candidates:
        raise ValueError("Thermostat fan modes do not include an on/circulate option")
    current = state.attributes.get("fan_mode")
    runtime = zone.runtime_state
    runtime.fan_hold_previous_mode = str(current) if current is not None else None
    runtime.fan_hold_until = (
        datetime.now().astimezone() + timedelta(minutes=minutes)
    ).isoformat()
    fan_select_entity_id = f"select.{zone_select_unique_id(zone, 'fan_mode')}"
    fan_select_state = coordinator.hass.states.get(fan_select_entity_id)
    select_options = [
        str(v)
        for v in (
            (fan_select_state.attributes.get("options") if fan_select_state else [])
            or []
        )
    ]

    applied_mode: str | None = None
    last_observed_mode: str | None = None
    last_observed_action: str | None = None
    for candidate in ordered_candidates:
        if candidate in select_options:
            await coordinator.hass.services.async_call(
                "select",
                "select_option",
                {"entity_id": fan_select_entity_id, "option": candidate},
                blocking=True,
            )
        else:
            await coordinator.hass.services.async_call(
                "climate",
                "set_fan_mode",
                {"entity_id": zone.climate_entity_id, "fan_mode": candidate},
                blocking=True,
            )
        # Some climate integrations update state asynchronously after service return.
        for _ in range(24):
            await asyncio.sleep(0.25)
            refreshed = coordinator.hass.states.get(zone.climate_entity_id)
            current_mode = (
                str(refreshed.attributes.get("fan_mode")).lower()
                if refreshed is not None
                else None
            )
            action = (
                str(refreshed.attributes.get("hvac_action", "")).lower()
                if refreshed is not None
                else None
            )
            last_observed_mode = current_mode
            last_observed_action = action
            if current_mode == candidate.lower():
                applied_mode = candidate
                break
        if applied_mode is not None:
            break
    if applied_mode is None:
        raise ValueError(
            "Fan command not applied by thermostat "
            f"(tried={ordered_candidates}, observed fan_mode={last_observed_mode}, "
            f"hvac_action={last_observed_action})"
        )
    mark_pending_write(
        coordinator,
        zone.climate_entity_id,
        "fan_mode",
        applied_mode,
    )
    await coordinator.async_save_config()


async def async_run_fan_hold_stage(
    coordinator: FlairZoningCoordinator,
) -> bool:
    """Restore zone thermostat fan mode when fan hold expires."""
    dirty = False
    now = datetime.now().astimezone()
    for zone in coordinator.config.zones.values():
        runtime = zone.runtime_state
        until = _parse_iso_timestamp(runtime.fan_hold_until)
        if until is None or now < until:
            continue
        if not zone.climate_entity_id:
            runtime.fan_hold_until = None
            runtime.fan_hold_previous_mode = None
            dirty = True
            continue
        state = coordinator.hass.states.get(zone.climate_entity_id)
        if state is None:
            continue
        fan_modes = [str(v) for v in (state.attributes.get("fan_modes") or [])]
        restore = runtime.fan_hold_previous_mode
        if restore not in fan_modes:
            restore = next(
                (mode for mode in fan_modes if mode.lower() == "auto"),
                fan_modes[0] if fan_modes else None,
            )
        current_fan = state.attributes.get("fan_mode")
        already_restored = (
            restore is not None
            and current_fan is not None
            and str(current_fan).lower() == restore.lower()
        )
        if restore is not None and not already_restored:
            try:
                await coordinator.hass.services.async_call(
                    "climate",
                    "set_fan_mode",
                    {"entity_id": zone.climate_entity_id, "fan_mode": restore},
                    blocking=True,
                )
            except HomeAssistantError as err:
                # Clear the hold anyway so a rate-limited/failed call is not
                # retried every cycle and never blocks later pipeline stages.
                _LOGGER.warning(
                    "Fan hold restore failed for %s (%s); clearing hold",
                    zone.climate_entity_id,
                    err,
                )
            else:
                mark_pending_write(
                    coordinator,
                    zone.climate_entity_id,
                    "fan_mode",
                    restore,
                )
        runtime.fan_hold_until = None
        runtime.fan_hold_previous_mode = None
        dirty = True
    return dirty


def handle_climate_state_change(
    coordinator: FlairZoningCoordinator,
    entity_id: str,
    old_state: State | None,
    new_state: State | None,
    *,
    now: datetime | None = None,
) -> bool:
    """Attribute a climate change; apply user override when appropriate.

    Returns True when config/runtime was mutated.
    """
    zone = next(
        (
            candidate
            for candidate in coordinator.config.zones.values()
            if candidate.climate_entity_id == entity_id
        ),
        None,
    )
    has_room_source = any(
        room.set_point_source_entity_id == entity_id
        for room in coordinator.config.rooms.values()
    )
    if zone is None and not has_room_source:
        return False
    trigger = classify_climate_user_change(
        coordinator, entity_id, old_state, new_state, now=now
    )
    fan_dirty = False
    if (
        zone is not None
        and not is_pending_write(coordinator, entity_id, now=now)
        and climate_fan_mode_changed(old_state, new_state)
    ):
        if set_user_fan_override(zone):
            _LOGGER.info(
                "User fan override on %s (fan_mode change)",
                entity_id,
            )
            fan_dirty = True
    if trigger is None:
        if fan_dirty:
            return True
        _LOGGER.debug(
            "Ignoring climate change on %s (pending write or no user delta)",
            entity_id,
        )
        return False
    _LOGGER.info(
        "User thermostat change on %s (%s)",
        entity_id,
        trigger,
    )
    if zone is not None:
        return (
            apply_user_climate_change(coordinator, zone, trigger, new_state)
            or fan_dirty
        )
    if trigger == UserThermostatOverrideTrigger.MODE:
        return fan_dirty
    return (
        bool(sync_rooms_from_set_point_climate(coordinator, entity_id, new_state))
        or fan_dirty
    )


def clear_zone_on_schedule_block_changed(
    coordinator: FlairZoningCoordinator,
    zone_id: str,
) -> bool:
    """Clear zone override + room schedule/vent overrides on schedule change."""
    from .comfort import clear_schedule_set_point_override
    from .vent_override import clear_zone_vent_position_overrides

    zone = coordinator.config.zones.get(zone_id)
    if zone is None:
        return False
    dirty = clear_user_thermostat_override_for_zone(coordinator, zone_id)
    if clear_user_fan_override(zone):
        dirty = True
    from .eco_mode import clear_zone_override_eco_on_schedule_change

    if clear_zone_override_eco_on_schedule_change(coordinator, zone_id):
        dirty = True
    for room in coordinator.config.rooms.values():
        if room.zone_id != zone_id:
            continue
        runtime = coordinator.room_runtime.setdefault(room.room_id, RoomRuntimeState())
        if clear_schedule_set_point_override(runtime, room=room):
            dirty = True
    if clear_zone_vent_position_overrides(coordinator, zone_id):
        dirty = True
    return dirty


def zone_eco_escalation_side(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
) -> DemandSide | None:
    """Eco compressor side: min/max, Bypass eco, or period escalate."""
    from .eco_mode import evaluate_zone_eco_plan

    return evaluate_zone_eco_plan(coordinator, zone).side


def zone_demand_side(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
) -> DemandSide | None:
    """Return cool/heat if any room is outside its effective threshold for this mode.

    Active rooms use the active set-point threshold; Inactive rooms use the
    inactive threshold (already reflected in ``comfort_state``). Rooms without
    a temperature sensor never create demand.
    """
    if zone.hvac_mode == HvacMode.ECO:
        return zone_eco_escalation_side(coordinator, zone)

    cool_need = False
    heat_need = False
    for room in coordinator.config.rooms.values():
        if room.zone_id != zone.zone_id:
            continue
        from .open_response import room_open_response_suspend_blocks_conditioning

        if room_open_response_suspend_blocks_conditioning(coordinator, room):
            continue
        if not room.temperature_entity_id:
            continue
        state = room.comfort_state
        demands = comfort_demands_conditioning(state, zone.hvac_mode)
        if not demands:
            continue
        # Outside active/inactive set-point band or min/max — both count for
        # thermostat drive (vents still follow Active-first airflow rules).
        cool_side = state in (
            ComfortState.ABOVE_TARGET,
            ComfortState.MAX_VIOLATION,
        )
        heat_side = state in (
            ComfortState.UNDER_TARGET,
            ComfortState.MIN_VIOLATION,
        )
        if cool_side:
            cool_need = True
        if heat_side:
            heat_need = True

    if zone.hvac_mode == HvacMode.COOL and cool_need:
        return "cool"
    if zone.hvac_mode == HvacMode.HEAT and heat_need:
        return "heat"
    if zone.hvac_mode == HvacMode.HEAT_COOL:
        if cool_need and not heat_need:
            return "cool"
        if heat_need and not cool_need:
            return "heat"
        if cool_need:
            return "cool"
        if heat_need:
            return "heat"
    return None


def _hvac_action_matches(action: str | None, side: DemandSide) -> bool:
    if action is None:
        return False
    value = action.lower()
    if side == "cool":
        return value in ("cooling", "cool")
    return value in ("heating", "heat")


def _room_demands_side(room: Any, side: DemandSide) -> bool:
    state = room.comfort_state
    if not room.temperature_entity_id:
        return False
    if side == "cool":
        return state in (
            ComfortState.ABOVE_TARGET,
            ComfortState.MAX_VIOLATION,
        )
    return state in (
        ComfortState.UNDER_TARGET,
        ComfortState.MIN_VIOLATION,
    )


def _zone_demand_set_points(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
    side: DemandSide,
) -> list[float]:
    """Set-points only for rooms outside threshold on the demanded side."""
    global_options = coordinator.config.global_options
    values: list[float] = []
    from .open_response import room_open_response_suspend_blocks_conditioning

    for room in coordinator.config.rooms.values():
        if room.zone_id != zone.zone_id:
            continue
        if room_open_response_suspend_blocks_conditioning(coordinator, room):
            continue
        if not _room_demands_side(room, side):
            continue
        targets = effective_comfort_targets(room, global_options, zone=zone)
        values.append(float(targets["set_point"]))
    return values


def _zone_room_set_points(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
) -> list[float]:
    """Effective set-points for rooms that should drive the zone thermostat.

    Prefer rooms that are outside their effective (active/inactive) threshold.
    Fall back to all rooms with a temperature (or set-point) source when none
    are outside — callers that require demand should gate separately.
    """
    cool = _zone_demand_set_points(coordinator, zone, "cool")
    heat = _zone_demand_set_points(coordinator, zone, "heat")
    if cool or heat:
        return cool + heat

    global_options = coordinator.config.global_options
    values: list[float] = []
    from .open_response import room_open_response_suspend_blocks_conditioning

    for room in coordinator.config.rooms.values():
        if room.zone_id != zone.zone_id:
            continue
        if room_open_response_suspend_blocks_conditioning(coordinator, room):
            continue
        if not room.temperature_entity_id and not room.set_point_source_entity_id:
            continue
        targets = effective_comfort_targets(room, global_options, zone=zone)
        values.append(float(targets["set_point"]))
    return values


async def async_run_demand_call_stage(
    coordinator: FlairZoningCoordinator,
) -> bool:
    """Nudge the zone thermostat when a room needs conditioning (FR-015k).

    Room sensors decide *whether* to call. The write target is the demanding
    room's set-point, clamped so it is always past the linked climate's own
    ambient (cool: ≤ ambient−threshold−1°; heat: ≥ ambient+threshold+1°).

    That covers remote rooms: Nest in the hallway can already be near its
    set-point while Master Bed is still far above/below — ambient-only nudges
    of a couple degrees leave Nest idle; room set-point pulls Nest hard enough
    to move air.
    """
    dirty = False
    offset = (
        float(coordinator.config.global_options.set_point_threshold)
        + DEMAND_CALL_OFFSET_EXTRA
    )

    for zone_id, zone in coordinator.config.zones.items():
        # Zone-agnostic: Main, Upstairs, and any future zone share this path.
        # Mode coverage: HEAT (heat side), COOL (cool side), HEAT_COOL (both).
        runtime = zone.runtime_state

        if runtime.open_response_applied_mode:
            continue

        if zone.hvac_mode == HvacMode.ECO:
            from .eco_mode import evaluate_zone_eco_plan

            plan = evaluate_zone_eco_plan(coordinator, zone)
            if plan.dirty:
                dirty = True
            eco_dirty = await _async_run_eco_demand_call(
                coordinator,
                zone,
                side=plan.side,
                want_fan=plan.want_fan,
            )
            if eco_dirty:
                dirty = True
            continue

        if zone.hvac_mode not in (
            HvacMode.HEAT,
            HvacMode.COOL,
            HvacMode.HEAT_COOL,
        ):
            if runtime.demand_call_active or _has_saved_demand_targets(runtime):
                if await _async_restore_targets(coordinator, zone):
                    dirty = True
            continue

        set_points = _zone_room_set_points(coordinator, zone)
        if not set_points:
            continue

        side = zone_demand_side(coordinator, zone)
        # No room outside its active/inactive threshold — satisfy climate so
        # Nest/ecobee does not keep calling on a stale room set-point.
        if side is None:
            if await _async_satisfy_climate_no_demand(coordinator, zone):
                dirty = True
            continue

        if runtime.user_thermostat_override_active:
            # Nest dial hold — do not nudge for new demand until schedule change.
            continue

        demand_points = _zone_demand_set_points(coordinator, zone, side)
        if not demand_points:
            if await _async_satisfy_climate_no_demand(coordinator, zone):
                dirty = True
            continue

        # Ensure physical climate mode matches zone mode (incl. heat_cool).
        if await _async_ensure_climate_mode(coordinator, zone, zone.hvac_mode):
            dirty = True

        climate = coordinator.bridge.read_climate_snapshot(zone.climate_entity_id)
        if climate is None:
            continue

        # Already calling the right direction — leave Nest alone.
        if _hvac_action_matches(climate.get("hvac_action"), side):
            runtime.demand_call_active = True
            continue

        current = climate.get("current_temperature")
        if current is None:
            continue
        current_f = float(current)
        room_sp = min(demand_points) if side == "cool" else max(demand_points)

        # Drive toward the demanding room's set-point, but always past Nest's
        # own ambient so equipment actually runs (remote-room case: Nest
        # hallway can be satisfied while Master Bed is still far off).
        if side == "cool":
            nudge = min(float(room_sp), current_f - offset)
            if nudge >= current_f - 0.05:
                nudge = current_f - offset
        else:
            nudge = max(float(room_sp), current_f + offset)
            if nudge <= current_f + 0.05:
                nudge = current_f + offset

        high = climate.get("target_temp_high")
        low = climate.get("target_temp_low")
        dual = high is not None or low is not None
        # Nest heat/cool typically needs ≥3°F between low and high.
        band = 3.0

        if dual:
            if side == "cool":
                new_high = nudge
                new_low = float(low) if low is not None else new_high - band
                if new_high - new_low < band:
                    new_low = new_high - band
            else:
                new_low = nudge
                new_high = float(high) if high is not None else new_low + band
                if new_high - new_low < band:
                    new_high = new_low + band
            if (
                low is not None
                and high is not None
                and abs(float(low) - new_low) < 0.05
                and abs(float(high) - new_high) < 0.05
            ):
                # Targets already set, but Nest is idle — keep pushing past
                # ambient so a satisfied Nest sensor cannot stall remote rooms.
                if side == "cool" and current_f <= float(high) + 0.25:
                    new_high = current_f - offset
                    new_low = new_high - band
                elif side == "heat" and current_f >= float(low) - 0.25:
                    new_low = current_f + offset
                    new_high = new_low + band
                else:
                    runtime.demand_call_active = True
                    continue
            if not runtime.demand_call_active:
                runtime.saved_target_temp_high = (
                    float(high) if high is not None else None
                )
                runtime.saved_target_temp_low = float(low) if low is not None else None
                runtime.saved_target_temperature = climate.get("temperature")
            ok = await coordinator.bridge.async_set_climate_temperature(
                zone.climate_entity_id,
                target_temp_high=new_high,
                target_temp_low=new_low,
            )
            if ok:
                mark_pending_write(
                    coordinator,
                    zone.climate_entity_id,
                    "target_temp_high" if side == "cool" else "target_temp_low",
                    (new_low, new_high),
                )
                runtime.demand_call_active = True
                dirty = True
                _LOGGER.info(
                    "Zone %s demand-call %s nudge->low=%s high=%s "
                    "(ambient=%s room_sp=%s)",
                    zone_id,
                    side,
                    new_low,
                    new_high,
                    current_f,
                    room_sp,
                )
        else:
            existing = climate.get("temperature")
            if existing is not None and abs(float(existing) - nudge) < 0.05:
                # Idle with target stuck at Nest ambient — push further.
                if side == "cool" and current_f <= float(existing) + 0.25:
                    nudge = current_f - offset
                elif side == "heat" and current_f >= float(existing) - 0.25:
                    nudge = current_f + offset
                else:
                    runtime.demand_call_active = True
                    continue
            if not runtime.demand_call_active:
                runtime.saved_target_temperature = (
                    float(existing) if existing is not None else None
                )
                runtime.saved_target_temp_high = (
                    float(high) if high is not None else None
                )
                runtime.saved_target_temp_low = float(low) if low is not None else None
            ok = await coordinator.bridge.async_set_climate_temperature(
                zone.climate_entity_id,
                temperature=nudge,
            )
            if ok:
                mark_pending_write(
                    coordinator,
                    zone.climate_entity_id,
                    "temperature",
                    nudge,
                )
                runtime.demand_call_active = True
                dirty = True
                _LOGGER.info(
                    "Zone %s demand-call %s nudge->%s (ambient=%s room_sp=%s)",
                    zone_id,
                    side,
                    nudge,
                    current_f,
                    room_sp,
                )

    return dirty


def _has_saved_demand_targets(runtime: Any) -> bool:
    """True when a demand-call stashed the previous climate target."""
    return (
        runtime.saved_target_temperature is not None
        or runtime.saved_target_temp_high is not None
        or runtime.saved_target_temp_low is not None
    )


async def _async_ensure_climate_mode(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
    mode: HvacMode,
) -> bool:
    """Set climate HVAC mode when it differs; mark pending write."""
    climate = coordinator.bridge.read_climate_snapshot(zone.climate_entity_id)
    if climate is None:
        return False
    current = map_climate_hvac_mode(str(climate.get("state") or ""))
    if current == mode or (mode == HvacMode.FAN and current == HvacMode.FAN):
        return False
    ok = await coordinator.bridge.async_set_climate_hvac_mode(
        zone.climate_entity_id, mode
    )
    if not ok:
        return False
    climate_mode = {
        HvacMode.HEAT: "heat",
        HvacMode.COOL: "cool",
        HvacMode.HEAT_COOL: "heat_cool",
        HvacMode.FAN: "fan_only",
        HvacMode.OFF: "off",
    }.get(mode, str(mode))
    mark_pending_write(coordinator, zone.climate_entity_id, "hvac_mode", climate_mode)
    return True


async def _async_run_eco_demand_call(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
    *,
    side: DemandSide | None,
    want_fan: bool = True,
) -> bool:
    """Eco: fan for equalization/drift; heat/cool + nudge when escalating."""
    dirty = False
    runtime = zone.runtime_state
    global_options = coordinator.config.global_options
    offset = float(global_options.set_point_threshold) + DEMAND_CALL_OFFSET_EXTRA

    if side is None:
        if runtime.demand_call_active or _has_saved_demand_targets(runtime):
            if await _async_restore_targets(coordinator, zone):
                dirty = True
        if want_fan:
            if await _async_ensure_climate_mode(coordinator, zone, HvacMode.FAN):
                dirty = True
                runtime.eco_status = EcoStatus.ACTIVE
        else:
            runtime.eco_status = EcoStatus.SKIPPED
        return dirty

    escalate_mode = HvacMode.COOL if side == "cool" else HvacMode.HEAT
    if await _async_ensure_climate_mode(coordinator, zone, escalate_mode):
        dirty = True
    runtime.eco_status = EcoStatus.ACTIVE

    climate = coordinator.bridge.read_climate_snapshot(zone.climate_entity_id)
    if climate is None:
        return dirty
    if _hvac_action_matches(climate.get("hvac_action"), side):
        return dirty
    current = climate.get("current_temperature")
    if current is None:
        return dirty

    if side == "cool":
        target = float(current) - offset
        high = climate.get("target_temp_high")
        low = climate.get("target_temp_low")
        if high is not None or low is not None:
            new_high = target
            new_low = float(low) if low is not None else None
            if high is not None and abs(float(high) - new_high) < 0.05:
                return dirty
            if not runtime.demand_call_active:
                runtime.saved_target_temp_high = (
                    float(high) if high is not None else None
                )
                runtime.saved_target_temp_low = float(low) if low is not None else None
                runtime.saved_target_temperature = climate.get("temperature")
            ok = await coordinator.bridge.async_set_climate_temperature(
                zone.climate_entity_id,
                target_temp_high=new_high,
                target_temp_low=new_low,
            )
            if ok:
                mark_pending_write(
                    coordinator,
                    zone.climate_entity_id,
                    "target_temp_high",
                    (new_low, new_high),
                )
                runtime.demand_call_active = True
                dirty = True
        else:
            existing = climate.get("temperature")
            if existing is not None and abs(float(existing) - target) < 0.05:
                return dirty
            if not runtime.demand_call_active:
                runtime.saved_target_temperature = (
                    float(existing) if existing is not None else None
                )
                runtime.saved_target_temp_high = None
                runtime.saved_target_temp_low = None
            ok = await coordinator.bridge.async_set_climate_temperature(
                zone.climate_entity_id,
                temperature=target,
            )
            if ok:
                mark_pending_write(
                    coordinator,
                    zone.climate_entity_id,
                    "temperature",
                    target,
                )
                runtime.demand_call_active = True
                dirty = True
    else:
        target = float(current) + offset
        high = climate.get("target_temp_high")
        low = climate.get("target_temp_low")
        if high is not None or low is not None:
            new_low = target
            new_high = float(high) if high is not None else None
            if low is not None and abs(float(low) - new_low) < 0.05:
                return dirty
            if not runtime.demand_call_active:
                runtime.saved_target_temp_high = (
                    float(high) if high is not None else None
                )
                runtime.saved_target_temp_low = float(low) if low is not None else None
                runtime.saved_target_temperature = climate.get("temperature")
            ok = await coordinator.bridge.async_set_climate_temperature(
                zone.climate_entity_id,
                target_temp_high=new_high,
                target_temp_low=new_low,
            )
            if ok:
                mark_pending_write(
                    coordinator,
                    zone.climate_entity_id,
                    "target_temp_low",
                    (new_low, new_high),
                )
                runtime.demand_call_active = True
                dirty = True
        else:
            existing = climate.get("temperature")
            if existing is not None and abs(float(existing) - target) < 0.05:
                return dirty
            if not runtime.demand_call_active:
                runtime.saved_target_temperature = (
                    float(existing) if existing is not None else None
                )
                runtime.saved_target_temp_high = None
                runtime.saved_target_temp_low = None
            ok = await coordinator.bridge.async_set_climate_temperature(
                zone.climate_entity_id,
                temperature=target,
            )
            if ok:
                mark_pending_write(
                    coordinator,
                    zone.climate_entity_id,
                    "temperature",
                    target,
                )
                runtime.demand_call_active = True
                dirty = True
    return dirty


async def _async_satisfy_climate_no_demand(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
) -> bool:
    """Move climate target off ambient so equipment stops when no room is out of band.

    Cool: target = current + slack. Heat: target = current - slack.
    Dual-setpoint climates adjust the active side the same way. Clears
    ``demand_call_active`` so a stale room set-point is not held forever.
    """
    climate = coordinator.bridge.read_climate_snapshot(zone.climate_entity_id)
    if climate is None:
        return False
    current = climate.get("current_temperature")
    if current is None:
        return False
    current_f = float(current)
    slack = max(
        float(coordinator.config.global_options.set_point_threshold),
        1.0,
    )
    mode = zone.hvac_mode
    action = str(climate.get("hvac_action") or "").lower()
    high = climate.get("target_temp_high")
    low = climate.get("target_temp_low")
    dual = high is not None or low is not None

    cool_side = mode == HvacMode.COOL or (
        mode == HvacMode.HEAT_COOL and action in ("cooling", "cool", "idle", "off", "")
    )
    heat_side = mode == HvacMode.HEAT or (
        mode == HvacMode.HEAT_COOL and action in ("heating", "heat")
    )
    if mode == HvacMode.HEAT_COOL and action in ("idle", "off", ""):
        # Prefer satisfying cool band when idle in heat/cool (common Nest case).
        cool_side = True
        heat_side = True

    dirty = False
    if dual:
        new_high = float(high) if high is not None else None
        new_low = float(low) if low is not None else None
        if cool_side or mode == HvacMode.COOL:
            desired_high = current_f + slack
            if new_high is None or new_high < desired_high - 0.05:
                new_high = desired_high
        if heat_side or mode == HvacMode.HEAT:
            desired_low = current_f - slack
            if new_low is None or new_low > desired_low + 0.05:
                new_low = desired_low
        if new_high is not None and new_low is not None and new_low >= new_high:
            mid = current_f
            new_low = mid - slack
            new_high = mid + slack
        if (
            high is not None
            and new_high is not None
            and abs(float(high) - new_high) < 0.05
            and low is not None
            and new_low is not None
            and abs(float(low) - new_low) < 0.05
        ):
            zone.runtime_state.demand_call_active = False
            return False
        ok = await coordinator.bridge.async_set_climate_temperature(
            zone.climate_entity_id,
            target_temp_high=new_high,
            target_temp_low=new_low,
        )
        if not ok:
            return False
        mark_pending_write(
            coordinator,
            zone.climate_entity_id,
            "target_park",
            (new_low, new_high),
        )
        dirty = True
        park_target = (new_low, new_high)
    else:
        existing = climate.get("temperature")
        if mode == HvacMode.HEAT:
            desired = current_f - slack
            needs = existing is None or float(existing) > desired + 0.05
        else:
            # Cool (and heat/cool single-target): raise target above ambient.
            desired = current_f + slack
            needs = existing is None or float(existing) < desired - 0.05
        if not needs:
            zone.runtime_state.demand_call_active = False
            return False
        ok = await coordinator.bridge.async_set_climate_temperature(
            zone.climate_entity_id,
            temperature=desired,
        )
        if not ok:
            return False
        mark_pending_write(
            coordinator,
            zone.climate_entity_id,
            "temperature",
            desired,
        )
        dirty = True
        park_target = desired

    zone.runtime_state.demand_call_active = False
    zone.runtime_state.saved_target_temperature = None
    zone.runtime_state.saved_target_temp_high = None
    zone.runtime_state.saved_target_temp_low = None
    _LOGGER.info(
        "Zone %s satisfied climate at %s; no room outside threshold",
        zone.zone_id,
        park_target,
    )
    return dirty


async def _async_park_climate_if_calling(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
) -> bool:
    """Compatibility wrapper — satisfy climate when no room demand."""
    return await _async_satisfy_climate_no_demand(coordinator, zone)


async def _async_restore_targets(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
) -> bool:
    """Restore saved climate targets after demand clears."""
    runtime = zone.runtime_state
    if not runtime.demand_call_active and not _has_saved_demand_targets(runtime):
        return False

    high = runtime.saved_target_temp_high
    low = runtime.saved_target_temp_low
    temp = runtime.saved_target_temperature
    ok = False
    if high is not None or low is not None:
        ok = await coordinator.bridge.async_set_climate_temperature(
            zone.climate_entity_id,
            target_temp_high=high,
            target_temp_low=low,
        )
        if ok:
            mark_pending_write(
                coordinator,
                zone.climate_entity_id,
                "target_restore",
                (low, high),
            )
    elif temp is not None:
        ok = await coordinator.bridge.async_set_climate_temperature(
            zone.climate_entity_id,
            temperature=temp,
        )
        if ok:
            mark_pending_write(
                coordinator,
                zone.climate_entity_id,
                "temperature",
                temp,
            )

    if not ok:
        _LOGGER.warning("Zone %s demand-call restore failed; will retry", zone.zone_id)
        return False
    runtime.demand_call_active = False
    runtime.saved_target_temperature = None
    runtime.saved_target_temp_high = None
    runtime.saved_target_temp_low = None
    _LOGGER.info("Zone %s demand-call restored climate targets", zone.zone_id)
    return True
