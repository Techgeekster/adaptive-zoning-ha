"""Home Assistant services for Flair Zoning."""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .control.comfort import set_room_active_automation
from .control.room_auto import async_return_room_to_auto
from .coordinator import FlairZoningCoordinator
from .lovelace_generator import async_regenerate_lovelace
from .models.room_runtime import RoomRuntimeState

_LOGGER = logging.getLogger(__name__)

SERVICE_SET_ROOM_ACTIVE = "set_room_active"
SERVICE_RETURN_ROOM_TO_AUTO = "return_room_to_auto"
SERVICE_REGENERATE_LOVELACE = "regenerate_lovelace"
SERVICE_REAPPLY_GLOBAL_SETTINGS = "reapply_global_settings"
SERVICE_REAPPLY_ZONE_SETTINGS = "reapply_zone_settings"
SERVICE_RUN_CONTROL_CYCLE = "run_control_cycle"

SET_ROOM_ACTIVE_SCHEMA = vol.Schema(
    {
        vol.Required("room_id"): cv.string,
        vol.Required("active"): cv.boolean,
    }
)

RETURN_ROOM_TO_AUTO_SCHEMA = vol.Schema(
    {
        vol.Required("room_id"): cv.string,
    }
)

REAPPLY_GLOBAL_SETTINGS_SCHEMA = vol.Schema(
    {
        vol.Required("confirm"): vol.All(cv.boolean, vol.Equal(True)),
    }
)

REAPPLY_ZONE_SETTINGS_SCHEMA = vol.Schema(
    {
        vol.Required("zone_id"): cv.string,
        vol.Required("confirm"): vol.All(cv.boolean, vol.Equal(True)),
    }
)


async def async_setup_services(hass: HomeAssistant) -> None:
    """Register domain services (re-register on integration reload)."""

    async def async_set_room_active(call: ServiceCall) -> None:
        room_id = call.data["room_id"]
        active = bool(call.data["active"])
        coordinator = _first_coordinator(hass)
        if coordinator is None:
            _LOGGER.warning("No Flair Zoning config entry loaded for service call")
            return
        room = coordinator.config.rooms.get(room_id)
        if room is None:
            _LOGGER.warning("Unknown room_id for set_room_active: %s", room_id)
            return
        previous = room.active
        runtime = coordinator.room_runtime.setdefault(room_id, RoomRuntimeState())
        set_room_active_automation(room, active, runtime=runtime)
        coordinator.events.fire_if_changed(
            "room_active_changed",
            ("room_active", room_id),
            active,
            {
                "room_id": room_id,
                "zone_id": room.zone_id,
                "area_id": room.area_id,
                "active": active,
                "previous_active": previous,
                "reason": str(room.active_reason) if room.active_reason else None,
            },
        )
        await coordinator.async_save_config(room_id=room_id)

    async def async_return_room_to_auto_service(call: ServiceCall) -> None:
        room_id = call.data["room_id"]
        coordinator = _first_coordinator(hass)
        if coordinator is None:
            _LOGGER.warning(
                "No Flair Zoning config entry loaded for return_room_to_auto"
            )
            return
        if coordinator.config.rooms.get(room_id) is None:
            _LOGGER.warning("Unknown room_id for return_room_to_auto: %s", room_id)
            return
        await async_return_room_to_auto(coordinator, room_id)

    async def async_regenerate(call: ServiceCall) -> None:
        coordinator = _first_coordinator(hass)
        if coordinator is None:
            _LOGGER.warning(
                "No Flair Zoning config entry loaded for regenerate_lovelace"
            )
            return
        path = await async_regenerate_lovelace(coordinator)
        _LOGGER.info("Regenerated Lovelace templates at %s", path)

    async def async_reapply_global_settings(call: ServiceCall) -> None:
        """Reset zone/room policy inheritable overrides to inherit (FR-036b)."""
        del call  # confirm validated by schema
        coordinator = _first_coordinator(hass)
        if coordinator is None:
            _LOGGER.warning(
                "No Flair Zoning config entry loaded for reapply_global_settings"
            )
            return
        await coordinator.async_reapply_globals()
        _LOGGER.info(
            "Re-applied global settings: all zone/room policy overrides set to inherit"
        )

    async def async_reapply_zone_settings(call: ServiceCall) -> None:
        """Reset rooms in one zone to inherit (FR-036e)."""
        zone_id = str(call.data["zone_id"])
        coordinator = _first_coordinator(hass)
        if coordinator is None:
            _LOGGER.warning(
                "No Flair Zoning config entry loaded for reapply_zone_settings"
            )
            return
        if zone_id not in coordinator.config.zones:
            _LOGGER.warning("Unknown zone_id for reapply_zone_settings: %s", zone_id)
            return
        count = await coordinator.async_reapply_zone(zone_id)
        _LOGGER.info(
            "Re-applied zone settings for %s: reset %s room(s) to inherit",
            zone_id,
            count,
        )

    async def async_run_control_cycle(call: ServiceCall) -> None:
        """Force one coordinator control cycle (debug / troubleshooting)."""
        del call
        coordinator = _first_coordinator(hass)
        if coordinator is None:
            _LOGGER.warning("No Flair Zoning config entry loaded for run_control_cycle")
            return
        await coordinator.async_request_refresh()
        error = coordinator._last_pipeline_error
        if error:
            _LOGGER.warning("Control cycle finished with pipeline error: %s", error)
            return
        _LOGGER.info("Completed one Flair Zoning control cycle")

    for service_name, handler, schema in (
        (SERVICE_SET_ROOM_ACTIVE, async_set_room_active, SET_ROOM_ACTIVE_SCHEMA),
        (
            SERVICE_RETURN_ROOM_TO_AUTO,
            async_return_room_to_auto_service,
            RETURN_ROOM_TO_AUTO_SCHEMA,
        ),
        (SERVICE_REGENERATE_LOVELACE, async_regenerate, None),
        (
            SERVICE_REAPPLY_GLOBAL_SETTINGS,
            async_reapply_global_settings,
            REAPPLY_GLOBAL_SETTINGS_SCHEMA,
        ),
        (
            SERVICE_REAPPLY_ZONE_SETTINGS,
            async_reapply_zone_settings,
            REAPPLY_ZONE_SETTINGS_SCHEMA,
        ),
        (SERVICE_RUN_CONTROL_CYCLE, async_run_control_cycle, None),
    ):
        if hass.services.has_service(DOMAIN, service_name):
            hass.services.async_remove(DOMAIN, service_name)
        if schema is not None:
            hass.services.async_register(DOMAIN, service_name, handler, schema=schema)
        else:
            hass.services.async_register(DOMAIN, service_name, handler)
    _LOGGER.debug(
        "Registered Flair Zoning services including %s, %s, and %s",
        SERVICE_REAPPLY_GLOBAL_SETTINGS,
        SERVICE_REAPPLY_ZONE_SETTINGS,
        SERVICE_RUN_CONTROL_CYCLE,
    )


async def async_unload_services(hass: HomeAssistant) -> None:
    """Remove domain services when the last config entry unloads."""
    if hass.config_entries.async_entries(DOMAIN):
        return
    for service_name in (
        SERVICE_SET_ROOM_ACTIVE,
        SERVICE_RETURN_ROOM_TO_AUTO,
        SERVICE_REGENERATE_LOVELACE,
        SERVICE_REAPPLY_GLOBAL_SETTINGS,
        SERVICE_REAPPLY_ZONE_SETTINGS,
        SERVICE_RUN_CONTROL_CYCLE,
    ):
        if hass.services.has_service(DOMAIN, service_name):
            hass.services.async_remove(DOMAIN, service_name)


def _first_coordinator(hass: HomeAssistant) -> FlairZoningCoordinator | None:
    entries = hass.data.get(DOMAIN) or {}
    for coordinator in entries.values():
        if isinstance(coordinator, FlairZoningCoordinator):
            return coordinator
    return None
