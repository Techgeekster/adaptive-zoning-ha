"""Binary sensor platform for Flair Vent Zoning."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import FlairZoningCoordinator
from .device_registry import (
    integration_device_info,
    integration_entity_object_id,
    room_device_info,
    room_entity_object_id,
    zone_device_info,
    zone_entity_object_id,
)
from .entity import FlairZoningCoordinatorEntity, FlairZoningEntityMixin
from .models.room_runtime import RoomRuntimeState
from .util.user_override import (
    room_user_override_active,
    room_user_override_reasons,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up binary sensors from a config entry."""
    coordinator: FlairZoningCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[BinarySensorEntity] = [
        StructureManualOkBinarySensor(coordinator, entry.entry_id),
        HvacClashBinarySensor(coordinator, entry.entry_id),
    ]
    for zone_id, zone in coordinator.config.zones.items():
        entities.append(
            ZoneUserThermostatOverrideBinarySensor(
                coordinator, entry.entry_id, zone_id, zone
            )
        )
    for room_id, room in coordinator.config.rooms.items():
        zone = coordinator.config.zones.get(room.zone_id)
        if zone is None:
            continue
        entities.append(
            RoomUserOverrideBinarySensor(
                coordinator, entry.entry_id, room_id, room, zone
            )
        )
    async_add_entities(entities)


class StructureManualOkBinarySensor(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, BinarySensorEntity
):
    """Flair structure Manual mode precondition sensor."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_translation_key = "structure_manual_ok"

    def __init__(self, coordinator: FlairZoningCoordinator, entry_id: str) -> None:
        """Initialize sensor."""
        super().__init__(coordinator)
        object_id = integration_entity_object_id("structure_manual_ok")
        self._attr_unique_id = object_id
        self._assign_contract_entity_id("binary_sensor", object_id)
        self._attr_device_info = integration_device_info(entry_id)

    @property
    def is_on(self) -> bool | None:
        """Return True when Flair structure is in Manual mode."""
        return self.coordinator.manual_mode_ok

    @property
    def available(self) -> bool:
        """Available when a Flair system mode entity is discovered."""
        return self.coordinator.bridge.find_system_mode_entity_id() is not None


class HvacClashBinarySensor(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, BinarySensorEntity
):
    """On while opposing heat/cool is active across thermostat zones (FR-004a)."""

    _attr_icon = "mdi:home-thermometer-outline"

    def __init__(self, coordinator: FlairZoningCoordinator, entry_id: str) -> None:
        super().__init__(coordinator)
        object_id = integration_entity_object_id("hvac_clash")
        self._attr_unique_id = object_id
        self._assign_contract_entity_id("binary_sensor", object_id)
        self._attr_name = "HVAC clash"
        self._attr_device_info = integration_device_info(entry_id)

    @property
    def is_on(self) -> bool:
        """Return True when a debounced HVAC clash episode is active."""
        return self.coordinator.hvac_clash_active

    @property
    def available(self) -> bool:
        """Available when two or more thermostat zones are configured."""
        return len(self.coordinator.config.zones) >= 2


class ZoneUserThermostatOverrideBinarySensor(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, BinarySensorEntity
):
    """On while user thermostat override is active for the zone (FR-004k–m)."""

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        zone_id: str,
        zone,
    ) -> None:
        """Initialize zone user thermostat override sensor."""
        super().__init__(coordinator)
        self._zone_id = zone_id
        object_id = zone_entity_object_id(zone, "user_thermostat_override")
        self._attr_unique_id = object_id
        self._assign_contract_entity_id("binary_sensor", object_id)
        self._attr_name = "User thermostat override"
        self._attr_device_info = zone_device_info(zone, entry_id)

    @property
    def is_on(self) -> bool:
        """Return True when user thermostat override is active."""
        zone = self.coordinator.config.zones[self._zone_id]
        return bool(zone.runtime_state.user_thermostat_override_active)


class RoomUserOverrideBinarySensor(
    FlairZoningEntityMixin, FlairZoningCoordinatorEntity, BinarySensorEntity
):
    """On while any user override is holding the room off schedule."""

    _attr_icon = "mdi:hand-back-left"

    def __init__(
        self,
        coordinator: FlairZoningCoordinator,
        entry_id: str,
        room_id: str,
        room,
        zone,
    ) -> None:
        super().__init__(coordinator)
        self._room_id = room_id
        self._zone_id = zone.zone_id
        object_id = room_entity_object_id(room, "user_override")
        self._attr_unique_id = object_id
        self._assign_contract_entity_id("binary_sensor", object_id)
        self._attr_name = "User override"
        self._attr_device_info = room_device_info(room, zone)

    @property
    def is_on(self) -> bool:
        room = self.coordinator.config.rooms.get(self._room_id)
        if room is None:
            return False
        runtime = self.coordinator.room_runtime.setdefault(
            self._room_id, RoomRuntimeState()
        )
        zone = self.coordinator.config.zones.get(self._zone_id)
        return room_user_override_active(room, runtime, zone=zone)

    @property
    def extra_state_attributes(self) -> dict:
        room = self.coordinator.config.rooms.get(self._room_id)
        if room is None:
            return {}
        runtime = self.coordinator.room_runtime.setdefault(
            self._room_id, RoomRuntimeState()
        )
        zone = self.coordinator.config.zones.get(self._zone_id)
        reasons = room_user_override_reasons(room, runtime, zone=zone)
        return {
            "reasons": reasons,
            "active_reason": (
                str(room.active_reason) if room.active_reason is not None else None
            ),
            "schedule_override_active": bool(runtime.schedule_override_active),
        }
