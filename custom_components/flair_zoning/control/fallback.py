"""Sensor and vent connection fallback + connection-lost scripts (FR-010)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN

from ..models import InheritTriState, VentPosition, VentZoningType, ZoningRoom
from ..models.room_runtime import RoomRuntimeState

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from ..coordinator import FlairZoningCoordinator
    from ..models.global_options import GlobalOptions

_LOGGER = logging.getLogger(__name__)


def effective_tri_state_enabled(
    value: InheritTriState,
    global_default: InheritTriState | str,
) -> bool:
    """Resolve inherit/enabled/disabled against a global default."""
    if value == InheritTriState.ENABLED:
        return True
    if value == InheritTriState.DISABLED:
        return False
    default = (
        global_default
        if isinstance(global_default, InheritTriState)
        else InheritTriState(global_default)
    )
    return default == InheritTriState.ENABLED


def _is_unavailable(hass: HomeAssistant, entity_id: str | None) -> bool:
    if not entity_id:
        return False
    state = hass.states.get(entity_id)
    return state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE)


def _smart_vent_entity_ids(room: ZoningRoom) -> list[str]:
    return [
        vent.entity_id
        for vent in room.vents
        if vent.vent_zoning_type == VentZoningType.SMART and vent.entity_id
    ]


async def _async_command_online_smart_vents(
    coordinator: FlairZoningCoordinator,
    room: ZoningRoom,
    position: VentPosition,
) -> None:
    """Command online smart vents in a room to Open/Half."""
    for entity_id in _smart_vent_entity_ids(room):
        if _is_unavailable(coordinator.hass, entity_id):
            continue
        await coordinator.bridge.async_set_vent_position(
            entity_id,
            position,
            manual_mode_ok=coordinator.manual_mode_ok,
        )


async def _async_invoke_connection_lost_script(
    coordinator: FlairZoningCoordinator,
    room: ZoningRoom,
    *,
    entity_id: str,
    device_type: str,
    duration_minutes: int,
) -> None:
    """Call the optional per-room connection-lost script once."""
    script_id = room.connection_lost_script_entity_id
    if not script_id:
        return
    object_id = script_id.removeprefix("script.")
    try:
        await coordinator.hass.services.async_call(
            "script",
            object_id,
            {
                "room_id": room.room_id,
                "room_name": room.name,
                "zone_id": room.zone_id,
                "area_id": room.area_id,
                "entity_id": entity_id,
                "device_type": device_type,
                "duration_minutes": duration_minutes,
            },
            blocking=False,
        )
    except Exception:  # noqa: BLE001 — script failures must not break control
        _LOGGER.exception(
            "Connection-lost script %s failed for room %s", script_id, room.room_id
        )


async def async_evaluate_room_fallback(
    coordinator: FlairZoningCoordinator,
    room: ZoningRoom,
    runtime: RoomRuntimeState,
    global_options: GlobalOptions,
    *,
    now: datetime,
) -> bool:
    """Apply sensor/vent fallback after grace and fire script once per episode."""
    zone = coordinator.config.zones.get(room.zone_id)
    from ..util.inherit import (
        effective_connection_alert_grace_minutes,
        effective_sensor_fallback_enabled,
        effective_vent_fallback_enabled,
    )

    grace = timedelta(
        minutes=effective_connection_alert_grace_minutes(
            room, global_options, zone=zone
        )
    )
    hass = coordinator.hass
    dirty = False

    sensor_id = room.temperature_entity_id
    sensor_down = _is_unavailable(hass, sensor_id)
    if sensor_down and sensor_id:
        if runtime.sensor_unavailable_since is None:
            runtime.sensor_unavailable_since = now
        runtime.active_outage_entity_ids.add(sensor_id)
    else:
        if runtime.sensor_fallback_active:
            runtime.sensor_fallback_active = False
            dirty = True
            coordinator.events.fire_if_changed(
                "sensor_fallback_changed",
                ("sensor_fallback", room.room_id),
                False,
                {
                    "room_id": room.room_id,
                    "active": False,
                    "sensor_entity_id": sensor_id,
                },
            )
        runtime.sensor_unavailable_since = None
        if sensor_id:
            runtime.active_outage_entity_ids.discard(sensor_id)

    smart_vents = _smart_vent_entity_ids(room)
    offline_vents = [eid for eid in smart_vents if _is_unavailable(hass, eid)]
    if offline_vents:
        if runtime.vent_unavailable_since is None:
            runtime.vent_unavailable_since = now
        runtime.active_outage_entity_ids.update(offline_vents)
    else:
        if runtime.vent_fallback_active:
            runtime.vent_fallback_active = False
            dirty = True
            coordinator.events.fire_if_changed(
                "vent_fallback_changed",
                ("vent_fallback", room.room_id),
                False,
                {"room_id": room.room_id, "active": False, "vent_entity_id": None},
            )
        runtime.vent_unavailable_since = None
        runtime.active_outage_entity_ids -= set(smart_vents)

    if not runtime.active_outage_entity_ids:
        runtime.connection_lost_script_fired = False

    # Sensor fallback (FR-010a/b)
    if (
        sensor_down
        and sensor_id
        and smart_vents
        and runtime.sensor_unavailable_since is not None
        and now - runtime.sensor_unavailable_since >= grace
    ):
        enabled = effective_sensor_fallback_enabled(room, global_options, zone=zone)
        position = VentPosition.OPEN if enabled else VentPosition.HALF
        if not runtime.sensor_fallback_active:
            await _async_command_online_smart_vents(coordinator, room, position)
            runtime.sensor_fallback_active = True
            dirty = True
            coordinator.events.fire_if_changed(
                "sensor_fallback_changed",
                ("sensor_fallback", room.room_id),
                True,
                {
                    "room_id": room.room_id,
                    "active": True,
                    "sensor_entity_id": sensor_id,
                },
            )

    # Vent fallback (FR-010h/i)
    if (
        offline_vents
        and smart_vents
        and runtime.vent_unavailable_since is not None
        and now - runtime.vent_unavailable_since >= grace
    ):
        enabled = effective_vent_fallback_enabled(room, global_options, zone=zone)
        position = VentPosition.OPEN if enabled else VentPosition.HALF
        if not runtime.vent_fallback_active:
            await _async_command_online_smart_vents(coordinator, room, position)
            runtime.vent_fallback_active = True
            dirty = True
            coordinator.events.fire_if_changed(
                "vent_fallback_changed",
                ("vent_fallback", room.room_id),
                True,
                {
                    "room_id": room.room_id,
                    "active": True,
                    "vent_entity_id": offline_vents[0],
                },
            )

    # Connection-lost script once per outage episode (FR-010f)
    outage_since = runtime.sensor_unavailable_since or runtime.vent_unavailable_since
    if (
        outage_since is not None
        and now - outage_since >= grace
        and not runtime.connection_lost_script_fired
        and runtime.active_outage_entity_ids
    ):
        entity_id = next(iter(runtime.active_outage_entity_ids))
        device_type = "temperature_sensor" if entity_id == sensor_id else "smart_vent"
        duration = int((now - outage_since).total_seconds() // 60)
        await _async_invoke_connection_lost_script(
            coordinator,
            room,
            entity_id=entity_id,
            device_type=device_type,
            duration_minutes=duration,
        )
        coordinator.events.fire_if_changed(
            "device_connection_lost",
            ("connection_lost", room.room_id, entity_id),
            True,
            {
                "room_id": room.room_id,
                "room_name": room.name,
                "zone_id": room.zone_id,
                "area_id": room.area_id,
                "entity_id": entity_id,
                "device_type": device_type,
                "duration_minutes": duration,
            },
        )
        runtime.connection_lost_script_fired = True

    return dirty


async def async_run_fallback_stage(coordinator: FlairZoningCoordinator) -> bool:
    """Evaluate fallbacks for every room."""
    now = datetime.now().astimezone()
    dirty = False
    for room_id, room in coordinator.config.rooms.items():
        runtime = coordinator.room_runtime.setdefault(room_id, RoomRuntimeState())
        if await async_evaluate_room_fallback(
            coordinator, room, runtime, coordinator.config.global_options, now=now
        ):
            dirty = True
    return dirty
