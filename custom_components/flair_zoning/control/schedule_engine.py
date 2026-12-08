"""Extension-owned schedule evaluation (FR-014a, FR-018, FR-022)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING

from ..models import HvacMode, RoomSchedule, ScheduleBlock, ZoneSchedule
from ..models.enums import ActiveReason
from ..models.room_runtime import RoomRuntimeState
from .comfort import (
    apply_schedule_active_transition,
    apply_schedule_temperature_targets,
)
from .thermostat_sync import clear_zone_on_schedule_block_changed

if TYPE_CHECKING:
    from ..coordinator import FlairZoningCoordinator
    from ..models.zone import ThermostatZone

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScheduleEvalResult:
    """Current block and next transition for a schedule."""

    block: ScheduleBlock | None
    next_change: datetime | None


def parse_schedule_time(value: str) -> time:
    """Parse ``HH:MM`` or ``HH:MM:SS`` into a time."""
    parts = str(value).strip().split(":")
    hour = int(parts[0])
    minute = int(parts[1]) if len(parts) > 1 else 0
    second = int(parts[2]) if len(parts) > 2 else 0
    return time(hour=hour, minute=minute, second=second)


def block_covers_instant(block: ScheduleBlock, when: datetime) -> bool:
    """Return True when ``when`` falls inside the block's day/time window.

    Selected days are *start* days (Flair-style). An overnight block
    20:00–08:00 on Mon–Fri covers Monday evening through Saturday morning,
    not Monday morning.
    """
    weekday = when.weekday()  # 0=Mon … 6=Sun (matches ScheduleBlock.days)
    previous_weekday = (weekday - 1) % 7
    current = when.timetz().replace(tzinfo=None)
    start = parse_schedule_time(block.start_time)
    end = parse_schedule_time(block.end_time)
    if start <= end:
        return weekday in block.days and start <= current <= end
    if weekday in block.days and current >= start:
        return True
    if previous_weekday in block.days and current <= end:
        return True
    return False


_WEEK_SECONDS = 7 * 86400


def _block_week_spans(block: ScheduleBlock) -> list[tuple[int, int]]:
    """Weekly [start, end) spans in seconds; overnight blocks wrap past midnight."""
    start = parse_schedule_time(block.start_time)
    end = parse_schedule_time(block.end_time)
    start_s = start.hour * 3600 + start.minute * 60 + start.second
    end_s = end.hour * 3600 + end.minute * 60 + end.second
    spans: list[tuple[int, int]] = []
    for day in block.days:
        begin = day * 86400 + start_s
        finish = day * 86400 + end_s
        if start_s > end_s:
            finish += 86400
        if finish > _WEEK_SECONDS:
            spans.append((begin, _WEEK_SECONDS))
            spans.append((0, finish - _WEEK_SECONDS))
        else:
            spans.append((begin, finish))
    return spans


def blocks_overlap(first: ScheduleBlock, second: ScheduleBlock) -> bool:
    """True when two blocks share time on the weekly timeline (touching ends don't)."""
    return any(
        a_start < b_end and b_start < a_end
        for a_start, a_end in _block_week_spans(first)
        for b_start, b_end in _block_week_spans(second)
    )


def find_zone_mode_conflict(
    coordinator: FlairZoningCoordinator,
    candidate: ScheduleBlock,
    ignore_block_ids: set[str],
) -> str | None:
    """Describe an overlapping event that sets a different mode for the same zone."""
    if not candidate.zone_modes:
        return None
    config = coordinator.config
    for room in config.rooms.values():
        schedule = config.schedules.get(room.schedule_id or "")
        if schedule is None:
            continue
        for other in schedule.blocks:
            if other.block_id == candidate.block_id or other.block_id in ignore_block_ids:
                continue
            for zone_id, mode in candidate.zone_modes.items():
                other_mode = other.zone_modes.get(zone_id)
                if other_mode is None or other_mode == mode:
                    continue
                if not blocks_overlap(candidate, other):
                    continue
                zone = config.zones.get(zone_id)
                zone_name = zone.name if zone else zone_id
                return (
                    f"Zone mode conflict: {room.name} has an overlapping event "
                    f"({other.start_time[:5]}-{other.end_time[:5]}) that sets "
                    f"{zone_name} to {other_mode}, but this event sets it to {mode}."
                )
    return None


def find_current_block(
    blocks: list[ScheduleBlock], when: datetime
) -> ScheduleBlock | None:
    """Return the first matching block for ``when`` (stable sort by start)."""
    ordered = sorted(blocks, key=lambda b: (b.start_time, b.block_id))
    for block in ordered:
        if block_covers_instant(block, when):
            return block
    return None


def find_next_change(blocks: list[ScheduleBlock], when: datetime) -> datetime | None:
    """Return the next start or end boundary after ``when``, or None."""
    if not blocks:
        return None
    candidates: list[datetime] = []
    base = when.replace(microsecond=0)
    for offset_days in range(0, 8):
        day = (base + timedelta(days=offset_days)).date()
        weekday = day.weekday()
        previous_weekday = (weekday - 1) % 7
        for block in blocks:
            start = parse_schedule_time(block.start_time)
            end = parse_schedule_time(block.end_time)
            stamps: list[time] = []
            if start <= end:
                if weekday in block.days:
                    stamps.extend((start, end))
            else:
                if weekday in block.days:
                    stamps.append(start)
                if previous_weekday in block.days:
                    stamps.append(end)
            for parsed in stamps:
                candidate = datetime.combine(day, parsed, tzinfo=when.tzinfo)
                if candidate > when:
                    candidates.append(candidate)
    if not candidates:
        return None
    return min(candidates)


def evaluate_schedule(
    blocks: list[ScheduleBlock], when: datetime
) -> ScheduleEvalResult:
    """Evaluate current block and next change time."""
    return ScheduleEvalResult(
        block=find_current_block(blocks, when),
        next_change=find_next_change(blocks, when),
    )


def resolve_block_set_point(
    block: ScheduleBlock, zone_hvac_mode: HvacMode | None
) -> float | None:
    """Resolve single or dual heat/cool targets to a room set-point (FR-022)."""
    if block.set_point is not None:
        return float(block.set_point)
    heat = block.set_point_heat
    cool = block.set_point_cool
    mode = zone_hvac_mode
    if mode == HvacMode.HEAT:
        return float(heat) if heat is not None else None
    if mode == HvacMode.COOL:
        return float(cool) if cool is not None else None
    if mode == HvacMode.HEAT_COOL and heat is not None and cool is not None:
        return (float(heat) + float(cool)) / 2.0
    if heat is not None:
        return float(heat)
    if cool is not None:
        return float(cool)
    return None


def block_wants_active(block: ScheduleBlock | None) -> bool:
    """True when the block explicitly sets active mode."""
    if block is None:
        return False
    return str(block.active).lower() == "active"


def _schedule_block_content_signature(block: ScheduleBlock | None) -> tuple | None:
    """Fingerprint the block fields that affect what gets applied to a room.

    Used to detect an in-place edit to the *currently active* block (e.g.
    changing its set-point in the schedule editor), which does not change
    ``block_id`` and so would otherwise never be re-applied.
    """
    if block is None:
        return None
    return (
        block.set_point,
        block.set_point_heat,
        block.set_point_cool,
        block.min,
        block.max,
        block.active,
        bool(block.fan_preference),
        block.zone_hvac_mode,
        block.override_inactive_limits,
    )


def _schedule_default_inactive(coordinator: "FlairZoningCoordinator") -> bool:
    """True when unscheduled time should force rooms inactive."""
    options = getattr(getattr(coordinator, "config", None), "global_options", None)
    if options is None:
        return True
    return bool(getattr(options, "schedule_default_inactive", True))


def fire_schedule_block_changed(
    coordinator: FlairZoningCoordinator,
    *,
    room_id: str | None,
    zone_id: str,
    block: ScheduleBlock | None,
    previous_block_id: str | None,
    key: tuple[str, ...],
) -> None:
    """Emit transition-only ``schedule_block_changed`` (T080 / contracts)."""
    block_id = block.block_id if block is not None else None
    coordinator.events.fire_if_changed(
        "schedule_block_changed",
        key,
        block_id,
        {
            "room_id": room_id,
            "zone_id": zone_id,
            "block_id": block_id,
            "previous_block_id": previous_block_id,
            "active": str(block.active) if block is not None else None,
            "set_point": block.set_point if block is not None else None,
            "min": block.min if block is not None else None,
            "max": block.max if block is not None else None,
            "fan_preference": bool(block.fan_preference) if block else False,
        },
    )


def _clear_manual_override(
    coordinator: "FlairZoningCoordinator",
    room,
    runtime: RoomRuntimeState,
    *,
    reason: str,
    reset_to_zone: bool = False,
) -> bool:
    """Clear a manual active override, returning True if state changed."""
    if room.active_reason != ActiveReason.MANUAL_OVERRIDE:
        return False
    previous_active = room.active
    _LOGGER.info("Room %s: manual override cleared (%s)", room.name, reason)
    zone = coordinator.config.zones.get(room.zone_id)
    room.active = False
    room.active_reason = None
    runtime.manual_override_at = None
    dirty = previous_active or True
    if reset_to_zone:
        from .comfort import (
            reset_room_set_point_to_zone,
            clear_schedule_set_point_override,
        )

        clear_schedule_set_point_override(runtime, room=room)
        reset_room_set_point_to_zone(
            room,
            zone=zone,
            global_options=coordinator.config.global_options,
        )
    _LOGGER.info("Manual override cleared for %s (%s)", room.room_id, reason)
    if previous_active != room.active:
        coordinator.events.fire_room_active_changed(
            room, previous_active=previous_active, zone=zone
        )
    return dirty


def apply_room_schedule_block(
    coordinator: FlairZoningCoordinator,
    room_id: str,
    block: ScheduleBlock | None,
    *,
    previous_block_id: str | None,
    block_changed: bool,
) -> bool:
    """Apply temperatures and active transitions for one room's current block.

    Only call when the current block *changes* (or on HA startup seed). Re-applying
    every control cycle would overwrite user holds (FR-015g / FR-018c).
    """
    room = coordinator.config.rooms.get(room_id)
    if room is None:
        return False
    zone = coordinator.config.zones.get(room.zone_id)
    runtime = coordinator.room_runtime.setdefault(room_id, RoomRuntimeState())
    dirty = False

    # Always keep bookkeeping current; only mutate comfort/active on change.
    runtime.current_schedule_block_id = block.block_id if block else None
    runtime.schedule_fan_preference = bool(block.fan_preference) if block else False

    if not block_changed:
        return False

    if _clear_manual_override(
        coordinator, room, runtime, reason="schedule block changed"
    ):
        dirty = True
    # Room block change clears Bypass eco for this room only.
    if runtime.override_eco_mode_active or room.runtime_state.override_eco_mode_active:
        runtime.override_eco_mode_active = False
        room.runtime_state.override_eco_mode_active = False
        runtime.eco_period_escalate = False
        runtime.eco_watch_started_at = None
        runtime.eco_watch_baseline_temp = None
        runtime.eco_watch_kind = None
        dirty = True
        coordinator.events.fire_if_changed(
            "override_eco_mode_changed",
            ("override_eco_mode", room_id),
            False,
            {"room_id": room_id, "active": False},
        )
    fire_schedule_block_changed(
        coordinator,
        room_id=room_id,
        zone_id=room.zone_id,
        block=block,
        previous_block_id=previous_block_id,
        key=("schedule_block", room_id),
    )
    # Clear this room's set-point override; zone thermostat override for the zone.
    from .comfort import clear_schedule_set_point_override
    from .thermostat_sync import clear_user_thermostat_override

    if clear_schedule_set_point_override(runtime, room=room):
        dirty = True
    # Schedule change event ends user holds so the new block can apply.
    if room.active_reason in (
        ActiveReason.USER_SET_POINT_CHANGE,
        ActiveReason.MANUAL_OVERRIDE,
    ):
        room.active_reason = None
        runtime.manual_override_at = None
        dirty = True
    if zone is not None and clear_user_thermostat_override(zone):
        dirty = True
        coordinator.events.fire_if_changed(
            "user_thermostat_override_changed",
            ("user_thermostat_override", room.zone_id),
            False,
            {
                "zone_id": room.zone_id,
                "active": False,
                "trigger": None,
            },
        )

    if block is None:
        if _schedule_default_inactive(coordinator):
            previous_active = room.active
            from .comfort import deactivate_room_and_reset_to_zone

            if deactivate_room_and_reset_to_zone(
                room,
                runtime,
                zone=zone,
                global_options=coordinator.config.global_options,
                reset_set_point=False,
            ):
                dirty = True
                if previous_active != room.active:
                    coordinator.events.fire_room_active_changed(
                        room,
                        previous_active=previous_active,
                        zone=zone,
                    )
        return dirty

    set_point = resolve_block_set_point(
        block, zone.hvac_mode if zone is not None else None
    )
    # After a block change, override was cleared — always apply new set-point.
    if apply_schedule_temperature_targets(
        room,
        set_point=set_point,
        min_temp=block.min,
        max_temp=block.max,
        schedule_override_active=False,
    ):
        dirty = True
        coordinator.events.fire_if_changed(
            "room_set_point_changed",
            ("room_set_point", room_id),
            (set_point, block.min, block.max),
            {
                "room_id": room_id,
                "zone_id": room.zone_id,
                "source": "schedule",
                "set_point": set_point,
                "min": block.min,
                "max": block.max,
                "previous_set_point": None,
                "previous_min": None,
                "previous_max": None,
            },
        )

    wants_active = block_wants_active(block)
    previous_active = room.active
    if wants_active:
        if apply_schedule_active_transition(room, active=True):
            dirty = True
            coordinator.events.fire_room_active_changed(
                room,
                previous_active=previous_active,
                zone=zone,
            )
    else:
        from .comfort import deactivate_room_and_reset_to_zone

        if deactivate_room_and_reset_to_zone(
            room,
            runtime,
            zone=zone,
            global_options=coordinator.config.global_options,
            reset_set_point=False,
        ):
            dirty = True
            if previous_active != room.active:
                coordinator.events.fire_room_active_changed(
                    room,
                    previous_active=previous_active,
                    zone=zone,
                )
    return dirty


async def apply_zone_schedule_block(
    coordinator: FlairZoningCoordinator,
    zone_id: str,
    block: ScheduleBlock | None,
    *,
    previous_block_id: str | None,
    block_changed: bool,
) -> bool:
    """Apply zone HVAC mode / fan from zone schedule blocks (FR-018d–e)."""
    zone = coordinator.config.zones.get(zone_id)
    if zone is None:
        return False
    dirty = False

    if not hasattr(coordinator, "_zone_schedule_block_ids"):
        coordinator._zone_schedule_block_ids = {}  # type: ignore[attr-defined]
    last: dict[str, str | None] = coordinator._zone_schedule_block_ids  # type: ignore[attr-defined]

    block_id = block.block_id if block else None
    if block_changed:
        last[zone_id] = block_id
        if clear_zone_on_schedule_block_changed(coordinator, zone_id):
            dirty = True
        fire_schedule_block_changed(
            coordinator,
            room_id=None,
            zone_id=zone_id,
            block=block,
            previous_block_id=previous_block_id,
            key=("zone_schedule_block", zone_id),
        )

    if block is None or block.zone_hvac_mode is None:
        return dirty

    if zone.runtime_state.user_thermostat_override_active:
        _LOGGER.debug(
            "Skip schedule zone HVAC for %s; user thermostat override active",
            zone_id,
        )
        return dirty

    if await _async_set_zone_mode_from_schedule(coordinator, zone, block.zone_hvac_mode):
        dirty = True
    return dirty


async def _async_set_zone_mode_from_schedule(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
    target: HvacMode,
) -> bool:
    """Set the zone HVAC mode (and thermostat) from a schedule; True if changed."""
    from .thermostat_sync import _async_ensure_climate_mode

    previous = zone.hvac_mode
    changed = previous != target
    if changed:
        if target == HvacMode.OFF and previous != HvacMode.OFF:
            zone.runtime_state.schedule_off_previous_mode = str(previous)
            zone.runtime_state.schedule_off_active = True
        elif target != HvacMode.OFF:
            zone.runtime_state.schedule_off_previous_mode = None
            zone.runtime_state.schedule_off_active = False
        zone.hvac_mode = target
        coordinator.events.fire_if_changed(
            "zone_hvac_mode_changed",
            ("zone_hvac_mode", zone.zone_id),
            str(target),
            {
                "zone_id": zone.zone_id,
                "mode": str(target),
                "previous_mode": str(previous),
                "source": "schedule",
            },
        )
    if zone.climate_entity_id and await _async_ensure_climate_mode(
        coordinator, zone, target
    ):
        changed = True
    return changed


def desired_zone_modes_from_room_blocks(
    current_blocks: dict[str, ScheduleBlock | None],
) -> dict[str, HvacMode]:
    """Zone modes requested by the rooms' current schedule blocks (first wins)."""
    desired: dict[str, HvacMode] = {}
    for block in current_blocks.values():
        if block is None:
            continue
        for zone_id, mode in block.zone_modes.items():
            desired.setdefault(zone_id, mode)
    return desired


async def apply_room_block_zone_modes(
    coordinator: FlairZoningCoordinator,
    desired: dict[str, HvacMode],
    *,
    startup: bool,
) -> bool:
    """Apply per-zone modes from room blocks; restore the prior mode when they end."""
    if not hasattr(coordinator, "_room_block_zone_modes"):
        coordinator._room_block_zone_modes = {}  # type: ignore[attr-defined]
    last: dict[str, HvacMode | None] = coordinator._room_block_zone_modes  # type: ignore[attr-defined]
    dirty = False
    for zone_id, zone in list(coordinator.config.zones.items()):
        target = desired.get(zone_id)
        if startup:
            if target is None and zone.schedule_mode_restore is not None:
                last[zone_id] = zone.hvac_mode
            else:
                last[zone_id] = target
            continue
        if last.get(zone_id) == target:
            continue
        last[zone_id] = target
        if zone.runtime_state.user_thermostat_override_active:
            if target is None and zone.schedule_mode_restore is not None:
                zone.schedule_mode_restore = None
                dirty = True
            continue
        if target is not None:
            if zone.schedule_mode_restore is None:
                zone.schedule_mode_restore = zone.hvac_mode
            new_mode = target
        else:
            new_mode = zone.schedule_mode_restore
            zone.schedule_mode_restore = None
            if new_mode is None:
                continue
        dirty = True
        await _async_set_zone_mode_from_schedule(coordinator, zone, new_mode)
    return dirty


def _room_schedule_blocks(
    coordinator: FlairZoningCoordinator, schedule_id: str | None
) -> list[ScheduleBlock]:
    if not schedule_id:
        return []
    schedule = coordinator.config.schedules.get(schedule_id)
    if schedule is None:
        return []
    return list(schedule.blocks)


def _room_has_custom_comfort_overrides(room) -> bool:
    """True when the room has Store-backed set-point/min/max overrides."""
    from ..models import InheritTriState

    overrides = room.inheritable_overrides
    for field in ("set_point", "min", "max"):
        if getattr(overrides, field) != InheritTriState.INHERIT:
            return True
    return False


def _room_has_persisted_user_hold(room, runtime: RoomRuntimeState) -> bool:
    """Return True when a user hold should survive HA restart without schedule re-apply."""
    from ..models.enums import ActiveReason

    if runtime.schedule_override_active or room.runtime_state.schedule_override_active:
        return True
    if runtime.override_eco_mode_active or room.runtime_state.override_eco_mode_active:
        return True
    if runtime.manual_override_at is not None or room.runtime_state.active_hold_at:
        return True
    if room.active_reason in (
        ActiveReason.MANUAL_OVERRIDE,
        ActiveReason.USER_SET_POINT_CHANGE,
        ActiveReason.USER,
        ActiveReason.USER_HVAC_MODE_CHANGE,
        ActiveReason.AUTOMATION,
    ):
        return True
    persisted = room.runtime_state.active_reason
    if persisted in {
        str(ActiveReason.MANUAL_OVERRIDE),
        str(ActiveReason.USER_SET_POINT_CHANGE),
        str(ActiveReason.USER),
        str(ActiveReason.USER_HVAC_MODE_CHANGE),
        str(ActiveReason.AUTOMATION),
    }:
        return True
    if (
        room.runtime_state.active
        and room.active
        and room.active_reason not in (None, ActiveReason.SCHEDULE, ActiveReason.MOTION)
    ):
        return True
    if _room_has_custom_comfort_overrides(room):
        return True
    return False


def _room_needs_startup_schedule_seed(room, runtime: RoomRuntimeState) -> bool:
    """True only for a never-seeded room with no stored comfort/user overrides."""
    if (
        runtime.current_schedule_block_id
        or room.runtime_state.current_schedule_block_id
    ):
        return False
    if _room_has_persisted_user_hold(room, runtime):
        return False
    if room.active or room.runtime_state.active:
        return False
    return not _room_has_custom_comfort_overrides(room)


def _ensure_hold_clock_from_store(room, runtime: RoomRuntimeState) -> None:
    """Restore hold timeout clock from Store. Never invent a new start time.

    Missing stamps must NOT reset to ``now`` — that restarts the 6h clock on
    every HA restart and is why holds past timeout stayed active.
    """
    if runtime.manual_override_at is not None:
        return
    stamp = room.runtime_state.active_hold_at
    if not stamp:
        return
    try:
        runtime.manual_override_at = datetime.fromisoformat(stamp)
    except ValueError:
        runtime.manual_override_at = None


def _expire_room_active_hold(
    coordinator: "FlairZoningCoordinator",
    room,
    runtime: RoomRuntimeState,
    *,
    now: datetime,
    override_timeout: timedelta,
) -> bool:
    """Clear manual / set-point holds after timeout. Return True if state changed."""
    hold_reasons = (
        ActiveReason.MANUAL_OVERRIDE,
        ActiveReason.USER_SET_POINT_CHANGE,
    )
    if room.active_reason not in hold_reasons:
        return False

    _ensure_hold_clock_from_store(room, runtime)
    hold_at = runtime.manual_override_at
    # No clock = stuck / legacy hold → expire immediately (do not reseed).
    expired = hold_at is None or now - hold_at >= override_timeout
    if not expired:
        return False

    previous_active = room.active
    previous_reason = room.active_reason
    zone = coordinator.config.zones.get(room.zone_id)
    blocks_now = _room_schedule_blocks(coordinator, room.schedule_id)
    result_now = evaluate_schedule(blocks_now, now)
    wants_schedule_active = block_wants_active(result_now.block)
    dirty = False

    if wants_schedule_active:
        runtime.manual_override_at = None
        from .comfort import clear_schedule_set_point_override
        from .eco_mode import sync_persisted_room_runtime

        clear_schedule_set_point_override(runtime, room=room)
        room.active = True
        room.active_reason = ActiveReason.SCHEDULE
        sync_persisted_room_runtime(room, runtime)
        dirty = True
        _LOGGER.info(
            "Active hold timed out for %s; schedule still Active → schedule",
            room.room_id,
        )
    else:
        from .comfort import (
            apply_schedule_temperature_targets,
            deactivate_room_and_reset_to_zone,
        )

        block = result_now.block
        if block is not None:
            set_point = resolve_block_set_point(
                block, zone.hvac_mode if zone is not None else None
            )
            apply_schedule_temperature_targets(
                room,
                set_point=set_point,
                min_temp=block.min,
                max_temp=block.max,
                schedule_override_active=False,
            )
        if deactivate_room_and_reset_to_zone(
            room,
            runtime,
            zone=zone,
            global_options=coordinator.config.global_options,
            reset_set_point=block is None,
        ):
            dirty = True
            _LOGGER.info(
                "Active hold timed out for %s (%s); inactive"
                " (no schedule Active / no schedule)",
                room.room_id,
                previous_reason,
            )

    if previous_active != room.active or previous_reason != room.active_reason:
        coordinator.events.fire_room_active_changed(
            room, previous_active=previous_active, zone=zone
        )
    return dirty


def _expire_zone_thermostat_override(
    coordinator: "FlairZoningCoordinator",
    zone,
    *,
    now: datetime,
    override_timeout: timedelta,
) -> bool:
    """Clear Nest dial hold after ``manual_override_timeout_hours`` (FR-004l)."""
    runtime = zone.runtime_state
    if not runtime.user_thermostat_override_active:
        return False
    stamp = runtime.user_thermostat_override_at
    started = None
    if stamp:
        try:
            started = datetime.fromisoformat(stamp)
        except ValueError:
            started = None
    expired = started is None or now - started >= override_timeout
    if not expired:
        return False
    from .thermostat_sync import clear_user_thermostat_override_for_zone

    _LOGGER.info(
        "User thermostat override timed out for zone %s; releasing Nest hold",
        zone.zone_id,
    )
    return clear_user_thermostat_override_for_zone(coordinator, zone.zone_id)


def _skip_startup_schedule_apply(
    _coordinator: "FlairZoningCoordinator",
    room,
    runtime: RoomRuntimeState,
    *,
    block: ScheduleBlock | None,
    new_id: str | None,
) -> None:
    """Bookkeeping-only startup path that preserves user holds."""
    runtime.current_schedule_block_id = new_id
    runtime.current_schedule_block_signature = _schedule_block_content_signature(block)
    runtime.schedule_fan_preference = bool(block.fan_preference) if block else False
    from .eco_mode import sync_persisted_room_runtime

    sync_persisted_room_runtime(room, runtime)


async def async_run_schedule_stage(coordinator: FlairZoningCoordinator) -> bool:
    """Evaluate room and zone schedules; apply only on real block transitions.

    Startup / integration reload never re-applies schedule targets — that was
    wiping persisted user overrides. Holds expire every cycle (including
    startup) once past ``manual_override_timeout_hours``.
    """
    dirty = False
    now = datetime.now().astimezone()
    startup = not bool(getattr(coordinator, "_schedule_seeded", False))

    override_timeout = timedelta(
        hours=coordinator.config.global_options.manual_override_timeout_hours
    )

    for _zone_id, zone in list(coordinator.config.zones.items()):
        if _expire_zone_thermostat_override(
            coordinator,
            zone,
            now=now,
            override_timeout=override_timeout,
        ):
            dirty = True

    current_blocks: dict[str, ScheduleBlock | None] = {}

    for room_id, room in list(coordinator.config.rooms.items()):
        runtime = coordinator.room_runtime.setdefault(room_id, RoomRuntimeState())
        zone = coordinator.config.zones.get(room.zone_id)

        if _expire_room_active_hold(
            coordinator,
            room,
            runtime,
            now=now,
            override_timeout=override_timeout,
        ):
            dirty = True

        from .vent_override import expire_room_vent_position_overrides

        if expire_room_vent_position_overrides(
            coordinator,
            room_id,
            runtime,
            now=now,
            override_timeout=override_timeout,
        ):
            dirty = True

        blocks = _room_schedule_blocks(coordinator, room.schedule_id)
        result = evaluate_schedule(blocks, now)
        previous_block_id = runtime.current_schedule_block_id
        previous_signature = runtime.current_schedule_block_signature
        new_id = result.block.block_id if result.block else None
        new_signature = _schedule_block_content_signature(result.block)
        current_blocks[room_id] = result.block

        # Startup/reload: never mutate comfort/active from schedule — only
        # record the current block id so the next real transition is detected.
        if startup:
            _skip_startup_schedule_apply(
                coordinator,
                room,
                runtime,
                block=result.block,
                new_id=new_id,
            )
            dirty = True
            continue

        # A transition to a different block always counts as changed. Staying
        # on the same block but with edited content (e.g. its set-point was
        # changed in the schedule editor) must also re-apply — otherwise a
        # live edit to the active block silently never takes effect.
        block_changed = previous_block_id != new_id or (
            new_id is not None and previous_signature != new_signature
        )
        if apply_room_schedule_block(
            coordinator,
            room_id,
            result.block,
            previous_block_id=previous_block_id,
            block_changed=block_changed,
        ):
            dirty = True
        runtime.current_schedule_block_signature = new_signature

    if not hasattr(coordinator, "_zone_schedule_block_ids"):
        coordinator._zone_schedule_block_ids = {}  # type: ignore[attr-defined]
    last: dict[str, str | None] = coordinator._zone_schedule_block_ids  # type: ignore[attr-defined]

    for zone_id, zone in list(coordinator.config.zones.items()):
        zone_schedule: ZoneSchedule | None = zone.zone_schedule
        blocks = list(zone_schedule.blocks) if zone_schedule else []
        result = evaluate_schedule(blocks, now)
        previous_block_id = last.get(zone_id)
        new_id = result.block.block_id if result.block else None
        if startup:
            last[zone_id] = new_id
            continue
        block_changed = previous_block_id != new_id
        if await apply_zone_schedule_block(
            coordinator,
            zone_id,
            result.block,
            previous_block_id=previous_block_id,
            block_changed=block_changed,
        ):
            dirty = True

    if await apply_room_block_zone_modes(
        coordinator,
        desired_zone_modes_from_room_blocks(current_blocks),
        startup=startup,
    ):
        dirty = True

    coordinator._schedule_seeded = True  # type: ignore[attr-defined]

    from .thermostat_sync import async_sync_schedule_fan

    if await async_sync_schedule_fan(coordinator):
        dirty = True
    return dirty


def copy_blocks(blocks: list[ScheduleBlock]) -> list[ScheduleBlock]:
    """Deep-copy schedule blocks."""
    return [ScheduleBlock.from_dict(block.to_dict()) for block in blocks]


def schedule_from_preset(
    schedule_id: str, name: str, blocks: list[ScheduleBlock]
) -> RoomSchedule:
    """Build a RoomSchedule from preset blocks."""
    return RoomSchedule(
        schedule_id=schedule_id,
        name=name,
        blocks=copy_blocks(blocks),
    )
