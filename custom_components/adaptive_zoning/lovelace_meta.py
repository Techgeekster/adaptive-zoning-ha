"""Authoritative entity IDs and options for Lovelace strategy generation."""

from __future__ import annotations

from typing import Any

from .control.runtime_tracker import RUNTIME_SENSOR_MODES
from .device_registry import (
    manual_vent_position_unique_id,
    room_entity_object_id,
    smart_vent_obstructed_unique_id,
    smart_vent_position_override_unique_id,
    window_door_sensor_open_response_unique_id,
    zone_entity_object_id,
    zone_runtime_unique_id,
)
from .models import ThermostatZone, VentZoningType, ZoningRoom
from .models.global_options import GlobalOptions
from .util.sensors import (
    effective_motion_entity_ids,
    effective_window_door_sensors,
    repair_sensor_model_fields,
    room_uses_custom_entry_entities,
    zone_motion_entity_ids_raw,
    zone_window_door_sensors_raw,
)
from .util.slug import make_entity_slug

ROOM_INHERIT_SELECT_FIELDS = (
    "set_point_source",
    "min_source",
    "max_source",
    "sensor_fallback",
    "vent_fallback",
    "open_response",
    "set_point_threshold",
    "inactive_set_point_threshold",
    "motion_timeout",
    "motion_entity_source",
    "entry_entity_source",
)
ZONE_INHERIT_SELECT_FIELDS = (
    "max_restriction_ratio_source",
    "set_point_threshold_source",
    "inactive_set_point_threshold_source",
    "eco_adjustment_period_minutes_source",
    "sensor_fallback",
    "vent_fallback",
    "open_response",
    "motion_entity_source",
    "entry_entity_source",
)


def _eid(platform: str, object_id: str) -> str:
    return f"{platform}.{object_id}"


def room_entity_groups(room: ZoningRoom) -> dict[str, list[str]]:
    """Grouped room entity IDs for strategy cards."""
    climate = _eid("climate", room_entity_object_id(room, "climate"))
    status = [
        _eid("switch", room_entity_object_id(room, "active")),
        _eid("switch", room_entity_object_id(room, "override_eco_mode")),
        _eid("sensor", room_entity_object_id(room, "active_reason")),
        _eid("sensor", room_entity_object_id(room, "comfort_state")),
        _eid("sensor", room_entity_object_id(room, "temperature")),
        _eid("sensor", room_entity_object_id(room, "status")),
        _eid("sensor", room_entity_object_id(room, "holding_until")),
        _eid("binary_sensor", room_entity_object_id(room, "user_override")),
        _eid("button", room_entity_object_id(room, "return_to_auto")),
    ]
    comfort = [
        _eid("number", room_entity_object_id(room, field))
        for field in ("set_point", "min", "max")
    ]
    comfort.append(
        _eid("number", room_entity_object_id(room, "set_point_threshold_custom"))
    )
    comfort.append(
        _eid(
            "number",
            room_entity_object_id(room, "inactive_set_point_threshold_custom"),
        )
    )
    controls = [
        _eid("select", room_entity_object_id(room, field))
        for field in ROOM_INHERIT_SELECT_FIELDS
    ]
    vents: list[str] = []
    for vent in room.vents:
        if vent.vent_zoning_type == VentZoningType.MANUAL:
            vents.append(_eid("select", manual_vent_position_unique_id(vent)))
        elif vent.vent_zoning_type == VentZoningType.SMART:
            vents.append(_eid("select", smart_vent_obstructed_unique_id(vent)))
            vents.append(
                _eid("select", smart_vent_position_override_unique_id(vent))
            )
    openings: list[str] = [
        sensor.entity_id
        for sensor in room.window_door_sensors
        if sensor.entity_id
    ]
    opening_controls: list[str] = [
        _eid("select", window_door_sensor_open_response_unique_id(sensor.entity_id))
        for sensor in room.window_door_sensors
        if sensor.entity_id
    ]
    fallbacks = [
        _eid("select", room_entity_object_id(room, field))
        for field in ("sensor_fallback", "vent_fallback", "open_response")
    ]
    motion = [
        _eid("switch", room_entity_object_id(room, "motion_enabled")),
        _eid("select", room_entity_object_id(room, "motion_timeout")),
        *[
            entity_id
            for entity_id in room.motion_entity_ids
            if entity_id
        ],
    ]
    return {
        "climate": climate,
        "status": status,
        "comfort": comfort,
        "controls": controls,
        "fallbacks": fallbacks,
        "motion": motion,
        "vents": vents,
        "openings": openings,
        "opening_controls": opening_controls,
        "vent_covers": [
            vent.entity_id
            for vent in room.vents
            if vent.entity_id and str(vent.entity_id).startswith("cover.")
        ],
        "all": [climate] + status + comfort + controls + vents + openings
        + [
            vent.entity_id
            for vent in room.vents
            if vent.entity_id and str(vent.entity_id).startswith("cover.")
        ],
    }


def zone_entity_groups(zone: ThermostatZone) -> dict[str, list[str]]:
    """Grouped zone entity IDs for strategy cards."""
    status = [
        _eid("sensor", zone_entity_object_id(zone, "status")),
        _eid("sensor", zone_entity_object_id(zone, "hvac_action")),
        *[
            _eid("sensor", zone_runtime_unique_id(zone, mode))
            for mode in RUNTIME_SENSOR_MODES
        ],
        _eid("binary_sensor", zone_entity_object_id(zone, "user_thermostat_override")),
        _eid("switch", zone_entity_object_id(zone, "restriction_ratio_risk_acked")),
    ]
    controls = [
        _eid("select", zone_entity_object_id(zone, "hvac_mode")),
        _eid("select", zone_entity_object_id(zone, "fan_mode")),
        *[
            _eid("select", zone_entity_object_id(zone, field))
            for field in ZONE_INHERIT_SELECT_FIELDS
        ],
        _eid("number", zone_entity_object_id(zone, "max_restriction_ratio")),
        _eid("number", zone_entity_object_id(zone, "set_point_threshold")),
        _eid("number", zone_entity_object_id(zone, "inactive_set_point_threshold")),
        _eid("number", zone_entity_object_id(zone, "eco_adjustment_period_minutes")),
        _eid("select", zone_entity_object_id(zone, "suspend_zone_mode")),
    ]
    linked_climate = zone.climate_entity_id or None
    safety = [
        "binary_sensor.flair_zoning_structure_manual_ok",
        _eid("binary_sensor", zone_entity_object_id(zone, "user_thermostat_override")),
    ]
    return {
        "status": status,
        "controls": controls,
        "linked_climate": linked_climate,
        "safety": safety,
        "fallbacks": [
            _eid("select", zone_entity_object_id(zone, field))
            for field in ("sensor_fallback", "vent_fallback", "open_response")
        ],
        "all": status + controls,
    }


def room_window_door_items(
    room: ZoningRoom, *, zone: ThermostatZone | None = None
) -> list[dict[str, Any]]:
    """Window/door sensor + open-response override controls for the room UI."""
    if not room_uses_custom_entry_entities(room):
        return []
    items: list[dict[str, Any]] = []
    for index, sensor in enumerate(room.window_door_sensors, start=1):
        if not sensor.entity_id:
            continue
        items.append(
            {
                "name": sensor.entity_id.split(".", 1)[-1].replace("_", " "),
                "entity": sensor.entity_id,
                "sensor_entity_id": sensor.entity_id,
                "controls": [
                    _eid(
                        "select",
                        window_door_sensor_open_response_unique_id(sensor.entity_id),
                    )
                ],
            }
        )
    return items


def room_motion_items(room: ZoningRoom) -> dict[str, Any]:
    """Motion-based active mode controls and linked sensor entities."""
    return {
        "motion_enabled_entity": _eid(
            "switch", room_entity_object_id(room, "motion_enabled")
        ),
        "motion_timeout_entity": _eid(
            "select", room_entity_object_id(room, "motion_timeout")
        ),
        "motion_entity_source_entity": _eid(
            "select", room_entity_object_id(room, "motion_entity_source")
        ),
        "entry_entity_source_entity": _eid(
            "select", room_entity_object_id(room, "entry_entity_source")
        ),
        "motion_sensor_entities": [
            entity_id for entity_id in room.motion_entity_ids if entity_id
        ],
    }


def zone_sensor_items(zone: ThermostatZone) -> dict[str, Any]:
    """Zone-level motion and entry sensor override controls."""
    return {
        "motion_entity_source_entity": _eid(
            "select", zone_entity_object_id(zone, "motion_entity_source")
        ),
        "entry_entity_source_entity": _eid(
            "select", zone_entity_object_id(zone, "entry_entity_source")
        ),
    }


def room_vent_items(room: ZoningRoom) -> list[dict[str, Any]]:
    """Vent cover + control entity ids for the room UI."""
    items: list[dict[str, Any]] = []
    for index, vent in enumerate(room.vents, start=1):
        controls: list[str] = []
        if vent.vent_zoning_type == VentZoningType.MANUAL:
            controls.append(_eid("select", manual_vent_position_unique_id(vent)))
        elif vent.vent_zoning_type == VentZoningType.SMART:
            controls.append(_eid("select", smart_vent_obstructed_unique_id(vent)))
            controls.append(
                _eid("select", smart_vent_position_override_unique_id(vent))
            )
        items.append(
            {
                "name": vent.name or f"Vent {index}",
                "entity": vent.entity_id,
                "cover_entity_id": vent.entity_id,
                "vent_zoning_type": str(vent.vent_zoning_type),
                "smart": vent.vent_zoning_type == VentZoningType.SMART,
                "controls": controls,
            }
        )
    return items


def build_lovelace_config(
    *,
    entry_id: str,
    global_options: GlobalOptions,
    zones: dict[str, ThermostatZone],
    rooms: dict[str, ZoningRoom],
) -> dict[str, Any]:
    """Return full Lovelace strategy metadata."""
    repair_sensor_model_fields(zones, rooms)
    zone_payload = []
    for zone in sorted(zones.values(), key=lambda z: z.name.lower()):
        motion_ids = zone_motion_entity_ids_raw(zone)
        entry_sensors = zone_window_door_sensors_raw(zone)
        motion_source = getattr(
            zone.inheritable_overrides, "motion_entity_ids_source", "inherit"
        )
        entry_source = getattr(
            zone.inheritable_overrides, "entry_entity_ids_source", "inherit"
        )
        zone_payload.append(
            {
                "zone_id": zone.zone_id,
                "name": zone.name,
                "slug": make_entity_slug(zone.name),
                "hvac_mode": str(zone.hvac_mode),
                "climate_entity_id": zone.climate_entity_id,
                "motion_entity_ids": list(motion_ids),
                "window_door_entity_ids": [
                    sensor.entity_id for sensor in entry_sensors if sensor.entity_id
                ],
                "motion_entity_ids_source": motion_source,
                "entry_entity_ids_source": entry_source,
                "effective_motion_entity_ids": [
                    entity_id
                    for entity_id in motion_ids
                    if entity_id and motion_source == "custom"
                ],
                "effective_window_door_entity_ids": [
                    sensor.entity_id
                    for sensor in entry_sensors
                    if sensor.entity_id and entry_source == "custom"
                ],
                "entities": zone_entity_groups(zone),
                "sensor_items": zone_sensor_items(zone),
            }
        )
    room_payload = []
    for room in sorted(
        rooms.values(),
        key=lambda r: (getattr(r, "sort_index", 0), r.name.lower()),
    ):
        zone = zones.get(room.zone_id)
        effective_motion = effective_motion_entity_ids(room, zone)
        effective_entry = effective_window_door_sensors(room, zone)
        room_payload.append(
            {
                "room_id": room.room_id,
                "name": room.name,
                "slug": make_entity_slug(room.name),
                "zone_id": room.zone_id,
                "schedule_id": room.schedule_id,
                "sort_index": getattr(room, "sort_index", 0),
                "has_temperature": bool(room.temperature_entity_id),
                "temperature_entity_id": room.temperature_entity_id,
                "motion_entity_ids": list(room.motion_entity_ids),
                "window_door_entity_ids": [
                    sensor.entity_id
                    for sensor in room.window_door_sensors
                    if sensor.entity_id
                ],
                "motion_entity_ids_source": (
                    room.inheritable_overrides.motion_entity_ids_source
                ),
                "entry_entity_ids_source": (
                    room.inheritable_overrides.entry_entity_ids_source
                ),
                "effective_motion_entity_ids": effective_motion,
                "effective_window_door_entity_ids": [
                    sensor.entity_id for sensor in effective_entry if sensor.entity_id
                ],
                "role": str(room.role),
                "entities": room_entity_groups(room),
                "vent_items": room_vent_items(room),
                "window_door_items": room_window_door_items(room, zone=zone),
                "motion_items": room_motion_items(room),
            }
        )
    return {
        "entry_id": entry_id,
        "global_options": global_options.to_dict(),
        "global_entities": {
            "safety": [
                "binary_sensor.flair_zoning_structure_manual_ok",
                "binary_sensor.flair_zoning_hvac_clash",
            ],
        },
        "zones": zone_payload,
        "rooms": room_payload,
    }


def resolve_by_friendly_name(
    items: list[dict[str, Any]], name: str, *, kind: str
) -> dict[str, Any]:
    """Resolve case-insensitively; error on missing or duplicate names."""
    needle = str(name or "").strip().lower()
    if not needle:
        return {"error": f"{kind} name is required"}
    matches = [item for item in items if str(item.get("name", "")).lower() == needle]
    if not matches:
        return {"error": f"Unknown {kind}: {name}"}
    if len(matches) > 1:
        return {"error": f"Duplicate {kind} name: {name}"}
    return {"item": matches[0]}
