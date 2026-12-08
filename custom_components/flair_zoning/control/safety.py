"""Back-pressure and duct-pressure safety helpers (FR-006, FR-003-manual-c)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..const import (
    DEFAULT_MAX_RESTRICTION_RATIO,
    DEFAULT_OBSTRUCTED_BACK_PRESSURE_WEIGHT,
    WEIGHT_CLOSED,
    WEIGHT_HALF,
    WEIGHT_OPEN,
)
from ..models import (
    HvacMode,
    RoomRole,
    ThermostatZone,
    VentPosition,
    VentZoningType,
    ZoningRoom,
    ZoningVent,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from ..coordinator import FlairZoningCoordinator
    from ..flair_bridge import FlairBridge
    from ..storage import FlairZoningConfig


@dataclass(frozen=True)
class ZoneRestrictionSummary:
    """Zone-level effective restriction totals for back-pressure math."""

    zone_id: str
    vent_count: int
    weight_sum: float
    max_allowed_weight: float
    at_or_over_limit: bool


@dataclass
class DuctPressureSafetyResult:
    """Outcome of duct / zone static pressure safety evaluation."""

    force_open_entity_ids: set[str] = field(default_factory=set)
    block_further_restriction: bool = False
    triggered_vents: list[tuple[str, str, float]] = field(default_factory=list)


def vent_restriction_weight(
    vent: ZoningVent,
    *,
    obstructed_weight: float = DEFAULT_OBSTRUCTED_BACK_PRESSURE_WEIGHT,
) -> float:
    """Return the effective restriction weight for one vent (FR-003-manual-c).

    Smart vents with ``obstructed_overlay`` use the global obstructed weight
    regardless of the last commanded damper position.
    """
    if vent.vent_zoning_type == VentZoningType.SMART and vent.obstructed_overlay:
        return float(obstructed_weight)

    if vent.position == VentPosition.OPEN:
        return WEIGHT_OPEN
    if vent.position == VentPosition.HALF:
        return WEIGHT_HALF
    if vent.position == VentPosition.CLOSED:
        return WEIGHT_CLOSED
    if vent.position == VentPosition.OBSTRUCTED:
        return float(obstructed_weight)
    return WEIGHT_OPEN


def max_allowed_restriction_weight(
    vent_count: int,
    *,
    ratio: float = DEFAULT_MAX_RESTRICTION_RATIO,
) -> float:
    """Return the zone back-pressure limit (vent_count × ratio; FR-006)."""
    if vent_count <= 0:
        return 0.0
    return vent_count * float(ratio)


def zone_restriction_summary(
    zone: ThermostatZone,
    rooms: list[ZoningRoom],
    *,
    obstructed_weight: float = DEFAULT_OBSTRUCTED_BACK_PRESSURE_WEIGHT,
    max_restriction_ratio: float = DEFAULT_MAX_RESTRICTION_RATIO,
) -> ZoneRestrictionSummary:
    """Sum restriction weights for all smart + manual vents in a zone (T039)."""
    vents = [
        vent for room in rooms if room.zone_id == zone.zone_id for vent in room.vents
    ]
    weight_sum = sum(
        vent_restriction_weight(vent, obstructed_weight=obstructed_weight)
        for vent in vents
    )
    vent_count = len(vents)
    if zone.total_vent_count > 0:
        vent_count = zone.total_vent_count
    limit = max_allowed_restriction_weight(vent_count, ratio=max_restriction_ratio)
    return ZoneRestrictionSummary(
        zone_id=zone.zone_id,
        vent_count=vent_count,
        weight_sum=weight_sum,
        max_allowed_weight=limit,
        at_or_over_limit=weight_sum >= limit if vent_count > 0 else False,
    )


def zone_restriction_summaries(
    config: FlairZoningConfig,
) -> dict[str, ZoneRestrictionSummary]:
    """Compute restriction summaries for every thermostat zone."""
    from ..util.inherit import (
        effective_zone_max_restriction_ratio,
        effective_zone_obstructed_weight,
    )

    rooms = list(config.rooms.values())
    global_options = config.global_options
    return {
        zone_id: zone_restriction_summary(
            zone,
            rooms,
            obstructed_weight=effective_zone_obstructed_weight(zone, global_options),
            max_restriction_ratio=effective_zone_max_restriction_ratio(
                zone, global_options
            ),
        )
        for zone_id, zone in config.zones.items()
    }


def evaluate_pressure_safety(
    hass: HomeAssistant,
    config: FlairZoningConfig,
    bridge: FlairBridge,
) -> DuctPressureSafetyResult:
    """Find vents (and optional zone static sensors) exceeding safety threshold."""
    del hass  # Bridge reads entity states.
    result = DuctPressureSafetyResult()
    threshold = float(config.global_options.duct_pressure_threshold_kpa)
    rooms_by_zone: dict[str, list[ZoningRoom]] = {}
    for room in config.rooms.values():
        rooms_by_zone.setdefault(room.zone_id, []).append(room)

    for zone_id, zone in config.zones.items():
        zone_triggered = False
        if zone.zone_static_pressure_entity_id:
            pressure = bridge.read_duct_pressure_kpa(
                zone.zone_static_pressure_entity_id
            )
            if pressure is not None and pressure > threshold:
                zone_triggered = True
                result.triggered_vents.append(
                    (zone_id, zone.zone_static_pressure_entity_id, pressure)
                )
                for room in rooms_by_zone.get(zone_id, []):
                    for vent in room.vents:
                        if (
                            vent.vent_zoning_type == VentZoningType.SMART
                            and vent.entity_id
                        ):
                            result.force_open_entity_ids.add(vent.entity_id)

        for room in rooms_by_zone.get(zone_id, []):
            for vent in room.vents:
                if vent.vent_zoning_type != VentZoningType.SMART:
                    continue
                entity_id = vent.duct_pressure_entity_id
                if not entity_id:
                    continue
                pressure = bridge.read_duct_pressure_kpa(entity_id)
                if pressure is None or pressure <= threshold:
                    continue
                zone_triggered = True
                result.force_open_entity_ids.add(vent.entity_id)
                result.triggered_vents.append((zone_id, vent.entity_id, pressure))

        if zone_triggered:
            result.block_further_restriction = True

    return result


async def async_apply_inactive_room_safety_modes(
    coordinator: FlairZoningCoordinator,
) -> bool:
    """Put a zone into heat/cool when an inactive scheduled room breaks a safety limit.

    Schedule blocks may suppress demand from inactive rooms inside the configured
    safety band. Outside that band, directly command the thermostat to condition
    in the required direction. Restore the mode that was active before the safety
    override once all affected rooms return inside the band.
    """
    from .comfort import _read_temperature, zones_overriding_inactive_limits
    from .thermostat_sync import _async_ensure_climate_mode

    global_options = coordinator.config.global_options
    override_zones = zones_overriding_inactive_limits(coordinator)
    desired: dict[str, HvacMode] = {}
    deviations: dict[str, float] = {}
    for room in coordinator.config.rooms.values():
        if room.active or room.zone_id not in override_zones:
            continue
        temperature = _read_temperature(
            coordinator.hass, room.temperature_entity_id, global_options
        )
        if temperature is None:
            continue
        if temperature < global_options.inactive_override_floor:
            deviation = global_options.inactive_override_floor - temperature
            mode = HvacMode.HEAT
        elif temperature > global_options.inactive_override_ceiling:
            deviation = temperature - global_options.inactive_override_ceiling
            mode = HvacMode.COOL
        else:
            continue
        if deviation > deviations.get(room.zone_id, -1):
            desired[room.zone_id] = mode
            deviations[room.zone_id] = deviation

    dirty = False
    for zone_id, zone in coordinator.config.zones.items():
        target = desired.get(zone_id)
        restore_mode = zone.inactive_safety_mode_restore
        coordinator.events.fire_if_changed(
            "safety_override",
            ("inactive_room_temperature", zone_id),
            target is not None,
            {
                "zone_id": zone_id,
                "safety_type": "inactive_room_temperature",
                "action_taken": (
                    "set_heat"
                    if target == HvacMode.HEAT
                    else "set_cool"
                    if target == HvacMode.COOL
                    else "restore_zone_mode"
                ),
            },
        )
        if target is None:
            if restore_mode is None:
                continue
            zone.inactive_safety_mode_restore = None
            dirty = True
            target = restore_mode
        elif restore_mode is None:
            zone.inactive_safety_mode_restore = zone.hvac_mode
            dirty = True

        if zone.hvac_mode == target:
            continue
        previous = zone.hvac_mode
        zone.hvac_mode = target
        # A safety override/restore is not schedule-attributed; don't let a
        # later manual set-point change auto-resume a stale schedule mode.
        zone.runtime_state.schedule_off_active = False
        zone.runtime_state.schedule_off_previous_mode = None
        if zone.climate_entity_id:
            await _async_ensure_climate_mode(coordinator, zone, target)
        coordinator.events.fire_if_changed(
            "zone_hvac_mode_changed",
            ("zone_hvac_mode", zone_id),
            str(target),
            {
                "zone_id": zone_id,
                "mode": str(target),
                "previous_mode": str(previous),
                "source": (
                    "inactive_safety_override"
                    if zone_id in desired
                    else "inactive_safety_restore"
                ),
            },
        )
        if zone.climate_entity_id:
            coordinator.async_notify_zone_hvac_mode_changed(zone_id)
        dirty = True
    return dirty


async def async_apply_pressure_safety(
    coordinator: FlairZoningCoordinator,
    safety: DuctPressureSafetyResult,
) -> bool:
    """Force Open on pressure-triggered vents and fire safety_override events."""
    dirty = False
    for vent_entity_id in safety.force_open_entity_ids:
        room = None
        vent = None
        for candidate in coordinator.config.rooms.values():
            for candidate_vent in candidate.vents:
                if candidate_vent.entity_id == vent_entity_id:
                    room = candidate
                    vent = candidate_vent
                    break
            if vent is not None:
                break
        if room is None or vent is None:
            continue
        if vent.position != VentPosition.OPEN:
            ok = await coordinator.bridge.async_set_vent_position(
                vent_entity_id,
                VentPosition.OPEN,
                manual_mode_ok=coordinator.manual_mode_ok,
            )
            if ok:
                vent.position = VentPosition.OPEN
                dirty = True
        coordinator.events.fire_if_changed(
            "safety_override",
            ("safety_override", vent_entity_id),
            True,
            {
                "zone_id": room.zone_id,
                "room_id": room.room_id,
                "safety_type": "duct_pressure",
                "vent_entity_id": vent_entity_id,
                "action_taken": "open",
            },
        )
    return dirty


def derive_room_role(room: ZoningRoom) -> RoomRole:
    """Derive room role from assigned vents and temperature sensor (FR-011)."""
    has_smart = any(
        vent.vent_zoning_type == VentZoningType.SMART for vent in room.vents
    )
    has_manual = any(
        vent.vent_zoning_type == VentZoningType.MANUAL for vent in room.vents
    )
    has_temp = bool(room.temperature_entity_id)

    if not has_smart:
        if has_manual and not has_temp:
            return RoomRole.MANUAL_ONLY
        if has_temp:
            return RoomRole.DEMAND
        return RoomRole.MANUAL_ONLY

    if has_temp:
        return RoomRole.BALANCED
    return RoomRole.ACTUATOR


def recompute_room_roles(config: FlairZoningConfig) -> bool:
    """Update every room's derived role. Return True if any role changed."""
    changed = False
    for room in config.rooms.values():
        role = derive_room_role(room)
        if room.role != role:
            room.role = role
            changed = True
    return changed
