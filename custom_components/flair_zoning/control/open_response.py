"""Window/door open-response evaluation and zone HVAC actions (US12 / FR-010-open)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN

from ..models import ComfortState, HvacMode, OpenResponse, SuspendZoneThermostatMode
from ..models.room import WindowDoorSensor
from ..util.inherit import effective_open_response
from ..util.sensors import effective_window_door_sensors

if TYPE_CHECKING:
    from ..coordinator import FlairZoningCoordinator
    from ..models import ThermostatZone, ZoningRoom

_LOGGER = logging.getLogger(__name__)

_ZONE_ACTION_PRIORITY = (
    OpenResponse.SUSPEND_ZONE,
    OpenResponse.FAN_ONLY,
)


def sensor_is_open(hass, entity_id: str) -> bool:
    """Return True when a registered window/door sensor reports open."""
    state = hass.states.get(entity_id)
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return False
    value = state.state.lower()
    return value in (STATE_ON, "open", "detected", "true", "1")


def effective_sensor_response(
    room: ZoningRoom,
    sensor: WindowDoorSensor,
    *,
    zone: ThermostatZone | None,
    global_options,
) -> OpenResponse:
    """Effective open-response for one sensor (per-sensor override or room chain)."""
    override = sensor.open_response_override
    if override not in (None, "inherit_room"):
        try:
            return (
                override
                if isinstance(override, OpenResponse)
                else OpenResponse(str(override))
            )
        except ValueError:
            pass
    return effective_open_response(room, global_options, zone=zone)


def open_sensor_responses_for_zone(
    coordinator: FlairZoningCoordinator,
    zone_id: str,
) -> list[OpenResponse]:
    """Collect effective responses for all open sensors in a zone."""
    hass = coordinator.hass
    global_options = coordinator.config.global_options
    responses: list[OpenResponse] = []
    for room in coordinator.config.rooms.values():
        if room.zone_id != zone_id:
            continue
        zone = coordinator.config.zones.get(room.zone_id)
        for sensor in effective_window_door_sensors(room, zone):
            if not sensor.entity_id or not sensor_is_open(hass, sensor.entity_id):
                continue
            responses.append(
                effective_sensor_response(
                    room, sensor, zone=zone, global_options=global_options
                )
            )
    return responses


def resolve_zone_open_response_action(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
) -> OpenResponse | None:
    """Arbitrate zone-level open-response among open sensors (FR-010-open)."""
    responses = open_sensor_responses_for_zone(coordinator, zone.zone_id)
    for action in _ZONE_ACTION_PRIORITY:
        if action in responses:
            return action
    return None


def room_has_open_suspend_room(
    coordinator: FlairZoningCoordinator,
    room: ZoningRoom,
) -> bool:
    """True when an open sensor on this room requires suspend-room."""
    hass = coordinator.hass
    global_options = coordinator.config.global_options
    zone = coordinator.config.zones.get(room.zone_id)
    for sensor in effective_window_door_sensors(room, zone):
        if not sensor.entity_id or not sensor_is_open(hass, sensor.entity_id):
            continue
        if (
            effective_sensor_response(
                room, sensor, zone=zone, global_options=global_options
            )
            == OpenResponse.SUSPEND_ROOM
        ):
            return True
    return False


def room_open_response_suspend_blocks_conditioning(
    coordinator: FlairZoningCoordinator,
    room: ZoningRoom,
) -> bool:
    """Suspend-room excludes demand unless min/max safety applies (FR-010-open-d)."""
    if not room_has_open_suspend_room(coordinator, room):
        return False
    if room.comfort_state in (
        ComfortState.MIN_VIOLATION,
        ComfortState.MAX_VIOLATION,
    ):
        return False
    return True


def _zone_open_response_active(
    coordinator: FlairZoningCoordinator,
    zone_id: str,
) -> bool:
    """True when any open sensor in the zone has a non-none response."""
    return any(
        response != OpenResponse.NONE
        for response in open_sensor_responses_for_zone(coordinator, zone_id)
    )


def _target_hvac_mode_for_zone_action(
    zone: ThermostatZone,
    action: OpenResponse,
) -> HvacMode | None:
    if action == OpenResponse.SUSPEND_ZONE:
        if zone.suspend_zone_thermostat_mode == SuspendZoneThermostatMode.FAN:
            return HvacMode.FAN
        return HvacMode.OFF
    if action == OpenResponse.FAN_ONLY:
        return HvacMode.FAN
    return None


async def _async_apply_zone_open_response_hvac(
    coordinator: FlairZoningCoordinator,
    zone: ThermostatZone,
) -> bool:
    """Drive or restore zone thermostat mode for open-response (FR-010-open-c/e)."""
    from .thermostat_sync import mark_pending_write

    runtime = zone.runtime_state
    if runtime.user_thermostat_override_active:
        return False

    action = resolve_zone_open_response_action(coordinator, zone)
    climate_id = zone.climate_entity_id
    if not climate_id:
        return False

    dirty = False
    if action is None:
        if not runtime.open_response_applied_mode:
            return False
        restore_raw = runtime.open_response_saved_hvac_mode
        runtime.open_response_applied_mode = None
        runtime.open_response_saved_hvac_mode = None
        if not restore_raw:
            return False
        try:
            restore_mode = HvacMode(str(restore_raw))
        except ValueError:
            return False
        ok = await coordinator.bridge.async_set_climate_hvac_mode(
            climate_id, restore_mode
        )
        if not ok:
            return False
        climate_mode = {
            HvacMode.HEAT: "heat",
            HvacMode.COOL: "cool",
            HvacMode.HEAT_COOL: "heat_cool",
            HvacMode.FAN: "fan_only",
            HvacMode.OFF: "off",
        }.get(restore_mode, str(restore_mode))
        mark_pending_write(coordinator, climate_id, "hvac_mode", climate_mode)
        coordinator.events.fire_if_changed(
            "zone_hvac_mode_changed",
            ("zone_hvac_mode", zone.zone_id),
            str(restore_mode),
            {
                "zone_id": zone.zone_id,
                "mode": str(restore_mode),
                "previous_mode": str(zone.hvac_mode),
                "source": "open_response",
            },
        )
        _LOGGER.info(
            "Zone %s open-response cleared; restored thermostat to %s",
            zone.zone_id,
            restore_mode,
        )
        return True

    target_mode = _target_hvac_mode_for_zone_action(zone, action)
    if target_mode is None:
        return False

    if not runtime.open_response_applied_mode:
        runtime.open_response_saved_hvac_mode = str(zone.hvac_mode)

    climate = coordinator.bridge.read_climate_snapshot(climate_id)
    if climate is not None:
        from ..flair_bridge import map_climate_hvac_mode

        current = map_climate_hvac_mode(str(climate.get("state") or ""))
        if current == target_mode:
            runtime.open_response_applied_mode = str(action)
            return dirty

    ok = await coordinator.bridge.async_set_climate_hvac_mode(climate_id, target_mode)
    if not ok:
        return False
    climate_mode = {
        HvacMode.HEAT: "heat",
        HvacMode.COOL: "cool",
        HvacMode.HEAT_COOL: "heat_cool",
        HvacMode.FAN: "fan_only",
        HvacMode.OFF: "off",
    }.get(target_mode, str(target_mode))
    mark_pending_write(coordinator, climate_id, "hvac_mode", climate_mode)
    runtime.open_response_applied_mode = str(action)
    coordinator.events.fire_if_changed(
        "zone_hvac_mode_changed",
        ("zone_hvac_mode", zone.zone_id),
        str(target_mode),
        {
            "zone_id": zone.zone_id,
            "mode": str(target_mode),
            "previous_mode": str(zone.hvac_mode),
            "source": "open_response",
        },
    )
    _LOGGER.info(
        "Zone %s open-response %s → thermostat %s",
        zone.zone_id,
        action,
        target_mode,
    )
    return True


async def async_run_open_response_stage(
    coordinator: FlairZoningCoordinator,
) -> bool:
    """Evaluate sensors, fire events, and apply zone suspend/fan actions."""
    hass = coordinator.hass
    global_options = coordinator.config.global_options
    dirty = False

    for room in coordinator.config.rooms.values():
        zone = coordinator.config.zones.get(room.zone_id)
        sensors = effective_window_door_sensors(room, zone)
        if not sensors:
            continue
        for sensor in sensors:
            entity_id = sensor.entity_id
            if not entity_id:
                continue
            response = effective_sensor_response(
                room, sensor, zone=zone, global_options=global_options
            )
            is_open = sensor_is_open(hass, entity_id)
            active = is_open and response != OpenResponse.NONE
            if coordinator.events.fire_open_response_changed(
                room,
                sensor_entity_id=entity_id,
                response=str(response),
                active=active,
                zone=zone,
            ):
                dirty = True

    for zone in coordinator.config.zones.values():
        zone.runtime_state.open_response_active = _zone_open_response_active(
            coordinator, zone.zone_id
        )
        if await _async_apply_zone_open_response_hvac(coordinator, zone):
            dirty = True

    return dirty
