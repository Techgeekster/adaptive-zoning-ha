"""WebSocket API for extension-owned schedules (research.md R11)."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .chart_series import ChartEntityRequest, async_build_chart_series
from .chart_periods import VALID_CHART_RANGES, VALID_COMPARE_MODES
from .const import DOMAIN, INTEGRATION_VERSION
from .coordinator import FlairZoningCoordinator
from .models import GlobalOptions, RoomSchedule, WindowDoorSensor, ZoneSchedule
from .storage import FlairZoningStorage
from .util.comfort import apply_threshold_number_change
from .util.validation import validate_global_comfort_band

_LOGGER = logging.getLogger(__name__)

WS_LIST = f"{DOMAIN}/schedule/list"
WS_GET = f"{DOMAIN}/schedule/get"
WS_SAVE = f"{DOMAIN}/schedule/save"
WS_VALIDATE_EVENT = f"{DOMAIN}/schedule/validate_event"
WS_APPLY_PRESET = f"{DOMAIN}/schedule/apply_preset"
WS_SAVE_PRESET = f"{DOMAIN}/schedule/save_preset"
WS_DELETE_PRESET = f"{DOMAIN}/schedule/delete_preset"
WS_DUPLICATE = f"{DOMAIN}/schedule/duplicate"
WS_LIST_PRESETS = f"{DOMAIN}/schedule/list_presets"
WS_LOVELACE_CONFIG = f"{DOMAIN}/lovelace/config"
WS_GLOBAL_GET = f"{DOMAIN}/global_options/get"
WS_GLOBAL_SAVE = f"{DOMAIN}/global_options/save"
WS_ROOMS_REORDER = f"{DOMAIN}/rooms/reorder"
WS_ROOM_SET_THRESHOLD = f"{DOMAIN}/room/set_threshold"
WS_ROOM_SAVE_SENSORS = f"{DOMAIN}/room/save_sensors"
WS_ZONE_SAVE_SENSORS = f"{DOMAIN}/zone/save_sensors"
WS_ROOM_RETURN_TO_AUTO = f"{DOMAIN}/room/return_to_auto"
WS_ZONE_FAN_HOLD = f"{DOMAIN}/zone/fan_hold"
WS_CHART_SERIES = f"{DOMAIN}/chart/series"
WS_HISTORY_SYNC_START = f"{DOMAIN}/chart/history_sync_start"
WS_HISTORY_SYNC_STATUS = f"{DOMAIN}/chart/history_sync_status"


def _coordinator(hass: HomeAssistant, entry_id: str | None) -> FlairZoningCoordinator:
    entries = hass.data.get(DOMAIN) or {}
    if entry_id and entry_id in entries:
        return entries[entry_id]
    for coordinator in entries.values():
        if isinstance(coordinator, FlairZoningCoordinator):
            return coordinator
    raise HomeAssistantError("Flair Zoning is not loaded")


def _schedule_payload(schedule: RoomSchedule) -> dict[str, Any]:
    return schedule.to_dict()


def _room_schedule_summary(
    coordinator: FlairZoningCoordinator, room_id: str
) -> dict[str, Any]:
    room = coordinator.config.rooms[room_id]
    schedule = None
    if room.schedule_id:
        schedule = coordinator.config.schedules.get(room.schedule_id)
    return {
        "room_id": room_id,
        "zone_id": room.zone_id,
        "name": room.name,
        "schedule_id": room.schedule_id,
        "schedule": schedule.to_dict() if schedule else None,
    }


async def handle_list_schedules(
    coordinator: FlairZoningCoordinator,
) -> dict[str, Any]:
    """List room schedules and presets."""
    rooms = [
        _room_schedule_summary(coordinator, room_id)
        for room_id in coordinator.config.rooms
    ]
    presets = [
        preset.to_dict() for preset in coordinator.config.schedule_presets.values()
    ]
    zones = [
        {"zone_id": zone.zone_id, "name": zone.name}
        for zone in coordinator.config.zones.values()
    ]
    return {
        "rooms": rooms,
        "presets": presets,
        "zones": zones,
        "schedule_default_inactive": bool(
            getattr(
                coordinator.config.global_options, "schedule_default_inactive", True
            )
        ),
        "schedule_active_preset_id": getattr(
            coordinator.config.global_options, "schedule_active_preset_id", None
        ),
    }


async def handle_get_schedule(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Get one room or zone schedule."""
    if msg.get("zone_id"):
        zone = coordinator.config.zones.get(msg["zone_id"])
        if zone is None:
            raise ValueError("Unknown zone_id")
        return {
            "zone_id": zone.zone_id,
            "zone_schedule": (
                zone.zone_schedule.to_dict() if zone.zone_schedule else None
            ),
        }
    room_id = msg.get("room_id")
    schedule_id = msg.get("schedule_id")
    if room_id:
        if room_id not in coordinator.config.rooms:
            raise ValueError("Unknown room_id")
        return _room_schedule_summary(coordinator, room_id)
    if schedule_id:
        schedule = coordinator.config.schedules.get(schedule_id)
        if schedule is None:
            raise ValueError("Unknown schedule_id")
        return {"schedule": _schedule_payload(schedule)}
    raise ValueError("room_id, schedule_id, or zone_id required")


async def handle_save_schedule(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Save a room or zone schedule."""
    raw = msg["schedule"]
    if msg.get("zone_id"):
        zone = coordinator.config.zones.get(msg["zone_id"])
        if zone is None:
            raise ValueError("Unknown zone_id")
        if not isinstance(raw, dict):
            raise ValueError("schedule must be an object")
        zone_data = dict(raw)
        if not zone_data.get("schedule_id"):
            zone_data["schedule_id"] = FlairZoningStorage.new_schedule_id()
        if "name" not in zone_data:
            zone_data["name"] = f"{zone.name} schedule"
        zone.zone_schedule = ZoneSchedule.from_dict(zone_data)
        await coordinator.storage.async_save(coordinator.config)
        await coordinator.async_request_refresh()
        return {
            "zone_id": zone.zone_id,
            "zone_schedule": zone.zone_schedule.to_dict(),
        }

    schedule_data = dict(raw)
    if not schedule_data.get("schedule_id"):
        schedule_data["schedule_id"] = FlairZoningStorage.new_schedule_id()
    if "blocks" not in schedule_data:
        schedule_data["blocks"] = []
    if "name" not in schedule_data:
        schedule_data["name"] = "Schedule"
    schedule = RoomSchedule.from_dict(schedule_data)
    room_id = msg.get("room_id")
    if room_id:
        room = coordinator.config.rooms.get(room_id)
        if room is None:
            raise ValueError("Unknown room_id")
        room.schedule_id = schedule.schedule_id
    await coordinator.storage.async_save_schedule(coordinator.config, schedule)
    await coordinator.async_request_refresh()
    return {
        "schedule": _schedule_payload(schedule),
        "room_id": room_id,
    }


async def handle_validate_event(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Check an event's zone modes against other rooms' overlapping events."""
    from .control.schedule_engine import find_zone_mode_conflict
    from .models import ScheduleBlock

    block = ScheduleBlock.from_dict(msg["block"])
    ignore = {str(block_id) for block_id in msg.get("ignore_block_ids", [])}
    return {"conflict": find_zone_mode_conflict(coordinator, block, ignore)}


async def handle_save_preset(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Save the current schedule as a named preset, or delete one.

    An empty name with preset_id deletes. This uses the long-registered
    save_preset websocket command so delete works even when delete_preset
    was never added to the running command table.
    """
    preset_id = msg.get("preset_id")
    name = str(msg.get("name") or "").strip()
    if preset_id and (not name or name.startswith("__deleted__")):
        await coordinator.storage.async_delete_preset(
            coordinator.config,
            preset_id=preset_id,
        )
        return {"deleted": preset_id}
    _, preset = await coordinator.storage.async_save_preset(
        coordinator.config,
        name=msg["name"],
        schedule_id=msg.get("schedule_id"),
        room_id=msg.get("room_id"),
        preset_id=preset_id,
    )
    return {"preset": preset.to_dict()}


async def handle_delete_preset(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Delete a named schedule preset."""
    await coordinator.storage.async_delete_preset(
        coordinator.config,
        preset_id=msg["preset_id"],
    )
    return {"deleted": msg["preset_id"]}


async def handle_apply_preset(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Apply a preset to a room."""
    await coordinator.storage.async_apply_preset(
        coordinator.config,
        preset_id=msg["preset_id"],
        room_id=msg["room_id"],
    )
    await coordinator.async_request_refresh()
    return _room_schedule_summary(coordinator, msg["room_id"])


async def handle_duplicate_schedule(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Duplicate a schedule to another room or day."""
    if msg["mode"] == "room":
        await coordinator.storage.async_duplicate_schedule_to_room(
            coordinator.config,
            source_room_id=msg["source_room_id"],
            target_room_id=msg["target_room_id"],
        )
        await coordinator.async_request_refresh()
        return _room_schedule_summary(coordinator, msg["target_room_id"])
    await coordinator.storage.async_duplicate_blocks_to_day(
        coordinator.config,
        schedule_id=msg.get("schedule_id"),
        room_id=msg.get("room_id"),
        source_day=int(msg["source_day"]),
        target_day=int(msg["target_day"]),
    )
    await coordinator.async_request_refresh()
    room_id = msg.get("room_id")
    if room_id:
        return _room_schedule_summary(coordinator, room_id)
    schedule_id = msg.get("schedule_id")
    schedule = coordinator.config.schedules.get(schedule_id or "")
    return {"schedule": schedule.to_dict() if schedule else None}


from .util.sensors import repair_sensor_model_fields


async def handle_lovelace_config(
    coordinator: FlairZoningCoordinator,
) -> dict[str, Any]:
    """Return zone/room metadata for Lovelace strategy generation."""
    # Always rebuild from storage so zone/room models match the current code,
    # even when HA kept stale instances in the coordinator after a hot reload.
    import importlib

    from . import lovelace_meta as lovelace_meta_module
    from .util import sensors as sensors_module

    importlib.reload(sensors_module)
    importlib.reload(lovelace_meta_module)

    fresh = await coordinator.storage.async_load()
    sensors_module.repair_sensor_model_fields(fresh.zones, fresh.rooms)
    return lovelace_meta_module.build_lovelace_config(
        entry_id=coordinator.entry.entry_id,
        global_options=fresh.global_options,
        zones=fresh.zones,
        rooms=fresh.rooms,
    )


def _validate_global_options_payload(raw: dict[str, Any]) -> GlobalOptions:
    """Validate and normalize a global-options save payload."""
    unit = str(raw.get("temperature_unit", "F")).upper()
    if unit not in ("F", "C"):
        raise ValueError("temperature_unit must be F or C")
    merged = dict(raw)
    merged["temperature_unit"] = unit
    try:
        options = GlobalOptions.from_dict(merged)
    except (TypeError, ValueError) as err:
        raise ValueError(str(err)) from err
    errors = validate_global_comfort_band(options)
    if errors:
        raise ValueError("; ".join(f"{key}: {code}" for key, code in errors.items()))
    return options


async def handle_get_global_options(
    coordinator: FlairZoningCoordinator,
) -> dict[str, Any]:
    """Return current global options."""
    return {"global_options": coordinator.config.global_options.to_dict()}


async def handle_save_global_options(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Validate and persist global options."""
    raw = msg.get("global_options")
    if not isinstance(raw, dict):
        raise ValueError("global_options must be an object")
    merged = coordinator.config.global_options.to_dict()
    merged.update(raw)
    options = _validate_global_options_payload(merged)
    coordinator.config.global_options = options
    await coordinator.async_save_config()
    return {"global_options": options.to_dict()}


async def handle_chart_series(
    hass: HomeAssistant,
    msg: dict[str, Any],
    coordinator: FlairZoningCoordinator | None = None,
) -> dict[str, Any]:
    """Return aligned chart series for runtime/state comparison charts."""
    import importlib

    from . import chart_periods as chart_periods_module
    from . import chart_series as chart_series_module
    from . import history_sync as history_sync_module

    # Custom components stay in memory until reload; re-read chart code from disk.
    importlib.reload(chart_periods_module)
    importlib.reload(history_sync_module)
    importlib.reload(chart_series_module)

    entities_raw = msg.get("entities")
    if not isinstance(entities_raw, list) or not entities_raw:
        raise ValueError("entities must be a non-empty list")
    entities: list[ChartEntityRequest] = []
    for item in entities_raw:
        if not isinstance(item, dict):
            raise ValueError("each entity must be an object")
        entity_id = item.get("entity_id") or item.get("entity")
        name = item.get("name")
        kind = item.get("kind")
        if not isinstance(entity_id, str) or not entity_id:
            raise ValueError("entity_id is required")
        if not isinstance(name, str) or not name:
            raise ValueError("name is required")
        if kind not in ("runtime", "state"):
            raise ValueError("kind must be runtime or state")
        entities.append(
            chart_series_module.ChartEntityRequest(
                entity_id=entity_id, name=name, kind=kind
            )
        )
    range_id = str(msg.get("range") or "day")
    compare_mode = str(msg.get("compare") or "off")
    if range_id not in VALID_CHART_RANGES:
        raise ValueError(f"Invalid range: {range_id}")
    if compare_mode not in VALID_COMPARE_MODES:
        raise ValueError(f"Invalid compare mode: {compare_mode}")
    zones = coordinator.config.zones if coordinator is not None else None
    retention_days = (
        int(coordinator.config.global_options.runtime_retention_days)
        if coordinator is not None
        else None
    )
    payload = await chart_series_module.async_build_chart_series(
        hass,
        entities=entities,
        range_id=range_id,
        compare_mode=compare_mode,
        zones=zones,
        runtime_retention_days=retention_days,
    )
    payload["chart_engine"] = INTEGRATION_VERSION
    return payload


async def handle_history_sync_start(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Start an async climate history sync job."""
    return await coordinator.async_start_history_sync()


async def handle_history_sync_status(
    coordinator: FlairZoningCoordinator,
) -> dict[str, Any]:
    """Return progress for the current history sync job."""
    return coordinator.history_sync_status()


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register schedule WebSocket commands."""
    websocket_api.async_register_command(hass, ws_list_schedules)
    websocket_api.async_register_command(hass, ws_get_schedule)
    websocket_api.async_register_command(hass, ws_save_schedule)
    websocket_api.async_register_command(hass, ws_validate_event)
    websocket_api.async_register_command(hass, ws_list_presets)
    websocket_api.async_register_command(hass, ws_save_preset)
    websocket_api.async_register_command(hass, ws_delete_preset)
    websocket_api.async_register_command(hass, ws_apply_preset)
    websocket_api.async_register_command(hass, ws_duplicate_schedule)
    websocket_api.async_register_command(hass, ws_lovelace_config)
    websocket_api.async_register_command(hass, ws_get_global_options)
    websocket_api.async_register_command(hass, ws_save_global_options)
    websocket_api.async_register_command(hass, ws_reorder_rooms)
    websocket_api.async_register_command(hass, ws_room_set_threshold)
    websocket_api.async_register_command(hass, ws_room_save_sensors)
    websocket_api.async_register_command(hass, ws_zone_save_sensors)
    websocket_api.async_register_command(hass, ws_room_return_to_auto)
    websocket_api.async_register_command(hass, ws_zone_fan_hold)
    websocket_api.async_register_command(hass, ws_chart_series)
    websocket_api.async_register_command(hass, ws_history_sync_start)
    websocket_api.async_register_command(hass, ws_history_sync_status)


def _send_error(
    connection: websocket_api.ActiveConnection,
    msg_id: int,
    code: str,
    message: str,
) -> None:
    connection.send_error(msg_id, code, message)


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_LIST,
        vol.Optional("entry_id"): cv.string,
    }
)
@websocket_api.async_response
async def ws_list_schedules(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """List room schedules."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    connection.send_result(msg["id"], await handle_list_schedules(coordinator))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_GET,
        vol.Optional("entry_id"): cv.string,
        vol.Optional("room_id"): cv.string,
        vol.Optional("schedule_id"): cv.string,
        vol.Optional("zone_id"): cv.string,
    }
)
@websocket_api.async_response
async def ws_get_schedule(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Get one room or zone schedule."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(msg["id"], await handle_get_schedule(coordinator, msg))
    except ValueError as err:
        _send_error(connection, msg["id"], "not_found", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_SAVE,
        vol.Optional("entry_id"): cv.string,
        vol.Optional("room_id"): cv.string,
        vol.Optional("zone_id"): cv.string,
        vol.Required("schedule"): dict,
    }
)
@websocket_api.async_response
async def ws_save_schedule(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Save a room or zone schedule."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(msg["id"], await handle_save_schedule(coordinator, msg))
    except ValueError as err:
        _send_error(connection, msg["id"], "invalid_format", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_LIST_PRESETS,
        vol.Optional("entry_id"): cv.string,
    }
)
@websocket_api.async_response
async def ws_list_presets(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """List named schedule presets."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    connection.send_result(
        msg["id"],
        {
            "presets": [
                preset.to_dict()
                for preset in coordinator.config.schedule_presets.values()
            ]
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_SAVE_PRESET,
        vol.Optional("entry_id"): cv.string,
        vol.Required("name"): cv.string,
        vol.Optional("room_id"): cv.string,
        vol.Optional("schedule_id"): cv.string,
        vol.Optional("preset_id"): cv.string,
    }
)
@websocket_api.async_response
async def ws_save_preset(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Save the current schedule as a named preset."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(msg["id"], await handle_save_preset(coordinator, msg))
    except ValueError as err:
        _send_error(connection, msg["id"], "invalid_format", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_DELETE_PRESET,
        vol.Optional("entry_id"): cv.string,
        vol.Required("preset_id"): cv.string,
    }
)
@websocket_api.async_response
async def ws_delete_preset(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Delete a named schedule preset."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(msg["id"], await handle_delete_preset(coordinator, msg))
    except ValueError as err:
        _send_error(connection, msg["id"], "not_found", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_APPLY_PRESET,
        vol.Optional("entry_id"): cv.string,
        vol.Required("preset_id"): cv.string,
        vol.Required("room_id"): cv.string,
    }
)
@websocket_api.async_response
async def ws_apply_preset(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Apply a preset to a room."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(msg["id"], await handle_apply_preset(coordinator, msg))
    except ValueError as err:
        _send_error(connection, msg["id"], "not_found", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_VALIDATE_EVENT,
        vol.Optional("entry_id"): cv.string,
        vol.Required("block"): dict,
        vol.Optional("ignore_block_ids"): [cv.string],
    }
)
@websocket_api.async_response
async def ws_validate_event(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Validate a schedule event before it is saved."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(
            msg["id"], await handle_validate_event(coordinator, msg)
        )
    except (KeyError, ValueError, TypeError) as err:
        _send_error(connection, msg["id"], "invalid_format", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_DUPLICATE,
        vol.Optional("entry_id"): cv.string,
        vol.Required("mode"): vol.In(["room", "day"]),
        vol.Optional("source_room_id"): cv.string,
        vol.Optional("target_room_id"): cv.string,
        vol.Optional("room_id"): cv.string,
        vol.Optional("schedule_id"): cv.string,
        vol.Optional("source_day"): vol.All(vol.Coerce(int), vol.Range(min=0, max=6)),
        vol.Optional("target_day"): vol.All(vol.Coerce(int), vol.Range(min=0, max=6)),
    }
)
@websocket_api.async_response
async def ws_duplicate_schedule(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Duplicate a schedule to another room or day."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(
            msg["id"], await handle_duplicate_schedule(coordinator, msg)
        )
    except (KeyError, ValueError, TypeError) as err:
        _send_error(connection, msg["id"], "invalid_format", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_LOVELACE_CONFIG,
        vol.Optional("entry_id"): cv.string,
    }
)
@websocket_api.async_response
async def ws_lovelace_config(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return zone/room metadata for the Lovelace strategy module."""
    try:
        coordinator = _coordinator(hass, msg.get("entry_id"))
        connection.send_result(msg["id"], await handle_lovelace_config(coordinator))
    except Exception as err:  # noqa: BLE001
        _LOGGER.exception("Flair Zoning lovelace/config failed")
        connection.send_error(msg["id"], "failed", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_GLOBAL_GET,
        vol.Optional("entry_id"): cv.string,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_get_global_options(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return integration global options."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    connection.send_result(msg["id"], await handle_get_global_options(coordinator))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_GLOBAL_SAVE,
        vol.Optional("entry_id"): cv.string,
        vol.Required("global_options"): dict,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_save_global_options(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Validate and persist integration global options."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(
            msg["id"], await handle_save_global_options(coordinator, msg)
        )
    except ValueError as err:
        _send_error(connection, msg["id"], "invalid_format", str(err))


async def handle_reorder_rooms(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Persist dashboard room order."""
    room_ids = msg.get("room_ids")
    if not isinstance(room_ids, list) or not room_ids:
        raise ValueError("room_ids must be a non-empty list")
    known = coordinator.config.rooms
    ordered: list[str] = []
    for room_id in room_ids:
        if not isinstance(room_id, str) or room_id not in known:
            raise ValueError(f"Unknown room id: {room_id}")
        if room_id not in ordered:
            ordered.append(room_id)
    remaining = [
        room_id
        for room_id, room in sorted(
            known.items(),
            key=lambda item: (getattr(item[1], "sort_index", 0), item[1].name.lower()),
        )
        if room_id not in ordered
    ]
    for index, room_id in enumerate(ordered + remaining):
        known[room_id].sort_index = index
    await coordinator.async_save_config()
    return {
        "rooms": [
            {"room_id": room.room_id, "sort_index": room.sort_index}
            for room in known.values()
        ]
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_ROOMS_REORDER,
        vol.Optional("entry_id"): cv.string,
        vol.Required("room_ids"): [cv.string],
    }
)
@websocket_api.async_response
async def ws_reorder_rooms(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Save user room list order for the dashboard."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(msg["id"], await handle_reorder_rooms(coordinator, msg))
    except ValueError as err:
        _send_error(connection, msg["id"], "invalid_format", str(err))


async def handle_room_save_sensors(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Persist room motion and entry sensor assignments from the dashboard."""
    room_id = msg.get("room_id")
    if not isinstance(room_id, str) or room_id not in coordinator.config.rooms:
        raise ValueError("Unknown room_id")
    room = coordinator.config.rooms[room_id]
    reload_entities = False

    if "motion_entity_ids" in msg:
        raw_motion = msg.get("motion_entity_ids")
        if raw_motion is None:
            motion_ids: list[str] = []
        elif not isinstance(raw_motion, list):
            raise ValueError("motion_entity_ids must be a list")
        else:
            motion_ids = []
            seen: set[str] = set()
            for item in raw_motion:
                if not isinstance(item, str) or not item.strip():
                    continue
                entity_id = item.strip()
                if entity_id in seen:
                    continue
                seen.add(entity_id)
                motion_ids.append(entity_id)
        room.motion_entity_ids = motion_ids
        if motion_ids:
            room.inheritable_overrides.motion_entity_ids_source = "custom"
        if not motion_ids:
            room.motion_enabled = False

    if "window_door_entity_ids" in msg:
        raw_entry = msg.get("window_door_entity_ids")
        if raw_entry is None:
            selected: list[str] = []
        elif not isinstance(raw_entry, list):
            raise ValueError("window_door_entity_ids must be a list")
        else:
            selected = []
            seen_entry: set[str] = set()
            for item in raw_entry:
                if not isinstance(item, str) or not item.strip():
                    continue
                entity_id = item.strip()
                if entity_id in seen_entry:
                    continue
                seen_entry.add(entity_id)
                selected.append(entity_id)
        prior = {
            sensor.entity_id: sensor
            for sensor in room.window_door_sensors
            if sensor.entity_id
        }
        room.window_door_sensors = [
            WindowDoorSensor(
                entity_id=entity_id,
                open_response_override=prior.get(
                    entity_id, WindowDoorSensor(entity_id=entity_id)
                ).open_response_override,
            )
            for entity_id in selected
        ]
        if selected:
            room.inheritable_overrides.entry_entity_ids_source = "custom"
        reload_entities = True

    await coordinator.async_save_config(room_id=room_id)
    if reload_entities:
        await coordinator.async_reload_entities()
    return {
        "room_id": room_id,
        "motion_entity_ids": list(room.motion_entity_ids),
        "window_door_entity_ids": [
            sensor.entity_id for sensor in room.window_door_sensors if sensor.entity_id
        ],
    }


async def handle_zone_save_sensors(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Persist zone motion and entry sensor assignments from the dashboard."""
    zone_id = msg.get("zone_id")
    if not isinstance(zone_id, str) or zone_id not in coordinator.config.zones:
        raise ValueError("Unknown zone_id")
    zone = coordinator.config.zones[zone_id]
    repair_sensor_model_fields({zone_id: zone}, coordinator.config.rooms)
    reload_entities = False

    if "motion_entity_ids" in msg:
        raw_motion = msg.get("motion_entity_ids")
        if raw_motion is None:
            motion_ids: list[str] = []
        elif not isinstance(raw_motion, list):
            raise ValueError("motion_entity_ids must be a list")
        else:
            motion_ids = []
            seen: set[str] = set()
            for item in raw_motion:
                if not isinstance(item, str) or not item.strip():
                    continue
                entity_id = item.strip()
                if entity_id in seen:
                    continue
                seen.add(entity_id)
                motion_ids.append(entity_id)
        zone.motion_entity_ids = motion_ids
        if motion_ids:
            zone.inheritable_overrides.motion_entity_ids_source = "custom"

    if "window_door_entity_ids" in msg:
        raw_entry = msg.get("window_door_entity_ids")
        if raw_entry is None:
            selected: list[str] = []
        elif not isinstance(raw_entry, list):
            raise ValueError("window_door_entity_ids must be a list")
        else:
            selected = []
            seen_entry: set[str] = set()
            for item in raw_entry:
                if not isinstance(item, str) or not item.strip():
                    continue
                entity_id = item.strip()
                if entity_id in seen_entry:
                    continue
                seen_entry.add(entity_id)
                selected.append(entity_id)
        prior = {
            sensor.entity_id: sensor
            for sensor in zone.window_door_sensors
            if sensor.entity_id
        }
        zone.window_door_sensors = [
            WindowDoorSensor(
                entity_id=entity_id,
                open_response_override=prior.get(
                    entity_id, WindowDoorSensor(entity_id=entity_id)
                ).open_response_override,
            )
            for entity_id in selected
        ]
        if selected:
            zone.inheritable_overrides.entry_entity_ids_source = "custom"
        reload_entities = True

    await coordinator.async_save_config()
    if reload_entities:
        await coordinator.async_reload_entities()
    return {
        "zone_id": zone_id,
        "motion_entity_ids": list(zone.motion_entity_ids),
        "window_door_entity_ids": [
            sensor.entity_id for sensor in zone.window_door_sensors if sensor.entity_id
        ],
    }


async def handle_room_set_threshold(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Persist a room set-point threshold; inherit unless the value moved."""
    from .util.inherit import is_inherit

    room_id = msg.get("room_id")
    if not isinstance(room_id, str) or room_id not in coordinator.config.rooms:
        raise ValueError("Unknown room_id")
    try:
        value = float(msg.get("value"))
    except (TypeError, ValueError) as err:
        raise ValueError("value must be a number") from err
    room = coordinator.config.rooms[room_id]
    zone = coordinator.config.zones.get(room.zone_id)
    apply_threshold_number_change(
        room,
        coordinator.config.global_options,
        value,
        zone=zone,
    )
    await coordinator.async_save_config(room_id=room_id)
    return {
        "room_id": room_id,
        "value": value,
        "source": (
            "inherit"
            if is_inherit(room.inheritable_overrides.set_point_threshold)
            else "override"
        ),
    }


async def handle_zone_fan_hold(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Enable a timed fan hold for a zone thermostat."""
    from .control.thermostat_sync import async_set_zone_fan_hold

    zone_id = msg.get("zone_id")
    if not isinstance(zone_id, str) or zone_id not in coordinator.config.zones:
        raise ValueError("Unknown zone_id")
    minutes = int(msg.get("minutes", 0))
    if minutes <= 0:
        raise ValueError("minutes must be greater than zero")
    await async_set_zone_fan_hold(coordinator, zone_id, minutes=minutes)
    return {"zone_id": zone_id, "minutes": minutes}


async def handle_room_return_to_auto(
    coordinator: FlairZoningCoordinator, msg: dict[str, Any]
) -> dict[str, Any]:
    """Clear user overrides and restore schedule-driven room state."""
    from .control.room_auto import async_return_room_to_auto

    room_id = msg.get("room_id")
    if not isinstance(room_id, str) or room_id not in coordinator.config.rooms:
        raise ValueError("Unknown room_id")
    changed = await async_return_room_to_auto(coordinator, room_id)
    room = coordinator.config.rooms[room_id]
    return {
        "room_id": room_id,
        "changed": changed,
        "active": room.active,
        "active_reason": (
            str(room.active_reason) if room.active_reason is not None else None
        ),
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_ROOM_SAVE_SENSORS,
        vol.Optional("entry_id"): cv.string,
        vol.Required("room_id"): cv.string,
        vol.Optional("motion_entity_ids"): [cv.string],
        vol.Optional("window_door_entity_ids"): [cv.string],
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_room_save_sensors(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Save motion and entry sensor entity assignments for a room."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(
            msg["id"], await handle_room_save_sensors(coordinator, msg)
        )
    except ValueError as err:
        _send_error(connection, msg["id"], "invalid_format", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_ZONE_SAVE_SENSORS,
        vol.Optional("entry_id"): cv.string,
        vol.Required("zone_id"): cv.string,
        vol.Optional("motion_entity_ids"): [cv.string],
        vol.Optional("window_door_entity_ids"): [cv.string],
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_zone_save_sensors(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Save motion and entry sensor entity assignments for a zone."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(
            msg["id"], await handle_zone_save_sensors(coordinator, msg)
        )
    except ValueError as err:
        _send_error(connection, msg["id"], "invalid_format", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_ROOM_RETURN_TO_AUTO,
        vol.Optional("entry_id"): cv.string,
        vol.Required("room_id"): cv.string,
    }
)
@websocket_api.async_response
async def ws_room_return_to_auto(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return one room to schedule-driven auto behavior."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(
            msg["id"], await handle_room_return_to_auto(coordinator, msg)
        )
    except ValueError as err:
        _send_error(connection, msg["id"], "invalid_format", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_ROOM_SET_THRESHOLD,
        vol.Optional("entry_id"): cv.string,
        vol.Required("room_id"): cv.string,
        vol.Required("value"): vol.Coerce(float),
    }
)
@websocket_api.async_response
async def ws_room_set_threshold(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Save a room set-point threshold from the dashboard control."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(
            msg["id"], await handle_room_set_threshold(coordinator, msg)
        )
    except ValueError as err:
        _send_error(connection, msg["id"], "invalid_format", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_ZONE_FAN_HOLD,
        vol.Optional("entry_id"): cv.string,
        vol.Required("zone_id"): cv.string,
        vol.Required("minutes"): vol.All(vol.Coerce(int), vol.Range(min=1, max=720)),
    }
)
@websocket_api.async_response
async def ws_zone_fan_hold(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Set a timed fan hold from the dashboard zone fan control."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(msg["id"], await handle_zone_fan_hold(coordinator, msg))
    except ValueError as err:
        _send_error(connection, msg["id"], "invalid_format", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_CHART_SERIES,
        vol.Optional("entry_id"): cv.string,
        vol.Required("range"): vol.In(VALID_CHART_RANGES),
        vol.Optional("compare"): vol.In(VALID_COMPARE_MODES),
        vol.Required("entities"): [dict],
    }
)
@websocket_api.async_response
async def ws_chart_series(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return chart series for comparison overlays."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(
            msg["id"], await handle_chart_series(hass, msg, coordinator)
        )
    except ValueError as err:
        _send_error(connection, msg["id"], "invalid_format", str(err))
    except Exception as err:  # noqa: BLE001
        _LOGGER.exception("Chart series failed")
        _send_error(connection, msg["id"], "unknown_error", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_HISTORY_SYNC_START,
        vol.Optional("entry_id"): cv.string,
    }
)
@websocket_api.async_response
async def ws_history_sync_start(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Start rebuilding runtime charts from thermostat history."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    try:
        connection.send_result(
            msg["id"], await handle_history_sync_start(coordinator, msg)
        )
    except ValueError as err:
        _send_error(connection, msg["id"], "invalid_format", str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_HISTORY_SYNC_STATUS,
        vol.Optional("entry_id"): cv.string,
    }
)
@websocket_api.async_response
async def ws_history_sync_status(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Poll async history sync progress."""
    coordinator = _coordinator(hass, msg.get("entry_id"))
    connection.send_result(msg["id"], await handle_history_sync_status(coordinator))
