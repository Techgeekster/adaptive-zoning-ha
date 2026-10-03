"""Return a room to schedule-driven (auto) behavior."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING

from ..models.enums import ActiveReason
from ..models.room_runtime import RoomRuntimeState
from ..util.user_override import USER_OVERRIDE_ACTIVE_REASONS
from .comfort import (
    apply_schedule_active_transition,
    apply_schedule_temperature_targets,
    clear_schedule_set_point_override,
    deactivate_room_and_reset_to_zone,
)
from .schedule_engine import (
    _room_schedule_blocks,
    _schedule_default_inactive,
    block_wants_active,
    evaluate_schedule,
    resolve_block_set_point,
)
from .vent_override import clear_room_vent_overrides_with_events

if TYPE_CHECKING:
    from ..coordinator import FlairZoningCoordinator

_LOGGER = logging.getLogger(__name__)


def return_room_to_auto(
    coordinator: FlairZoningCoordinator,
    room_id: str,
) -> bool:
    """Clear user overrides and re-apply the current schedule block.

    Does not fire ``schedule_block_changed`` when the block id is unchanged.
    """
    room = coordinator.config.rooms.get(room_id)
    if room is None:
        return False

    runtime = coordinator.room_runtime.setdefault(room_id, RoomRuntimeState())
    zone = coordinator.config.zones.get(room.zone_id)
    global_options = coordinator.config.global_options
    dirty = False

    if clear_room_vent_overrides_with_events(coordinator, room_id, runtime):
        dirty = True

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

    previous_active = room.active
    previous_reason = room.active_reason

    if room.active_reason in USER_OVERRIDE_ACTIVE_REASONS:
        room.active_reason = None
        runtime.manual_override_at = None
        dirty = True

    if clear_schedule_set_point_override(runtime, room=room):
        dirty = True

    if zone is not None:
        from .thermostat_sync import clear_user_thermostat_override_for_zone

        if clear_user_thermostat_override_for_zone(coordinator, room.zone_id):
            dirty = True

    now = datetime.now().astimezone()
    blocks = _room_schedule_blocks(coordinator, room.schedule_id)
    result = evaluate_schedule(blocks, now)
    block = result.block

    if block is None:
        if _schedule_default_inactive(coordinator):
            if deactivate_room_and_reset_to_zone(
                room,
                runtime,
                zone=zone,
                global_options=global_options,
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
                "source": "return_to_auto",
                "set_point": set_point,
                "min": block.min,
                "max": block.max,
                "previous_set_point": None,
                "previous_min": None,
                "previous_max": None,
            },
        )

    wants_active = block_wants_active(block)
    if wants_active:
        if apply_schedule_active_transition(room, active=True):
            dirty = True
            coordinator.events.fire_room_active_changed(
                room,
                previous_active=previous_active,
                zone=zone,
            )
    elif deactivate_room_and_reset_to_zone(
        room,
        runtime,
        zone=zone,
        global_options=global_options,
        reset_set_point=False,
    ):
        dirty = True
        if previous_active != room.active:
            coordinator.events.fire_room_active_changed(
                room,
                previous_active=previous_active,
                zone=zone,
            )
    elif previous_reason != room.active_reason:
        coordinator.events.fire_room_active_changed(
            room,
            previous_active=previous_active,
            zone=zone,
        )

    if dirty:
        _LOGGER.info("Returned room %s to auto (schedule-driven)", room_id)
    return dirty


async def async_return_room_to_auto(
    coordinator: FlairZoningCoordinator,
    room_id: str,
) -> bool:
    """Persist config after returning a room to auto."""
    dirty = return_room_to_auto(coordinator, room_id)
    if dirty:
        await coordinator.async_save_config(room_id=room_id)
    return dirty
