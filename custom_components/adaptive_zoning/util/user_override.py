"""Detect room user overrides for UI, entities, and automations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..models.enums import ActiveReason
from ..models.room_runtime import RoomRuntimeState

if TYPE_CHECKING:
    from ..models import ThermostatZone, ZoningRoom

USER_OVERRIDE_ACTIVE_REASONS = frozenset(
    {
        ActiveReason.MANUAL_OVERRIDE,
        ActiveReason.USER_SET_POINT_CHANGE,
        ActiveReason.USER,
        ActiveReason.USER_HVAC_MODE_CHANGE,
        ActiveReason.AUTOMATION,
    }
)

USER_THERMOSTAT_OVERRIDE_REASON = "user_thermostat"


def room_is_zone_thermostat_source(
    room: ZoningRoom,
    zone: ThermostatZone | None,
) -> bool:
    """True when this room mirrors the zone thermostat dial (set-point source)."""
    if zone is None or not zone.climate_entity_id:
        return False
    return room.set_point_source_entity_id == zone.climate_entity_id


def zone_user_thermostat_override_for_room(
    room: ZoningRoom,
    zone: ThermostatZone | None,
) -> bool:
    """Zone Nest dial hold applies only to the room assigned as set-point source."""
    if not room_is_zone_thermostat_source(room, zone):
        return False
    return bool(zone and zone.runtime_state.user_thermostat_override_active)


def room_user_override_reasons(
    room: ZoningRoom,
    runtime: RoomRuntimeState,
    *,
    zone: ThermostatZone | None = None,
) -> list[str]:
    """Return human-readable override reasons currently active for a room."""
    reasons: list[str] = []
    if (
        room.active
        and room.active_reason in USER_OVERRIDE_ACTIVE_REASONS
    ):
        reasons.append(str(room.active_reason))
    if runtime.schedule_override_active:
        reasons.append("schedule_set_point")
    if runtime.override_eco_mode_active or room.runtime_state.override_eco_mode_active:
        reasons.append("bypass_eco")
    if runtime.vent_position_overrides:
        reasons.append("vent_position")
    if zone_user_thermostat_override_for_room(room, zone):
        reasons.append(USER_THERMOSTAT_OVERRIDE_REASON)
    return reasons


def room_user_override_active(
    room: ZoningRoom,
    runtime: RoomRuntimeState,
    *,
    zone: ThermostatZone | None = None,
) -> bool:
    """Return True when any user override is holding this room off schedule."""
    return bool(room_user_override_reasons(room, runtime, zone=zone))
