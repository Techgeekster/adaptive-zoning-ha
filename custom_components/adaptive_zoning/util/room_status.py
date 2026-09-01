"""Build FR-027 room status JSON payloads."""

from __future__ import annotations

from typing import Any

from ..models import InheritTriState, ZoningRoom
from ..models.global_options import GlobalOptions
from ..models.room_runtime import RoomRuntimeState
from ..util.comfort import (
    effective_comfort_targets,
    effective_inactive_set_point_threshold,
    effective_set_point_threshold,
)
from ..util.inherit import effective_comfort_threshold
from ..util.user_override import (
    room_user_override_active,
    room_user_override_reasons,
    zone_user_thermostat_override_for_room,
)


def build_room_status(
    room: ZoningRoom,
    global_options: GlobalOptions,
    runtime: RoomRuntimeState,
    *,
    reported_positions: dict[str, str | None] | None = None,
    zone=None,
) -> dict[str, Any]:
    """Return room status attributes for the status sensor (FR-027)."""
    targets = effective_comfort_targets(room, global_options, zone=zone)
    threshold = effective_comfort_threshold(room, global_options, zone=zone)
    active_threshold = effective_set_point_threshold(room, global_options, zone=zone)
    inactive_threshold = effective_inactive_set_point_threshold(
        room, global_options, zone=zone
    )
    overrides = room.inheritable_overrides
    reported = reported_positions or {}

    vents = []
    for vent in room.vents:
        override = None
        if vent.entity_id:
            locked = runtime.vent_position_overrides.get(vent.entity_id)
            if locked is not None:
                override = str(locked)
        entry = {
            "entity_id": vent.entity_id,
            "name": vent.name,
            "vent_zoning_type": str(vent.vent_zoning_type),
            "commanded_position": str(vent.position),
            "reported_position": reported.get(vent.entity_id),
            "obstructed_overlay": bool(vent.obstructed_overlay),
            "position_override": override,
            "duct_pressure_entity_id": vent.duct_pressure_entity_id,
        }
        vents.append(entry)

    return {
        "room_id": room.room_id,
        "zone_id": room.zone_id,
        "area_id": room.area_id,
        "name": room.name,
        "active": room.active,
        "has_temperature": bool(room.temperature_entity_id),
        "reason": str(room.active_reason) if room.active_reason else None,
        "role": str(room.role),
        "set_point": targets["set_point"],
        "min": targets["min"],
        "max": targets["max"],
        "effective_threshold": threshold,
        "effective_active_threshold": active_threshold,
        "effective_inactive_threshold": inactive_threshold,
        "threshold_custom": (
            overrides.set_point_threshold != InheritTriState.INHERIT
        ),
        "inactive_threshold_custom": (
            overrides.inactive_set_point_threshold != InheritTriState.INHERIT
        ),
        "schedule_override_active": bool(runtime.schedule_override_active),
        "user_override_active": room_user_override_active(room, runtime, zone=zone),
        "user_override_reasons": room_user_override_reasons(room, runtime, zone=zone),
        "user_thermostat_override": zone_user_thermostat_override_for_room(
            room, zone
        ),
        "override_eco_mode_active": bool(runtime.override_eco_mode_active),
        "eco_mode_effective": (
            zone is not None and str(getattr(zone, "hvac_mode", "")) == "eco"
        ),
        "eco_period_escalate": bool(getattr(runtime, "eco_period_escalate", False)),
        "eco_watch_kind": getattr(runtime, "eco_watch_kind", None),
        "comfort_state": str(room.comfort_state),
        "sensor_fallback": runtime.sensor_fallback_active,
        "vent_fallback": runtime.vent_fallback_active,
        "openings": [
            {
                "entity_id": sensor.entity_id,
                "open_response_override": str(sensor.open_response_override),
            }
            for sensor in room.window_door_sensors
        ],
        "vents": vents,
        "last_command": (
            {
                entity_id: str(position)
                for entity_id, position in runtime.last_commanded_positions.items()
            }
            if runtime.last_commanded_positions
            else None
        ),
        "duct_pressure_safety": False,
        "vent_command_mismatch": runtime.vent_command_mismatch,
        "vent_command_mismatch_entity_ids": sorted(runtime.mismatch_entity_ids),
    }
