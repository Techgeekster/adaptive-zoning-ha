"""Eco mode: Bypass eco, room equalization, and adjustment-period escalate."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median
from typing import TYPE_CHECKING, Literal

from homeassistant.core import HomeAssistant

from ..models import ComfortState, HvacMode
from ..models.global_options import GlobalOptions
from ..models.room import ZoningRoom
from ..models.room_runtime import RoomRuntimeState
from ..util.comfort import effective_comfort_targets, effective_set_point_threshold
from ..util.inherit import effective_eco_adjustment_period_minutes

if TYPE_CHECKING:
    from ..coordinator import FlairZoningCoordinator
    from ..models.zone import ThermostatZone

DemandSide = Literal["cool", "heat"]

# Minimum movement (°F/°C-agnostic) that counts as "improved" during Eco fan window.
_ECO_IMPROVE_EPSILON = 0.3


@dataclass
class EcoZonePlan:
    """Control plan for a zone in Eco HVAC mode."""

    side: DemandSide | None = None
    want_fan: bool = False
    dirty: bool = False


def sync_persisted_room_runtime(
    room: ZoningRoom,
    runtime: RoomRuntimeState,
) -> None:
    """Mirror schedule override + Bypass eco + active hold + vent locks onto Store."""
    from ..models.enums import ActiveReason

    room.runtime_state.schedule_override_active = bool(
        runtime.schedule_override_active
    )
    room.runtime_state.override_eco_mode_active = bool(
        runtime.override_eco_mode_active
    )
    room.runtime_state.active = bool(room.active)
    room.runtime_state.active_reason = (
        str(room.active_reason) if room.active_reason is not None else None
    )
    room.runtime_state.current_schedule_block_id = runtime.current_schedule_block_id
    if runtime.manual_override_at is not None:
        room.runtime_state.active_hold_at = runtime.manual_override_at.isoformat()
    elif room.active_reason not in (
        ActiveReason.MANUAL_OVERRIDE,
        ActiveReason.USER_SET_POINT_CHANGE,
    ):
        room.runtime_state.active_hold_at = None

    overrides = {
        entity_id: str(position)
        for entity_id, position in getattr(
            runtime, "vent_position_overrides", {}
        ).items()
    }
    stamps = {
        entity_id: started.isoformat()
        for entity_id, started in getattr(
            runtime, "vent_position_override_at", {}
        ).items()
        if entity_id in overrides
    }
    try:
        room.runtime_state.vent_position_overrides = overrides
        room.runtime_state.vent_position_override_at = stamps
    except AttributeError:
        # Pre-upgrade RoomPersistedRuntime instance — skip vent mirror.
        pass


def hydrate_room_runtime_from_store(
    room: ZoningRoom,
    runtime: RoomRuntimeState,
) -> None:
    """Load Store-backed schedule override / Bypass eco / hold / vents into runtime."""
    from ..models import VentPosition
    from ..models.enums import ActiveReason

    runtime.schedule_override_active = bool(
        room.runtime_state.schedule_override_active
    )
    runtime.override_eco_mode_active = bool(
        room.runtime_state.override_eco_mode_active
    )
    runtime.current_schedule_block_id = room.runtime_state.current_schedule_block_id
    stamp = room.runtime_state.active_hold_at
    if stamp:
        try:
            runtime.manual_override_at = datetime.fromisoformat(stamp)
        except ValueError:
            runtime.manual_override_at = None
    else:
        runtime.manual_override_at = None

    if not hasattr(runtime, "vent_position_overrides"):
        runtime.vent_position_overrides = {}
    if not hasattr(runtime, "vent_position_override_at"):
        runtime.vent_position_override_at = {}
    runtime.vent_position_overrides.clear()
    runtime.vent_position_override_at.clear()
    persisted_vents = getattr(room.runtime_state, "vent_position_overrides", None) or {}
    persisted_stamps = (
        getattr(room.runtime_state, "vent_position_override_at", None) or {}
    )
    for entity_id, raw_pos in persisted_vents.items():
        try:
            position = VentPosition(raw_pos)
        except ValueError:
            continue
        if position not in (
            VentPosition.OPEN,
            VentPosition.HALF,
            VentPosition.CLOSED,
        ):
            continue
        runtime.vent_position_overrides[entity_id] = position
        raw_stamp = persisted_stamps.get(entity_id)
        if raw_stamp:
            try:
                runtime.vent_position_override_at[entity_id] = datetime.fromisoformat(
                    raw_stamp
                )
            except ValueError:
                pass

    persisted_reason = room.runtime_state.active_reason
    if persisted_reason:
        try:
            room.active_reason = ActiveReason(persisted_reason)
            room.active = bool(room.runtime_state.active)
        except ValueError:
            pass
    elif room.runtime_state.active:
        room.active = True


def repair_spurious_schedule_overrides(coordinator: "FlairZoningCoordinator") -> bool:
    """Clear schedule_override flags falsely set for every custom set-point room.

    0.3.215–0.3.216 hydrate treated any stored set_point/min/max as a user
    schedule override, lighting Override on every room. Keep the flag only when
    a real user set-point hold is active.
    """
    from ..models.enums import ActiveReason

    dirty = False
    for room_id, room in coordinator.config.rooms.items():
        runtime = coordinator.room_runtime.setdefault(room_id, RoomRuntimeState())
        if room.active_reason == ActiveReason.USER_SET_POINT_CHANGE:
            continue
        if (
            not runtime.schedule_override_active
            and not room.runtime_state.schedule_override_active
        ):
            continue
        runtime.schedule_override_active = False
        room.runtime_state.schedule_override_active = False
        dirty = True
    return dirty


def clear_zone_override_eco_on_schedule_change(
    coordinator: FlairZoningCoordinator,
    zone_id: str,
) -> bool:
    """Clear Bypass eco for all rooms in the zone on schedule block change."""
    dirty = False
    for room in coordinator.config.rooms.values():
        if room.zone_id != zone_id:
            continue
        runtime = coordinator.room_runtime.setdefault(
            room.room_id, RoomRuntimeState()
        )
        if not runtime.override_eco_mode_active and not room.runtime_state.override_eco_mode_active:
            _clear_eco_watch(runtime)
            continue
        runtime.override_eco_mode_active = False
        room.runtime_state.override_eco_mode_active = False
        _clear_eco_watch(runtime)
        dirty = True
        coordinator.events.fire_if_changed(
            "override_eco_mode_changed",
            ("override_eco_mode", room.room_id),
            False,
            {"room_id": room.room_id, "active": False},
        )
    return dirty


def set_room_bypass_eco(
    coordinator: FlairZoningCoordinator,
    room_id: str,
    active: bool,
) -> bool:
    """Turn Bypass eco on/off for a room (persisted)."""
    room = coordinator.config.rooms.get(room_id)
    if room is None:
        return False
    runtime = coordinator.room_runtime.setdefault(room_id, RoomRuntimeState())
    previous = bool(runtime.override_eco_mode_active)
    if previous == bool(active):
        return False
    runtime.override_eco_mode_active = bool(active)
    room.runtime_state.override_eco_mode_active = bool(active)
    if not active:
        runtime.eco_period_escalate = False
    coordinator.events.fire_if_changed(
        "override_eco_mode_changed",
        ("override_eco_mode", room_id),
        bool(active),
        {"room_id": room_id, "active": bool(active)},
    )
    return True


def _clear_eco_watch(runtime: RoomRuntimeState) -> None:
    runtime.eco_watch_started_at = None
    runtime.eco_watch_baseline_temp = None
    runtime.eco_watch_kind = None
    runtime.eco_period_escalate = False


def _read_room_temperature(
    hass: HomeAssistant,
    room: ZoningRoom,
) -> float | None:
    entity_id = room.temperature_entity_id
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    if state is None:
        return None
    try:
        return float(state.state)
    except (TypeError, ValueError):
        return None


def _read_outdoor_temperature(
    hass: HomeAssistant,
    global_options: GlobalOptions,
) -> float | None:
    entity_id = global_options.outdoor_temperature_entity_id
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    if state is None:
        return None
    try:
        return float(state.state)
    except (TypeError, ValueError):
        return None


def _period_elapsed(
    started: datetime | None,
    *,
    minutes: float,
    now: datetime,
) -> bool:
    if started is None:
        return False
    return now - started >= timedelta(minutes=max(0.0, minutes))


def _improved_toward(
    *,
    baseline: float,
    current: float,
    goal: float,
) -> bool:
    """True when current is closer to goal than baseline by epsilon."""
    base_err = abs(baseline - goal)
    cur_err = abs(current - goal)
    return cur_err <= base_err - _ECO_IMPROVE_EPSILON


def _peer_spread_threshold(threshold: float) -> float:
    return max(float(threshold), 0.5)


def has_cooler_peer(
    temps: dict[str, float],
    room_id: str,
    *,
    threshold: float,
) -> bool:
    """True when another room is meaningfully cooler (equalization source)."""
    temp = temps.get(room_id)
    if temp is None:
        return False
    spread = _peer_spread_threshold(threshold)
    return any(
        other <= temp - spread for rid, other in temps.items() if rid != room_id
    )


def has_warmer_peer(
    temps: dict[str, float],
    room_id: str,
    *,
    threshold: float,
) -> bool:
    """True when another room is meaningfully warmer (equalization source)."""
    temp = temps.get(room_id)
    if temp is None:
        return False
    spread = _peer_spread_threshold(threshold)
    return any(
        other >= temp + spread for rid, other in temps.items() if rid != room_id
    )


def eco_fan_viable_for_side(
    side: DemandSide,
    *,
    room_temp: float | None,
    room_id: str,
    temps: dict[str, float],
    outdoor: float | None,
    eco_delta: float,
    threshold: float,
) -> bool:
    """Whether recirculate fan can help before compressor for this side.

    Cooling: viable if a cooler peer exists, or outdoor is not much hotter than
    the room (eco cooling delta). Heating: viable if a warmer peer exists, or
    outdoor is not much colder. Missing outdoor does not block fan.
    """
    if side == "cool":
        if has_cooler_peer(temps, room_id, threshold=threshold):
            return True
        if room_temp is None or outdoor is None:
            return True
        return outdoor < room_temp + max(float(eco_delta), 0.0)
    if has_warmer_peer(temps, room_id, threshold=threshold):
        return True
    if room_temp is None or outdoor is None:
        return True
    return outdoor > room_temp - max(float(eco_delta), 0.0)


def evaluate_zone_eco_plan(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
    *,
    now: datetime | None = None,
) -> EcoZonePlan:
    """Decide Eco fan vs heat/cool escalate for a zone (mutates room eco watch)."""
    plan = EcoZonePlan()
    if zone.hvac_mode != HvacMode.ECO:
        return plan

    stamped = now or datetime.now().astimezone()
    global_options = coordinator.config.global_options
    period_minutes = effective_eco_adjustment_period_minutes(zone, global_options)
    outdoor = _read_outdoor_temperature(coordinator.hass, global_options)
    eco_delta = float(global_options.eco_cooling_delta)

    zone_rooms = [
        room
        for room in coordinator.config.rooms.values()
        if room.zone_id == zone.zone_id
    ]
    temps: dict[str, float] = {}
    for room in zone_rooms:
        temp = _read_room_temperature(coordinator.hass, room)
        if temp is not None:
            temps[room.room_id] = temp

    cool_need = False
    heat_need = False
    want_fan = False

    for room in zone_rooms:
        runtime = coordinator.room_runtime.setdefault(
            room.room_id, RoomRuntimeState()
        )
        # Keep Store flag in sync if only one side was set.
        if room.runtime_state.override_eco_mode_active and not runtime.override_eco_mode_active:
            runtime.override_eco_mode_active = True
        if runtime.override_eco_mode_active and not room.runtime_state.override_eco_mode_active:
            room.runtime_state.override_eco_mode_active = True

        state = room.comfort_state
        temp = temps.get(room.room_id)

        # Bypass eco: force heat/cool until at target, then auto-clear.
        if runtime.override_eco_mode_active:
            if state == ComfortState.AT_TARGET:
                runtime.override_eco_mode_active = False
                room.runtime_state.override_eco_mode_active = False
                _clear_eco_watch(runtime)
                plan.dirty = True
                coordinator.events.fire_if_changed(
                    "override_eco_mode_changed",
                    ("override_eco_mode", room.room_id),
                    False,
                    {"room_id": room.room_id, "active": False},
                )
            else:
                if state in (
                    ComfortState.ABOVE_TARGET,
                    ComfortState.MAX_VIOLATION,
                ):
                    cool_need = True
                if state in (
                    ComfortState.UNDER_TARGET,
                    ComfortState.MIN_VIOLATION,
                ):
                    heat_need = True
                continue

        # Immediate escalate on min/max.
        if state == ComfortState.MAX_VIOLATION:
            cool_need = True
            _clear_eco_watch(runtime)
            continue
        if state == ComfortState.MIN_VIOLATION:
            heat_need = True
            _clear_eco_watch(runtime)
            continue

        peers = [v for rid, v in temps.items() if rid != room.room_id]
        peer_med = median(peers) if peers else None
        threshold = effective_set_point_threshold(
            room, global_options, zone=zone
        )
        targets = effective_comfort_targets(room, global_options, zone=zone)
        set_point = float(targets["set_point"])

        equalize = (
            temp is not None
            and peer_med is not None
            and abs(temp - peer_med) >= _peer_spread_threshold(threshold)
        )
        drift = state in (ComfortState.ABOVE_TARGET, ComfortState.UNDER_TARGET) and (
            room.active or state != ComfortState.AT_TARGET
        )
        # Inactive rooms: only equalize (mixing), not set-point drift compressor path.
        if not room.active:
            drift = False

        if not equalize and not drift and not runtime.eco_period_escalate:
            if runtime.eco_watch_started_at is not None or runtime.eco_period_escalate:
                _clear_eco_watch(runtime)
                plan.dirty = True
            continue

        goal = peer_med if equalize and peer_med is not None else set_point
        kind = "equalize" if equalize else "drift"
        side_hint: DemandSide | None = None
        if equalize and temp is not None and peer_med is not None:
            side_hint = "cool" if temp > peer_med else "heat"
        elif state in (ComfortState.ABOVE_TARGET, ComfortState.MAX_VIOLATION):
            side_hint = "cool"
        elif state in (ComfortState.UNDER_TARGET, ComfortState.MIN_VIOLATION):
            side_hint = "heat"

        fan_viable = True
        if side_hint is not None:
            fan_viable = eco_fan_viable_for_side(
                side_hint,
                room_temp=temp,
                room_id=room.room_id,
                temps=temps,
                outdoor=outdoor,
                eco_delta=eco_delta,
                threshold=threshold,
            )

        if runtime.eco_period_escalate:
            if equalize or drift:
                if side_hint == "cool":
                    cool_need = True
                elif side_hint == "heat":
                    heat_need = True
            else:
                _clear_eco_watch(runtime)
                plan.dirty = True
            continue

        # Outdoor adverse + no peer source → skip fan, escalate now.
        if not fan_viable and side_hint is not None and (equalize or drift):
            if side_hint == "cool":
                cool_need = True
            else:
                heat_need = True
            if runtime.eco_watch_started_at is not None:
                _clear_eco_watch(runtime)
                plan.dirty = True
            continue

        if temp is None:
            want_fan = True
            continue

        if (
            runtime.eco_watch_started_at is None
            or runtime.eco_watch_kind != kind
            or runtime.eco_watch_baseline_temp is None
        ):
            runtime.eco_watch_started_at = stamped
            runtime.eco_watch_baseline_temp = temp
            runtime.eco_watch_kind = kind
            runtime.eco_period_escalate = False
            plan.dirty = True
            want_fan = True
            continue

        if _period_elapsed(
            runtime.eco_watch_started_at, minutes=period_minutes, now=stamped
        ):
            if _improved_toward(
                baseline=float(runtime.eco_watch_baseline_temp),
                current=temp,
                goal=goal,
            ):
                # Still uneven/drifting but improving — restart watch window.
                runtime.eco_watch_started_at = stamped
                runtime.eco_watch_baseline_temp = temp
                plan.dirty = True
                want_fan = True
            else:
                runtime.eco_period_escalate = True
                plan.dirty = True
                if side_hint == "cool":
                    cool_need = True
                elif side_hint == "heat":
                    heat_need = True
            continue

        want_fan = True

    if cool_need and not heat_need:
        plan.side = "cool"
    elif heat_need and not cool_need:
        plan.side = "heat"
    elif cool_need:
        plan.side = "cool"
    elif heat_need:
        plan.side = "heat"
    else:
        plan.side = None
        plan.want_fan = want_fan

    if plan.side is not None:
        plan.want_fan = False
    return plan
