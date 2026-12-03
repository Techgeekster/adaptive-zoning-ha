"""Comfort evaluation: active mode (motion) and comfort state (FR-013, FR-015)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN

from ..models import (
    ActiveReason,
    ComfortState,
    HvacMode,
    ZoningRoom,
)
from ..models.room_runtime import RoomRuntimeState
from ..util.comfort import (
    effective_comfort_targets,
    set_comfort_override,
)
from ..util.inherit import (
    effective_comfort_threshold,
    effective_motion_timeout_minutes as _effective_motion_timeout_minutes,
    effective_set_point_threshold,
)
from ..util.sensors import effective_motion_entity_ids
from ..util.temperature import normalize_temperature
from .vent_override import clear_room_vent_position_overrides

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from ..coordinator import FlairZoningCoordinator
    from ..models.global_options import GlobalOptions

_LOGGER = logging.getLogger(__name__)
    from ..models.zone import ThermostatZone


def effective_motion_timeout_minutes(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> int:
    """Return effective motion timeout in minutes (FR-013 / FR-036)."""
    return _effective_motion_timeout_minutes(room, global_options, zone=zone)


def _read_temperature(
    hass: HomeAssistant,
    entity_id: str | None,
    global_options: GlobalOptions,
) -> float | None:
    """Return temperature converted to the integration unit."""
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return None
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    unit = (
        state.attributes.get("unit_of_measurement") or global_options.temperature_unit
    )
    return normalize_temperature(value, str(unit), global_options.temperature_unit)


def comfort_demands_conditioning(
    comfort_state: ComfortState,
    hvac_mode: HvacMode,
    *,
    eco_cool_ok: bool = False,
) -> bool:
    """Return True when zone mode should act on this comfort position.

    Eco: fan-first toward set-point and heat/cool on min/max — any off-target
    cool/heat side is demand for vents. Legacy FAN + eco_cool_ok still supported
    for older callers; Eco mode ignores eco_cool_ok.
    """
    if comfort_state == ComfortState.AT_TARGET:
        return False

    cool_side = comfort_state in (
        ComfortState.ABOVE_TARGET,
        ComfortState.MAX_VIOLATION,
    )
    heat_side = comfort_state in (
        ComfortState.UNDER_TARGET,
        ComfortState.MIN_VIOLATION,
    )

    if hvac_mode == HvacMode.COOL:
        return cool_side
    if hvac_mode == HvacMode.HEAT:
        return heat_side
    if hvac_mode == HvacMode.HEAT_COOL:
        return cool_side or heat_side
    if hvac_mode == HvacMode.ECO:
        return cool_side or heat_side
    if hvac_mode == HvacMode.FAN:
        return eco_cool_ok and cool_side
    return False


def eco_mode_active(zone: ThermostatZone | None) -> bool:
    """True when the zone HVAC mode is Eco (zoning-only setting)."""
    return zone is not None and zone.hvac_mode == HvacMode.ECO


def effective_eco_mode_enabled(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    override_eco_mode: bool = False,
    zone: ThermostatZone | None = None,
) -> bool:
    """Compatibility wrapper: Eco is zone HVAC mode only (no room bypass)."""
    del room, global_options, override_eco_mode
    return eco_mode_active(zone)


def eco_cooling_favorable(
    hass: HomeAssistant,
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    set_point: float,
    override_eco_mode: bool = False,
    zone: ThermostatZone | None = None,
) -> bool:
    """Deprecated outdoor-gate helper; Eco no longer uses outdoor delta.

    Returns True only when zone is Eco (so legacy FAN+eco_cool_ok call sites
    that pass this into comfort_demands for Eco should prefer HvacMode.ECO).
    """
    del hass, room, global_options, set_point, override_eco_mode
    return eco_mode_active(zone)


def room_outside_active_setpoint_threshold(
    hass: HomeAssistant,
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> bool:
    """True when room temp is outside the *active* set-point band (within min/max)."""
    temperature = _read_temperature(hass, room.temperature_entity_id, global_options)
    if temperature is None:
        return False
    targets = effective_comfort_targets(room, global_options, zone=zone)
    if temperature < targets["min"] or temperature > targets["max"]:
        return False
    threshold = effective_set_point_threshold(room, global_options, zone=zone)
    return abs(temperature - targets["set_point"]) > threshold


def zone_has_active_outside_active_threshold(
    hass: HomeAssistant,
    rooms: list[ZoningRoom] | dict[str, ZoningRoom],
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
    zone_id: str | None = None,
) -> bool:
    """True when an Active room in the zone is outside its active set-point band."""
    zid = zone_id or (zone.zone_id if zone is not None else None)
    room_iter = rooms.values() if isinstance(rooms, dict) else rooms
    for room in room_iter:
        if zid is not None and room.zone_id != zid:
            continue
        if not room.active:
            continue
        if room_outside_active_setpoint_threshold(
            hass, room, global_options, zone=zone
        ):
            return True
    return False


def zones_overriding_inactive_limits(coordinator: FlairZoningCoordinator) -> set[str]:
    """Zones with a room whose current schedule block overrides inactive limits."""
    zones: set[str] = set()
    for room_id, room in coordinator.config.rooms.items():
        runtime = coordinator.room_runtime.get(room_id)
        block_id = runtime.current_schedule_block_id if runtime else None
        if not block_id or not room.schedule_id:
            continue
        schedule = coordinator.config.schedules.get(room.schedule_id)
        if schedule is None:
            continue
        if any(
            block.block_id == block_id and block.override_inactive_limits
            for block in schedule.blocks
        ):
            zones.add(room.zone_id)
    return zones


def evaluate_comfort_state(
    hass: HomeAssistant,
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
    ignore_inactive_setpoint: bool = False,
    ignore_inactive_limits: bool = False,
) -> ComfortState:
    """Derive position comfort state (min/max first, then set-point band).

    When ``ignore_inactive_setpoint`` is True for an Inactive room (zone has an
    Active room outside its active threshold), set-point hysteresis is skipped
    so Active demand takes priority; min/max violations still apply.

    When ``ignore_inactive_limits`` is True (a current schedule block asked to
    override inactive rooms), an Inactive room creates no demand at all while its
    temperature is inside the global safety floor/ceiling.
    """
    temperature = _read_temperature(hass, room.temperature_entity_id, global_options)
    if temperature is None:
        # No sensor → no set-point demand (do not keep a stale above/under).
        return ComfortState.AT_TARGET

    if (
        ignore_inactive_limits
        and not room.active
        and global_options.inactive_override_floor
        <= temperature
        <= global_options.inactive_override_ceiling
    ):
        return ComfortState.AT_TARGET

    targets = effective_comfort_targets(room, global_options, zone=zone)
    threshold = effective_comfort_threshold(room, global_options, zone=zone)
    minimum = targets["min"]
    maximum = targets["max"]
    set_point = targets["set_point"]

    if temperature < minimum:
        return ComfortState.MIN_VIOLATION
    if temperature > maximum:
        return ComfortState.MAX_VIOLATION
    if ignore_inactive_setpoint and not room.active:
        return ComfortState.AT_TARGET
    if abs(temperature - set_point) <= threshold:
        return ComfortState.AT_TARGET
    if temperature > set_point:
        return ComfortState.ABOVE_TARGET
    return ComfortState.UNDER_TARGET


def _motion_detected(
    hass: HomeAssistant,
    room: ZoningRoom,
    *,
    zone: ThermostatZone | None = None,
) -> bool:
    """Return True when any configured motion entity reports on/detected."""
    for entity_id in effective_motion_entity_ids(room, zone):
        state = hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            continue
        value = state.state.lower()
        if value in (STATE_ON, "detected", "motion", "true", "1"):
            return True
        if value not in (STATE_OFF, "clear", "no_motion", "false", "0"):
            # binary_sensor often uses on/off; treat other non-off as motion.
            if value not in ("unknown", "unavailable"):
                return True
    return False


def apply_motion_active_transitions(
    hass: HomeAssistant,
    room: ZoningRoom,
    runtime: RoomRuntimeState,
    global_options: GlobalOptions,
    *,
    now: datetime,
    zone: ThermostatZone | None = None,
) -> bool:
    """Update room active from motion when motion_enabled (FR-013).

    Returns True when active/active_reason changed.
    """
    if not room.motion_enabled or not effective_motion_entity_ids(room, zone):
        return False

    changed = False
    timeout = timedelta(
        minutes=effective_motion_timeout_minutes(room, global_options, zone=zone)
    )

    if _motion_detected(hass, room, zone=zone):
        runtime.last_motion_at = now
        if not room.active or room.active_reason != ActiveReason.MOTION:
            room.active = True
            room.active_reason = ActiveReason.MOTION
            changed = True
        return changed

    if (
        room.active
        and room.active_reason == ActiveReason.MOTION
        and runtime.last_motion_at is not None
        and now - runtime.last_motion_at >= timeout
    ):
        room.active = False
        room.active_reason = None
        reset_room_set_point_to_zone(room, zone=zone, global_options=global_options)
        clear_schedule_set_point_override(runtime, room=room)
        changed = True
    return changed


def set_room_active_manual(
    room: ZoningRoom,
    active: bool,
    *,
    runtime: RoomRuntimeState | None = None,
    zone: ThermostatZone | None = None,
    global_options: GlobalOptions | None = None,
) -> None:
    """User toggled the active switch (FR-012d)."""
    _LOGGER.info(
        "Room %s: manual active override %s (was active=%s, reason=%s)",
        room.name,
        "on" if active else "off",
        room.active,
        room.active_reason,
    )
    room.active = active
    room.active_reason = ActiveReason.MANUAL_OVERRIDE if active else None
    if runtime is not None:
        runtime.manual_override_at = datetime.now().astimezone() if active else None
        from .eco_mode import sync_persisted_room_runtime

        if not active and zone is not None and global_options is not None:
            clear_schedule_set_point_override(runtime, room=room)
            reset_room_set_point_to_zone(room, zone=zone, global_options=global_options)
        else:
            sync_persisted_room_runtime(room, runtime)


def set_room_active_automation(
    room: ZoningRoom,
    active: bool,
    *,
    runtime: RoomRuntimeState | None = None,
) -> None:
    """Explicit automation active control via service (FR-014b)."""
    _LOGGER.info(
        "Room %s: automation active override %s (was active=%s, reason=%s)",
        room.name,
        "on" if active else "off",
        room.active,
        room.active_reason,
    )
    room.active = active
    room.active_reason = ActiveReason.AUTOMATION if active else None
    if runtime is not None:
        runtime.manual_override_at = datetime.now().astimezone() if active else None
        from .eco_mode import sync_persisted_room_runtime

        sync_persisted_room_runtime(room, runtime)


def activate_room_user_set_point(
    room: ZoningRoom,
    *,
    runtime: RoomRuntimeState | None = None,
) -> bool:
    """Activate room for user set-point change (FR-014). Return True if changed."""
    stamped = datetime.now().astimezone()
    if room.active and room.active_reason == ActiveReason.USER_SET_POINT_CHANGE:
        # Refresh hold clock so further dial changes extend the timeout.
        if runtime is not None:
            runtime.manual_override_at = stamped
            from .eco_mode import sync_persisted_room_runtime

            sync_persisted_room_runtime(room, runtime)
        return False
    room.active = True
    room.active_reason = ActiveReason.USER_SET_POINT_CHANGE
    if runtime is not None:
        runtime.manual_override_at = stamped
        from .eco_mode import sync_persisted_room_runtime

        sync_persisted_room_runtime(room, runtime)
    return True


def apply_schedule_temperature_targets(
    room: ZoningRoom,
    *,
    set_point: float | None = None,
    min_temp: float | None = None,
    max_temp: float | None = None,
    schedule_override_active: bool = False,
) -> bool:
    """Apply schedule comfort targets without changing active (FR-014a).

    When ``schedule_override_active`` is True (FR-015g), skip set-point, min,
    and max so a zone/home user edit for the current block is preserved.
    """
    dirty = False
    if schedule_override_active:
        return False
    if set_point is not None:
        set_comfort_override(room, "set_point", float(set_point))
        dirty = True
    if min_temp is not None:
        set_comfort_override(room, "min", float(min_temp))
        dirty = True
    if max_temp is not None:
        set_comfort_override(room, "max", float(max_temp))
        dirty = True
    return dirty


def apply_schedule_active_transition(room: ZoningRoom, *, active: bool) -> bool:
    """Apply schedule active/inactive on a schedule *change event* (FR-018a–b).

    Call only when a new block becomes current (or on HA startup seed). Do not
    call every control cycle — that would wipe user holds (FR-015g).

    Manual overrides and user set-point holds are never overwritten here; they
    clear on timeout or when the schedule block changes (schedule_engine).
    """
    if room.active_reason in (
        ActiveReason.MANUAL_OVERRIDE,
        ActiveReason.USER_SET_POINT_CHANGE,
        ActiveReason.AUTOMATION,
        ActiveReason.MOTION,
    ):
        return False
    if active:
        if room.active and room.active_reason == ActiveReason.SCHEDULE:
            return False
        room.active = True
        room.active_reason = ActiveReason.SCHEDULE
        return True
    if not room.active:
        return False
    room.active = False
    room.active_reason = None
    return True


def reset_room_set_point_to_zone(
    room: ZoningRoom,
    *,
    zone: ThermostatZone | None,
    global_options: GlobalOptions,
) -> bool:
    """Set the room set-point to the zone effective set-point (inactive reset)."""
    from ..models import InheritTriState
    from ..util.inherit import effective_zone_float

    zone_sp = float(
        effective_zone_float(zone, global_options, "set_point", "default_set_point")
    )
    current_override = room.inheritable_overrides.set_point
    if (
        current_override != InheritTriState.INHERIT
        and abs(float(current_override) - zone_sp) < 0.05
    ):
        return False
    set_comfort_override(room, "set_point", zone_sp)
    return True


def deactivate_room_and_reset_to_zone(
    room: ZoningRoom,
    runtime: RoomRuntimeState,
    *,
    zone: ThermostatZone | None,
    global_options: GlobalOptions,
    reset_set_point: bool = True,
) -> bool:
    """Mark room inactive.

    Reset the set-point to the zone default only when no schedule block is
    current. An inactive block still owns its own set-point.
    """
    dirty = False
    if room.active or room.active_reason is not None:
        room.active = False
        room.active_reason = None
        dirty = True
    runtime.manual_override_at = None
    if clear_schedule_set_point_override(runtime, room=room):
        dirty = True
    from .eco_mode import sync_persisted_room_runtime

    sync_persisted_room_runtime(room, runtime)
    if reset_set_point and reset_room_set_point_to_zone(
        room, zone=zone, global_options=global_options
    ):
        dirty = True
    return dirty


def apply_user_set_point_change(
    room: ZoningRoom,
    runtime: RoomRuntimeState,
    set_point: float,
    *,
    coordinator: FlairZoningCoordinator | None = None,
    set_point_source: str = "user",
) -> bool:
    """Persist user set-point, schedule override, and activate room (FR-014/015g).

    Also clears transient vent position overrides (FR-015l). When ``coordinator``
    is provided, clearance events are fired for each cleared vent.

    Zoning UI / HA room set-point edits (``set_point_source='user'``) end any
    active zone **user thermostat override** so schedule or another room can
    drive the Nest again. Nest dial sync passes ``user_thermostat`` and keeps
    the override that ``apply_user_climate_change`` just started.

    Override eco-mode is NOT cleared here (only schedule or explicit switch).
    """
    if coordinator is not None:
        previous_set_point = effective_comfort_targets(
            room,
            coordinator.config.global_options,
            zone=coordinator.config.zones.get(room.zone_id),
        )["set_point"]
        _LOGGER.info(
            "Room %s: set-point override %s -> %s (source=%s, was active=%s, reason=%s)",
            room.name,
            previous_set_point,
            set_point,
            set_point_source,
            room.active,
            room.active_reason,
        )
    else:
        _LOGGER.info(
            "Room %s: set-point override -> %s (source=%s)",
            room.name,
            set_point,
            set_point_source,
        )
    if coordinator is not None and set_point_source == "user":
        from .thermostat_sync import clear_user_thermostat_override_for_zone

        clear_user_thermostat_override_for_zone(coordinator, room.zone_id)

    cleared = clear_room_vent_position_overrides(runtime)
    if cleared and coordinator is not None:
        from .vent_override import fire_vent_position_override_cleared

        fire_vent_position_override_cleared(coordinator, room.room_id, cleared)
    set_comfort_override(room, "set_point", float(set_point))
    runtime.schedule_override_active = True
    from .eco_mode import sync_persisted_room_runtime

    sync_persisted_room_runtime(room, runtime)
    activate_room_user_set_point(room, runtime=runtime)
    return True


def clear_schedule_set_point_override(
    runtime: RoomRuntimeState,
    *,
    room: ZoningRoom | None = None,
) -> bool:
    """Clear FR-015g schedule set-point override (next schedule change event)."""
    if not runtime.schedule_override_active:
        return False
    runtime.schedule_override_active = False
    if room is not None:
        from .eco_mode import sync_persisted_room_runtime

        sync_persisted_room_runtime(room, runtime)
    return True


async def async_run_comfort_stage(coordinator: FlairZoningCoordinator) -> bool:
    """Evaluate motion + comfort state for all rooms. Return True if config dirty."""
    dirty = False
    now = datetime.now().astimezone()
    global_options = coordinator.config.global_options

    # Per zone: Active rooms outside active threshold suppress inactive set-point need.
    active_priority_zones: set[str] = set()
    for zone_id, zone in coordinator.config.zones.items():
        if zone_has_active_outside_active_threshold(
            coordinator.hass,
            coordinator.config.rooms,
            global_options,
            zone=zone,
            zone_id=zone_id,
        ):
            active_priority_zones.add(zone_id)

    override_zones = zones_overriding_inactive_limits(coordinator)

    for room_id, room in coordinator.config.rooms.items():
        zone = coordinator.config.zones.get(room.zone_id)
        runtime = coordinator.room_runtime.setdefault(room_id, RoomRuntimeState())
        previous_active = room.active
        if apply_motion_active_transitions(
            coordinator.hass,
            room,
            runtime,
            global_options,
            now=now,
            zone=zone,
        ):
            dirty = True
            coordinator.events.fire_room_active_changed(
                room,
                previous_active=previous_active,
                zone=zone,
            )

        previous = room.comfort_state
        room.comfort_state = evaluate_comfort_state(
            coordinator.hass,
            room,
            global_options,
            zone=zone,
            ignore_inactive_setpoint=room.zone_id in active_priority_zones,
            ignore_inactive_limits=room.zone_id in override_zones,
        )
        if room.comfort_state != previous:
            if coordinator.events.fire_room_comfort_state_changed(
                room,
                comfort_state=str(room.comfort_state),
                previous_comfort_state=str(previous),
                zone=zone,
            ):
                dirty = True
    return dirty
