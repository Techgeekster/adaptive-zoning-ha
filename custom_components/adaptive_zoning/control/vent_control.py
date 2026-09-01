"""Vent target selection and application (US3 / FR-016 comfort tiers)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from ..models import (
    ComfortState,
    HvacMode,
    RoomRole,
    VentPosition,
    VentZoningType,
    ZoningRoom,
)
from ..models.room_runtime import RoomRuntimeState
from ..util.comfort import effective_comfort_targets
from ..const import DEFAULT_MAX_RESTRICTION_RATIO
from .comfort import (
    _read_temperature,
    comfort_demands_conditioning,
)
from .safety import (
    max_allowed_restriction_weight,
    vent_restriction_weight,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from ..coordinator import FlairZoningCoordinator
    from ..models.global_options import GlobalOptions
    from ..models.zone import ThermostatZone

_LOGGER = logging.getLogger(__name__)

TIER_ACTIVE_DEMAND = 1
TIER_INACTIVE_BOUNDS = 2
TIER_INACTIVE_DEMAND = 3  # unused: inactive no longer Open for set-point (FR-015d)
TIER_ACTIVE_AT_TARGET = 4
TIER_INACTIVE_AT_TARGET = 5
TIER_ACTUATOR_YIELD = 6
TIER_NO_DEMAND_CLOSED = 7


@dataclass(frozen=True)
class RoomVentPlan:
    """Desired smart-vent position and priority for one room."""

    room_id: str
    tier: int
    position: VentPosition
    severity: float = 0.0


def room_conditioning_severity(
    room: ZoningRoom,
    global_options: GlobalOptions,
    *,
    temperature: float | None,
    zone: ThermostatZone | None = None,
) -> float:
    """Distance past set-point/bounds used to break priority ties."""
    if temperature is None:
        return 0.0
    targets = effective_comfort_targets(room, global_options, zone=zone)
    state = room.comfort_state
    if state == ComfortState.MIN_VIOLATION:
        return targets["min"] - temperature
    if state == ComfortState.MAX_VIOLATION:
        return temperature - targets["max"]
    return abs(temperature - targets["set_point"])


def classify_room_vent_plan(
    room: ZoningRoom,
    zone: ThermostatZone,
    global_options: GlobalOptions,
    *,
    temperature: float | None,
    eco_cool_ok: bool,
    zone_has_higher_demand: bool,
    open_response_suspended: bool = False,
) -> RoomVentPlan | None:
    """Return desired smart-vent plan for a room, or None if no smart vents."""
    if not any(v.vent_zoning_type == VentZoningType.SMART for v in room.vents):
        return None
    if room.role == RoomRole.MANUAL_ONLY:
        return None

    if open_response_suspended:
        return RoomVentPlan(
            room_id=room.room_id,
            tier=TIER_INACTIVE_AT_TARGET,
            position=VentPosition.HALF,
        )

    if room.role == RoomRole.ACTUATOR:
        position = (
            VentPosition.HALF if zone_has_higher_demand else VentPosition.OPEN
        )
        return RoomVentPlan(
            room_id=room.room_id,
            tier=TIER_ACTUATOR_YIELD,
            position=position,
        )

    if zone.hvac_mode == HvacMode.OFF:
        return RoomVentPlan(
            room_id=room.room_id,
            tier=TIER_INACTIVE_AT_TARGET,
            position=VentPosition.HALF,
        )

    state = room.comfort_state
    severity = room_conditioning_severity(
        room, global_options, temperature=temperature, zone=zone
    )
    bounds = state in (ComfortState.MIN_VIOLATION, ComfortState.MAX_VIOLATION)
    demands = comfort_demands_conditioning(
        state, zone.hvac_mode, eco_cool_ok=eco_cool_ok
    )
    # Mode-correctable bounds only (cool→max; heat→min); else treat as no corrective Open.
    correctable_bounds = bounds and demands

    if correctable_bounds:
        return RoomVentPlan(
            room_id=room.room_id,
            tier=TIER_ACTIVE_DEMAND if room.active else TIER_INACTIVE_BOUNDS,
            position=VentPosition.OPEN,
            severity=severity,
        )

    # Inactive: min/max only when mode-correctable (handled above); else prefer Closed.
    if not room.active:
        return RoomVentPlan(
            room_id=room.room_id,
            tier=TIER_INACTIVE_AT_TARGET,
            position=VentPosition.CLOSED,
        )

    if demands:
        return RoomVentPlan(
            room_id=room.room_id,
            tier=TIER_ACTIVE_DEMAND,
            position=VentPosition.OPEN,
            severity=severity,
        )

    if state == ComfortState.AT_TARGET:
        return RoomVentPlan(
            room_id=room.room_id,
            tier=TIER_ACTIVE_AT_TARGET,
            position=VentPosition.HALF,
        )

    if zone_has_higher_demand:
        return RoomVentPlan(
            room_id=room.room_id,
            tier=TIER_ACTUATOR_YIELD,
            position=VentPosition.HALF,
        )
    return RoomVentPlan(
        room_id=room.room_id,
        tier=TIER_NO_DEMAND_CLOSED,
        position=VentPosition.CLOSED,
    )


def plan_zone_vent_targets(
    hass: HomeAssistant,
    zone: ThermostatZone,
    rooms: list[ZoningRoom],
    global_options: GlobalOptions,
    *,
    room_runtimes: dict[str, RoomRuntimeState] | None = None,
    open_response_suspended_rooms: set[str] | None = None,
) -> dict[str, RoomVentPlan]:
    """Compute per-room vent plans for one thermostat zone."""
    temps: dict[str, float | None] = {}
    demand_flags: dict[str, bool] = {}
    runtimes = room_runtimes or {}

    for room in rooms:
        temp = _read_temperature(hass, room.temperature_entity_id, global_options)
        temps[room.room_id] = temp
        state = room.comfort_state
        bounds = state in (
            ComfortState.MIN_VIOLATION,
            ComfortState.MAX_VIOLATION,
        )
        demands = comfort_demands_conditioning(state, zone.hvac_mode)
        # Active set-point demand, or any mode-correctable bounds (incl. inactive).
        demand_flags[room.room_id] = (bounds and demands) or (
            room.active and demands
        )

    suspended = open_response_suspended_rooms or set()
    zone_has_demand = any(demand_flags.values())
    plans: dict[str, RoomVentPlan] = {}
    for room in rooms:
        plan = classify_room_vent_plan(
            room,
            zone,
            global_options,
            temperature=temps[room.room_id],
            eco_cool_ok=False,
            zone_has_higher_demand=zone_has_demand
            and not demand_flags.get(room.room_id, False),
            open_response_suspended=room.room_id in suspended,
        )
        if plan is not None:
            plans[room.room_id] = plan
    return plans


def weight_for_position(
    position: VentPosition,
    *,
    obstructed_weight: float,
    obstructed_overlay: bool,
) -> float:
    """Restriction weight if a smart vent were at ``position``."""
    if obstructed_overlay:
        return float(obstructed_weight)
    if position == VentPosition.OPEN:
        return 0.0
    if position == VentPosition.HALF:
        return 0.5
    if position == VentPosition.CLOSED:
        return 1.0
    return float(obstructed_weight)


def clamp_plans_to_back_pressure(
    rooms: list[ZoningRoom],
    plans: dict[str, RoomVentPlan],
    *,
    vent_count: int,
    obstructed_weight: float,
    block_further_restriction: bool,
    max_restriction_ratio: float = DEFAULT_MAX_RESTRICTION_RATIO,
) -> dict[str, VentPosition]:
    """Assign final per-vent positions without exceeding restriction limit.

    Returns ``entity_id → position``. Multi-vent rooms are expanded so each
    vent can close independently; among equal tier, prefer closing a vent in a
    room that does not already have a Closed vent.
    """
    final: dict[str, VentPosition] = {}
    candidates: list[tuple[int, float, str, str]] = []
    # tuple: (tier, severity, room_id, entity_id)

    for room in rooms:
        plan = plans.get(room.room_id)
        if plan is None:
            continue
        for vent in room.vents:
            if vent.vent_zoning_type != VentZoningType.SMART or not vent.entity_id:
                continue
            if vent.obstructed_overlay:
                continue
            if plan.position == VentPosition.CLOSED:
                final[vent.entity_id] = VentPosition.HALF
                candidates.append(
                    (plan.tier, plan.severity, room.room_id, vent.entity_id)
                )
            else:
                final[vent.entity_id] = plan.position

    limit = max_allowed_restriction_weight(
        vent_count, ratio=max_restriction_ratio
    )

    def current_weight_sum() -> float:
        total = 0.0
        for room in rooms:
            for vent in room.vents:
                if vent.vent_zoning_type == VentZoningType.MANUAL:
                    total += vent_restriction_weight(
                        vent, obstructed_weight=obstructed_weight
                    )
                    continue
                if vent.vent_zoning_type != VentZoningType.SMART:
                    continue
                if vent.obstructed_overlay:
                    total += float(obstructed_weight)
                    continue
                if not vent.entity_id:
                    continue
                position = final.get(vent.entity_id, vent.position)
                if position == VentPosition.OBSTRUCTED:
                    position = VentPosition.HALF
                total += weight_for_position(
                    position,
                    obstructed_weight=obstructed_weight,
                    obstructed_overlay=False,
                )
        return total

    closed_by_room: dict[str, int] = {}
    if not block_further_restriction:
        remaining = list(candidates)
        while remaining:
            remaining.sort(
                key=lambda item: (
                    -item[0],  # higher tier (lower priority) first
                    closed_by_room.get(item[2], 0),  # spread across rooms
                    -item[1],
                    item[3],
                )
            )
            tier, severity, room_id, entity_id = remaining.pop(0)
            del tier, severity
            final[entity_id] = VentPosition.CLOSED
            if current_weight_sum() > limit:
                final[entity_id] = VentPosition.HALF
            else:
                closed_by_room[room_id] = closed_by_room.get(room_id, 0) + 1

    # If still over limit (manual Closed vents, etc.), open yield vents.
    ordered_open = sorted(
        candidates,
        key=lambda item: (item[0], -item[1], item[2], item[3]),
        reverse=True,
    )
    for _tier, _sev, _room_id, entity_id in ordered_open:
        if current_weight_sum() <= limit:
            break
        if final.get(entity_id) == VentPosition.CLOSED:
            final[entity_id] = VentPosition.HALF
        elif final.get(entity_id) == VentPosition.HALF:
            plan = plans.get(_room_id)
            if plan and plan.tier >= TIER_ACTUATOR_YIELD:
                final[entity_id] = VentPosition.OPEN

    return final


async def async_apply_zone_vent_plans(
    coordinator: FlairZoningCoordinator,
    rooms: list[ZoningRoom],
    final_positions: dict[str, VentPosition],
    *,
    skip_entity_ids: set[str] | None = None,
    now: datetime | None = None,
) -> bool:
    """Command smart vents to planned positions. Return True if Store dirty.

    ``final_positions`` is keyed by vent ``entity_id``. Per-vent position
    overrides (FR-015l) pin Open/Half/Closed over the plan. Entities in
    ``skip_entity_ids`` (duct-pressure force-open) are left alone.
    """
    from .vent_override import (
        clear_pending_vent_write,
        mark_pending_vent_write,
        resolve_command_position,
    )

    skip = skip_entity_ids or set()
    dirty = False
    manual_ok = coordinator.manual_mode_ok
    stamped = now or datetime.now().astimezone()
    for room in rooms:
        runtime = coordinator.room_runtime.setdefault(
            room.room_id, RoomRuntimeState()
        )
        for vent in room.vents:
            if vent.vent_zoning_type != VentZoningType.SMART or not vent.entity_id:
                continue
            if vent.entity_id in skip:
                continue
            if vent.obstructed_overlay:
                continue
            vent_plan = final_positions.get(vent.entity_id)
            if vent_plan is None:
                continue
            override = runtime.vent_position_overrides.get(vent.entity_id)
            target = resolve_command_position(
                room_plan=vent_plan, override=override
            )
            reported = coordinator.bridge.read_cover_reported_position(
                vent.entity_id
            )
            if reported is not None:
                vent.position = reported
            if reported == target or (
                reported is None and vent.position == target
            ):
                runtime.last_commanded_positions[vent.entity_id] = target
                continue
            mark_pending_vent_write(
                coordinator, vent.entity_id, target, now=stamped
            )
            ok = await coordinator.bridge.async_set_vent_position(
                vent.entity_id, target, manual_mode_ok=manual_ok
            )
            if ok:
                vent.position = target
                runtime.last_commanded_positions[vent.entity_id] = target
                runtime.last_smart_command_at = stamped
                dirty = True
            else:
                clear_pending_vent_write(coordinator, vent.entity_id)
                _LOGGER.debug(
                    "Vent command skipped for %s → %s", vent.entity_id, target
                )
    return dirty
