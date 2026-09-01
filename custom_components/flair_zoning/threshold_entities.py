"""Ensure inactive threshold entities exist after integration updates."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import async_get_platforms

from .const import DOMAIN
from .coordinator import FlairZoningCoordinator
from .device_registry import (
    room_entity_object_id,
    room_number_unique_id,
    room_select_unique_id,
    zone_number_unique_id,
    zone_select_unique_id,
)

_LOGGER = logging.getLogger(__name__)


def _platform(hass: HomeAssistant, entry: ConfigEntry, domain: str):
    for platform in async_get_platforms(hass, domain):
        if platform.platform_name == DOMAIN and platform.config_entry == entry:
            return platform
    return None


async def async_ensure_inactive_threshold_entities(
    hass: HomeAssistant,
    entry: ConfigEntry,
    coordinator: FlairZoningCoordinator,
) -> None:
    """Late-register entities added after initial setup (thresholds, eco period, overrides)."""
    from .binary_sensor import RoomUserOverrideBinarySensor
    from .button import RoomReturnToAutoButton
    from .number import RoomThresholdNumber, ZoneEcoAdjustmentPeriodNumber, ZoneThresholdNumber
    from .select import RoomInheritSelect, ZoneInheritSelect

    registry = er.async_get(hass)
    missing_numbers: list = []
    missing_selects: list = []
    missing_binary: list = []
    missing_buttons: list = []

    for zone_id, zone in coordinator.config.zones.items():
        uid = zone_number_unique_id(zone, "inactive_set_point_threshold")
        if registry.async_get_entity_id("number", DOMAIN, uid) is None:
            missing_numbers.append(
                ZoneThresholdNumber(
                    coordinator, entry.entry_id, zone_id, zone, inactive=True
                )
            )
        select_uid = zone_select_unique_id(zone, "inactive_set_point_threshold_source")
        if registry.async_get_entity_id("select", DOMAIN, select_uid) is None:
            missing_selects.append(
                ZoneInheritSelect(
                    coordinator,
                    entry.entry_id,
                    zone_id,
                    zone,
                    "inactive_set_point_threshold_source",
                )
            )
        eco_uid = zone_number_unique_id(zone, "eco_adjustment_period_minutes")
        if registry.async_get_entity_id("number", DOMAIN, eco_uid) is None:
            missing_numbers.append(
                ZoneEcoAdjustmentPeriodNumber(
                    coordinator, entry.entry_id, zone_id, zone
                )
            )
        eco_source_uid = zone_select_unique_id(
            zone, "eco_adjustment_period_minutes_source"
        )
        if registry.async_get_entity_id("select", DOMAIN, eco_source_uid) is None:
            missing_selects.append(
                ZoneInheritSelect(
                    coordinator,
                    entry.entry_id,
                    zone_id,
                    zone,
                    "eco_adjustment_period_minutes_source",
                )
            )

    for room_id, room in coordinator.config.rooms.items():
        zone = coordinator.config.zones.get(room.zone_id)
        if zone is None:
            continue
        uid = room_number_unique_id(room, "inactive_set_point_threshold_custom")
        if registry.async_get_entity_id("number", DOMAIN, uid) is None:
            missing_numbers.append(
                RoomThresholdNumber(
                    coordinator, entry.entry_id, room_id, room, zone, inactive=True
                )
            )
        select_uid = room_select_unique_id(room, "inactive_set_point_threshold")
        if registry.async_get_entity_id("select", DOMAIN, select_uid) is None:
            missing_selects.append(
                RoomInheritSelect(
                    coordinator,
                    entry.entry_id,
                    room_id,
                    room,
                    zone,
                    "inactive_set_point_threshold",
                )
            )
        override_uid = room_entity_object_id(room, "user_override")
        if registry.async_get_entity_id("binary_sensor", DOMAIN, override_uid) is None:
            missing_binary.append(
                RoomUserOverrideBinarySensor(
                    coordinator, entry.entry_id, room_id, room, zone
                )
            )
        auto_uid = room_entity_object_id(room, "return_to_auto")
        if registry.async_get_entity_id("button", DOMAIN, auto_uid) is None:
            missing_buttons.append(
                RoomReturnToAutoButton(
                    coordinator, entry.entry_id, room_id, room, zone
                )
            )

    if missing_numbers:
        platform = _platform(hass, entry, "number")
        if platform is None:
            _LOGGER.error(
                "Inactive threshold number entities missing but number platform unavailable"
            )
        else:
            _LOGGER.warning(
                "Late-registering %d inactive threshold number(s)",
                len(missing_numbers),
            )
            await platform.async_add_entities(missing_numbers)

    if missing_selects:
        platform = _platform(hass, entry, "select")
        if platform is None:
            _LOGGER.error(
                "Inactive threshold select entities missing but select platform unavailable"
            )
        else:
            _LOGGER.warning(
                "Late-registering %d inactive threshold select(s)",
                len(missing_selects),
            )
            await platform.async_add_entities(missing_selects)

    if missing_binary:
        platform = _platform(hass, entry, "binary_sensor")
        if platform is None:
            _LOGGER.error(
                "Room user override binary_sensor(s) missing but binary_sensor platform unavailable"
            )
        else:
            _LOGGER.warning(
                "Late-registering %d room user override binary_sensor(s)",
                len(missing_binary),
            )
            await platform.async_add_entities(missing_binary)

    if missing_buttons:
        platform = _platform(hass, entry, "button")
        if platform is None:
            _LOGGER.error(
                "Room return-to-auto button(s) missing but button platform unavailable"
            )
        else:
            _LOGGER.warning(
                "Late-registering %d room return-to-auto button(s)",
                len(missing_buttons),
            )
            await platform.async_add_entities(missing_buttons)
