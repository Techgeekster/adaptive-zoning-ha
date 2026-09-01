"""Device registry helpers for zone and room hierarchy."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN, ENTITY_PREFIX, INTEGRATION_NAME
from .models import ThermostatZone, ZoningRoom, ZoningVent
from .storage import FlairZoningConfig
from .util.slug import make_entity_slug

_LOGGER = logging.getLogger(__name__)


def integration_device_info(entry_id: str) -> DeviceInfo:
    """Return DeviceInfo for the integration hub device."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry_id)},
        name=INTEGRATION_NAME,
        manufacturer=INTEGRATION_NAME,
        model="Zoning Controller",
    )


def zone_device_info(zone: ThermostatZone, entry_id: str) -> DeviceInfo:
    """Return DeviceInfo for a thermostat zone parent device."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"zone_{zone.zone_id}")},
        name=f"{zone.name} (Flair Zoning Zone)",
        model="Thermostat Zone",
        via_device=(DOMAIN, entry_id),
    )


def room_device_info(room: ZoningRoom, zone: ThermostatZone) -> DeviceInfo:
    """Return DeviceInfo for a zoning room child device."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"room_{room.room_id}")},
        name=f"{room.name} (Flair Zoning Room)",
        model="Zoning Room",
        via_device=(DOMAIN, f"zone_{zone.zone_id}"),
    )


def _expected_zone_room_unique_ids(config: FlairZoningConfig) -> set[str]:
    """Return unique_ids for zone/room entities still present in config."""
    from .control.runtime_tracker import RUNTIME_SENSOR_MODES
    from .entity_registry_fix import (
        ROOM_NUMBER_FIELDS,
        ROOM_SELECT_FIELDS,
        ZONE_NUMBER_FIELDS,
        ZONE_SELECT_FIELDS,
    )
    from .models import VentZoningType

    expected: set[str] = set()
    for zone in config.zones.values():
        expected.add(zone_status_unique_id(zone))
        expected.add(zone_hvac_action_unique_id(zone))
        for mode in RUNTIME_SENSOR_MODES:
            expected.add(zone_runtime_unique_id(zone, mode))
        for field in ZONE_NUMBER_FIELDS:
            expected.add(zone_number_unique_id(zone, field))
        for field in ZONE_SELECT_FIELDS:
            expected.add(zone_select_unique_id(zone, field))
        expected.add(zone_select_unique_id(zone, "suspend_zone_mode"))
        expected.add(zone_entity_object_id(zone, "restriction_ratio_risk_acked"))
        expected.add(zone_entity_object_id(zone, "user_thermostat_override"))
    for room in config.rooms.values():
        for field in ROOM_NUMBER_FIELDS:
            expected.add(room_number_unique_id(room, field))
        for field in ROOM_SELECT_FIELDS:
            expected.add(room_select_unique_id(room, field))
        expected.add(room_entity_object_id(room, "active"))
        expected.add(room_entity_object_id(room, "motion_enabled"))
        expected.add(room_entity_object_id(room, "override_eco_mode"))
        expected.add(room_entity_object_id(room, "active_reason"))
        expected.add(room_entity_object_id(room, "comfort_state"))
        expected.add(room_entity_object_id(room, "temperature"))
        expected.add(room_entity_object_id(room, "status"))
        expected.add(room_climate_unique_id(room))
        for vent in room.vents:
            if vent.vent_zoning_type == VentZoningType.MANUAL:
                expected.add(manual_vent_position_unique_id(vent))
            elif vent.vent_zoning_type == VentZoningType.SMART:
                expected.add(smart_vent_obstructed_unique_id(vent))
                expected.add(smart_vent_position_override_unique_id(vent))
        for sensor in room.window_door_sensors:
            if sensor.entity_id:
                expected.add(
                    window_door_sensor_open_response_unique_id(sensor.entity_id)
                )
    return expected


def async_cleanup_orphan_zone_room_registry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    config: FlairZoningConfig,
) -> None:
    """Remove devices and entity-registry rows for deleted zones/rooms."""
    expected_zone_ids = set(config.zones)
    expected_room_ids = set(config.rooms)
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)

    for device in list(device_registry.devices.values()):
        if entry.entry_id not in device.config_entries:
            continue
        remove = False
        for ident_domain, ident in device.identifiers:
            if ident_domain != DOMAIN:
                continue
            if ident.startswith("zone_"):
                zone_id = ident.removeprefix("zone_")
                if zone_id not in expected_zone_ids:
                    remove = True
                    break
            elif ident.startswith("room_"):
                room_id = ident.removeprefix("room_")
                if room_id not in expected_room_ids:
                    remove = True
                    break
        if remove:
            _LOGGER.debug("Removing orphan zoning device %s", device.id)
            device_registry.async_remove_device(device.id)

    expected_unique_ids = _expected_zone_room_unique_ids(config)
    zone_prefix = f"{ENTITY_PREFIX}zone_"
    room_prefix = f"{ENTITY_PREFIX}room_"

    for reg_entity in list(entity_registry.entities.values()):
        if reg_entity.platform != DOMAIN:
            continue
        if reg_entity.config_entry_id != entry.entry_id:
            continue
        unique_id = reg_entity.unique_id or ""
        if not (
            unique_id.startswith(zone_prefix) or unique_id.startswith(room_prefix)
        ):
            continue
        if unique_id in expected_unique_ids:
            continue
        _LOGGER.debug(
            "Removing orphan zoning entity %s (unique_id=%s)",
            reg_entity.entity_id,
            unique_id,
        )
        entity_registry.async_remove(reg_entity.entity_id)


def zone_status_unique_id(zone: ThermostatZone) -> str:
    """Unique id for zone status sensor."""
    return zone_entity_object_id(zone, "status")


def zone_hvac_action_unique_id(zone: ThermostatZone) -> str:
    """Unique id for zone HVAC action sensor."""
    return zone_entity_object_id(zone, "hvac_action")


def zone_runtime_unique_id(zone: ThermostatZone, mode: str) -> str:
    """Unique id for a zone cumulative runtime sensor (heating/cooling/fan/idle)."""
    return zone_entity_object_id(zone, f"runtime_{mode}")


def zone_number_unique_id(zone: ThermostatZone, field: str) -> str:
    """Unique id for a zone number entity."""
    return zone_entity_object_id(zone, field)


def zone_select_unique_id(zone: ThermostatZone, field: str) -> str:
    """Unique id for a zone select entity."""
    return zone_entity_object_id(zone, field)


def room_number_unique_id(room: ZoningRoom, field: str) -> str:
    """Unique id for a room number entity."""
    return room_entity_object_id(room, field)


def room_select_unique_id(room: ZoningRoom, field: str) -> str:
    """Unique id for a room select entity."""
    return room_entity_object_id(room, field)


def room_climate_unique_id(room: ZoningRoom) -> str:
    """Unique id for the owned room climate thermostat entity."""
    return room_entity_object_id(room, "climate")


def integration_entity_object_id(function: str) -> str:
    """Entity object id for integration-level entities."""
    return f"{ENTITY_PREFIX}{function}"


def window_door_sensor_open_response_unique_id(sensor_entity_id: str) -> str:
    """Unique id for per-sensor open-response override select."""
    object_id = sensor_entity_id.split(".", 1)[-1]
    return f"{ENTITY_PREFIX}sensor_{make_entity_slug(object_id)}_open_response"


def zone_entity_object_id(zone: ThermostatZone, function: str) -> str:
    """Entity object id for zone-scoped entities."""
    slug = make_entity_slug(zone.name)
    return f"{ENTITY_PREFIX}zone_{slug}_{function}"


def room_entity_object_id(room: ZoningRoom, function: str) -> str:
    """Entity object id for room-scoped entities."""
    slug = make_entity_slug(room.name)
    return f"{ENTITY_PREFIX}room_{slug}_{function}"


def manual_vent_position_object_id(
    room_name: str,
    vent_name: str,
    *,
    suffix: int | None = None,
) -> str:
    """Object id for an auto-created manual vent position select."""
    object_id = (
        f"{ENTITY_PREFIX}room_{make_entity_slug(room_name)}"
        f"_vent_{make_entity_slug(vent_name)}_position"
    )
    if suffix is not None:
        object_id = f"{object_id}_{suffix}"
    return object_id


def allocate_manual_vent_entity_id(
    room_name: str,
    vent_name: str,
    used: set[str],
) -> str:
    """Return a unique select.entity_id for a manual vent position."""
    object_id = manual_vent_position_object_id(room_name, vent_name)
    entity_id = f"select.{object_id}"
    suffix = 2
    while entity_id in used:
        object_id = manual_vent_position_object_id(
            room_name, vent_name, suffix=suffix
        )
        entity_id = f"select.{object_id}"
        suffix += 1
    used.add(entity_id)
    return entity_id


def manual_vent_position_unique_id(vent: ZoningVent) -> str:
    """Unique id for a manual vent position select (object id without domain)."""
    entity_id = vent.entity_id or ""
    if entity_id.startswith("select."):
        return entity_id.removeprefix("select.")
    name = vent.name or "vent"
    return manual_vent_position_object_id("room", name)


def smart_vent_obstructed_unique_id(vent: ZoningVent) -> str:
    """Unique id for smart vent obstruction-state select."""
    object_id = (vent.entity_id or "cover.vent").split(".", 1)[-1]
    return f"{ENTITY_PREFIX}vent_{make_entity_slug(object_id)}_obstruction_state"


def smart_vent_position_override_unique_id(vent: ZoningVent) -> str:
    """Unique id for transient smart-vent position override select (FR-015l)."""
    object_id = (vent.entity_id or "cover.vent").split(".", 1)[-1]
    return (
        f"{ENTITY_PREFIX}vent_{make_entity_slug(object_id)}_position_override"
    )
