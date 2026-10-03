"""Global → Zone → Room inheritance resolution."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..models import HvacMode, InheritTriState, OpenResponse, ZoningRoom
from ..models.global_options import GlobalOptions
from ..models.zone import ThermostatZone
from ..models.zone_overrides import ZoneInheritableOverrides

if TYPE_CHECKING:
    pass


def is_inherit(value: object) -> bool:
    """True when a value means inherit from the parent layer."""
    return value == InheritTriState.INHERIT or value == "inherit"


def resolve_float_chain(
    room_value: InheritTriState | float,
    zone_value: InheritTriState | float,
    global_value: float,
) -> float:
    """Room → zone → global for float settings."""
    if not is_inherit(room_value):
        return float(room_value)
    if not is_inherit(zone_value):
        return float(zone_value)
    return float(global_value)


def resolve_int_chain(
    room_value: InheritTriState | int,
    zone_value: InheritTriState | int,
    global_value: int,
) -> int:
    """Room → zone → global for int settings."""
    if not is_inherit(room_value):
        return int(room_value)
    if not is_inherit(zone_value):
        return int(zone_value)
    return int(global_value)


def resolve_tri_chain(
    room_value: InheritTriState,
    zone_value: InheritTriState,
    global_default: InheritTriState,
) -> InheritTriState:
    """Resolve tri-state to enabled/disabled using zone then global defaults."""
    if room_value != InheritTriState.INHERIT:
        return room_value
    if zone_value != InheritTriState.INHERIT:
        return zone_value
    return global_default


def resolve_tri_to_bool(
    room_value: InheritTriState,
    zone_value: InheritTriState,
    global_default: InheritTriState,
) -> bool:
    """Resolve inherit chain to a bool (enabled=True)."""
    effective = resolve_tri_chain(room_value, zone_value, global_default)
    return effective == InheritTriState.ENABLED


def zone_overrides(zone: ThermostatZone | None) -> ZoneInheritableOverrides:
    """Return zone overrides or an all-inherit placeholder."""
    if zone is None:
        return ZoneInheritableOverrides()
    return zone.inheritable_overrides


def effective_zone_float(
    zone: ThermostatZone | None,
    global_options: GlobalOptions,
    field: str,
    global_attr: str,
) -> float:
    """Zone → global for a float override field."""
    overrides = zone_overrides(zone)
    value = getattr(overrides, field)
    if not is_inherit(value):
        return float(value)
    return float(getattr(global_options, global_attr))


def effective_zone_max_restriction_ratio(
    zone: ThermostatZone | None,
    global_options: GlobalOptions,
) -> float:
    """Effective back-pressure ratio for a zone (FR-006)."""
    return effective_zone_float(
        zone,
        global_options,
        "max_restriction_ratio",
        "max_restriction_ratio",
    )


def effective_zone_obstructed_weight(
    zone: ThermostatZone | None,
    global_options: GlobalOptions,
) -> float:
    """Effective obstructed weight for a zone."""
    return effective_zone_float(
        zone,
        global_options,
        "obstructed_back_pressure_weight",
        "obstructed_back_pressure_weight",
    )


def effective_eco_adjustment_period_minutes(
    zone: ThermostatZone | None,
    global_options: GlobalOptions,
) -> float:
    """Minutes of Eco fan equalization/drift before compressor escalate (zone→global)."""
    return effective_zone_float(
        zone,
        global_options,
        "eco_adjustment_period_minutes",
        "eco_adjustment_period_minutes",
    )


def effective_eco_adjustment_period_hours(
    zone: ThermostatZone | None,
    global_options: GlobalOptions,
) -> float:
    """Compatibility wrapper returning hours (minutes / 60)."""
    return effective_eco_adjustment_period_minutes(zone, global_options) / 60.0


def effective_comfort_value(
    room: ZoningRoom,
    global_options: GlobalOptions,
    field: str,
    *,
    zone: ThermostatZone | None = None,
) -> float:
    """Return effective set_point, min, or max (room → zone → global)."""
    room_val = getattr(room.inheritable_overrides, field)
    zone_val = getattr(zone_overrides(zone), field)
    global_val = getattr(global_options, f"default_{field}")
    return resolve_float_chain(room_val, zone_val, global_val)


def effective_comfort_targets(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> dict[str, float]:
    """Return effective set_point, min, and max for a room."""
    return {
        field: effective_comfort_value(room, global_options, field, zone=zone)
        for field in ("set_point", "min", "max")
    }


def effective_set_point_threshold(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> float:
    """Effective active-room set-point threshold (room → zone → global)."""
    return resolve_float_chain(
        room.inheritable_overrides.set_point_threshold,
        zone_overrides(zone).set_point_threshold,
        global_options.set_point_threshold,
    )


def effective_inactive_set_point_threshold(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> float:
    """Effective inactive-room set-point threshold (room → zone → global)."""
    return resolve_float_chain(
        room.inheritable_overrides.inactive_set_point_threshold,
        zone_overrides(zone).inactive_set_point_threshold,
        global_options.inactive_set_point_threshold,
    )


def effective_comfort_threshold(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> float:
    """Return active or inactive threshold based on room active state."""
    if room.active:
        return effective_set_point_threshold(room, global_options, zone=zone)
    return effective_inactive_set_point_threshold(room, global_options, zone=zone)


def effective_motion_timeout_minutes(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> int:
    """Effective motion timeout minutes."""
    return resolve_int_chain(
        room.inheritable_overrides.motion_timeout_minutes,
        zone_overrides(zone).motion_timeout_minutes,
        global_options.motion_timeout_minutes_default,
    )


def effective_connection_alert_grace_minutes(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> int:
    """Grace period used for sensor/vent fallback (room→zone→global)."""
    return resolve_int_chain(
        InheritTriState.INHERIT,  # room has no grace override field today
        zone_overrides(zone).connection_alert_grace_minutes,
        global_options.connection_alert_grace_minutes,
    )


def effective_open_response(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> OpenResponse:
    """Effective open window/door response for a room."""
    room_val = room.inheritable_overrides.open_window_door_response
    if not is_inherit(room_val) and isinstance(room_val, OpenResponse):
        return room_val
    zone_val = zone_overrides(zone).open_window_door_response
    if not is_inherit(zone_val) and isinstance(zone_val, OpenResponse):
        return zone_val
    return global_options.open_window_door_response_default


def effective_eco_mode_enabled(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
    override_eco_mode: bool = False,
) -> bool:
    """Whether Eco applies — zone HVAC mode Eco only (no room bypass)."""
    del room, global_options, override_eco_mode
    return zone is not None and zone.hvac_mode == HvacMode.ECO


def effective_sensor_fallback_enabled(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> bool:
    """Effective sensor fallback enabled flag."""
    return resolve_tri_to_bool(
        room.inheritable_overrides.sensor_fallback,
        zone_overrides(zone).sensor_fallback,
        global_options.sensor_fallback_default,
    )


def effective_vent_fallback_enabled(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    zone: ThermostatZone | None = None,
) -> bool:
    """Effective vent fallback enabled flag."""
    return resolve_tri_to_bool(
        room.inheritable_overrides.vent_fallback,
        zone_overrides(zone).vent_fallback,
        global_options.vent_fallback_default,
    )


def reset_room_overrides_to_inherit(room: ZoningRoom) -> None:
    """Reset room policy inheritable overrides to inherit.

    Preserves comfort band ``set_point`` / ``min`` / ``max`` (SC-027 / FR-036b).
    Does not touch runtime / transient user overrides.
    """
    ov = room.inheritable_overrides
    ov.set_point_threshold = InheritTriState.INHERIT
    ov.inactive_set_point_threshold = InheritTriState.INHERIT
    ov.eco_mode = InheritTriState.INHERIT
    ov.sensor_fallback = InheritTriState.INHERIT
    ov.vent_fallback = InheritTriState.INHERIT
    ov.motion_timeout_minutes = InheritTriState.INHERIT
    ov.open_window_door_response = InheritTriState.INHERIT
    ov.motion_entity_ids_source = "inherit"
    ov.entry_entity_ids_source = "inherit"


def reapply_globals_to_config(
    zones: dict[str, ThermostatZone], rooms: dict[str, ZoningRoom]
) -> None:
    """Reset all zone and room policy inheritable overrides to inherit.

    Preserves comfort ``set_point`` / ``min`` / ``max`` and does not clear
    transient user overrides (schedule set-point, Bypass eco, thermostat /
    fan holds, vent position locks).
    """
    for zone in zones.values():
        zone.inheritable_overrides.reset_to_inherit(preserve_comfort=True)
    for room in rooms.values():
        reset_room_overrides_to_inherit(room)


def reapply_zone_to_rooms(
    zone_id: str,
    rooms: dict[str, ZoningRoom],
) -> int:
    """Reset rooms in a zone to inherit. Return count reset."""
    count = 0
    for room in rooms.values():
        if room.zone_id != zone_id:
            continue
        reset_room_overrides_to_inherit(room)
        count += 1
    return count
