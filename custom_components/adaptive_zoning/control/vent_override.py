"""Transient smart-vent position overrides (FR-015l)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from ..models import VentPosition
from ..models.room_runtime import RoomRuntimeState

if TYPE_CHECKING:
    from ..coordinator import FlairZoningCoordinator

_LOGGER = logging.getLogger(__name__)

_COMMANDABLE = frozenset(
    {VentPosition.OPEN, VentPosition.HALF, VentPosition.CLOSED}
)
_PENDING_VENT_WRITE_TTL_SECONDS = 10


@dataclass
class PendingVentWrite:
    """Expected smart-cover report from an integration-owned command."""

    position: VentPosition
    expires_at: datetime


def mark_pending_vent_write(
    coordinator: FlairZoningCoordinator,
    entity_id: str,
    position: VentPosition,
    *,
    now: datetime | None = None,
) -> None:
    """Record an expected cover echo so it does not become a user override."""
    stamped = now or datetime.now().astimezone()
    coordinator.pending_vent_writes[entity_id] = PendingVentWrite(
        position=position,
        expires_at=stamped + timedelta(seconds=_PENDING_VENT_WRITE_TTL_SECONDS),
    )


def consume_matching_pending_vent_write(
    coordinator: FlairZoningCoordinator,
    entity_id: str,
    reported: VentPosition,
    *,
    now: datetime | None = None,
) -> bool:
    """Consume and return True only when the report matches our pending command."""
    pending = coordinator.pending_vent_writes.get(entity_id)
    if pending is None:
        return False
    stamped = now or datetime.now().astimezone()
    if stamped >= pending.expires_at:
        coordinator.pending_vent_writes.pop(entity_id, None)
        return False
    if pending.position != reported:
        # A different live report is an external/user move that supersedes ours.
        coordinator.pending_vent_writes.pop(entity_id, None)
        return False
    coordinator.pending_vent_writes.pop(entity_id, None)
    return True


def clear_pending_vent_write(
    coordinator: FlairZoningCoordinator,
    entity_id: str,
) -> None:
    """Discard attribution after a failed integration-owned command."""
    coordinator.pending_vent_writes.pop(entity_id, None)


def set_vent_position_override(
    runtime: RoomRuntimeState,
    entity_id: str,
    position: VentPosition | None,
    *,
    now: datetime | None = None,
) -> bool:
    """Set or clear a per-vent override. Return True when the map changed."""
    if not entity_id:
        return False
    previous = runtime.vent_position_overrides.get(entity_id)
    if position is None:
        if previous is None:
            return False
        del runtime.vent_position_overrides[entity_id]
        runtime.vent_position_override_at.pop(entity_id, None)
        return True
    if position not in _COMMANDABLE:
        return False
    if previous == position:
        return False
    stamped = now or datetime.now().astimezone()
    runtime.vent_position_overrides[entity_id] = position
    runtime.vent_position_override_at[entity_id] = stamped
    return True


def clear_room_vent_position_overrides(runtime: RoomRuntimeState) -> list[str]:
    """Clear all vent position overrides on a room. Return cleared entity ids."""
    cleared = sorted(runtime.vent_position_overrides)
    runtime.vent_position_overrides.clear()
    runtime.vent_position_override_at.clear()
    return cleared


def fire_vent_position_override_cleared(
    coordinator: FlairZoningCoordinator,
    room_id: str,
    entity_ids: list[str],
) -> None:
    """Emit vent_position_override_changed for each cleared vent."""
    for entity_id in entity_ids:
        coordinator.events.fire_if_changed(
            "vent_position_override_changed",
            ("vent_position_override", room_id, entity_id),
            "off",
            {
                "room_id": room_id,
                "vent_entity_id": entity_id,
                "active": False,
                "position": None,
            },
        )


def clear_room_vent_overrides_with_events(
    coordinator: FlairZoningCoordinator,
    room_id: str,
    runtime: RoomRuntimeState,
) -> bool:
    """Clear room vent overrides and fire events. Return True if any cleared."""
    cleared = clear_room_vent_position_overrides(runtime)
    if not cleared:
        return False
    fire_vent_position_override_cleared(coordinator, room_id, cleared)
    return True


def clear_zone_vent_position_overrides(
    coordinator: FlairZoningCoordinator,
    zone_id: str,
) -> bool:
    """Clear vent position overrides for all rooms in a zone."""
    dirty = False
    for room in coordinator.config.rooms.values():
        if room.zone_id != zone_id:
            continue
        runtime = coordinator.room_runtime.setdefault(
            room.room_id, RoomRuntimeState()
        )
        if clear_room_vent_overrides_with_events(
            coordinator, room.room_id, runtime
        ):
            dirty = True
    return dirty


def expire_room_vent_position_overrides(
    coordinator: FlairZoningCoordinator,
    room_id: str,
    runtime: RoomRuntimeState,
    *,
    now: datetime,
    override_timeout: timedelta,
) -> bool:
    """Clear vent locks past ``manual_override_timeout_hours``.

    Missing start stamps expire immediately (same rule as Active holds).
    """
    if not runtime.vent_position_overrides:
        return False
    expired: list[str] = []
    for entity_id in list(runtime.vent_position_overrides):
        started = runtime.vent_position_override_at.get(entity_id)
        if started is None or now - started >= override_timeout:
            expired.append(entity_id)
    if not expired:
        return False
    for entity_id in expired:
        runtime.vent_position_overrides.pop(entity_id, None)
        runtime.vent_position_override_at.pop(entity_id, None)
    fire_vent_position_override_cleared(coordinator, room_id, sorted(expired))
    _LOGGER.info(
        "Vent position override timed out for room %s: %s",
        room_id,
        ", ".join(sorted(expired)),
    )
    return True


def resolve_command_position(
    *,
    room_plan: VentPosition,
    override: VentPosition | None,
) -> VentPosition:
    """Resolve per-vent command target (duct-pressure skip handled by caller).

    Open/Half/Closed overrides pin over the comfort room plan. Callers skip
    force-open entity ids so duct-pressure safety still wins.
    """
    if override in _COMMANDABLE:
        return override
    return room_plan
