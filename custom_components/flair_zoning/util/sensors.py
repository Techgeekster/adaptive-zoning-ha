"""Effective motion and entry sensor resolution (zone → room)."""

from __future__ import annotations

from ..models import ThermostatZone, WindowDoorSensor, ZoningRoom
from .inherit import is_inherit


def zone_motion_entity_ids_raw(zone: ThermostatZone | None) -> list[str]:
    """Motion entity ids stored on a zone (safe for pre-migration instances)."""
    if zone is None:
        return []
    return list(getattr(zone, "motion_entity_ids", None) or [])


def zone_window_door_sensors_raw(
    zone: ThermostatZone | None,
) -> list[WindowDoorSensor]:
    """Entry sensors stored on a zone (safe for pre-migration instances)."""
    if zone is None:
        return []
    return list(getattr(zone, "window_door_sensors", None) or [])


def _zone_sensor_source(overrides: object, field: str) -> str:
    raw = getattr(overrides, field, "inherit")
    if is_inherit(raw):
        return "inherit"
    return "custom"


def _zone_motion_entity_ids(zone: ThermostatZone | None) -> list[str]:
    if zone is None:
        return []
    if is_inherit(
        getattr(zone.inheritable_overrides, "motion_entity_ids_source", "inherit")
    ):
        return []
    return [entity_id for entity_id in zone_motion_entity_ids_raw(zone) if entity_id]


def _zone_window_door_sensors(zone: ThermostatZone | None) -> list[WindowDoorSensor]:
    if zone is None:
        return []
    if is_inherit(
        getattr(zone.inheritable_overrides, "entry_entity_ids_source", "inherit")
    ):
        return []
    return [sensor for sensor in zone_window_door_sensors_raw(zone) if sensor.entity_id]


def effective_motion_entity_ids(
    room: ZoningRoom, zone: ThermostatZone | None
) -> list[str]:
    """Room motion sensors, inheriting from zone when configured."""
    overrides = room.inheritable_overrides
    if getattr(overrides, "motion_entity_ids_source", "inherit") != "custom":
        return _zone_motion_entity_ids(zone)
    return [entity_id for entity_id in room.motion_entity_ids if entity_id]


def effective_window_door_sensors(
    room: ZoningRoom, zone: ThermostatZone | None
) -> list[WindowDoorSensor]:
    """Room entry sensors, inheriting from zone when configured."""
    overrides = room.inheritable_overrides
    if getattr(overrides, "entry_entity_ids_source", "inherit") != "custom":
        return _zone_window_door_sensors(zone)
    return [sensor for sensor in room.window_door_sensors if sensor.entity_id]


def room_uses_custom_motion_entities(room: ZoningRoom) -> bool:
    return (
        getattr(room.inheritable_overrides, "motion_entity_ids_source", "inherit")
        == "custom"
    )


def room_uses_custom_entry_entities(room: ZoningRoom) -> bool:
    return (
        getattr(room.inheritable_overrides, "entry_entity_ids_source", "inherit")
        == "custom"
    )


def zone_uses_custom_motion_entities(zone: ThermostatZone) -> bool:
    return (
        _zone_sensor_source(zone.inheritable_overrides, "motion_entity_ids_source")
        == "custom"
    )


def zone_uses_custom_entry_entities(zone: ThermostatZone) -> bool:
    return (
        _zone_sensor_source(zone.inheritable_overrides, "entry_entity_ids_source")
        == "custom"
    )


def _ensure_attr(obj: object, name: str, default: object) -> None:
    """Set a missing attribute on legacy in-memory model instances."""
    try:
        getattr(obj, name)
    except AttributeError:
        object.__setattr__(obj, name, default)


def repair_sensor_model_fields(
    zones: dict[str, ThermostatZone],
    rooms: dict[str, ZoningRoom],
) -> None:
    """Patch in-memory zone/room models after a hot reload (new fields on old instances)."""
    for zone in zones.values():
        _ensure_attr(zone, "motion_entity_ids", [])
        _ensure_attr(zone, "window_door_sensors", [])
        ov = zone.inheritable_overrides
        for field in ("motion_entity_ids_source", "entry_entity_ids_source"):
            if not hasattr(ov, field):
                object.__setattr__(ov, field, "inherit")
            else:
                raw = getattr(ov, field)
                if not isinstance(raw, str):
                    object.__setattr__(
                        ov, field, "inherit" if is_inherit(raw) else "custom"
                    )
    for room in rooms.values():
        ov = room.inheritable_overrides
        for field in ("motion_entity_ids_source", "entry_entity_ids_source"):
            if not hasattr(ov, field):
                object.__setattr__(ov, field, "inherit")
